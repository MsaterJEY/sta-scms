"""ผู้ใช้ที่กำลังใช้งานอยู่: เก็บเฉพาะเวลาที่เริ่มใช้และ "เวลาใช้งานล่าสุด" ของแต่ละบัญชี ไม่เก็บว่าเปิดหน้าไหนหรือทำอะไร

- collection presence รหัสเอกสาร = user_id, {since, last_seen}
- since = เวลาที่เริ่มใช้งานครั้งนี้ เริ่มนับใหม่เมื่อหายไปเกิน ONLINE_MINUTES หรือออกจากระบบ
- บันทึกเมื่อเปิดหน้าเว็บ (ไม่ถี่กว่า TOUCH_SECONDS) และจากเบราว์เซอร์ทุก 3 นาทีขณะที่แท็บเปิดให้เห็นอยู่ (app.js)
- ถือว่าออนไลน์เมื่อใช้งานภายใน ONLINE_MINUTES ออกจากระบบแล้วหายทันที
"""
from datetime import timedelta

from flask import Blueprint, jsonify, request, session

from .db import repo
from .rbac import GRANTOR, OWNER, admin_rank, user_holdings
from .services import display_name
from .utils import now, now_iso, parse_dt, to_iso

bp = Blueprint("presence", __name__)
ONLINE_MINUTES = 5
TOUCH_SECONDS = 120
HISTORY_HOURS = 24

# ระดับสิทธิ์ที่แสดง: (ป้าย, สี) เรียงจากสูงไปต่ำ
LEVELS = {
    "OWNER": ("เจ้าของ", "success"), "ADMIN+": ("ADMIN+", "dark"), "ADMIN": ("ADMIN", "dark"),
    "BOARD": ("บอร์ด", "primary"), "STAFF": ("อาจารย์ที่ปรึกษา", "primary"), "COMMITTEE": ("กรรมการ", "info"),
    "SUBCOMMITTEE": ("อนุกรรมการ", "info"), "SCI": ("นักศึกษา", "light"), "OTHER_MRU": ("นักศึกษาต่างคณะ", "light"),
    "EXTERNAL": ("บุคคลภายนอก", "light"),
}


def _save(uid):
    old = repo().get("presence", uid) or {}
    last = parse_dt(old.get("last_seen"))
    here = last and now() - last < timedelta(minutes=ONLINE_MINUTES)
    repo().set("presence", uid, {"since": (old.get("since") or old["last_seen"]) if here else now_iso(), "last_seen": now_iso()})
    session["seen"] = int(now().timestamp())


def touch():
    """before_request: บันทึกเวลาใช้งานเมื่อเปิดหน้าเว็บ (ข้ามรูป ไฟล์ และคำขอจากสคริปต์)"""
    uid = session.get("uid")
    if not uid or request.method != "GET" or request.endpoint in (None, "static", "presence.ping"):
        return
    if "text/html" not in request.headers.get("Accept", "text/html"):
        return
    if int(now().timestamp()) - int(session.get("seen") or 0) >= TOUCH_SECONDS:
        _save(uid)


def forget(uid):
    if uid:
        repo().delete("presence", uid)


@bp.route("/api/ping", methods=["POST"])
def ping():
    """เบราว์เซอร์แจ้งว่ายังเปิดอยู่ ตอบกลับจำนวนแจ้งเตือนที่ยังไม่อ่านเพื่ออัปเดตตัวเลขที่กระดิ่ง"""
    uid = session.get("uid")
    if not uid:
        return jsonify(ok=False), 401
    _save(uid)
    return jsonify(ok=True, unread=len(repo().where("notifications", user_id=uid, is_read=False)))


def level_of(user, holdings):
    rank = admin_rank(user)
    if rank:
        return {OWNER: "OWNER", GRANTOR: "ADMIN+"}.get(rank, "ADMIN")
    have = {h["position"].get("level") for h in holdings}
    return next((x for x in LEVELS if x in have), None) or (user.get("account_type") if user.get("account_type") in LEVELS else "EXTERNAL")


def ago(seconds):
    if seconds < 60:
        return "เมื่อสักครู่"
    if seconds < 3600:
        return f"{seconds // 60} นาทีที่แล้ว"
    return f"{seconds // 3600} ชั่วโมงที่แล้ว"


def duration(seconds):
    """เวลาที่อยู่ในระบบ เช่น 12 นาที 05 วินาที (app.js นับต่อทุกวินาทีในรูปแบบเดียวกัน)"""
    h, m, s = seconds // 3600, seconds // 60 % 60, seconds % 60
    return (f"{h} ชม. " if h else "") + (f"{m} นาที " if h or m else "") + (f"{s:02d}" if h or m else str(s)) + " วินาที"


def recent():
    """บัญชีที่ใช้งานใน 24 ชั่วโมง ล่าสุดขึ้นก่อน"""
    t = now()
    rows = []
    for p in repo().since("presence", "last_seen", to_iso(t - timedelta(hours=HISTORY_HOURS))):
        u = repo().get("users", p["id"])
        if not u or u.get("status") != "ACTIVE":
            continue
        holdings = user_holdings(u["id"])
        secs = max(0, int((t - parse_dt(p["last_seen"])).total_seconds()))
        stay = max(0, int((t - (parse_dt(p.get("since")) or parse_dt(p["last_seen"]))).total_seconds()))
        rows.append({"id": u["id"], "name": display_name(u), "code": u.get("student_code") or u.get("email") or "",
                     "level": level_of(u, holdings), "positions": [h["position"].get("name") or "" for h in holdings],
                     "last_seen": p["last_seen"], "ago": ago(secs), "online": secs < ONLINE_MINUTES * 60,
                     "stay": stay, "stay_text": duration(stay)})
    return sorted(rows, key=lambda r: r["last_seen"], reverse=True)
