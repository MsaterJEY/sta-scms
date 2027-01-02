"""ชั้นเข้าถึงข้อมูล (Repository)

ใช้ Cloud Firestore เมื่อมี FIREBASE_CREDENTIALS
ถ้าไม่มีจะใช้ไฟล์ JSON ในเครื่องแทน (สำหรับพัฒนา/ทดสอบเท่านั้น)

ใช้เฉพาะ query แบบเท่ากับ (equality) หรือช่วงของฟิลด์เดียว (since) เพื่อไม่ต้องสร้าง composite index
การเรียงลำดับทำใน Python (ข้อมูลระดับหลักพันรายการ)
"""
import base64
import copy
import json
import os
import threading
import time
import uuid

from flask import has_request_context, request, session

_repo = None


class LocalRepo:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.lock = threading.Lock()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            self._write({})

    def _read(self):
        with open(self.path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, data):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def get(self, col, doc_id):
        if not doc_id:
            return None
        with self.lock:
            doc = self._read().get(col, {}).get(str(doc_id))
        return dict(doc, id=str(doc_id)) if doc is not None else None

    def add(self, col, data):
        doc_id = uuid.uuid4().hex[:20]
        self.set(col, doc_id, data)
        return doc_id

    def set(self, col, doc_id, data, merge=False):
        data = {k: v for k, v in data.items() if k != "id"}
        with self.lock:
            db = self._read()
            c = db.setdefault(col, {})
            if merge and str(doc_id) in c:
                c[str(doc_id)].update(data)
            else:
                c[str(doc_id)] = data
            self._write(db)
        return str(doc_id)

    def bump(self, col, doc_id, by):
        """บวกจำนวนเข้าไปในเอกสาร: by = {ฟิลด์: จำนวน หรือ {ฟิลด์ย่อย: จำนวน}}"""
        def plus(d, inc):
            for k, v in inc.items():
                d[k] = plus(dict(d.get(k) or {}), v) if isinstance(v, dict) else (d.get(k) or 0) + v
            return d
        with self.lock:
            db = self._read()
            c = db.setdefault(col, {})
            c[str(doc_id)] = plus(c.get(str(doc_id)) or {}, by)
            self._write(db)

    def set_many(self, items):
        """เขียนหลายเอกสารในครั้งเดียว: items = [(collection, doc_id, data)]"""
        with self.lock:
            db = self._read()
            for col, doc_id, data in items:
                db.setdefault(col, {})[str(doc_id)] = {k: v for k, v in data.items() if k != "id"}
            self._write(db)

    def update(self, col, doc_id, data):
        data = {k: v for k, v in data.items() if k != "id"}
        with self.lock:
            db = self._read()
            c = db.setdefault(col, {})
            if str(doc_id) not in c:
                raise KeyError(f"{col}/{doc_id} not found")
            c[str(doc_id)].update(data)
            self._write(db)

    def delete(self, col, doc_id):
        with self.lock:
            db = self._read()
            db.get(col, {}).pop(str(doc_id), None)
            self._write(db)

    def where(self, col, **eq):
        with self.lock:
            items = self._read().get(col, {})
        out = []
        for k, v in items.items():
            if all(v.get(f) == val for f, val in eq.items()):
                out.append(dict(v, id=k))
        return out

    def all(self, col):
        return self.where(col)

    def since(self, col, field, value):
        """เอกสารที่ค่าในฟิลด์ (เวลาแบบ ISO) ตั้งแต่ value เป็นต้นไป"""
        return [d for d in self.where(col) if (d.get(field) or "") >= value]

    def latest(self, col, field, n):
        """n เอกสารล่าสุดตามฟิลด์เวลา"""
        return sorted(self.where(col), key=lambda d: d.get(field) or "", reverse=True)[:n]

    def count(self, col, **eq):
        return len(self.where(col, **eq))

    def fresh(self, col, doc_id):
        return self.get(col, doc_id)

    def fresh_where(self, col, **eq):
        return self.where(col, **eq)


class FirestoreRepo:
    def __init__(self, cred_raw):
        import firebase_admin
        from firebase_admin import credentials, firestore

        raw = cred_raw.strip()
        if not raw.startswith("{"):
            raw = base64.b64decode(raw).decode("utf-8")
        info = json.loads(raw)
        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(info))
        self.client = firestore.client()

    def _doc(self, snap):
        d = snap.to_dict() or {}
        d["id"] = snap.id
        return d

    def get(self, col, doc_id):
        if not doc_id:
            return None
        snap = self.client.collection(col).document(str(doc_id)).get()
        return self._doc(snap) if snap.exists else None

    def add(self, col, data):
        data = {k: v for k, v in data.items() if k != "id"}
        ref = self.client.collection(col).document()
        ref.set(data)
        return ref.id

    def set(self, col, doc_id, data, merge=False):
        data = {k: v for k, v in data.items() if k != "id"}
        self.client.collection(col).document(str(doc_id)).set(data, merge=merge)
        return str(doc_id)

    def bump(self, col, doc_id, by):
        """บวกจำนวนที่ฐานข้อมูลโดยไม่ต้องอ่านก่อน คนเข้าพร้อมกันจึงไม่นับทับกัน"""
        from google.cloud.firestore_v1 import Increment

        def inc(d):
            return {k: inc(v) if isinstance(v, dict) else Increment(v) for k, v in d.items()}
        self.client.collection(col).document(str(doc_id)).set(inc(by), merge=True)

    def set_many(self, items):
        """เขียนหลายเอกสารด้วย batch (1 round trip ต่อ 400 เอกสาร): items = [(collection, doc_id, data)]"""
        items = list(items)
        for i in range(0, len(items), 400):
            batch = self.client.batch()
            for col, doc_id, data in items[i:i + 400]:
                batch.set(self.client.collection(col).document(str(doc_id)), {k: v for k, v in data.items() if k != "id"})
            batch.commit()

    def update(self, col, doc_id, data):
        data = {k: v for k, v in data.items() if k != "id"}
        self.client.collection(col).document(str(doc_id)).update(data)

    def delete(self, col, doc_id):
        self.client.collection(col).document(str(doc_id)).delete()

    def where(self, col, **eq):
        from google.cloud.firestore_v1.base_query import FieldFilter

        q = self.client.collection(col)
        for f, v in eq.items():
            q = q.where(filter=FieldFilter(f, "==", v))
        return [self._doc(s) for s in q.stream()]

    def all(self, col):
        return [self._doc(s) for s in self.client.collection(col).stream()]

    def since(self, col, field, value):
        """เอกสารที่ค่าในฟิลด์ (เวลาแบบ ISO) ตั้งแต่ value เป็นต้นไป ใช้ดัชนีฟิลด์เดียวที่ Firestore สร้างให้เอง"""
        from google.cloud.firestore_v1.base_query import FieldFilter

        return [self._doc(s) for s in self.client.collection(col).where(filter=FieldFilter(field, ">=", value)).stream()]

    def latest(self, col, field, n):
        """n เอกสารล่าสุดตามฟิลด์เวลา อ่านเฉพาะ n รายการ ไม่อ่านทั้ง collection"""
        return [self._doc(s) for s in self.client.collection(col).order_by(field, direction="DESCENDING").limit(n).stream()]

    def count(self, col, **eq):
        """นับจำนวนโดยไม่อ่านเอกสาร (Firestore คิด 1 ครั้งต่อ 1,000 รายการ) ถ้านับไม่ได้จึงอ่านแล้วนับเอง"""
        from google.cloud.firestore_v1.base_query import FieldFilter

        try:
            q = self.client.collection(col)
            for f, v in eq.items():
                q = q.where(filter=FieldFilter(f, "==", v))
            return int(q.count(alias="n").get()[0][0].value)
        except Exception as e:
            if quota_exceeded(e):
                raise
            return len(self.where(col, **eq))


# ข้อมูลที่เปลี่ยนไม่บ่อยแต่ทุกหน้าอ่านซ้ำ จำไว้ชั่วคราวเพื่อประหยัดโควตาอ่านของ Firestore (ฟรี 50,000 เอกสารต่อวัน)
CACHED = {"system_settings", "site_content", "positions", "divisions", "programs", "academic_years", "student_level_codes",
          "announcement_categories", "faq_categories", "faqs", "ticket_categories", "equipment_categories", "home_banners",
          "announcements", "org_members", "org_charts", "calendar_entries", "approval_flows",
          "team_events", "team_positions", "team_applications", "join_rounds", "recruitment_rounds", "audit_logs", "site_stats"}
CACHE_SECONDS = 300  # 5 นาที ข้อมูลส่วนตัวที่ต้องเห็นผลทันทีให้ใช้ fresh / fresh_where


def quota_exceeded(e):
    """ข้อผิดพลาดจาก Firestore ว่าใช้โควตาเต็ม (gRPC RESOURCE_EXHAUSTED / HTTP 429)"""
    return type(e).__name__ in ("ResourceExhausted", "TooManyRequests")


class CachedRepo:
    """ครอบ repo จริง: จำผลอ่านของ CACHED ไว้ CACHE_SECONDS วินาที ในเครื่องเดียวกัน

    - อ่านค่าสดเสมอเมื่อบันทึกข้อมูล (ไม่ใช่ GET) และงาน cron ผู้ที่เพิ่งบันทึกจะไม่ได้ค่าที่จำไว้ก่อนการบันทึกของตน (อาจได้เซิร์ฟเวอร์คนละเครื่อง)
    - เขียนแล้วล้างที่จำไว้ของ collection นั้นทันที
    - โควตาเต็ม: ใช้ค่าเดิมที่เคยอ่านได้ ถ้าไม่มีจึงแจ้งข้อผิดพลาด
    """

    def __init__(self, inner):
        self.inner = inner
        self.store = {}
        self.gates = {}
        self.lock = threading.Lock()

    @staticmethod
    def _may_use(col, at):
        return (has_request_context() and request.method in ("GET", "HEAD") and not request.path.startswith("/cron")
                and time.time() - at < CACHE_SECONDS
                and at > (session.get("wrote") or 0) + 1)

    def _valid(self, col, key):
        """ค่าที่จำไว้ (เวลาที่อ่าน, ค่า) ถ้าคำขอนี้ใช้ได้"""
        hit = self.store.get((col, key))
        if not hit or not has_request_context() or request.method not in ("GET", "HEAD"):
            return None
        # ในหนึ่งหน้าอ่านเรื่องเดิมครั้งเดียวพอ แม้เป็นผู้ที่เพิ่งบันทึก
        mine = hit[0] >= request.environ.setdefault("sta.t0", time.time())
        return hit if mine or self._may_use(col, hit[0]) else None

    def _read(self, col, key, load, pick=None):
        """pick: หาคำตอบจากรายการทั้ง collection ที่จำไว้แล้ว โดยไม่ต้องอ่านใหม่"""
        if col not in CACHED:
            return load()
        if has_request_context():
            request.environ.setdefault("sta.t0", time.time())
        with self.lock:
            gate = self.gates.setdefault((col, key), threading.Lock()) if len(self.gates) < 5000 else threading.Lock()
        with gate:  # คนเข้าพร้อมกันหลายคน อ่านจริงครั้งเดียว ที่เหลือรอใช้ผลเดียวกัน
            hit = self._valid(col, key)
            if hit:
                return copy.deepcopy(hit[1])
            whole = self._valid(col, ("all",)) if pick else None
            if whole:
                return copy.deepcopy(pick(whole[1]))
            return self._load(col, key, load)

    def _load(self, col, key, load):
        hit = self.store.get((col, key))
        started = time.time()  # นับอายุจากตอนเริ่มอ่าน ถ้ามีคนบันทึกระหว่างอ่าน ผู้บันทึกจะไม่ได้ค่านี้
        try:
            value = load()
        except Exception as e:
            if hit and quota_exceeded(e):
                return copy.deepcopy(hit[1])
            raise
        with self.lock:
            self.store[(col, key)] = (started, copy.deepcopy(value))
        return value

    def _forget(self, col):
        with self.lock:
            for k in [k for k in self.store if k[0] == col]:
                del self.store[k]

    def get(self, col, doc_id):
        return self._read(col, ("get", str(doc_id)), lambda: self.inner.get(col, doc_id),
                          lambda rows: next((d for d in rows if d["id"] == str(doc_id)), None))

    def where(self, col, **eq):
        return self._read(col, ("where", repr(sorted(eq.items()))), lambda: self.inner.where(col, **eq),
                          lambda rows: [d for d in rows if all(d.get(f) == v for f, v in eq.items())])

    def fresh(self, col, doc_id):
        """อ่านค่าล่าสุดจากฐานข้อมูลเสมอ ใช้ก่อนเขียนทับในหน้าที่เป็น GET และหน้าของเจ้าของข้อมูลเอง"""
        return self.inner.get(col, doc_id)

    def fresh_where(self, col, **eq):
        return self.inner.where(col, **eq)

    def all(self, col):
        return self._read(col, ("all",), lambda: self.inner.all(col))

    def since(self, col, field, value):
        return self.inner.since(col, field, value)

    def latest(self, col, field, n):
        return self._read(col, ("latest", field, n), lambda: self.inner.latest(col, field, n))

    def count(self, col, **eq):
        return self.inner.count(col, **eq)

    def add(self, col, data):
        try:
            return self.inner.add(col, data)
        finally:
            self._forget(col)

    def set(self, col, doc_id, data, merge=False):
        try:
            return self.inner.set(col, doc_id, data, merge=merge)
        finally:
            self._forget(col)

    def bump(self, col, doc_id, by):
        """ตัวนับ: ไม่ล้างค่าที่จำไว้ ไม่อย่างนั้นทุกครั้งที่นับจะต้องอ่านใหม่"""
        return self.inner.bump(col, doc_id, by)

    def set_many(self, items):
        items = list(items)
        try:
            return self.inner.set_many(items)
        finally:
            for col in {i[0] for i in items}:
                self._forget(col)

    def update(self, col, doc_id, data):
        try:
            return self.inner.update(col, doc_id, data)
        finally:
            self._forget(col)

    def delete(self, col, doc_id):
        try:
            return self.inner.delete(col, doc_id)
        finally:
            self._forget(col)


def init_repo(app):
    global _repo
    cred = app.config.get("FIREBASE_CREDENTIALS")
    if cred:
        _repo = CachedRepo(FirestoreRepo(cred))
        app.config["DB_BACKEND"] = "firestore"
    else:
        _repo = LocalRepo(app.config["LOCAL_DB_PATH"])
        app.config["DB_BACKEND"] = "local"
    return _repo


def repo():
    return _repo
