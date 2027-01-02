"""ทดสอบการทำงานหลักแบบ end-to-end ด้วยฐานข้อมูลไฟล์ชั่วคราว

รัน: python tests/smoke_test.py
"""
import io
import os
import re
import sys
import tempfile
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.pop("FIREBASE_CREDENTIALS", None)

from app import create_app  # noqa: E402
from app.db import repo  # noqa: E402
from app.utils import now  # noqa: E402

tmp = tempfile.mkdtemp()
app = create_app(LOCAL_DB_PATH=os.path.join(tmp, "db.json"), LOCAL_UPLOAD_DIR=os.path.join(tmp, "up"),
                 WTF_CSRF_ENABLED=False, TESTING=True, SETUP_TOKEN="tok", CRON_SECRET="cron", SERVER_NAME="localhost",
                 ACTIVITIES_ENABLED=True)

PW = "demo12345"
FAILS = []


def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def dt(days=0, hours=0):
    return (now() + timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M")


def client_for(code):
    c = app.test_client()
    r = c.post("/login", data={"identifier": code, "password": PW})
    assert r.status_code == 302, f"login {code} failed"
    return c


def get_ok(c, url, label=None):
    r = c.get(url)
    check(r.status_code == 200, f"GET {label or url} -> {r.status_code}")
    return r


with app.app_context():
    import subprocess
    env = dict(os.environ, LOCAL_DB_PATH=os.path.join(tmp, "db.json"), LOCAL_UPLOAD_DIR=os.path.join(tmp, "up"))
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "scripts", "seed.py"), "--demo",
                    "--admin-email", "admin@demo.local", "--admin-password", PW], check=True, env=env)

    print("== public")
    pub = app.test_client()
    for u in ["/", "/news", "/faq", "/login", "/register"]:
        get_ok(pub, u)
    check(pub.get("/app/").status_code == 302, "dashboard requires login")
    print("== two systems: club website vs management system")
    for u in ["/equipment/", "/team/", "/join/", "/tickets/", "/documents/", "/members/"]:
        check(pub.get(u).status_code == 302, f"guest sent to login: {u}")
    for u in ["/org/", "/tickets/anon", "/news", "/faq"]:
        check(pub.get(u).status_code == 200, f"website page open to guests: {u}")
    hp = pub.get("/").get_data(as_text=True)
    check('id="sideMenu"' not in hp and 'data-gate="login"' in hp and 'data-gate="register"' in hp and 'id="sysGate"' in hp,
          "website shows only login/register (with system notice) and no system sidebar")
    lp = pub.get("/login?next=/equipment/").get_data(as_text=True)
    check("ระบบบริหารสโมสรนักศึกษา" in lp and "กรุณาเข้าสู่ระบบก่อน" in lp and "กลับหน้าเว็บไซต์สโมสร" in lp, "login page explains the management system")
    check("สมัครสมาชิก" in pub.get("/register").get_data(as_text=True), "register page renamed to สมัครสมาชิก")
    check(pub.get("/setup?token=tok").status_code == 200, "setup page with token")
    check(pub.get("/setup").status_code == 404, "setup hidden without token")

    print("== register + student code parsing")
    pub.post("/register", data={"mode": "student", "student_code": "406765007", "first_name": "สมชาย", "last_name": "ใจดี",
                                "email": "s7@demo.local", "password": PW, "password2": PW, "consent": "1"})
    check(not repo().where("users", email="s7@demo.local"), "register needs a gender choice")
    r = pub.post("/register", data={"mode": "student", "student_code": "406765007", "first_name": "สมชาย", "last_name": "ใจดี",
                                    "gender": "N", "email": "s7@demo.local", "password": PW, "password2": PW, "consent": "1"})
    check(r.status_code == 302, "register SCI")
    u7 = repo().where("users", student_code="406765007")[0]
    check(u7["account_type"] == "SCI" and u7["year_level"] == 3 and u7["program_code"] == "65", "parse 406765007 -> SCI ปี 3 สาขา 65")
    u_other = repo().where("users", student_code="406111011")[0]
    check(u_other["account_type"] == "OTHER_MRU", "406111011 -> OTHER_MRU")
    r = pub.post("/register", data={"mode": "external", "first_name": "a", "last_name": "b", "gender": "M", "email": "x@x.com",
                                    "password": PW, "password2": PW, "consent": "1"})
    check(not repo().where("users", email="x@x.com"), "external registration blocked by default")

    admin = client_for("admin@demo.local")
    pres, psec, avp, asec = (client_for(c) for c in ("406765001", "406765002", "406765003", "406765004"))
    eqh, ph, pr, acvp = (client_for(c) for c in ("406765005", "406765006", "406765008", "406765009"))
    stu, other = client_for("406865010"), client_for("406111011")
    s7 = client_for("406765007")

    print("== admin pages")
    for u in ["/admin/users", "/admin/users?review=1", "/admin/holders", "/admin/positions", "/admin/years", "/admin/programs",
              "/admin/settings", "/admin/permissions", "/admin/audit", f"/admin/users/{u7['id']}"]:
        get_ok(admin, u)
    check(stu.get("/admin/users").status_code == 403, "student blocked from admin")
    r = admin.post("/admin/holders", data={"action": "add", "identifier": "406865010", "position_id": "EQUIP_HEAD", "year": 2569})
    check(len(repo().where("position_holders", position_id="EQUIP_HEAD", status="ACTIVE")) == 1, "single-holder EQUIP_HEAD not duplicated")
    r = admin.post("/admin/permissions", data={"perm": "eqp.manage", "roles": ["PR"]})
    check(r.status_code == 403, "locked permission cannot be changed")

    print("== dashboard / exports")
    for c in (stu, eqh, avp, pres):
        get_ok(c, "/app/")
        get_ok(c, "/profile")
    ap = stu.get("/app/").get_data(as_text=True)
    check('id="sideMenu"' in ap and "sys-top" in ap and "หน้าเว็บไซต์สโมสร" in ap and "| ระบบบริหารสโมสรนักศึกษา</title>" in ap,
          "management system has its own header, sidebar and title")
    hp = stu.get("/").get_data(as_text=True)
    check('id="sideMenu"' not in hp and 'id="sysGate"' not in hp and 'href="/app/"' in hp, "members on the website get a button into the system")
    r = admin.get("/export/users?fmt=tsv")
    check(r.status_code == 200 and "รหัสนักศึกษา\t" in r.get_data(as_text=True), "export users TSV header")
    r = admin.get("/export/users?fmt=csv")
    check(r.data.startswith("﻿".encode()), "CSV has UTF-8 BOM")
    r = admin.get("/export/users?fmt=xlsx")
    check(r.status_code == 200 and r.data[:2] == b"PK", "XLSX export")
    check(len(repo().all("export_jobs")) >= 3, "export_jobs logged")
    check(stu.get("/export/users?fmt=tsv").status_code == 403, "student cannot export users")

    print("== recruitment (REC)")
    r = ph.post("/recruit/new", data={"title": "รับสมัครกรรมการ 2569", "type": "COMMITTEE", "academic_year": 2569,
                                      "open_at": dt(-1), "close_at": dt(7), "min_year": 1,
                                      "quota_COMM_ACTIVITY": 2, "quota_COMM_PR": 1,
                                      "crit_name": ["บุคลิก", "ความรู้"], "crit_max": [10, 10], "crit_weight": [1, 1]})
    rid = repo().all("recruitment_rounds")[0]["id"]
    ph.post(f"/recruit/{rid}/status", data={"status": "OPEN"})
    check(repo().get("recruitment_rounds", rid)["status"] == "OPEN", "round opened (no approval needed)")
    check(any(a.get("source_type") == "recruitment_round" for a in repo().all("announcements")), "auto draft announcement")
    rps = repo().where("round_positions", round_id=rid)
    rp_ac = next(x for x in rps if x["position_id"] == "COMM_ACTIVITY")["id"]
    rp_sp = next(x for x in rps if x["position_id"] == "COMM_PR")["id"]
    get_ok(stu, f"/recruit/{rid}", "round detail (student)")
    stu.post(f"/recruit/{rid}/apply", data={"choice_1": rp_ac, "choice_2": rp_ac})
    check(not repo().where("member_applications", round_id=rid), "duplicate choice rejected")
    stu.post(f"/recruit/{rid}/apply", data={"choice_1": rp_ac, "choice_2": rp_sp, "gpa": "3.2"})
    s7.post(f"/recruit/{rid}/apply", data={"choice_1": rp_sp, "gpa": "2.8"})
    eqh.post(f"/recruit/{rid}/apply", data={"choice_1": rp_sp})
    other.post(f"/recruit/{rid}/apply", data={"choice_1": rp_sp})
    apps = repo().where("member_applications", round_id=rid)
    check(len(apps) == 2, "BOARD and OTHER_MRU cannot apply; 2 applications")
    stu.post(f"/recruit/{rid}/apply", data={"choice_1": rp_sp})
    check(len(repo().where("member_applications", round_id=rid)) == 2, "one application per round")
    get_ok(ph, f"/recruit/{rid}", "round detail (personnel head)")
    r = ph.get(f"/recruit/{rid}")
    check("3.2" in r.get_data(as_text=True), "personnel head sees GPA")
    r = eqh.get(f"/recruit/{rid}")
    check("3.2" not in r.get_data(as_text=True), "other board does not see GPA")
    for a in apps:
        ph.post(f"/recruit/application/{a['id']}/screen", data={"result": "QUALIFIED"})
    ph.post(f"/recruit/{rid}/sessions", data={"start_at": dt(2), "location": "ห้อง 101"})
    sid = repo().all("interview_sessions")[0]["id"]
    ph.post(f"/recruit/{rid}/sessions", data={"action": "assign", "session_id": sid, "app_ids": [a["id"] for a in apps]})
    crits = repo().where("score_criteria", round_id=rid)
    for c, score_val in ((eqh, 8), (pres, 9)):
        for a in apps:
            c.post(f"/recruit/application/{a['id']}/score", data={"action": "submit", **{f"c_{k['id']}": score_val for k in crits}})
    check(len([s for s in repo().all("interview_scores") if s.get("submitted_at")]) == 8, "board scores submitted")
    eqh.post(f"/recruit/application/{apps[0]['id']}/score", data={"action": "submit", **{f"c_{k['id']}": 1 for k in crits}})
    check(all(s["score"] == 8 for s in repo().where("interview_scores", scorer_id=repo().where("users", student_code="406765005")[0]["id"])), "score locked after submit")
    check(stu.get(f"/recruit/application/{apps[0]['id']}/score").status_code == 403, "student cannot score")
    get_ok(ph, f"/recruit/{rid}/batch", "batch form")
    form = {}
    for a in apps:
        ch = sorted(repo().where("application_choices", application_id=a["id"]), key=lambda c: c["rank"])[0]
        form[f"res_{a['id']}"] = "PASS"
        form[f"choice_{a['id']}"] = ch["id"]
    ph.post(f"/recruit/{rid}/batch", data=form)
    bid = repo().all("selection_batches")[0]["id"]
    check(ph.get(f"/export/recruit_results?fmt=tsv&batch_id={bid}").status_code == 403, "results export blocked before approval")
    get_ok(avp, f"/recruit/batch/{bid}", "batch view (ADMIN_VP)")
    get_ok(avp, "/app/approvals", "approvals center")
    avp.post(f"/recruit/batch/{bid}", data={"action": "reject"})
    check(repo().get("selection_batches", bid)["status"] == "PENDING", "reject without reason refused")
    avp.post(f"/recruit/batch/{bid}", data={"action": "approve"})
    b = repo().get("selection_batches", bid)
    check(b["status"] == "PENDING", "ALL mode: 1/2 approval not final")
    eqh.post(f"/recruit/batch/{bid}", data={"action": "approve"})
    check(len(repo().all("approval_logs")) == 1, "non-approver cannot approve")
    ph.post(f"/recruit/batch/{bid}", data={"action": "announce"})
    check(not any(a.get("source_type") == "selection_batch" for a in repo().all("announcements")), "cannot draft result announcement before approval")
    asec.post(f"/recruit/batch/{bid}", data={"action": "approve"})
    check(repo().get("selection_batches", bid)["status"] == "APPROVED", "ALL mode: approved after both")
    r = ph.get(f"/export/recruit_results?fmt=tsv&batch_id={bid}")
    check(r.status_code == 200 and "406865010" in r.get_data(as_text=True), "results export after approval")
    ph.post(f"/recruit/batch/{bid}", data={"action": "announce"})
    ann = next(a for a in repo().all("announcements") if a.get("source_type") == "selection_batch")
    get_ok(stu, "/recruit/my", "my applications")
    res = repo().where("selection_results", user_id=repo().where("users", student_code="406865010")[0]["id"])[0]
    stu.post("/recruit/my", data={"result_id": res["id"], "action": "confirm"})
    check(repo().where("position_holders", user_id=res["user_id"], position_id="COMM_ACTIVITY", status="ACTIVE"), "appointment creates position holder")

    print("== announcements (ANN)")
    get_ok(pr, "/manage/announcements")
    get_ok(pr, f"/manage/announcements/{ann['id']}/edit", "announcement edit")
    pr.post(f"/manage/announcements/{ann['id']}/status", data={"action": "publish"})
    check(repo().get("announcements", ann["id"])["status"] == "PUBLISHED", "result announcement published after approval")
    get_ok(pub, f"/news/{ann['slug']}", "public news detail")
    pr.post("/manage/announcements/new", data={"title": "ข่าวทดสอบ", "body": "เนื้อหา", "category_id": "NEWS"})
    a2 = next(a for a in repo().all("announcements") if a["title"] == "ข่าวทดสอบ")
    pr.post(f"/manage/announcements/{a2['id']}/status", data={"action": "schedule", "publish_at": dt(hours=-1)})
    check("ข่าวทดสอบ" in pub.get("/news").get_data(as_text=True), "scheduled (past) visible")
    check(stu.get("/manage/announcements").status_code == 403, "student cannot manage announcements")

    print("== FAQ")
    acvp_sec = client_for("406765004")  # ADMIN_SEC is DIV_SEC
    acvp_sec.post("/manage/faq", data={"action": "save", "category_id": "GENERAL", "question": "ยืมของยังไง", "answer": "ส่งคำขอ", "published": "1"})
    check("ยืมของยังไง" in pub.get("/faq").get_data(as_text=True), "FAQ visible publicly")

    print("== activities (ACT)")
    acvp.post("/activities/new", data={"title": "ค่ายวิชาการ", "division_id": "ACTIVITY", "start_at": dt(10), "end_at": dt(11), "location": "หอประชุม"})
    act = repo().all("activities")[0]
    check(act["division_id"] == "ACTIVITY", "DIV_VP creates activity in own division")
    r = acvp.post("/activities/new", data={"title": "x", "division_id": "PR", "start_at": dt(1), "end_at": dt(2)})
    check(r.status_code == 403, "cannot create in other division")
    acvp.post(f"/activities/{act['id']}/positions", data={"name": "พิธีกร", "quota": 2, "groups": ["STUDENT"], "open_at": dt(-1), "close_at": dt(5)})
    pos = repo().all("activity_positions")[0]
    acvp.post(f"/activities/position/{pos['id']}/status", data={"status": "OPEN"})
    get_ok(stu, f"/activities/{act['id']}", "activity detail (student)")
    s7.post(f"/activities/position/{pos['id']}/apply")
    eqh.post(f"/activities/position/{pos['id']}/apply")
    other.post(f"/activities/position/{pos['id']}/apply")
    check(len(repo().all("activity_applications")) == 1, "only eligible SCI non-board can apply")
    app_id = repo().all("activity_applications")[0]["id"]
    r = ph.post(f"/activities/application/{app_id}/screen", data={"result": "SCREEN_PASS"})
    check(r.status_code == 403, "personnel head needs delegation to screen")
    get_ok(avp, "/admin/delegations")
    ph_id = repo().where("users", student_code="406765006")[0]["id"]
    avp.post("/admin/delegations", data={"action": "grant", "to_user_id": ph_id, "activity_id": act["id"], "expires_at": dt(30)})
    ph.post(f"/activities/application/{app_id}/screen", data={"result": "SCREEN_PASS"})
    check(repo().get("activity_applications", app_id)["status"] == "SCREEN_PASS", "screen with delegation")
    get_ok(ph, f"/activities/{act['id']}", "activity detail (screener)")
    ph.post(f"/activities/{act['id']}/batch", data={f"res_{app_id}": "APPROVED"})
    sb = repo().all("staff_selection_batches")[0]
    r = ph.post(f"/activities/batch/{sb['id']}", data={"action": "approve"})
    check(r.status_code == 403, "screener cannot approve")
    asec.post(f"/activities/batch/{sb['id']}", data={"action": "approve"})
    check(repo().get("staff_selection_batches", sb["id"])["status"] == "APPROVED", "ANY mode: one approval enough")
    staff = repo().all("activity_staff")[0]
    s7.post(f"/activities/staff/{staff['id']}/confirm", data={"action": "confirm"})
    check(repo().get("activity_staff", staff["id"])["confirm_status"] == "CONFIRMED", "staff confirmed")
    acvp.post(f"/activities/{act['id']}/sessions", data={"name": "วันแรก", "start_at": dt(0, -1), "end_at": dt(0, 2)})
    sess = repo().all("activity_sessions")[0]
    get_ok(acvp, f"/activities/session/{sess['id']}/qr", "QR page")
    tok = acvp.get(f"/activities/session/{sess['id']}/token").get_json()["url"]
    path = tok.split("localhost", 1)[1]
    r = s7.get(path)
    check("เช็กชื่อสำเร็จ" in r.get_data(as_text=True), "QR check-in")
    r = s7.get(path)
    check("ไปแล้ว" in r.get_data(as_text=True), "check-in only once")
    r = stu.get(path)
    check("เฉพาะทีมงาน" in r.get_data(as_text=True), "non-staff cannot check in")
    r = s7.get(f"/activities/checkin/{sess['id']}?t=bad")
    check("หมดอายุ" in r.get_data(as_text=True), "bad token rejected")
    h = repo().all("activity_hours")[0]
    check(abs(h["hours"] - 3.0) < 0.01, "hours computed from attendance")
    get_ok(s7, "/activities/my")
    check(acvp.get(f"/export/activity_staff?fmt=tsv&activity_id={act['id']}").status_code == 200, "staff export")

    print("== equipment (EQP)")

    def snap(client, rid, stage):
        """ผู้ยืมถ่ายรูปก่อนยืม/ตอนคืน"""
        return client.post(f"/equipment/request/{rid}/action", content_type="multipart/form-data",
                           data={"action": "photo", "stage": stage, "photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg")})

    eqh.post("/equipment/manage", data={"category_id": "AV", "code": "SPK", "name": "ลำโพง", "is_serialized": "1",
                                        "replacement_cost": 5000, "is_active": "1"})
    eqh.post("/equipment/manage", data={"category_id": "TENT", "code": "CHR", "name": "เก้าอี้", "quantity_total": 50,
                                        "replacement_cost": 200, "is_active": "1"})
    spk = repo().where("equipment_models", code="SPK")[0]
    chr_ = repo().where("equipment_models", code="CHR")[0]
    for tag in ("SPK-001", "SPK-002"):
        eqh.post(f"/equipment/model/{spk['id']}", data={"action": "add_unit", "asset_tag": tag})
    r = stu.post("/equipment/manage", data={"code": "X", "name": "x"})
    check(r.status_code == 403, "only EQUIP_HEAD manages equipment")
    check(avp.post("/equipment/manage", data={"code": "X", "name": "x"}).status_code == 403, "ADMIN_VP cannot manage equipment")
    get_ok(stu, "/equipment/", "catalog")
    get_ok(stu, f"/equipment/request/new?start={dt(1)}&end={dt(2)}", "request form")
    stu.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(2), "purpose": "งาน", f"qty_{spk['id']}": 1,
                                             f"qty_{chr_['id']}": 10, "consent": "1"})
    req = repo().where("equipment_requests", requester_id=repo().where("users", student_code="406865010")[0]["id"])[0]
    check(req["status"] == "PENDING" and not req["is_self_request"], "request created")
    check(len(repo().where("equipment_photos", request_id=req["id"], stage="PICKUP")) == 1, "photo of the items is saved with the request")
    stu.post("/equipment/request/new", data={"borrow_at": dt(1), "due_at": dt(2), "purpose": "ไม่มีรูป", f"qty_{chr_['id']}": 1, "consent": "1"})
    check(len(repo().all("equipment_requests")) == 1, "request without item photos is refused")
    stu.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(2), "purpose": "x", f"qty_{chr_['id']}": 60, "consent": "1"})
    check(len(repo().all("equipment_requests")) == 1, "over-availability request rejected")
    other.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(2), "purpose": "x", f"qty_{chr_['id']}": 1, "consent": "1"})
    check(len(repo().all("equipment_requests")) == 1, "OTHER_MRU must attach student card")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    other.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(2), "purpose": "x", f"qty_{chr_['id']}": 1,
                                               "consent": "1", "borrower_doc": (io.BytesIO(png), "card.png")})
    check(len(repo().all("borrower_documents")) == 1, "borrower doc uploaded (encrypted)")
    doc = repo().all("borrower_documents")[0]
    raw = open(os.path.join(tmp, "up", doc["file_path"]), "rb").read()
    check(not raw.startswith(b"\x89PNG"), "borrower doc encrypted at rest")
    check(eqh.get(f"/equipment/doc/{doc['id']}").data == png, "EQUIP_HEAD can view decrypted doc")
    check(avp.get(f"/equipment/doc/{doc['id']}").status_code == 403, "others cannot view borrower doc")
    rid_ = req["id"]
    items = repo().where("equipment_request_items", request_id=rid_)
    get_ok(eqh, f"/equipment/request/{rid_}", "request detail (head)")
    appr = {"action": "approve", **{f"approve_{i['id']}": i["qty_requested"] for i in items}}
    kept = repo().where("equipment_photos", request_id=rid_)[0]
    repo().delete("equipment_photos", kept["id"])  # จำลองคำขอเก่าที่ยังไม่มีรูป
    eqh.post(f"/equipment/request/{rid_}/action", data=appr)
    check(repo().get("equipment_requests", rid_)["status"] == "PENDING", "cannot approve a request that has no item photos")
    check("ต้องถ่ายรูปอุปกรณ์ที่จะยืมทั้งหมดก่อน" in stu.get(f"/equipment/request/{rid_}").get_data(as_text=True)
          and "ยังไม่มีรูปอุปกรณ์จากผู้ยืม" in eqh.get(f"/equipment/request/{rid_}").get_data(as_text=True), "both sides see the photo requirement")
    snap(stu, rid_, "PICKUP")
    eqh.post(f"/equipment/request/{rid_}/action", data=appr)
    check(repo().get("equipment_requests", rid_)["status"] == "APPROVED", "approved by EQUIP_HEAD")
    it_spk = next(i for i in items if i["model_id"] == spk["id"])
    ph0 = repo().where("equipment_photos", request_id=rid_)[0]
    check(stu.get(f"/equipment/photo/{ph0['id']}").status_code == 200 and eqh.get(f"/equipment/photo/{ph0['id']}").status_code == 200
          and psec.get(f"/equipment/photo/{ph0['id']}").status_code == 403, "item photo visible to borrower and EQUIP_HEAD only")
    check(snap(eqh, rid_, "PICKUP").status_code == 403, "only the borrower uploads photos")
    snap(stu, rid_, "RETURN")
    check(len(repo().where("equipment_photos", request_id=rid_)) == 1, "return photo not accepted before pickup")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "issue", f"units_{it_spk['id']}": "SPK-001", "receiver_name": "x", "id_checked": "1"})
    check(repo().get("equipment_requests", rid_)["status"] == "ISSUED", "issued")
    check(repo().where("equipment_units", asset_tag="SPK-001")[0]["status"] == "BORROWED", "unit borrowed")
    unit1 = repo().where("equipment_units", asset_tag="SPK-001")[0]
    it_chr = next(i for i in items if i["model_id"] == chr_["id"])
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "return", f"ret_{it_chr['id']}": 8, f"lost_{it_chr['id']}": 2})
    check(repo().get("equipment_requests", rid_)["status"] == "ISSUED", "cannot receive a return before the return photo")
    snap(stu, rid_, "RETURN")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "return", f"ret_{it_chr['id']}": 8, f"lost_{it_chr['id']}": 2})
    check(repo().get("equipment_requests", rid_)["status"] == "PARTIAL_RETURNED", "partial return")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "return", f"unit_{unit1['id']}": "RETURN"})
    check(repo().get("equipment_requests", rid_)["status"] == "PARTIAL_RETURNED", "every return needs a new photo")
    snap(stu, rid_, "RETURN")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "return", f"unit_{unit1['id']}": "RETURN"})
    check(repo().get("equipment_requests", rid_)["status"] == "RETURNED", "fully returned")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "close"})
    check(repo().get("equipment_requests", rid_)["status"] != "CLOSED", "cannot close with lost items and no fine")
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "fine", "type": "LOSS", "amount": 400})
    fine = repo().all("equipment_fines")[0]
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "close"})
    check(repo().get("equipment_requests", rid_)["status"] != "CLOSED", "cannot close with pending fine")
    stu.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(3), "due_at": dt(4), "purpose": "x", f"qty_{chr_['id']}": 1, "consent": "1"})
    check(len(repo().where("equipment_requests", requester_id=req["requester_id"])) == 1, "blocked while fine pending")
    eqh.post(f"/equipment/fine/{fine['id']}", data={"status": "PAID"})
    eqh.post(f"/equipment/request/{rid_}/action", data={"action": "close"})
    check(repo().get("equipment_requests", rid_)["status"] == "CLOSED", "closed after fine paid")
    check(len(repo().all("equipment_transactions")) >= 4, "transactions appended")
    # self request
    eqh.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(2), "purpose": "ใช้เอง", f"qty_{chr_['id']}": 5, "consent": "1"})
    sr = next(r for r in repo().all("equipment_requests") if r.get("is_self_request"))
    i_sr = repo().where("equipment_request_items", request_id=sr["id"])[0]
    r = eqh.post(f"/equipment/request/{sr['id']}/action", data={"action": "approve", f"approve_{i_sr['id']}": 5})
    check(r.status_code == 403, "EQUIP_HEAD cannot approve own request")
    avp.post(f"/equipment/request/{sr['id']}/action", data={"action": "approve", f"approve_{i_sr['id']}": 5})
    check(repo().get("equipment_requests", sr["id"])["status"] == "APPROVED", "ADMIN_VP approves self request")
    eqh.post(f"/equipment/request/{sr['id']}/action", data={"action": "issue", "receiver_name": "me"})
    snap(eqh, sr["id"], "RETURN")
    eqh.post(f"/equipment/request/{sr['id']}/action", data={"action": "return", f"ret_{i_sr['id']}": 5})
    eqh.post(f"/equipment/request/{sr['id']}/action", data={"action": "close"})
    check(repo().get("equipment_requests", sr["id"])["status"] == "RETURNED", "self request needs ADMIN_VP return confirm")
    avp.post(f"/equipment/request/{sr['id']}/action", data={"action": "confirm_return"})
    eqh.post(f"/equipment/request/{sr['id']}/action", data={"action": "close"})
    check(repo().get("equipment_requests", sr["id"])["status"] == "CLOSED", "self request closed after confirm")
    for u in ["/equipment/requests", "/equipment/requests?status=OVERDUE", "/equipment/fines", "/equipment/maintenance", "/equipment/manage",
              f"/equipment/model/{spk['id']}"]:
        get_ok(eqh, u)
    eqh.post("/equipment/maintenance", data={"action": "add", "asset_tag": "SPK-002", "issue": "เสียงแตก"})
    check(repo().where("equipment_units", asset_tag="SPK-002")[0]["status"] == "REPAIR", "unit in repair")
    for ds in ("equipment_models", "equipment_requests", "equipment_fines"):
        check(eqh.get(f"/export/{ds}?fmt=xlsx").status_code == 200, f"export {ds}")

    print("== equipment rules set by EQUIP_HEAD")
    get_ok(eqh, "/equipment/settings")
    check(stu.get("/equipment/settings").status_code == 403 and admin.get("/equipment/settings").status_code == 403
          and avp.post("/equipment/settings", data={"action": "rules", "max_loan_days": 30}).status_code == 403,
          "only EQUIP_HEAD sets loan rules (not even SYS_ADMIN)")
    eqh.post("/equipment/settings", data={"action": "rules", "max_loan_days": 0, "late_fine_per_item": 20})
    check(not repo().get("system_settings", "equipment"), "invalid loan rules rejected")
    eqh.post("/equipment/settings", data={"action": "rules", "max_loan_days": 3, "late_fine_per_item": 20, "late_fine_per_day": "1"})
    es = repo().get("system_settings", "equipment")
    check(es["max_loan_days"] == 3 and es["late_fine_per_item"] == 20 and es["late_fine_per_day"], "EQUIP_HEAD saves loan rules")
    cat_html = stu.get("/equipment/").get_data(as_text=True)
    check("ไม่เกิน <strong>3 วัน</strong>" in cat_html and "20 บาท" in cat_html, "borrowers see the rules in the catalog")
    n_req = len(repo().all("equipment_requests"))
    psec.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(6), "purpose": "ยาวเกิน", "consent": "1", f"qty_{chr_['id']}": 1})
    check(len(repo().all("equipment_requests")) == n_req, "loan longer than the maximum is refused")
    psec.post("/equipment/request/new", content_type="multipart/form-data", data={"photos": (io.BytesIO(b"\xff\xd8\xff\xe0" + b"p" * 120), "p.jpg"), "borrow_at": dt(1), "due_at": dt(3), "purpose": "ทดสอบค่าปรับ", "consent": "1",
                                               f"qty_{chr_['id']}": 2})
    lr = [x for x in repo().all("equipment_requests") if x.get("purpose") == "ทดสอบค่าปรับ"][0]
    check(lr["status"] == "PENDING", "loan within the maximum is accepted")
    li = repo().where("equipment_request_items", request_id=lr["id"])[0]
    eqh.post(f"/equipment/request/{lr['id']}/action", data={"action": "approve", f"qty_{li['id']}": 2})
    eqh.post(f"/equipment/request/{lr['id']}/action", data={"action": "issue", "receiver_name": "x", "id_checked": "1"})
    check(repo().get("equipment_requests", lr["id"])["status"] == "ISSUED", "loan issued")
    from app.utils import to_iso as _to_iso
    repo().update("equipment_requests", lr["id"], {"due_at": _to_iso(now() - timedelta(days=2, hours=1))})
    snap(psec, lr["id"], "RETURN")
    eqh.post(f"/equipment/request/{lr['id']}/action", data={"action": "return", f"ret_{li['id']}": 2})
    lf = repo().where("equipment_fines", request_id=lr["id"])
    check(len(lf) == 1 and lf[0]["type"] == "LATE" and lf[0]["amount"] == 60 and lf[0]["status"] == "PENDING",
          "late return auto-records fine: 1 item x 20 baht x 3 days")
    # ข้อความจากฝ่ายอุปกรณ์ + QR รับเงิน + แจ้งชำระด้วยสลิป
    eqh.post("/equipment/settings", content_type="multipart/form-data",
             data={"action": "payment", "pay_name": "สโมสรนักศึกษา", "pay_note": "โอนแล้วแนบสลิป", "pay_qr": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"q" * 90), "qr.png")})
    es = repo().get("system_settings", "equipment")
    check(es.get("pay_qr_path") and es["max_loan_days"] == 3, "payment QR saved without losing the loan rules")
    check(stu.post("/equipment/settings", data={"action": "payment", "pay_name": "x"}).status_code == 403, "only EQUIP_HEAD sets the payment QR")
    check(psec.post(f"/equipment/request/{lr['id']}/action", data={"action": "feedback", "message": "x"}).status_code == 403, "borrower cannot send feedback")
    eqh.post(f"/equipment/request/{lr['id']}/action", data={"action": "feedback", "message": "คืนช้า 3 วัน กรุณาชำระค่าปรับ", "with_qr": "1"})
    pg = psec.get(f"/equipment/request/{lr['id']}").get_data(as_text=True)
    check("คืนช้า 3 วัน กรุณาชำระค่าปรับ" in pg and "/equipment/pay-qr" in pg and "60.00 บาท" in pg and "สโมสรนักศึกษา" in pg,
          "borrower sees feedback, payment QR and the amount to pay")
    check(psec.get("/equipment/pay-qr").status_code == 200 and app.test_client().get("/equipment/pay-qr").status_code == 302, "payment QR needs login")

    def slip(c, fill):
        return c.post(f"/equipment/request/{lr['id']}/action", content_type="multipart/form-data",
                      data={"action": "slip", "fine_id": lf[0]["id"], "slip": (io.BytesIO(b"\xff\xd8\xff\xe0" + fill * 80), "s.jpg")})
    check(slip(stu, b"a").status_code == 403, "only the borrower submits the slip")
    slip(psec, b"a")
    f1 = repo().get("equipment_fines", lf[0]["id"])
    check(f1["slip_status"] == "SUBMITTED" and f1["status"] == "PENDING", "slip submitted, fine waits for review")
    check(psec.get(f"/equipment/slip/{f1['id']}").status_code == 200 and eqh.get(f"/equipment/slip/{f1['id']}").status_code == 200
          and stu.get(f"/equipment/slip/{f1['id']}").status_code == 403, "slip visible to borrower and EQUIP_HEAD only")
    eqh.post(f"/equipment/fine/{f1['id']}", data={"status": "SLIP_REJECT", "note": "ยอดไม่ครบ"})
    f1 = repo().get("equipment_fines", lf[0]["id"])
    check(f1["slip_status"] == "REJECTED" and not f1["slip_path"] and "ยอดไม่ครบ" in psec.get(f"/equipment/request/{lr['id']}").get_data(as_text=True),
          "EQUIP_HEAD rejects a slip with a reason")
    slip(psec, b"b")
    eqh.post(f"/equipment/fine/{lf[0]['id']}", data={"status": "PAID"})
    f1 = repo().get("equipment_fines", lf[0]["id"])
    check(f1["status"] == "PAID" and f1["slip_status"] == "CONFIRMED", "EQUIP_HEAD confirms the payment")
    psec_id = repo().where("users", student_code="406765002")[0]["id"]
    titles = [n["title"] for n in repo().where("notifications", user_id=psec_id)]
    check(all(any(k in t for t in titles) for k in ["ได้รับอนุมัติ", "รับอุปกรณ์แล้ว", "บันทึกรับคืน", "ค่าปรับคืนอุปกรณ์ล่าช้า", "ข้อความจากฝ่ายอุปกรณ์", "ไม่ผ่าน", "ยืนยันรับชำระแล้ว"]),
          "borrower is notified at every step")
    eqh_id = repo().where("users", student_code="406765005")[0]["id"]
    titles = [n["title"] for n in repo().where("notifications", user_id=eqh_id)]
    check(all(any(k in t for t in titles) for k in ["คำขอยืมอุปกรณ์ใหม่", "ส่งรูปก่อนยืม", "ส่งรูปตอนคืน", "แจ้งชำระเงินแล้ว"]), "EQUIP_HEAD is notified of borrower actions")
    eqh.post(f"/equipment/request/{lr['id']}/action", data={"action": "close"})
    check(repo().get("equipment_requests", lr["id"])["status"] == "CLOSED", "loan closes after the fine is settled")
    # ลบอุปกรณ์/รายชิ้น/หมวด
    eqh.post("/equipment/settings", data={"action": "category", "name": "หมวดทดสอบ"})
    tc = repo().where("equipment_categories", name="หมวดทดสอบ")[0]
    eqh.post("/equipment/manage", data={"category_id": tc["id"], "code": "TMP", "name": "ของชั่วคราว", "is_serialized": "1", "is_active": "1"})
    tmp_m = repo().where("equipment_models", code="TMP")[0]
    eqh.post("/equipment/settings", data={"action": "delete_category", "category_id": tc["id"]})
    check(repo().get("equipment_categories", tc["id"]), "category with equipment cannot be deleted")
    eqh.post(f"/equipment/model/{tmp_m['id']}", data={"action": "add_unit", "asset_tag": "TMP-1"})
    tu = repo().where("equipment_units", asset_tag="TMP-1")[0]
    check(stu.post(f"/equipment/model/{tmp_m['id']}", data={"action": "delete"}).status_code == 403, "others cannot delete equipment")
    eqh.post(f"/equipment/model/{tmp_m['id']}", data={"action": "delete_unit", "unit_id": tu["id"]})
    check(not repo().get("equipment_units", tu["id"]), "EQUIP_HEAD deletes an unused unit")
    eqh.post(f"/equipment/model/{tmp_m['id']}", data={"action": "delete"})
    check(not repo().get("equipment_models", tmp_m["id"]), "never-borrowed equipment is deleted for real")
    eqh.post(f"/equipment/model/{chr_['id']}", data={"action": "delete"})
    check(repo().get("equipment_models", chr_["id"])["is_active"] is False, "borrowed equipment is deactivated, history kept")
    repo().update("equipment_models", chr_["id"], {"is_active": True})
    eqh.post("/equipment/settings", data={"action": "delete_category", "category_id": tc["id"]})
    check(not repo().get("equipment_categories", tc["id"]), "empty category deleted")
    eqh.post("/equipment/settings", data={"action": "rules", "max_loan_days": 7, "late_fine_per_item": 0})

    print("== tickets (TKT)")
    tp_ = get_ok(stu, "/tickets/").get_data(as_text=True)
    check('id="ticketForm"' in tp_ and "คำร้องของฉัน" in tp_ and 'action="/tickets/new"' in tp_, "ticket form and my tickets on one page")
    check("/tickets/" in stu.get("/tickets/new").headers.get("Location", ""), "old /tickets/new opens the combined page")
    check('id="ticketForm"' not in other.get("/tickets/").get_data(as_text=True), "non-science users see no ticket form")
    bad = stu.post("/tickets/new", data={"category_id": "GENERAL", "title": "ค้างไว้", "detail": ""}).get_data(as_text=True)
    check('value="ค้างไว้"' in bad and not repo().where("tickets", title="ค้างไว้"), "invalid form keeps typed values on the same page")
    r = stu.post("/tickets/new", data={"category_id": "GENERAL", "title": "แอร์เสีย", "detail": "ห้อง 201"})
    t1 = repo().where("tickets", title="แอร์เสีย")[0]
    check(r.headers["Location"].endswith(f"/tickets/?sent={t1['id']}") and "เพิ่งส่ง" in stu.get(r.headers["Location"]).get_data(as_text=True),
          "after sending, back to the same page with the new ticket marked")
    check(t1["handler_roles"] == ["ADMIN_SEC", "PRES_SEC"], "normal routing")
    other.post("/tickets/new", data={"category_id": "GENERAL", "title": "x", "detail": "x"})
    check(not repo().where("tickets", title="x"), "OTHER_MRU cannot submit ticket")
    get_ok(psec, f"/tickets/{t1['id']}", "handler views ticket")
    psec.post(f"/tickets/{t1['id']}/action", data={"action": "claim"})
    asec.post(f"/tickets/{t1['id']}/action", data={"action": "claim"})
    check(repo().get("tickets", t1["id"])["handler_id"] == repo().where("users", student_code="406765002")[0]["id"], "first claimer owns")
    asec.post(f"/tickets/{t1['id']}/action", data={"action": "message", "body": "ตอบ"})
    check(not [m for m in repo().where("ticket_messages", ticket_id=t1["id"]) if not m.get("is_internal")], "non-owner handler cannot reply")
    psec.post(f"/tickets/{t1['id']}/action", data={"action": "message", "body": "โน้ตภายใน", "is_internal": "1"})
    psec.post(f"/tickets/{t1['id']}/action", data={"action": "message", "body": "กำลังซ่อม"})
    r = stu.get(f"/tickets/{t1['id']}")
    check("กำลังซ่อม" in r.get_data(as_text=True) and "โน้ตภายใน" not in r.get_data(as_text=True), "submitter sees reply but not internal note")
    check("โน้ตภายใน" in avp.get(f"/tickets/{t1['id']}").get_data(as_text=True), "ADMIN_VP sees internal note (view only)")
    avp.post(f"/tickets/{t1['id']}/action", data={"action": "claim"})
    check(repo().get("tickets", t1["id"])["handler_id"] != repo().where("users", student_code="406765003")[0]["id"], "ADMIN_VP cannot claim")
    psec.post(f"/tickets/{t1['id']}/action", data={"action": "close"})
    check(repo().get("tickets", t1["id"])["status"] != "CLOSED", "close requires reason")
    psec.post(f"/tickets/{t1['id']}/action", data={"action": "close", "reason": "ซ่อมแล้ว"})
    check(repo().get("tickets", t1["id"])["status"] == "CLOSED", "closed")
    stu.post(f"/tickets/{t1['id']}/action", data={"action": "rate", "score": 5})
    check(repo().get("ticket_ratings", t1["id"])["score"] == 5, "rated")
    stu.post(f"/tickets/{t1['id']}/action", data={"action": "reopen"})
    check(repo().get("tickets", t1["id"])["status"] == "IN_PROGRESS", "reopened within 7 days")
    # complaint against ADMIN_SEC, anonymous (SRS v3: ไม่เก็บตัวตนผู้ส่ง ใช้รหัสติดตาม + PIN)
    stu_id = repo().where("users", student_code="406865010")[0]["id"]
    r = stu.post("/tickets/new", data={"category_id": "COMPLAINT", "title": "ร้องเรียนเลขา", "detail": "...", "is_anonymous": "1",
                                       "target_position_ids": ["ADMIN_SEC"], "files": (io.BytesIO(b"x" * 50), "a.txt")},
                 content_type="multipart/form-data")
    t2 = repo().where("tickets", title="ร้องเรียนเลขา")[0]
    html = r.get_data(as_text=True)
    pin = re.search(r"PIN</div><div[^>]*>(\d{6})<", html)
    check(r.status_code == 200 and t2["tracking_code"] in html and pin, "anonymous ticket shows tracking code and PIN once")
    pin = pin.group(1)
    check(t2["submitter_id"] is None and pin not in str(t2) and not t2["files"], "anonymous ticket stores no submitter, no PIN, no files")
    check(t2["created_at"].endswith("T00:00:00+07:00"), "anonymous created_at rounded to the day")
    check(not repo().where("consents", ref=t2["id"]) and stu_id not in str(repo().where("audit_logs", entity_id=t2["id"])),
          "no consent or audit row links the submitter")
    check(t2["handler_roles"] == ["PRES_SEC"] and "ADMIN_SEC" in t2["hidden_roles"], "routing when ADMIN_SEC targeted")
    check(asec.get(f"/tickets/{t2['id']}").status_code == 403, "hidden from target")
    check("ร้องเรียนเลขา" not in asec.get("/tickets/").get_data(as_text=True), "hidden from target queue")
    check("ร้องเรียนเลขา" not in app.test_client().get(f"/tickets/{t2['id']}").get_data(as_text=True), "guest without PIN cannot read")
    r = psec.get(f"/tickets/{t2['id']}")
    check(r.status_code == 200 and "นิรนาม" in r.get_data(as_text=True) and "406865010" not in r.get_data(as_text=True), "handler sees anonymous")
    anon = app.test_client()  # ผู้ส่งกลับมาดูโดยไม่ล็อกอิน
    get_ok(anon, "/tickets/anon")
    anon.post("/tickets/anon", data={"code": t2["tracking_code"], "pin": "000000" if pin != "000000" else "111111"})
    check(anon.get(f"/tickets/{t2['id']}").status_code == 302, "wrong PIN gives no access")
    r = anon.post("/tickets/anon", data={"code": t2["tracking_code"], "pin": pin})
    check(r.status_code == 302 and anon.get(f"/tickets/{t2['id']}").status_code == 200, "tracking code + PIN opens the ticket")
    anon.post(f"/tickets/{t2['id']}/action", data={"action": "message", "body": "ข้อมูลเพิ่ม"})
    msg = repo().where("ticket_messages", ticket_id=t2["id"])[0]
    check(msg["sender_id"] is None and msg["body"] == "ข้อมูลเพิ่ม", "anonymous owner replies without identity")
    t_lock = dict(t2)
    for _ in range(5):
        app.test_client().post("/tickets/anon", data={"code": t2["tracking_code"], "pin": "999999" if pin != "999999" else "888888"})
    check(repo().get("tickets", t2["id"]).get("pin_locked_until"), "PIN locked after repeated failures")
    locked = app.test_client()
    locked.post("/tickets/anon", data={"code": t2["tracking_code"], "pin": pin})
    check(locked.get(f"/tickets/{t2['id']}").status_code == 302, "correct PIN refused while locked")
    repo().update("tickets", t2["id"], {"pin_locked_until": None})
    for i in range(2):
        stu.post("/tickets/new", data={"category_id": "SUGGESTION", "title": f"นิรนาม {i}", "detail": "...", "is_anonymous": "1"})
    stu.post("/tickets/new", data={"category_id": "SUGGESTION", "title": "นิรนามเกินโควตา", "detail": "...", "is_anonymous": "1"})
    check(not repo().where("tickets", title="นิรนามเกินโควตา") and stu_id not in str(repo().all("ticket_anon_quota")),
          "anonymous daily quota enforced without storing user id")
    # เรื่องร้องเรียนนายกไม่รับผ่านระบบ (TKT-04, TKT-16, TKT-17)
    form_html = stu.get("/tickets/").get_data(as_text=True)
    check('value="PRES"' not in form_html and "เรื่องร้องเรียนนายกสโมสรไม่รับผ่านระบบนี้" in form_html, "PRES not selectable, notice shown")
    stu.post("/tickets/new", data={"category_id": "COMPLAINT", "title": "ร้องเรียนนายก", "detail": "...", "target_position_ids": ["PRES"]})
    t3 = repo().where("tickets", title="ร้องเรียนนายก")[0]
    check(t3["target_position_ids"] == [] and set(t3["handler_roles"]) == {"ADMIN_SEC", "PRES_SEC"}, "PRES target dropped, normal queue")
    asec.post(f"/tickets/{t3['id']}/action", data={"action": "close_scope"})
    t3 = repo().get("tickets", t3["id"])
    check(t3["status"] == "CLOSED" and t3.get("out_of_scope") and not t3.get("reopen_until"), "close as out of scope (president matter)")
    stu.post("/tickets/new", data={"category_id": "COMPLAINT", "title": "ร้องเรียนสองเลขา", "detail": "...",
                                   "target_position_ids": ["ADMIN_SEC", "PRES_SEC"]})
    t4 = repo().where("tickets", title="ร้องเรียนสองเลขา")[0]
    check(t4["handler_roles"] == ["PRES"] and t4["routing_level"] == "PRESIDENT", "both secretaries targeted -> PRES")
    # escalate ไปนายกเท่านั้น และไม่มีการเปิดตัวตน
    psec.post(f"/tickets/{t2['id']}/action", data={"action": "escalate", "to": "ADVISOR", "reason": "ร้ายแรง"})
    t2 = repo().get("tickets", t2["id"])
    check(t2["routing_level"] == "PRESIDENT" and t2["handler_roles"] == ["PRES"], "escalated to PRES only")
    check(pres.post(f"/tickets/{t2['id']}/action", data={"action": "reveal", "reason": "x"}).status_code == 400
          and "เปิดตัวตน" not in pres.get(f"/tickets/{t2['id']}").get_data(as_text=True), "identity reveal removed")
    check(len(repo().all("ticket_access_logs")) > 0, "ticket access logged")
    get_ok(pres, "/tickets/stats")
    r = pres.get("/export/ticket_stats?fmt=tsv")
    check(r.status_code == 200 and "< 5" in r.get_data(as_text=True), "ticket stats hide small groups")

    print("== documents / reports / cron")
    drive = "https://drive.google.com/file/d/abc/view"
    acvp.post("/documents/", data={"title": "โครงการค่าย", "doc_type": "PROJECT", "division_id": "ACTIVITY",
                                   "access_level": "DIVISION", "url": drive})
    d = repo().where("documents", title="โครงการค่าย")[0]
    r = acvp.get(f"/documents/{d['id']}/open")
    check(r.status_code == 302 and r.headers["Location"] == drive, "owner opens doc link (redirect)")
    check(eqh.get(f"/documents/{d['id']}/open").status_code == 403, "other division cannot see DIVISION doc")
    check(pres.get(f"/documents/{d['id']}/open").status_code == 302, "PRES sees division doc")
    acvp.post("/documents/", data={"title": "x", "division_id": "ACTIVITY", "url": "javascript:alert(1)"})
    acvp.post("/documents/", data={"title": "y", "division_id": "ACTIVITY", "url": "http://insecure.example"})
    check(len(repo().all("documents")) == 1, "non-https link rejected")
    check("โครงการค่าย" not in eqh.get("/documents/").get_data(as_text=True), "doc hidden from other division list")
    get_ok(pres, "/documents/")
    acvp.post("/documents/", data={"action": "delete", "doc_id": d["id"]})
    check(not repo().all("documents"), "creator deletes doc link")

    print("== activity evidence (max 5 images)")
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 200
    files = [(io.BytesIO(jpg), f"e{i}.jpg") for i in range(3)]
    acvp.post(f"/activities/{act['id']}/report", data={"result_summary": "ok", "evidence": files}, content_type="multipart/form-data")
    check(len(repo().where("activity_evidence", activity_id=act["id"])) == 3, "3 evidence images saved")
    files = [(io.BytesIO(jpg), f"f{i}.jpg") for i in range(3)]
    acvp.post(f"/activities/{act['id']}/report", data={"result_summary": "ok", "evidence": files}, content_type="multipart/form-data")
    check(len(repo().where("activity_evidence", activity_id=act["id"])) == 3, "over limit (3+3>5) rejected")
    acvp.post(f"/activities/{act['id']}/report", data={"result_summary": "ok", "evidence": [(io.BytesIO(b"%PDF-1.4"), "a.pdf")]},
              content_type="multipart/form-data")
    check(len(repo().where("activity_evidence", activity_id=act["id"])) == 3, "evidence must be image")
    ev = repo().where("activity_evidence", activity_id=act["id"])[0]
    check(acvp.get(f"/activities/evidence/{ev['id']}").data == jpg, "manager views evidence image")
    check(stu.get(f"/activities/evidence/{ev['id']}").status_code == 403, "student cannot view evidence")
    acvp.post(f"/activities/evidence/{ev['id']}/delete")
    check(len(repo().where("activity_evidence", activity_id=act["id"])) == 2, "evidence deleted")
    big = b"\xff\xd8\xff\xe0" + b"0" * (2 * 1024 * 1024 + 10)
    acvp.post(f"/activities/{act['id']}/report", data={"evidence": [(io.BytesIO(big), "big.jpg")]}, content_type="multipart/form-data")
    check(len(repo().where("activity_evidence", activity_id=act["id"])) == 2, "file over 2 MB rejected")
    get_ok(pres, "/reports/")
    check(stu.get("/reports/").status_code == 403, "student cannot view reports")
    for ds in ("report_activities", "report_hours", "holders", "documents"):
        check(pres.get(f"/export/{ds}?fmt=csv").status_code == 200, f"export {ds}")
    check(pres.get("/export/audit?fmt=csv").status_code == 403, "audit export blocked for PRES")
    check(admin.get("/export/audit?fmt=csv").status_code == 200, "audit export for admin")
    r = pub.get("/cron/daily")
    check(r.status_code == 401, "cron requires secret")
    r = pub.get("/cron/daily", headers={"Authorization": "Bearer cron"})
    check(r.status_code == 200, "cron runs")
    get_ok(stu, "/app/notifications")
    check(len(repo().all("audit_logs")) > 20, "audit logs written")

    print("== rights by board position")
    page = get_ok(admin, "/admin/position-rights/").get_data(as_text=True)
    check("เหรัญญิก" in page and "ไม่มีสิทธิ์เพิ่ม" in page and "จัดการอุปกรณ์ อนุมัติ" in page, "table lists rights of each board position")
    check(client_for("406765009").get("/admin/position-rights/").status_code == 403, "rights page needs admin.holders")
    tre = repo().where("users", student_code="406865010")[0]
    old9 = repo().where("position_holders", position_id="EQUIP_HEAD", status="ACTIVE", academic_year=2569)
    om = [repo().add("org_members", {"academic_year": 2569, "position_id": "TREASURER", "first_name": "ผัง", "last_name": "เหรัญญิก", "student_code": "406865010"}),
          repo().add("org_members", {"academic_year": 2569, "position_id": "EQUIP_HEAD", "first_name": "ผัง", "last_name": "อุปกรณ์", "student_code": "406865010"}),
          repo().add("org_members", {"academic_year": 2569, "position_id": "PRES", "first_name": "ไม่มี", "last_name": "บัญชี", "student_code": "406799999"})]
    page = admin.get("/admin/position-rights/").get_data(as_text=True)
    check(f"TREASURER:{tre['id']}" in page and old9[0]["id"] in page and "ยังไม่มีบัญชีในระบบ" in page, "differences between org chart and holders are shown")
    check(not repo().where("position_holders", position_id="TREASURER", status="ACTIVE"), "nothing changes before confirming")
    admin.post("/admin/position-rights/", data={"year": 2569, "add": [f"TREASURER:{tre['id']}", f"EQUIP_HEAD:{tre['id']}", f"PRES_SEC:{tre['id']}"]})
    check(len(repo().where("position_holders", position_id="TREASURER", user_id=tre["id"], status="ACTIVE")) == 1, "confirmed person gets the position")
    check(not repo().where("position_holders", position_id="EQUIP_HEAD", user_id=tre["id"]) and not repo().where("position_holders", position_id="PRES_SEC", user_id=tre["id"]),
          "occupied single position and rows not in the chart are refused")
    admin.post("/admin/position-rights/", data={"year": 2569, "end": [old9[0]["id"]], "add": [f"EQUIP_HEAD:{tre['id']}"]})
    from app.rbac import can as can_
    check(can_("eqp.manage", tre) and not can_("eqp.manage", repo().get("users", old9[0]["user_id"])), "rights move with the position")
    check(not (repo().get("users", tre["id"]).get("system_roles")), "position never gives admin rights")
    for x in repo().where("position_holders", user_id=tre["id"], source="ORG"):
        repo().delete("position_holders", x["id"])
    repo().update("position_holders", old9[0]["id"], {"status": "ACTIVE", "end_date": None})
    for x in om:
        repo().delete("org_members", x)

    print("== read cache and database limit")
    from app import db as _db
    class ResourceExhausted(Exception):
        pass
    real, reads = _db._repo, []
    class Counting:
        broken = False
        def __getattr__(self, name):
            fn = getattr(real, name)
            def call(col, *a, **k):
                if name in ("get", "where", "all", "since", "latest", "count"):
                    if self.broken:
                        raise ResourceExhausted("quota")
                    reads.append(col)
                return fn(col, *a, **k)
            return call if name != "set_many" else fn
    slow = Counting()
    _db._repo = _db.CachedRepo(slow)
    try:
        adm = client_for("admin@demo.local")
        with adm.session_transaction() as ss:
            ss.pop("wrote", None)
        reads.clear(); adm.get("/app/")
        check(reads.count("system_settings") <= 3, f"settings are read once per page, not every time ({reads.count('system_settings')})")
        reads.clear(); adm.get("/app/")
        check("system_settings" not in reads and "users" in reads, "next page reuses settings but reads the account fresh")
        adm.post("/manage/banners", data={"action": "hero", "hero_title": "ทดสอบแคช"})
        check("ทดสอบแคช" in adm.get("/").get_data(as_text=True) and "ทดสอบแคช" in pub.get("/").get_data(as_text=True), "a saved change shows at once")
        with app.test_request_context("/"):
            a1 = repo().get("site_content", "home_hero"); a1["title"] = "x"
            check(repo().get("site_content", "home_hero")["title"] == "ทดสอบแคช", "cached data cannot be changed by a page")
        with app.test_request_context("/", method="POST"):
            reads.clear(); repo().get("site_content", "home_hero")
            check(reads == ["site_content"], "saving always works on fresh data")
        adm.get("/admin/online"); n0 = len(reads)
        reads.clear(); adm.get("/admin/online", headers={"X-Refresh": "1"})
        check(reads.count("users") == 1 and "presence" in reads, "auto refresh of the online page does not re-read everyone")
        for i in range(3):
            repo().add("audit_logs", {"action": f"old.action{i}", "at": "2020-01-01T00:00:00+07:00", "actor_name": "x"})
        from app.views import admin as _ad
        keep, _ad.AUDIT_LATEST = _ad.AUDIT_LATEST, 5
        check("old.action1" not in adm.get("/admin/audit?q=old.action").get_data(as_text=True)
              and "old.action1" in adm.get("/admin/audit?q=old.action&all=1").get_data(as_text=True), "audit page reads the latest rows, all rows on request")
        _ad.AUDIT_LATEST = keep
        check(repo().count("audit_logs", action="old.action1") == 1, "count without loading")
        import threading as _th
        from app import storage as _st
        ev_c = repo().add("team_events", {"title": "ทดสอบแคชกิจกรรม", "status": "WAITING", "open_at": "2020-01-01T00:00:00+07:00", "start_date": "2099-01-01"})
        repo().add("team_positions", {"event_id": ev_c, "name": "x"})
        guests = [app.test_client() for _ in range(12)]
        guests[0].get("/")
        check(repo().get("team_events", ev_c)["status"] == "OPEN", "scheduled event still opens by itself")
        _db._repo = _db.CachedRepo(slow); reads.clear()
        ts = [_th.Thread(target=lambda c=c: c.get("/")) for c in guests]
        [x.start() for x in ts]; [x.join() for x in ts]
        check(reads.count("team_events") <= 3 and len([c for c in reads if c in _db.CACHED]) <= 20,
              f"12 visitors at once share one set of reads ({ {c: reads.count(c) for c in set(reads)} })")
        real.update("team_events", ev_c, {"status": "WAITING", "open_at": "2020-01-01T00:00:00+07:00"})
        with app.test_request_context("/"):
            repo().where("team_events", status="WAITING")
        real.update("team_events", ev_c, {"status": "CLOSED", "open_at": None})
        guests[1].get("/")
        check(real.get("team_events", ev_c)["status"] == "CLOSED", "remembered schedule never reopens an event closed elsewhere")
        repo().delete("team_events", ev_c)
        for p in repo().where("team_positions", event_id=ev_c):
            repo().delete("team_positions", p["id"])
        with app.app_context():
            pth = _st.save_bytes("site", b"\x89PNG-test", "png", "image/png")
            repo().set("site_content", "branding", {"logo_path": pth})
        u0 = re.search(r'rel="icon" href="([^"]+)"', guests[2].get("/").get_data(as_text=True)).group(1).replace("&amp;", "&")
        for who, c in (("guest", guests[2]), ("signed-in", adm)):
            r = c.get(u0)
            check(r.status_code == 200 and "Vercel-CDN-Cache-Control" in r.headers and "Cookie" not in (r.headers.get("Vary") or "") and "Set-Cookie" not in r.headers,
                  f"logo can be kept by the network ({who})")
        check("Vercel-CDN-Cache-Control" not in adm.get("/app/").headers and "Cookie" in adm.get("/app/").headers.get("Vary", ""), "personal pages are never shared")
        with app.app_context():
            _st.delete_file(pth)
        repo().delete("site_content", "branding")
        check(pth not in _st._kept, "deleted image is forgotten")
        check(app.test_client().get("/login").status_code == 200, "login page after the image test")
        slow.broken = True
        app.config["PROPAGATE_EXCEPTIONS"] = False
        check(app.test_client().get("/login").status_code == 200, "pages with remembered data still open when the limit is reached")
        r = adm.get("/app/")
        from app.utils import parse_dt as _pd, quota_back
        page = r.get_data(as_text=True)
        check(r.status_code == 503 and "ขณะนี้มีผู้ใช้งานจำนวนมาก" in page and quota_back()[0] in page and quota_back()[1] in page and r.headers.get("Retry-After"),
              "limit reached shows a clear page")
        check([quota_back(_pd(x))[0] for x in ("2027-01-02T19:00", "2027-01-03T14:59", "2027-01-03T15:01", "2027-07-01T10:00")]
              == ["15:00 น. วันที่ 3 ม.ค. 2570", "15:00 น. วันที่ 3 ม.ค. 2570", "15:00 น. วันที่ 4 ม.ค. 2570", "14:00 น. วันที่ 1 ก.ค. 2570"]
              and quota_back(_pd("2027-01-02T19:00"))[1] == "3 pm on 3 Jan 2027", "the page tells the right day")
        check(app.test_client().get("/no-such-page").status_code in (404, 503), "unknown page does not crash")
    finally:
        app.config["PROPAGATE_EXCEPTIONS"] = None
        _db._repo = real
        repo().delete("site_content", "home_hero")

    print("== delete accounts in the review queue")
    def new_acc(code, **kw):
        uid_ = repo().add("users", {"first_name": "ลบได้", "last_name": code, "student_code": code, "email": f"{code}@demo.local", "status": "ACTIVE",
                                    "account_type": "OTHER_MRU", "system_roles": [], "password_hash": generate_password_hash("demo12345"),
                                    "created_at": now().isoformat(), **kw})
        repo().add("notifications", {"user_id": uid_, "title": "x", "is_read": False, "created_at": now().isoformat()})
        repo().add("consents", {"user_id": uid_, "purpose": "REGISTER"})
        return uid_
    from werkzeug.security import generate_password_hash
    bad, used_, okay = new_acc("406999001", needs_review=True), new_acc("406999002", over_duration=True), new_acc("406999003")
    boss = new_acc("406999004", needs_review=True, system_roles=["SYS_ADMIN"], admin_level=1)
    app_id = repo().add("team_applications", {"user_id": used_, "event_id": "zz", "position_id": "zz", "status": "PENDING"})
    queue = get_ok(admin, "/admin/users?review=1").get_data(as_text=True)
    check(f"/admin/users/{bad}/delete" in queue and f"/admin/users/{boss}/delete" not in queue
          and "/delete" not in get_ok(admin, "/admin/users").get_data(as_text=True), "delete button only in the review queue")
    check("ลบบัญชีนี้" in get_ok(admin, f"/admin/users/{bad}").get_data(as_text=True)
          and "ใบสมัครทีมงาน 1 รายการ" in get_ok(admin, f"/admin/users/{used_}").get_data(as_text=True)
          and 'id="delete"' not in get_ok(admin, f"/admin/users/{okay}").get_data(as_text=True), "edit page explains whether the account can be deleted")
    gone = client_for("406999001")
    check(client_for("406865010").post(f"/admin/users/{bad}/delete").status_code == 403 and repo().get("users", bad), "only admins delete accounts")
    for x in (used_, okay, boss):
        admin.post(f"/admin/users/{x}/delete")
    check(all(repo().get("users", x) for x in (used_, okay, boss)), "accounts in use, reviewed, or admin are kept")
    admin.post(f"/admin/users/{bad}/delete")
    check(not repo().get("users", bad) and not repo().where("notifications", user_id=bad) and not repo().where("consents", user_id=bad)
          and repo().where("audit_logs", action="user.delete", entity_id=bad), "queued account and its personal data are removed and logged")
    check(gone.get("/profile").status_code == 302 and admin.post(f"/admin/users/{bad}/delete").status_code == 404, "deleted user is signed out")
    repo().delete("team_applications", app_id); admin.post(f"/admin/users/{used_}/delete")
    check(not repo().get("users", used_), "account can be deleted once its records are gone")
    for x in (okay, boss):
        repo().delete("users", x)

    print("== online users")
    onl = client_for("406765009")
    onl_id = repo().where("users", student_code="406765009")[0]["id"]
    onl.get("/app/")
    check(repo().get("presence", onl_id) and set(repo().get("presence", onl_id)) == {"id", "since", "last_seen"}, "opening a page stores times only")
    from app import presence as _pr
    ago_iso = lambda **k: (now() - timedelta(**k)).isoformat()
    ago_ts = lambda **k: int((now() - timedelta(**k)).timestamp())
    with app.test_request_context():
        from flask import session as _ses
        _ses.update(since=ago_iso(minutes=12), seen=ago_ts(minutes=7))
        _pr._save(onl_id)
        row = next(x for x in _pr.recent() if x["id"] == onl_id)
        check(719 <= row["stay"] <= 725 and row["online"], "time in the system keeps counting while in use")
        _ses.update(since=ago_iso(hours=2), seen=ago_ts(minutes=9))
        _pr._save(onl_id)
        check(next(x for x in _pr.recent() if x["id"] == onl_id)["stay"] < 5, "time restarts after being away over 8 minutes")
        repo().set("presence", onl_id, {"last_seen": ago_iso(minutes=2)})
        check(119 <= next(x for x in _pr.recent() if x["id"] == onl_id)["stay"] <= 125, "older records without a start time still work")
    check([_pr.duration(n) for n in (7, 725, 3725)] == ["7 วินาที", "12 นาที 05 วินาที", "1 ชม. 2 นาที 05 วินาที"], "duration wording")
    page = get_ok(admin, "/admin/online").get_data(as_text=True)
    me9 = repo().get("users", onl_id)
    check(me9["first_name"] in page and "บอร์ด" in page, "admin sees who is online with permission level")
    check(onl.get("/admin/online").status_code == 403 and app.test_client().get("/admin/online").status_code == 302, "online page is admin only")
    check(me9["first_name"] not in admin.get("/admin/online?level=EXTERNAL").get_data(as_text=True), "online page filters by level")
    repo().set("presence", onl_id, {"last_seen": (now() - timedelta(minutes=30)).isoformat()})
    check("30 นาทีที่แล้ว" in admin.get("/admin/online").get_data(as_text=True)
          and me9["first_name"] not in admin.get("/admin/online?show=now").get_data(as_text=True), "idle user is listed as recently used, not online")
    r = onl.post("/api/ping")
    check(r.status_code == 200 and "unread" in r.get_json() and app.test_client().post("/api/ping").status_code == 401, "ping needs login")
    check(me9["first_name"] in admin.get("/admin/online?show=now").get_data(as_text=True), "ping marks user online again")
    repo().set("presence", onl_id, {"last_seen": (now() - timedelta(hours=30)).isoformat()})
    check(me9["first_name"] not in admin.get("/admin/online").get_data(as_text=True), "older than 24 hours is not listed")
    onl.post("/api/ping"); onl.post("/logout")
    check(not repo().get("presence", onl_id), "logout removes the user from online list")

    print("== team recruitment (TEAM)")
    ph = client_for("406765006")
    guest = app.test_client()  # pub ล็อกอินค้างจากขั้นลงทะเบียนแล้ว
    r = ph.post("/team/manage/new", data={"title": "งานทดสอบทีม", "start_date": "2026-12-01"})
    tev = repo().where("team_events", title="งานทดสอบทีม")[0]
    tid = tev["id"]
    check(r.status_code == 302 and tev["status"] == "WAITING", "create team event (waiting)")
    check(guest.get(f"/team/{tid}").status_code == 302 and stu.get(f"/team/{tid}").status_code == 404,
          "team pages need login (management system); waiting event hidden from members")
    ph.post(f"/team/manage/{tid}/status", data={"action": "OPEN"})
    check(repo().get("team_events", tid)["status"] == "WAITING", "cannot open without positions")
    ph.post(f"/team/manage/{tid}/positions", data={"name": "พิธีกร", "division_id": "ADMIN", "quota": "9", "applicant_type": "ALL",
                                                   "type_cap": "1", "comm_quota": "8", "sub_quota": "8", "gender": "ANY"})
    check(not repo().where("team_positions", event_id=tid), "type caps over quota rejected")
    ph.post(f"/team/manage/{tid}/positions", data={"name": "พิธีกร", "division_id": "ADMIN", "quota": "1", "applicant_type": "ALL",
                                                   "gender": "M", "restrict": ["ADMIN"]})
    tp = repo().where("team_positions", event_id=tid)[0]
    ph.post(f"/team/manage/{tid}/status", data={"action": "OPEN"})
    check(repo().get("team_events", tid)["status"] == "OPEN", "open team event")
    ph.post("/team/manage/new", data={"title": "งานวิซาร์ด", "start_date": "2026-12-05", "next_step": "2", "wizard": "1"})
    wid = repo().where("team_events", title="งานวิซาร์ด")[0]["id"]
    ph.post(f"/team/manage/{wid}/finish", data={"open_mode": "now"})
    check(repo().get("team_events", wid)["status"] == "WAITING", "wizard cannot finish without positions")
    ph.post(f"/team/manage/{wid}/positions", data={"wizard": "1", "name": "สวัสดิการ", "division_id": "ADMIN", "quota": "2",
                                                   "applicant_type": "ALL", "gender": "ANY", "scope": "limit"})
    check(not repo().where("team_positions", event_id=wid), "limited scope needs at least one division")
    ph.post(f"/team/manage/{wid}/positions", data={"wizard": "1", "name": "สวัสดิการ", "division_id": "ADMIN", "quota": "2",
                                                   "applicant_type": "ALL", "gender": "ANY", "scope": "all", "restrict": ["ADMIN"]})
    check(repo().where("team_positions", event_id=wid)[0]["restrict_divisions"] == [], "scope all clears division limits")
    for st in (1, 2, 3):
        get_ok(ph, f"/team/manage/{wid}/edit?wizard=1&step={st}")
    ph.post(f"/team/manage/{wid}/finish", data={"open_mode": "now"})
    check(repo().get("team_events", wid)["status"] == "OPEN", "wizard finish opens event")
    ph.post(f"/team/manage/{wid}/status", data={"action": "delete"})
    print("== scheduled opening of team events")
    from datetime import timedelta as _td
    from app.utils import now as _now, to_iso as _iso
    soon = _now() + _td(days=2)
    ph.post("/team/manage/new", data={"title": "งานตั้งเวลา", "start_date": (soon + _td(days=5)).date().isoformat(), "wizard": "1", "next_step": "2"})
    oe = repo().where("team_events", title="งานตั้งเวลา")[0]["id"]
    at = soon.strftime("%Y-%m-%dT%H:%M")
    ph.post(f"/team/manage/{oe}/schedule", data={"open_at": at})
    check(not repo().get("team_events", oe).get("open_at"), "cannot schedule without positions")
    ph.post(f"/team/manage/{oe}/positions", data={"name": "ผู้ช่วย", "division_id": "ADMIN", "quota": "2", "applicant_type": "ALL", "gender": "ANY", "scope": "all"})
    for bad in ("", "2020-01-01T09:00", (soon + _td(days=30)).strftime("%Y-%m-%dT%H:%M")):
        ph.post(f"/team/manage/{oe}/finish", data={"open_mode": "at", "open_at": bad})
    check(not repo().get("team_events", oe).get("open_at"), "empty, past and after-event times are refused")
    ph.post(f"/team/manage/{oe}/finish", data={"open_mode": "at", "open_at": at})
    x = repo().get("team_events", oe)
    check(x["status"] == "WAITING" and x["open_at"][:16] == at and "งานตั้งเวลา" not in stu.get("/team/").get_data(as_text=True), "scheduled event stays hidden until its time")
    check("เปิดเอง" in ph.get("/team/manage").get_data(as_text=True) and "เปิดเอง" in ph.get(f"/team/manage/{oe}/edit").get_data(as_text=True), "managers see the opening time")
    check(stu.post(f"/team/manage/{oe}/schedule", data={"action": "clear"}).status_code == 403, "only managers change the schedule")
    ph.post(f"/team/manage/{oe}/schedule", data={"action": "clear"})
    check(not repo().get("team_events", oe)["open_at"], "schedule can be cancelled")
    for path in ("/team/", "/", "/calendar/"):
        repo().update("team_events", oe, {"status": "WAITING", "open_at": _iso(_now() - _td(minutes=1))})
        body = stu.get(path).get_data(as_text=True)
        x = repo().get("team_events", oe)
        check(x["status"] == "OPEN" and not x["open_at"], f"event opens by itself at its time ({path})")
    log = [l for l in repo().where("audit_logs", entity_id=oe) if l["action"] == "team.event_status"][-1]
    check(log["actor_name"] == "system" and not log["actor_id"], "automatic opening is logged as the system, not the visitor")
    print("== scheduled closing of team events")
    close = lambda v, c=ph: c.post(f"/team/manage/{oe}/schedule-close", data={"close_at": v})
    for bad in ("", "2020-01-01T09:00", (soon + _td(days=30)).strftime("%Y-%m-%dT%H:%M")):
        close(bad)
    check(not repo().get("team_events", oe).get("close_at") and close(at, stu).status_code == 403, "bad closing times and non-managers are refused")
    close(at)
    check(repo().get("team_events", oe)["close_at"][:16] == at and "ปิดเอง" in ph.get("/team/manage").get_data(as_text=True)
          and "ปิดรับ " in stu.get("/team/").get_data(as_text=True), "closing time is set and shown to applicants")
    repo().update("team_events", oe, {"status": "WAITING"})
    ph.post(f"/team/manage/{oe}/schedule", data={"open_at": (soon + _td(hours=1)).strftime("%Y-%m-%dT%H:%M")})
    check(not repo().get("team_events", oe).get("open_at"), "cannot open after the closing time")
    ph.post(f"/team/manage/{oe}/finish", data={"open_mode": "at", "open_at": at, "close_at": at})
    check(not repo().get("team_events", oe).get("open_at"), "wizard refuses a closing time that is not after opening")
    ph.post(f"/team/manage/{oe}/finish", data={"open_mode": "now", "close_at": at})
    check(repo().get("team_events", oe)["status"] == "OPEN" and repo().get("team_events", oe)["close_at"][:16] == at, "wizard sets the closing time")
    op = repo().where("team_positions", event_id=oe)[0]["id"]
    past = {"status": "OPEN", "close_at": _iso(_now() - _td(minutes=1))}
    repo().update("team_events", oe, past)
    ph.post(f"/team/position/{op}/apply", data={"volunteer": "no"})
    check(not repo().where("team_applications", event_id=oe) and repo().get("team_events", oe)["status"] == "CLOSED", "nobody can apply after the closing time")
    for path in ("/team/", "/", "/calendar/"):
        repo().update("team_events", oe, past)
        (app.test_client() if path != "/team/" else stu).get(path)
        check(repo().get("team_events", oe)["status"] == "CLOSED" and not repo().get("team_events", oe)["close_at"], f"event closes by itself at its time ({path})")
    repo().update("team_events", oe, {"close_at": _iso(_now() - _td(minutes=1))})
    ph.post(f"/team/manage/{oe}/status", data={"action": "OPEN"}); stu.get("/team/")
    check(repo().get("team_events", oe)["status"] == "OPEN", "reopening after the closing time does not close at once")
    ph.post(f"/team/manage/{oe}/status", data={"action": "delete"})
    check("งานทดสอบทีม" in stu.get("/team/").get_data(as_text=True), "members see open team event")
    check("/login?next=/team/" in guest.get("/team/").headers.get("Location", ""), "guest is sent to login for the team page")
    def cov(fill):
        return (io.BytesIO(jpg[:4] + fill * 200), "c.jpg")
    base = {"title": "งานทดสอบทีม", "start_date": "2026-12-01"}
    ph.post(f"/team/manage/{tid}/edit", data=dict(base, cover=cov(b"1")), content_type="multipart/form-data")
    page1 = ph.get(f"/team/manage/{tid}/edit").get_data(as_text=True)
    url1 = page1.split('data-saved="')[1].split('"')[0].replace("&amp;", "&")
    img1 = ph.get(url1).data
    ph.post(f"/team/manage/{tid}/edit", data=dict(base, cover=cov(b"2")), content_type="multipart/form-data")
    url2 = ph.get(f"/team/manage/{tid}/edit").get_data(as_text=True).split('data-saved="')[1].split('"')[0].replace("&amp;", "&")
    check(url1 != url2 and ph.get(url2).data != img1, "replacing cover without ticking remove changes image and its URL")
    ph.post(f"/team/manage/{tid}/edit", data=dict(base, remove_cover="on"))
    check(not repo().get("team_events", tid).get("cover_path"), "remove cover")
    check(guest.get(f"/team/{tid}").status_code == 302, "guest must log in to see/apply")
    check(guest.post(f"/team/position/{tp['id']}/apply").status_code == 302 and not repo().where("team_applications", event_id=tid),
          "guest cannot apply")
    ph.post(f"/team/position/{tp['id']}/apply", data={"volunteer": "no"})
    check(not repo().where("team_applications", event_id=tid), "gender required for gender-limited position")
    acv = client_for("406765009")
    acv.post(f"/team/position/{tp['id']}/apply", data={"gender": "M", "volunteer": "no"})
    check(not repo().where("team_applications", event_id=tid), "other division blocked by restriction")
    cu = f"/team/position/{tp['id']}/apply"
    body = get_ok(ph, cu + "?volunteer=no").get_data(as_text=True)
    check("ยืนยันการสมัคร" in body and "พิธีกร" in body and "406765006" in body and 'name="gender"' in body and not repo().where("team_applications", event_id=tid),
          "summary page shows the details before anything is sent")
    check("ยินยอมไม่รับชั่วโมงกิจกรรม" in get_ok(ph, cu + "?volunteer=yes&accept=1").get_data(as_text=True), "summary shows the volunteer club consent")
    check(all(ph.get(cu + q).status_code == 302 for q in ("", "?volunteer=yes")) and acv.get(cu + "?volunteer=no").status_code == 302, "summary needs the answer, the consent and eligibility")
    ph.post(f"/team/position/{tp['id']}/apply", data={"gender": "M", "volunteer": "no"})
    tapps = repo().where("team_applications", event_id=tid)
    check(len(tapps) == 1 and tapps[0]["member_type"] == "COMM" and tapps[0]["home_division_id"] == "ADMIN", "member applies")
    ph_id = repo().where("users", student_code="406765006")[0]["id"]
    conf = [n for n in repo().where("notifications", user_id=ph_id) if "สมัครทีมงานสำเร็จ: งานทดสอบทีม" in n["title"]]
    check(len(conf) == 1 and "พิธีกร" in conf[0]["body"], "applicant gets a success confirmation for the application")
    ph.post(f"/team/position/{tp['id']}/apply", data={"volunteer": "no"})
    eqh.post(f"/team/position/{tp['id']}/apply", data={"gender": "M", "volunteer": "no"})
    check(len(repo().where("team_applications", event_id=tid)) == 1, "duplicate and over-quota applications rejected")
    ph.post(f"/team/application/{tapps[0]['id']}/status", data={"action": "APPROVED"})
    check(repo().get("team_applications", tapps[0]["id"])["status"] == "APPROVED", "approve applicant")
    check(ph.get(cu + "?volunteer=no").status_code == 302, "summary is not shown again after applying")
    lact = repo().where("activities", title="ค่ายวิชาการ")[0]["id"]
    tsid = f"team_{tapps[0]['id']}"
    check(not repo().get("activity_staff", tsid), "unlinked team event grants no activity staff")
    ph.post(f"/team/manage/{tid}/edit", data={"title": "งานทดสอบทีม", "start_date": "2026-12-01", "activity_id": lact})
    ts = repo().get("activity_staff", tsid) or {}
    check(ts.get("activity_id") == lact and ts.get("confirm_status") == "CONFIRMED", "linking activity makes approved applicant staff")
    check("ผ่านหน้ารับสมัครทีมงาน" in get_ok(acv, f"/activities/{lact}").get_data(as_text=True), "activity page shows linked team event")
    r = acv.get(f"/export/activity_staff?fmt=tsv&activity_id={lact}")
    check(r.status_code == 200 and "พิธีกร" in r.get_data(as_text=True), "staff export includes team-sourced staff")
    ph.post(f"/team/application/{tapps[0]['id']}/status", data={"action": "REJECTED"})
    check(not repo().get("activity_staff", tsid), "rejecting removes activity staff")
    ph.post(f"/team/application/{tapps[0]['id']}/status", data={"action": "APPROVED"})
    check(repo().get("activity_staff", tsid), "re-approving restores activity staff")
    check(f"/activities/{lact}" not in ph.get("/team/my").get_data(as_text=True), "activity link hidden until the list is announced")
    repo().update("team_applications", tapps[0]["id"], {"result_hidden": False, "announced_round": 1})
    check(f"/activities/{lact}" in ph.get("/team/my").get_data(as_text=True), "my applications link to activity")
    ph.post(f"/team/manage/{tid}/applicants/add", data={"full_name": "คนนอก ทดสอบ", "position_id": tp["id"]})
    check(len(repo().where("team_applications", event_id=tid)) == 2, "admin adds outsider past quota")
    for u in ["/team/manage", "/team/manage/new", f"/team/manage/{tid}/edit", f"/team/manage/{tid}/edit?step=2", f"/team/manage/{tid}/applicants?status=active", f"/team/manage/{tid}/print",
              "/team/my", f"/team/{tid}"]:
        get_ok(ph, u, f"{u} as team manager")
    check("คนนอก ทดสอบ" in ph.get(f"/team/manage/{tid}/list.txt").get_data(as_text=True), "copy list text")
    r = ph.get(f"/export/team_applicants?fmt=tsv&event_id={tid}")
    check(r.status_code == 200 and "คนนอก ทดสอบ" in r.get_data(as_text=True), "export team applicants")
    check(client_for("406111011").get("/team/manage").status_code == 403, "non-manager cannot manage team events")
    check(acv.post(f"/team/manage/{tid}/status", data={"action": "delete"}).status_code == 403, "delete needs team.delete")
    ph.post(f"/team/manage/{tid}/status", data={"action": "delete"})
    check(not repo().get("team_events", tid) and not repo().where("team_applications", event_id=tid), "delete event with its data")
    check(not repo().get("activity_staff", tsid), "deleting event removes linked staff")

    print("== reject with a reason, approve everyone")
    ph.post("/team/manage/new", data={"title": "งานพิจารณา", "start_date": "2027-04-01"})
    rev = repo().where("team_events", title="งานพิจารณา")[0]["id"]
    ph.post(f"/team/manage/{rev}/positions", data={"name": "พยาบาล", "division_id": "ACTIVITY", "quota": "9", "applicant_type": "ALL", "gender": "ANY"})
    rp = repo().where("team_positions", event_id=rev)[0]["id"]
    def rapp(n, **kw):
        return repo().add("team_applications", {"event_id": rev, "position_id": rp, "user_id": None, "full_name": n, "status": "PENDING",
                                                "submitted_at": now().isoformat(), "round": 1, **kw})
    u5_ = repo().where("users", student_code="406765005")[0]["id"]
    r1, r2, r3, late = rapp("คนที่หนึ่ง", user_id=u5_), rapp("คนที่สอง"), rapp("คนที่สาม"), rapp("มาทีหลัง")
    st_ = lambda x: repo().get("team_applications", x)
    ph.post(f"/team/application/{r1}/status", data={"action": "REJECTED", "reason": " เวลาไม่ตรง<b> "})
    check(st_(r1)["status"] == "REJECTED" and st_(r1)["reject_reason"] == "เวลาไม่ตรง<b>", "reject reason saved")
    page = get_ok(ph, f"/team/manage/{rev}/applicants").get_data(as_text=True)
    check("เวลาไม่ตรง&lt;b&gt;" in page and "แก้เหตุผล" in page and "ให้ผ่านทั้งหมด (3)" in page, "manager sees the reason and the approve-all button")
    check("เวลาไม่ตรง" in ph.get(f"/export/team_applicants?fmt=tsv&event_id={rev}").get_data(as_text=True), "reason is exported")
    check("เวลาไม่ตรง" not in eqh.get("/team/my").get_data(as_text=True), "reason hidden until announced")
    check(client_for("406111011").post(f"/team/manage/{rev}/approve-all", data={"ids": [r2]}).status_code == 403 and st_(r2)["status"] == "PENDING", "approve-all is for organizers")
    ph.post(f"/team/manage/{rev}/approve-all", data={"ids": [r1, r2, r3, tapps[0]["id"]]})
    check([st_(x)["status"] for x in (r1, r2, r3, late)] == ["REJECTED", "APPROVED", "APPROVED", "PENDING"] and st_(r2)["result_hidden"]
          and st_(r2)["full_name"] == "คนที่สอง", "approve-all only touches the pending people on the list")
    ph.post(f"/team/manage/{rev}/approve-all", data={"ids": [late]})
    check("ให้ผ่านทั้งหมด" not in ph.get(f"/team/manage/{rev}/applicants").get_data(as_text=True), "approve-all hidden when nobody is waiting")
    ph.post(f"/team/manage/{rev}/status", data={"action": "CLOSED"})
    repo().update("team_events", rev, {"deadlines": {"1": (now() + timedelta(days=2)).isoformat()}})
    client_for("406765002").post(f"/team/manage/{rev}/announce", data={"count": "3"})
    check("เวลาไม่ตรง&lt;b&gt;" in eqh.get("/team/my").get_data(as_text=True)
          and any("ดูเหตุผล" in (n.get("body") or "") and "เวลาไม่ตรง" not in n["body"] for n in repo().where("notifications", user_id=u5_)), "applicant reads the reason after the announcement")
    ph.post(f"/team/application/{r1}/status", data={"action": "PENDING"})
    check(st_(r1)["reject_reason"] is None, "undoing the result clears the reason")
    ph.post(f"/team/manage/{rev}/status", data={"action": "delete"})

    print("== website visits")
    v0 = app.test_client()
    check(v0.post("/api/visit").status_code == 204 and v0.post("/api/visit").status_code == 204, "visit accepted without login")
    app.test_client().post("/api/visit")
    sv = repo().get("site_stats", "visits")
    check(sv["total"] == 2 and sv["days"] == {now().strftime("%Y-%m-%d"): 2} and set(sv) == {"id", "total", "days"}, "one visit per browser per day, counts only")
    repo().bump("site_stats", "visits", {"total": 1500, "days": {"2026-01-05": 1500}})
    check("1,502" in get_ok(v0, "/").get_data(as_text=True), "home page shows total visits")
    check("ยอดเข้าชม" not in get_ok(admin, "/app/").get_data(as_text=True), "personal overview has no visit counter")
    page = get_ok(admin, "/reports/").get_data(as_text=True)
    check("1,502" in page and "cVisit" in page, "report shows visits with the daily chart")

    print("== applicant list reads only what changed")
    import threading
    from app import db as _db
    started = repo()
    plain, seen = getattr(repo(), "inner", repo()), []

    class Meter:
        """นับจำนวนเอกสารที่อ่านจากฐานข้อมูลจริง"""
        def __getattr__(self, name):
            fn = getattr(plain, name)
            if name not in ("get", "where", "all", "since", "latest", "count"):
                return fn

            def call(col, *a, **k):
                out = fn(col, *a, **k)
                seen.extend([col] * (max(1, len(out)) if isinstance(out, list) else 1))
                return out
            return call
    try:
        _db._repo = here = _db.CachedRepo(Meter())
        there = _db.CachedRepo(Meter())  # เซิร์ฟเวอร์อีกเครื่อง
        lev = repo().add("team_events", {"title": "งานคนเยอะ", "status": "OPEN", "start_date": "2099-04-01", "round": 1})
        lp = repo().add("team_positions", {"event_id": lev, "name": "ที่นั่งเดียว", "division_id": "ACTIVITY", "quota": 1, "applicant_type": "ALL", "gender": "ANY"})
        big = repo().add("team_positions", {"event_id": lev, "name": "รับเยอะ", "division_id": "ACTIVITY", "quota": 500, "applicant_type": "ALL", "gender": "ANY"})
        old = (now() - timedelta(days=1))
        for i in range(120):
            plain.add("team_applications", {"event_id": lev, "position_id": big, "user_id": None, "full_name": f"คน {i:03}", "status": "PENDING",
                                            "submitted_at": old.isoformat(), "round": 1})
        ids = [a["id"] for a in plain.where("team_applications", event_id=lev)]
        mgr = client_for("406765006")
        apps_read = lambda: seen.count("team_applications")
        page = lambda c=None: (c or mgr).get(f"/team/manage/{lev}/applicants").get_data(as_text=True)
        check("คน 119" in page() and len(there.where("team_applications", event_id=lev)) == 120, "full list is read the first time")
        seen.clear()
        mgr.post(f"/team/application/{ids[0]}/status", data={"action": "REJECTED", "reason": "ทดสอบอ่านน้อย"})
        check("ทดสอบอ่านน้อย" in page() and apps_read() <= 8, f"one decision shows at once without reading everyone ({apps_read()} reads)")
        seen.clear()
        check({a["id"]: a for a in there.where("team_applications", event_id=lev)}[ids[0]]["status"] == "REJECTED" and apps_read() <= 4, "another server sees the change")
        plain.delete("team_applications", ids[1])
        check(ids[1] not in {a["id"] for a in there.where("team_applications", event_id=lev)}, "a deletion elsewhere is noticed")
        here.delete("team_applications", ids[2]); seen.clear()
        check(len(here.where("team_applications", event_id=lev)) == 118, "a deletion here is noticed")
        here.where("team_applications", event_id=lev)[0]["status"] = "x"
        check(all(a["status"] != "x" for a in here.where("team_applications", event_id=lev)), "the kept list cannot be changed by a page")
        racers = [client_for(c) for c in ("406765005", "406765009", "406765004", "406111011")]
        seen.clear()
        ts = [threading.Thread(target=lambda c=c: c.post(f"/team/position/{lp}/apply", data={"volunteer": "no"})) for c in racers]
        [t.start() for t in ts]; [t.join() for t in ts]
        won = plain.where("team_applications", position_id=lp)
        check(len(won) == 1, f"four people at once, one seat: one gets it ({len(won)})")
        rest = racers
        for c in rest:
            c.post(f"/team/position/{lp}/apply", data={"volunteer": "no"})
        check(len(plain.where("team_applications", position_id=lp)) == 1, "a full position refuses everyone else")
        winner = client_for(won[0]["student_code"])
        ts = [threading.Thread(target=lambda: winner.post(f"/team/position/{big}/apply", data={"volunteer": "no"})) for _ in range(3)]
        [t.start() for t in ts]; [t.join() for t in ts]
        check(len(plain.where("team_applications", event_id=lev, user_id=won[0]["user_id"])) == 1, "the same person cannot apply twice")
        loser = next(c for c in ("406765005", "406765009", "406765004", "406111011") if c != won[0]["student_code"])
        lc = client_for(loser); lc.get("/team/"); seen.clear()
        lc.post(f"/team/position/{big}/apply", data={"volunteer": "no"})
        check("รับเยอะ" in lc.get("/team/my").get_data(as_text=True) and lc.get("/team/").status_code == 200 and apps_read() <= 20,
              f"applying does not read everyone ({apps_read()} reads)")
        check("406" in page() and loser in page(), "organizer sees the new applicant")
        plain.update("team_events", lev, {"close_at": (now() - timedelta(minutes=1)).isoformat()})
        here._forget("team_events")
        lc.get("/team/")
        last = client_for(next(c for c in ("406765004", "406111011") if c not in (loser, won[0]["student_code"])))
        n_before = plain.count("team_applications", event_id=lev)
        last.post(f"/team/position/{big}/apply", data={"volunteer": "no"})
        check(plain.get("team_events", lev)["status"] == "CLOSED" and plain.count("team_applications", event_id=lev) == n_before, "no applications after the closing time")
        with mgr.session_transaction() as ss:
            ss.pop("wrote", None)
        mgr.post(f"/team/application/{ids[5]}/status", data={"action": "APPROVED"})
        with mgr.session_transaction() as ss:
            check(set(ss["wrote"]) == {"team_applications", "audit_logs"}, f"only the saved parts are read again ({set(ss['wrote'])})")
    finally:
        _db._repo = started
        for c_ in ("team_applications", "team_positions"):
            for d in repo().where(c_, event_id=lev):
                repo().delete(c_, d["id"])
        repo().delete("team_events", lev)

    print("== team announcement, decline, extra round")
    psec = client_for("406765002")
    prs = client_for("406765008")
    ph.post("/team/manage/new", data={"title": "งานประกาศผล", "start_date": "2027-03-01"})
    aev = repo().where("team_events", title="งานประกาศผล")[0]["id"]
    ph.post(f"/team/manage/{aev}/positions", data={"name": "ฝ่ายต้อนรับ", "division_id": "ACTIVITY", "unit_name": "ฝ่ายวัฒนธรรม", "quota": "2", "applicant_type": "ALL", "gender": "ANY"})
    ap = repo().where("team_positions", event_id=aev)[0]
    check(ap["unit_name"] == "วัฒนธรรม", "unit name saved without the word ฝ่าย")
    ph.post(f"/team/manage/{aev}/status", data={"action": "OPEN"})
    for c in (eqh, acv):
        c.post(f"/team/position/{ap['id']}/apply", data={"volunteer": "no"})
    by = {a["student_code"]: a["id"] for a in repo().where("team_applications", event_id=aev)}
    a5, a9 = by["406765005"], by["406765009"]
    u5 = repo().where("users", student_code="406765005")[0]["id"]
    n5 = lambda: [n for n in repo().where("notifications", user_id=u5) if "ผลการสมัครทีมงาน งานประกาศผล" in n["title"]]
    ph.post(f"/team/application/{a5}/status", data={"action": "APPROVED"})
    check(not n5() and "รอประกาศผล" in eqh.get("/team/my").get_data(as_text=True) and "ผ่านการคัดเลือก" not in eqh.get("/team/my").get_data(as_text=True),
          "result stays hidden from the applicant until announced")
    asec.post(f"/team/manage/{aev}/announce", data={"count": "1"})
    check(not repo().get("team_applications", a5).get("announced_round"), "cannot announce while applications are open")
    ph.post(f"/team/manage/{aev}/status", data={"action": "CLOSED"})
    asec.post(f"/team/manage/{aev}/deadline", data={"until": dt(3)})
    asec.post(f"/team/manage/{aev}/announce", data={"count": "1"})
    check(not repo().get("team_applications", a5).get("announced_round"), "cannot announce while someone is still pending")
    check(not [n for n in repo().all("notifications") if "พร้อมประกาศ: งานประกาศผล" in n["title"]], "announcers not told before all are decided")
    ph.post(f"/team/application/{a9}/status", data={"action": "APPROVED"})
    told = {n["user_id"] for n in repo().all("notifications") if "พร้อมประกาศ: งานประกาศผล" in n["title"]}
    sec_ids = {repo().where("users", student_code=c)[0]["id"] for c in ("406765002", "406765004")}
    check(sec_ids <= told, "announcers are told when the list is ready")
    repo().update("team_events", aev, {"deadlines": {}})
    psec.post(f"/team/manage/{aev}/announce", data={"count": "2"})
    check(not repo().get("team_applications", a5).get("announced_round"), "needs a decline deadline first")
    check(psec.post(f"/team/manage/{aev}/deadline", data={"until": dt(3)}).status_code == 403
          and ph.post(f"/team/manage/{aev}/deadline", data={"until": dt(3)}).status_code == 403, "only ADMIN_SEC sets the deadline")
    asec.post(f"/team/manage/{aev}/deadline", data={"until": dt(-1)})
    check(not repo().get("team_events", aev).get("deadlines"), "deadline must be in the future")
    asec.post(f"/team/manage/{aev}/deadline", data={"until": dt(3)})
    check(ph.post(f"/team/manage/{aev}/announce", data={"count": "2"}).status_code == 403
          and admin.post(f"/team/manage/{aev}/announce", data={"count": "2"}).status_code == 403, "only the three secretaries can announce")
    for c, who in ((psec, "secretary"), (ph, "organizer"), (asec, "admin secretary")):
        get_ok(c, f"/team/manage/{aev}/announce", f"announce page as {who}")
        get_ok(c, "/team/announce", f"announce list as {who}")
    check(client_for("406111011").get(f"/team/manage/{aev}/announce").status_code == 403, "others cannot open the announce page")
    psec.post(f"/team/manage/{aev}/announce", data={"count": "1"})
    check(not repo().get("team_applications", a5).get("announced_round"), "changed list must be reviewed again")
    psec.post(f"/team/manage/{aev}/announce", data={"count": "2"})
    check(repo().get("team_applications", a5)["announced_round"] == 1 and len(n5()) == 1 and "ฝ่ายต้อนรับ" in n5()[0]["body"], "one secretary announces; applicants are told with position")
    page = eqh.get(f"/team/{aev}").get_data(as_text=True)
    check('id="names"' in page and "ฝ่ายต้อนรับ" in page and "406765009" not in page, "event page lists names without student codes")
    check("งานประกาศผล" in eqh.get("/team/").get_data(as_text=True), "latest announcements shown on the team page")
    r = psec.get(f"/team/manage/{aev}/announcement.docx")
    import zipfile
    from xml.dom import minidom
    xml = zipfile.ZipFile(io.BytesIO(r.data)).read("word/document.xml").decode("utf-8")
    minidom.parseString(xml)
    check("งานประกาศผล" in xml and "406765005" in xml and "วัฒนธรรม" in xml and "สละสิทธิ์ได้ถึง" in xml, "Word form is filled in")
    check(eqh.get(f"/team/manage/{aev}/announcement.docx").status_code == 403 and client_for("406111011").get(f"/team/manage/{aev}/announcement.docx").status_code == 403,
          "Word form is for organizers and announcers")
    check(acv.post(f"/team/application/{a5}/decline").status_code == 404, "cannot decline for someone else")
    old = repo().get("team_events", aev)["deadlines"]
    repo().update("team_events", aev, {"deadlines": {"1": (now() - timedelta(minutes=1)).isoformat()}})
    eqh.post(f"/team/application/{a5}/decline")
    check(repo().get("team_applications", a5)["status"] == "APPROVED" and "หมดเวลาสละสิทธิ์" in eqh.get("/team/my").get_data(as_text=True), "cannot decline after the deadline")
    print("== team group link")
    gp, gl = f"/team/manage/{aev}/group", "https://line.me/ti/g/smoketest"
    gn = lambda: [n for n in repo().where("notifications", user_id=u5) if "เข้ากลุ่มทีมงาน งานประกาศผล" in n["title"]]
    png = b"\x89PNG" + b"0" * 50
    check(psec.post(gp, data={"link": gl}).status_code == 403 and ph.post(gp, data={"link": gl}).status_code == 403, "only ADMIN_SEC attaches the group link")
    asec.post(gp, data={"link": "javascript:alert(1)"}); asec.post(gp, data={"link": ""})
    check(not repo().get("team_events", aev).get("group_link"), "unsafe or empty link refused")
    repo().update("team_events", aev, {"deadlines": old})
    asec.post(gp, data={"link": gl, "qr": (io.BytesIO(png), "q.png")}, content_type="multipart/form-data")
    check(gl not in eqh.get("/team/my").get_data(as_text=True) and not gn() and eqh.get(f"/team/{aev}/group-qr").status_code == 403, "group stays hidden while declining is possible")
    repo().update("team_events", aev, {"deadlines": {"1": (now() - timedelta(minutes=1)).isoformat()}})
    eqh.get("/team/"); eqh.get("/team/")
    check(len(gn()) == 1 and gl not in gn()[0]["body"], "members are told once when the decline time ends")
    check(gl in eqh.get("/team/my").get_data(as_text=True) and eqh.get(f"/team/{aev}/group-qr").data == png, "member sees the link and QR code")
    check(client_for("406111011").get(f"/team/{aev}/group-qr").status_code == 403 and gl not in client_for("406111011").get(f"/team/{aev}").get_data(as_text=True), "others cannot see the group")
    repo().update("team_applications", a5, {"status": "DECLINED"})
    check(gl not in eqh.get("/team/my").get_data(as_text=True) and eqh.get(f"/team/{aev}/group-qr").status_code == 403, "person who declined cannot see the group")
    repo().update("team_applications", a5, {"status": "APPROVED"})
    asec.post(gp, data={"link": gl + "2", "remove_qr": "1"})
    check(len(gn()) == 2 and not repo().get("team_events", aev)["group_qr_path"], "a changed link is announced again")
    get_ok(asec, f"/team/manage/{aev}/announce", "announce page with group link")
    asec.post(gp, data={"action": "clear"})
    check(not repo().get("team_events", aev)["group_link"], "group link removed")
    repo().update("team_events", aev, {"deadlines": old})
    check("data-decline=" in eqh.get("/team/my").get_data(as_text=True), "decline button shown in time")
    eqh.post(f"/team/application/{a5}/decline", data={"reason": "ติดสอบ"})
    check(repo().get("team_applications", a5)["status"] == "DECLINED" and "ติดสอบ" in asec.get(f"/team/manage/{aev}/announce").get_data(as_text=True), "applicant declines with a reason")
    xml = zipfile.ZipFile(io.BytesIO(psec.get(f"/team/manage/{aev}/announcement.docx").data)).read("word/document.xml").decode("utf-8")
    check("406765005" not in xml and "406765009" in xml, "declined person is not in the new Word file")
    ph.post(f"/team/manage/{aev}/status", data={"action": "OPEN"})
    ev2 = repo().get("team_events", aev)
    check(ev2["round"] == 2 and ev2["status"] == "OPEN" and "รอบเก็บตก" in eqh.get("/team/").get_data(as_text=True), "reopening after announcing starts the extra round")
    eqh.post(f"/team/position/{ap['id']}/apply", data={"volunteer": "no"})
    again = [a for a in repo().where("team_applications", event_id=aev) if a["status"] == "PENDING"]
    check(len(again) == 1 and again[0]["round"] == 2, "vacant seat can be applied for in the extra round")
    ph.post(f"/team/application/{again[0]['id']}/status", data={"action": "APPROVED"})
    ph.post(f"/team/manage/{aev}/status", data={"action": "CLOSED"})
    asec.post(f"/team/manage/{aev}/announce", data={"count": "1"})
    check(not repo().get("team_applications", again[0]["id"]).get("announced_round"), "extra round needs its own deadline")
    asec.post(f"/team/manage/{aev}/deadline", data={"until": dt(5)})
    asec.post(f"/team/manage/{aev}/announce", data={"count": "1"})
    check(repo().get("team_applications", again[0]["id"])["announced_round"] == 2 and repo().get("team_applications", a9)["announced_round"] == 1
          and repo().get("team_events", aev)["deadlines"]["1"] == old["1"], "extra round announced; first round unchanged")
    ph.post(f"/team/manage/{aev}/status", data={"action": "OPEN"})
    check(repo().get("team_events", aev)["status"] == "CLOSED", "no extra round when every position is full")
    ph.post(f"/team/application/{a9}/status", data={"action": "PENDING"})
    check(not repo().get("team_applications", a9).get("announced_round"), "changing a result after announcing needs a new announcement")
    from app.rbac import user_roles
    media = repo().where("users", student_code="406765008")[0]
    repo().add("position_holders", {"user_id": media["id"], "position_id": "PR_SEC", "position_code": "PR_SEC", "academic_year": 2569, "status": "ACTIVE"})
    repo().update("positions", "PR_SEC", {"roles": ["BOARD", "DIV_SEC", "PR"]})
    check("PR_SEC" in user_roles(media) and media["id"] in __import__("app.rbac", fromlist=["x"]).holders_of_role("PR_SEC"), "PR secretary saved before this version can announce too")
    for h in repo().where("position_holders", position_id="PR_SEC", user_id=media["id"]):
        if not h.get("created_at"):
            repo().delete("position_holders", h["id"])
    repo().update("positions", "PR_SEC", {"roles": ["BOARD", "DIV_SEC", "PR", "PR_SEC"]})
    for u in [f"/team/manage/{aev}/applicants", "/team/manage", f"/team/manage/{aev}/edit?step=2", f"/team/manage/{aev}/print"]:
        get_ok(ph, u)
    ph.post(f"/team/manage/{aev}/status", data={"action": "delete"})

    print("== SRS v3: org chart, fallback, advisor, feature flag")
    from app.rbac import holders_of_role
    from app.seed import migrate_v3, run_seed
    run_seed(2569)
    board = [p for p in repo().all("positions") if p.get("level") == "BOARD"]
    check(len(board) == 23 and len(repo().all("divisions")) == 5 and len(repo().all("positions")) == 34,
          "seed is idempotent: 23 board positions, 5 divisions")
    check(repo().get("divisions", "SECRETARY")["name"] == "กองเลขา" and repo().get("positions", "SUB_SECRETARY")["level"] == "SUBCOMMITTEE",
          "secretary division has committee and subcommittee positions")
    repo().delete("divisions", "SECRETARY"); repo().delete("positions", "COMM_SECRETARY"); repo().delete("positions", "SUB_SECRETARY")
    admin.post("/admin/positions", data={"action": "seed_defaults", "year": 2569})
    check(repo().get("divisions", "SECRETARY") and repo().get("positions", "COMM_SECRETARY"), "admin can add missing default divisions/positions")
    check(all(p.get("academic_year") == 2569 and "function_code" in p for p in board), "board chart bound to year with function codes")
    # สิทธิ์สำรองเมื่อตำแหน่งบุคลากรว่าง
    avp_id = repo().where("users", student_code="406765003")[0]["id"]
    check(avp.get("/recruit/new").status_code == 403, "ADMIN_VP has no rec.manage while PERSONNEL_HEAD is held")
    ph_hold = repo().where("position_holders", position_id="PERSONNEL_HEAD", status="ACTIVE")[0]
    admin.post("/admin/holders", data={"action": "end", "holder_id": ph_hold["id"], "year": 2569})
    check(avp.get("/recruit/new").status_code == 200 and asec.get("/recruit/new").status_code == 200,
          "vacant PERSONNEL_HEAD: ADMIN_VP and ADMIN_SEC get rec.manage")
    check(avp_id in holders_of_role("PERSONNEL_HEAD"), "role notifications reach fallback holders")
    check(eqh.get("/recruit/new").status_code == 403, "other board members get no fallback")
    avp.post("/recruit/new", data={"title": "รอบสิทธิ์สำรอง", "type": "COMMITTEE", "academic_year": 2569, "open_at": dt(-1),
                                   "close_at": dt(7), "min_year": 1, "quota_COMM_ADMIN": 1,
                                   "crit_name": ["ก"], "crit_max": [10], "crit_weight": [1]})
    logs = [a for a in repo().where("audit_logs", action="recruit.round_save") if a.get("via_fallback")]
    check(logs and "rec.manage" in logs[-1]["via_fallback"] and "ใช้สิทธิ์สำรอง" in logs[-1]["note"], "audit log marks fallback use")
    check("ใช้ผู้สำรอง" in admin.get("/admin/holders").get_data(as_text=True), "holders page shows vacancy fallback")
    admin.post("/admin/holders", data={"action": "add", "identifier": "406765006", "position_id": "PERSONNEL_HEAD", "year": 2569})
    check(avp.get("/recruit/new").status_code == 403 and ph.get("/recruit/new").status_code == 200, "rights return when position is filled")
    # ผังรายปี
    get_ok(admin, "/admin/positions")
    admin.post("/admin/years", data={"action": "add", "year": 2570, "start_date": "2027-06-01", "end_date": "2028-05-31"})
    admin.post("/admin/positions", data={"action": "copy_chart", "year": 2569, "to_year": 2570})
    c70 = [p for p in repo().all("positions") if p.get("academic_year") == 2570]
    check(len(c70) == 23 and repo().get("positions", "ADMIN_SEC-2570")["parent_id"] == "ADMIN_VP-2570", "copy chart to next year keeps hierarchy")
    admin.post("/admin/positions", data={"action": "position", "year": 2570, "position_id": "PERSONNEL_HEAD-2570", "name": "หัวหน้าฝ่ายบุคลากรและสวัสดิการ",
                                         "level": "BOARD", "division_id": "ADMIN", "function_code": "PERSONNEL_HEAD", "single_holder": "1"})
    check(repo().get("positions", "PERSONNEL_HEAD-2570")["name"].endswith("สวัสดิการ") and repo().get("positions", "PERSONNEL_HEAD")["name"] == "หัวหน้าฝ่ายบุคลากร",
          "editing next year's chart leaves the current chart untouched")
    admin.post("/admin/positions", data={"action": "position", "year": 2569, "position_id": "EQUIP_HEAD", "name": "หัวหน้าฝ่ายอุปกรณ์และสถานที่",
                                         "level": "BOARD", "division_id": "ADMIN", "function_code": "", "single_holder": "1"})
    check("EQUIP_HEAD" in repo().get("positions", "EQUIP_HEAD")["roles"], "locked position keeps its function")
    check("ADMIN_VP-2570" not in [p["id"] for p in repo().all("positions") if p.get("academic_year") in (None, 2569)]
          and 'value="ADMIN_VP-2570"' not in admin.get("/admin/holders?year=2569").get_data(as_text=True), "holders page lists only that year's chart")
    # อาจารย์ที่ปรึกษา: Dashboard สรุปอย่างเดียว
    adv_id = repo().add("users", {"email": "advisor@demo.local", "first_name": "อาจารย์", "last_name": "ที่ปรึกษา", "account_type": "EXTERNAL",
                                  "status": "ACTIVE", "system_roles": [], "failed_logins": 0, "created_at": "2026-01-01T00:00:00+07:00",
                                  "password_hash": repo().where("users", student_code="406765001")[0]["password_hash"]})
    admin.post("/admin/holders", data={"action": "add", "identifier": "advisor@demo.local", "position_id": "ADVISOR", "year": 2569})
    adv = client_for("advisor@demo.local")
    r = get_ok(adv, "/reports/advisor", "advisor dashboard")
    body = r.get_data(as_text=True)
    check("406865010" not in body and "ร้องเรียน" in body and "ร้องเรียนเลขา" not in body, "advisor dashboard has totals only, no names or content")
    for u in ["/reports/", "/tickets/stats", "/documents/", "/admin/audit", f"/tickets/{t2['id']}", "/equipment/manage"]:
        check(adv.get(u).status_code in (302, 403), f"advisor blocked from {u}")
    check(adv.get("/export/ticket_stats?fmt=tsv").status_code == 403 and adv.get("/export/holders?fmt=tsv").status_code == 403,
          "advisor cannot export detailed data")
    check(stu.get("/reports/advisor").status_code == 403, "advisor dashboard needs dashboard.advisor")
    # ประกาศ: ทีมสื่อร่างได้อย่างเดียว
    repo().add("position_holders", {"user_id": stu_id, "position_id": "PHOTO_HEAD", "position_code": "PHOTO_HEAD", "academic_year": 2569,
                                    "start_date": "2026-06-01", "end_date": None, "status": "ACTIVE", "source": "TEST", "created_at": "x"})
    photo = client_for("406865010")
    photo.post("/manage/announcements/new", data={"title": "ร่างจากทีมสื่อ", "body": "x", "category_id": "NEWS", "is_pinned": "1"})
    dr = repo().where("announcements", title="ร่างจากทีมสื่อ")[0]
    check(dr["status"] == "DRAFT" and not dr["is_pinned"], "media team creates draft only")
    check(photo.post(f"/manage/announcements/{dr['id']}/status", data={"action": "publish"}).status_code == 403, "media team cannot publish")
    pr.post(f"/manage/announcements/{dr['id']}/status", data={"action": "publish"})
    check(repo().get("announcements", dr["id"])["status"] == "PUBLISHED", "PR_VP publishes the draft")
    check(photo.get(f"/manage/announcements/{dr['id']}/edit").status_code == 403, "media team cannot edit published item")
    for hh in repo().where("position_holders", user_id=stu_id, position_id="PHOTO_HEAD"):
        repo().delete("position_holders", hh["id"])
    # อุปกรณ์: ชื่อกิจกรรมเป็นข้อความ
    check("event_name" in get_ok(stu, "/equipment/request/new").get_data(as_text=True) and 'name="activity_id"' not in stu.get("/equipment/request/new").get_data(as_text=True),
          "equipment request uses free-text event name")
    # เอกสาร: บอร์ดในกองบันทึกเอกสารของกองตนได้
    eqh.post("/documents/", data={"title": "ทะเบียนครุภัณฑ์", "doc_type": "OTHER", "division_id": "ADMIN", "access_level": "DIVISION",
                                  "url": "https://drive.google.com/file/d/eq/view"})
    check(repo().where("documents", title="ทะเบียนครุภัณฑ์"), "board member records document for own division")
    eqh.post("/documents/", data={"title": "ข้ามกอง", "division_id": "PR", "url": "https://drive.google.com/file/d/x/view"})
    check(not repo().where("documents", title="ข้ามกอง"), "board member cannot record for another division")
    # ปิดโมดูลกิจกรรม
    app.config["ACTIVITIES_ENABLED"] = False
    check(stu.get("/activities/").status_code == 404 and acvp.get("/activities/new").status_code == 404, "activities module off -> 404")
    home = stu.get("/").get_data(as_text=True)
    check("/activities/" not in home and "/team/" in home, "activity links hidden, team recruitment kept")
    for u in ["/app/", "/reports/", "/documents/", "/team/manage/new", "/admin/permissions", "/tickets/"]:
        get_ok(pres if u == "/reports/" else (admin if u.startswith("/admin") else ph), u, f"{u} with activities off")
    check("act.manage" not in admin.get("/admin/permissions").get_data(as_text=True), "activity permissions hidden when off")
    check(avp.get("/admin/delegations").status_code == 404 and 'name="activity_id"' not in ph.get("/team/manage/new").get_data(as_text=True),
          "delegation page and team-activity link hidden when off")
    app.config["ACTIVITIES_ENABLED"] = True

    print("== SRS v3: migration from the pre-v3 structure")
    r_ = repo()
    r_.set("divisions", "SPORT", {"code": "SPORT", "name": "กองกีฬา"})
    r_.set("positions", "SPORT_VP", {"code": "SPORT_VP", "name": "อุปนายกกองกีฬา", "level": "BOARD", "division_id": "SPORT",
                                     "roles": ["BOARD", "DIV_VP"], "single_holder": True, "locked_required": False})
    r_.set("positions", "PR_HEAD", {"code": "PR_HEAD", "name": "หัวหน้าฝ่ายประชาสัมพันธ์", "level": "BOARD", "division_id": "ADMIN",
                                    "roles": ["BOARD", "PR"], "single_holder": False, "locked_required": False})
    u7id = repo().where("users", student_code="406765007")[0]["id"]
    h1 = r_.add("position_holders", {"user_id": u7id, "position_id": "SPORT_VP", "position_code": "SPORT_VP", "academic_year": 2569, "status": "ACTIVE"})
    h2 = r_.add("position_holders", {"user_id": u7id, "position_id": "PR_HEAD", "position_code": "PR_HEAD", "academic_year": 2569, "status": "ACTIVE"})
    tp_old = r_.add("team_positions", {"event_id": "x", "name": "กรรมการผู้ตัดสิน", "division_id": "SPORT", "restrict_divisions": ["SPORT", "ADMIN"]})
    tk_old = r_.add("tickets", {"tracking_code": "TOLD", "is_anonymous": True, "submitter_id": u7id, "status": "SUBMITTED", "category_id": "GENERAL",
                                "title": "เก่า", "handler_roles": [], "viewer_roles": []})
    eq_old = r_.add("equipment_requests", {"requester_id": u7id, "activity_id": act["id"], "status": "CLOSED"})
    r_.delete("system_settings", "migrations")
    check("ย้ายเป็นผังบอร์ด 69" in admin.get("/admin/positions").get_data(as_text=True), "positions page offers the v3 migration")
    admin.post("/admin/positions", data={"action": "migrate_v3"})
    check(r_.get("position_holders", h1)["position_id"] == "SPORT_HEAD" and r_.get("position_holders", h1)["status"] == "ACTIVE",
          "old division VP moved to the same-named unit head")
    check(r_.get("position_holders", h2)["status"] == "ENDED", "holder of a removed position is ended")
    check(not r_.get("positions", "SPORT_VP") and not r_.get("divisions", "SPORT"), "old positions and divisions removed")
    tpm = r_.get("team_positions", tp_old)
    check(tpm["division_id"] == "ACTIVITY" and tpm["unit_name"] == "กีฬา" and tpm["restrict_divisions"] == ["ACTIVITY", "ADMIN"],
          "team position moved to the activity division, unit name kept")
    check(r_.get("tickets", tk_old)["submitter_id"] is None, "existing anonymous tickets lose submitter id")
    eqm = r_.get("equipment_requests", eq_old)
    check(eqm["event_name"] == act["title"] and eqm["activity_id"] is None, "equipment request keeps event name as text")
    check("ย้ายเป็นผังบอร์ด 69 (v3)" not in admin.get("/admin/positions").get_data(as_text=True), "migration banner gone after migrating")
    check(migrate_v3(2569)["holders_moved"] == 0, "migration is repeatable")
    r_.delete("team_positions", tp_old)

    print("== LINE OA notifications (NTF-02..09, simulated LINE API)")
    import base64, hashlib, hmac as _hmac, json as _json
    from app import line as line_mod
    check(stu.get("/line/settings").status_code == 200 and "ยังไม่ได้เปิดใช้" in stu.get("/line/settings").get_data(as_text=True),
          "LINE settings page explains when LINE is off")
    check(app.test_client().post("/line/webhook", data="{}").status_code == 404, "webhook closed when LINE is not configured")
    sent, quota = [], {"limit": 200, "used": 10, "push_status": 200}

    def fake_line(method, path, payload):
        if path == "/message/quota":
            return 200, {"type": "limited", "value": quota["limit"]}
        if path == "/message/quota/consumption":
            return 200, {"totalUsage": quota["used"]}
        sent.append((path, payload))
        return (quota["push_status"] if path == "/message/push" else 200), {}

    app.config.update(LINE_CHANNEL_ACCESS_TOKEN="tok", LINE_CHANNEL_SECRET="sec", LINE_ADD_FRIEND_URL="https://line.me/R/ti/p/@demo",
                      LINE_TRANSPORT=fake_line, SITE_URL="https://sta.example")

    def hook(events, secret="sec"):
        raw = _json.dumps({"events": events}).encode()
        sig = base64.b64encode(_hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()
        return app.test_client().post("/line/webhook", data=raw, headers={"X-Line-Signature": sig, "Content-Type": "application/json"})

    def say(text, who="Ustu"):
        return hook([{"type": "message", "replyToken": "rt", "source": {"userId": who}, "message": {"type": "text", "text": text}}])

    check(hook([], secret="wrong").status_code == 401, "webhook rejects a bad signature")
    check("รับแจ้งเตือนทาง LINE" in stu.get("/app/").get_data(as_text=True), "dashboard shows LINE banner")
    stu.post("/line/settings", data={"action": "code", "ev_EQP_DECISION": "1"})
    check(not repo().all("line_link_codes"), "link code needs PDPA consent")
    r = stu.post("/line/settings", data={"action": "code", "consent": "1", "ev_EQP_DECISION": "1", "ev_TICKET_REPLY": "1"}, follow_redirects=True)
    code = re.search(r"font-monospace\">(\d{6})<", r.get_data(as_text=True)).group(1)
    stored = repo().all("line_link_codes")[0]
    check(code not in str(stored) and stored["user_id"] == stu_id, "link code stored as hash only")
    check(code not in ph.get("/line/settings").get_data(as_text=True), "code shown only in the requesting session")
    say("000000" if code != "000000" else "111111")
    check(not line_mod.link_of(stu_id) and "ไม่ถูกต้อง" in sent[-1][1]["messages"][0]["text"], "wrong code is refused by reply")
    for _ in range(5):
        say("999999" if code != "999999" else "888888", who="Uattacker")
    say(code, who="Uattacker")
    check(not line_mod.link_of(stu_id), "LINE account locked after repeated wrong codes")
    say(code)
    lk = line_mod.link_of(stu_id)
    check(lk and lk["line_user_id"] == "Ustu" and lk["status"] == "ACTIVE" and sent[-1][0] == "/message/reply", "code in chat links the account, confirmed by reply")
    check(not repo().all("line_link_codes"), "code is single use")
    check("ผูกบัญชีแล้ว" in stu.get("/line/settings").get_data(as_text=True) and "รับแจ้งเตือนทาง LINE</strong>" not in stu.get("/app/").get_data(as_text=True),
          "settings show linked state and banner disappears")
    sent.clear()
    from app.services import notify as _notify
    with app.test_request_context():
        _notify(stu_id, "คำขอยืมได้รับอนุมัติ", "ข้อความลับภายใน", "/equipment/requests/1", event="EQP_DECISION")
        _notify(stu_id, "ผลคัดเลือก", "x", "/recruit/my", event="RECRUIT")
    pushes = [x for x in sent if x[0] == "/message/push"]
    check(len(pushes) == 1 and pushes[0][1]["to"] == "Ustu", "push only for event types the user opted into")
    txt = pushes[0][1]["messages"][0]["text"]
    check("ข้อความลับภายใน" not in txt and "https://sta.example/equipment/requests/1" in txt, "LINE text is generic with a link, no item content")
    sent.clear()
    from app.views.equipment import eqp_notify
    with app.test_request_context():
        eqp_notify(stu_id, "รับอุปกรณ์แล้ว (EQTEST)", "รายละเอียดภายใน", "/equipment/request/1")
    pushes = [x for x in sent if x[0] == "/message/push"]
    check(len(pushes) == 1 and "ยืม-คืนอุปกรณ์: รับอุปกรณ์แล้ว (EQTEST)" in pushes[0][1]["messages"][0]["text"]
          and "รายละเอียดภายใน" not in pushes[0][1]["messages"][0]["text"], "every equipment event pushes a short LINE message")
    check(repo().where("notification_deliveries", user_id=stu_id, status="SENT"), "delivery recorded")
    say("เช็กสถานะคำขอยืม")
    check("คำขอยืม" in sent[-1][1]["messages"][0]["text"] and sent[-1][0] == "/message/reply", "rich menu answered by reply")
    say("คำร้องของฉัน", who="Unobody")
    check("ยังไม่ได้ผูกบัญชี" in sent[-1][1]["messages"][0]["text"], "menu asks unlinked LINE users to link first")
    # โควตาใกล้เต็ม -> หยุดส่ง ใช้อีเมลแทน และแจ้งผู้ดูแลระบบ
    quota["used"] = 185
    repo().delete("system_settings", "line_quota")
    sent.clear()
    with app.test_request_context():
        _notify(stu_id, "คำขอยืมถูกปฏิเสธ", "x", "/equipment/requests/1", event="EQP_DECISION")
    check(not [x for x in sent if x[0] == "/message/push"] and repo().where("notification_deliveries", user_id=stu_id, status="FAILED", error="quota"),
          "stops pushing when quota is nearly used")
    check(any("โควตา" in n["title"] for n in repo().all("notifications")), "admin warned about LINE quota")
    check("185" in admin.get("/line/settings").get_data(as_text=True), "admin sees quota usage")
    quota["used"] = 10
    repo().delete("system_settings", "line_quota")
    # ผู้ใช้บล็อก OA
    hook([{"type": "unfollow", "source": {"userId": "Ustu"}}])
    check(line_mod.link_of(stu_id)["status"] == "BLOCKED" and not line_mod.wants(stu_id, "EQP_DECISION"), "blocking the OA deactivates the link")
    hook([{"type": "follow", "replyToken": "rt", "source": {"userId": "Ustu"}}])
    check(line_mod.link_of(stu_id)["status"] == "ACTIVE", "unblocking reactivates the link")
    # เรื่องนิรนามไม่แจ้งทาง LINE
    sent.clear()
    psec.post(f"/tickets/{t2['id']}/action", data={"action": "message", "body": "x", "is_internal": "1"})
    check(not [x for x in sent if x[0] == "/message/push"], "anonymous tickets never push to LINE")
    # สรุปรายการรออนุมัติ
    repo().set("line_links", avp_id, {"user_id": avp_id, "line_user_id": "Uavp", "status": "ACTIVE", "linked_at": "x"})
    repo().set("notification_preferences", avp_id, {"line": {"APPROVAL": True}})
    rq = repo().add("approval_requests", {"flow_code": "REC_FINAL", "subject_type": "t", "subject_id": "1", "title": "ทดสอบ", "link": "/",
                                          "status": "PENDING", "cycle": 1, "requested_by": None, "created_at": "x"})
    sent.clear()
    app.test_client().get("/cron/daily", headers={"Authorization": "Bearer cron"})
    dig = [x for x in sent if x[0] == "/message/push" and x[1]["to"] == "Uavp"]
    check(len(dig) == 1 and "รออนุมัติ" in dig[0][1]["messages"][0]["text"], "approvers get one daily digest message")
    repo().delete("approval_requests", rq)
    repo().set("notification_preferences", stu_id, {"line": {"TEAM": True}})
    sent.clear()
    with app.test_request_context():
        _notify(stu_id, "สมัครทีมงานสำเร็จ: งานรับน้อง", "ตำแหน่ง พิธีกร", "/team/my", event="TEAM", line_text="สมัครทีมงานสำเร็จ: งานรับน้อง · ตำแหน่ง พิธีกร")
    tp_push = [x for x in sent if x[0] == "/message/push"]
    check(len(tp_push) == 1 and "สมัครทีมงานสำเร็จ: งานรับน้อง" in tp_push[0][1]["messages"][0]["text"], "team application confirmation is pushed to LINE")
    stu.post("/line/settings", data={"action": "unlink"})
    check(not line_mod.link_of(stu_id) and not repo().get("notification_preferences", stu_id), "unlink deletes LINE user id and preferences")
    app.config.update(LINE_CHANNEL_ACCESS_TOKEN="", LINE_CHANNEL_SECRET="", LINE_TRANSPORT=None)

    print("== home banners")
    home0 = app.test_client().get("/").get_data(as_text=True)
    check("/static/img/banners/" in home0, "home shows default banners until one is uploaded")
    get_ok(admin, "/manage/banners")
    check(stu.get("/manage/banners").status_code == 403, "student cannot manage banners")
    admin.post("/manage/banners", data={"action": "add", "title": "งานรับน้อง", "link": "javascript:alert(1)",
                                        "image": [(io.BytesIO(jpg), "b1.jpg"), (io.BytesIO(jpg[:4] + b"2" * 300), "b2.jpg")]},
               content_type="multipart/form-data")
    bn = sorted(repo().all("home_banners"), key=lambda b: b["order"])
    check(len(bn) == 2 and bn[0]["link"] == "" and bn[0]["title"] == "งานรับน้อง", "upload banners, unsafe link dropped")
    home1 = app.test_client().get("/").get_data(as_text=True)
    check(f"/banner/{bn[0]['id']}" in home1 and "/static/img/banners/" not in home1, "home uses uploaded banners")
    check(app.test_client().get(f"/banner/{bn[0]['id']}").data == jpg, "banner image is public")
    admin.post("/manage/banners", data={"action": "down", "banner_id": bn[0]["id"]})
    check(repo().get("home_banners", bn[0]["id"])["order"] == 2 and repo().get("home_banners", bn[1]["id"])["order"] == 1, "reorder banners")
    admin.post("/manage/banners", data={"action": "save", "banner_id": bn[1]["id"], "title": "งานรับน้อง", "is_active": "on",
                                        "pos_x": "20", "pos_y": "999", "zoom": "150"})
    fb = repo().get("home_banners", bn[1]["id"])
    check((fb["pos_x"], fb["pos_y"], fb["zoom"]) == (20, 100, 150), "banner crop (focus + zoom) saved and clamped")
    check("object-position: 20% 100%; transform: scale(1.5)" in app.test_client().get("/").get_data(as_text=True), "home renders banner crop")
    admin.post("/manage/banners", data={"action": "save", "banner_id": bn[0]["id"], "title": "x", "link": "/news"})
    check(f"/banner/{bn[0]['id']}" not in app.test_client().get("/").get_data(as_text=True)
          and repo().get("home_banners", bn[0]["id"])["link"] == "/news", "hidden banner not shown, internal link kept")
    for b in bn:
        admin.post("/manage/banners", data={"action": "delete", "banner_id": b["id"]})
    check(not repo().all("home_banners") and "/static/img/banners/" in app.test_client().get("/").get_data(as_text=True),
          "deleting all banners restores the defaults")

    print("== forgotten password: admin sets a temporary password")
    tu = repo().where("users", student_code="406111011")[0]
    check(asec.post(f"/admin/users/{tu['id']}", data={"action": "temp_password"}).status_code == 403, "only admin.manage can set temp passwords")
    repo().update("users", tu["id"], {"failed_logins": 3, "locked_until": "2999-01-01T00:00:00+07:00"})
    page = admin.post(f"/admin/users/{tu['id']}", data={"action": "temp_password"}).get_data(as_text=True)
    temp = page.split('id="tempPw">')[1].split("<")[0]
    tu2 = repo().get("users", tu["id"])
    check(len(temp) == 10 and tu2["must_change_password"] and not tu2.get("locked_until") and tu2["failed_logins"] == 0,
          "temp password shown once, account unlocked, must change")
    check(temp not in admin.get(f"/admin/users/{tu['id']}").get_data(as_text=True), "temp password not shown again")
    check(other.get("/app/").status_code == 302, "old session cannot reach the system until a new password is set")
    tc = app.test_client()
    check(tc.post("/login", data={"identifier": "406111011", "password": PW}).status_code == 200, "old password no longer works")
    r = tc.post("/login", data={"identifier": "406111011", "password": temp})
    r2 = tc.get("/app/")
    check(r.status_code == 302 and r2.status_code == 302 and "/password/new" in r2.headers["Location"], "temp login is forced to set a new password")
    check("/password/new" in r.headers["Location"], "temp login goes straight to setting a new password")
    check(tc.get("/").status_code == 200, "website still opens while a new password is pending")
    tc.post("/password/new", data={"new_password": temp, "new_password2": temp})
    tc.post("/password/new", data={"new_password": "abc12345", "new_password2": "abc12399"})
    check(repo().get("users", tu["id"])["must_change_password"], "reusing temp or mismatched confirmation rejected")
    tc.post("/password/new", data={"new_password": PW, "new_password2": PW})
    check(not repo().get("users", tu["id"])["must_change_password"] and tc.get("/app/").status_code == 200, "new password set, system opens")
    check(any(l.get("action") == "user.temp_password" and l.get("entity_id") == tu["id"] for l in repo().all("audit_logs")), "temp password audited")

    print("== forgot-password request -> admin -> temp password by email")
    import app.services as services
    import app.views.admin as admin_views
    import app.views.auth as auth_views
    outbox = []
    real_send = services.send_email

    def fake_send(to, subject, body):
        outbox.append((to, subject, body))
        return True
    auth_views.send_email = admin_views.send_email = fake_send
    guest = app.test_client()
    check("/password/forgot" in guest.get("/login").get_data(as_text=True), "login page links to the forgot-password form")
    get_ok(guest, "/password/forgot")
    a = guest.post("/password/forgot", data={"identifier": "406111011", "email": "evil@example.com"}).get_data(as_text=True)
    b = guest.post("/password/forgot", data={"identifier": "499999999"}).get_data(as_text=True)
    check("รับคำขอแล้ว" in a and a == b, "same answer whether or not the account exists")
    guest.post("/password/forgot", data={"identifier": "406111011"})
    reqs = repo().all("password_requests")
    check(len(reqs) == 1 and "evil@example.com" not in str(reqs), "one pending request per account, requester's own email ignored")
    check('name="email"' not in guest.get("/password/forgot").get_data(as_text=True), "form does not ask where to send the code")
    adm_id = repo().where("users", email="admin@demo.local")[0]["id"]
    check(any(n["title"] == "มีคำขอลืมรหัสผ่าน" for n in repo().where("notifications", user_id=adm_id)), "admin notified")
    check("คำขอลืมรหัสผ่านที่รอดำเนินการ (1)" in admin.get("/admin/users").get_data(as_text=True), "pending requests on users page")
    url = f"/admin/users/{tu['id']}"
    before = repo().get("users", tu["id"])["password_hash"]
    admin.post(url, data={"action": "dismiss_request", "request_id": reqs[0]["id"]})
    check(not outbox and repo().get("users", tu["id"])["password_hash"] == before, "dismissing changes nothing")
    guest.post("/password/forgot", data={"identifier": "406111011"})
    req = repo().where("password_requests", status="PENDING")[0]
    # คำขอรุ่นเก่าที่มีอีเมลของผู้ขอค้างอยู่ ต้องไม่ถูกใช้เป็นปลายทาง
    repo().update("password_requests", req["id"], {"email": "evil@example.com"})
    page = admin.post(url, data={"action": "temp_password", "request_id": req["id"]}).get_data(as_text=True)
    temp = page.split('id="tempPw">')[1].split("<")[0]
    check(len(outbox) == 1 and outbox[0][0] == tu["email"] and temp in outbox[0][2], "temp password emailed only to the registered address")
    check({r["status"] for r in repo().all("password_requests")} == {"DONE", "REJECTED"}, "requests closed")
    admin.post(url, data={"action": "temp_password", "request_id": req["id"]})
    check(len(outbox) == 1, "a closed request cannot be reused")
    tc = app.test_client()
    tc.post("/login", data={"identifier": "406111011", "password": temp})
    tc.post("/password/new", data={"new_password": PW, "new_password2": PW})
    check(tc.get("/app/").status_code == 200, "user sets a new password")

    print("== change password by university email link")
    outbox.clear()
    check("ยังไม่ได้ตั้งค่าการส่งอีเมล" in tc.get("/password/change").get_data(as_text=True), "no SMTP: email option explained")
    check(tc.post("/password/change", data={"action": "send_link"}).status_code == 400, "no SMTP: cannot send")
    app.config["SMTP_HOST"] = "smtp.test"
    tc.post("/password/change", data={"action": "set_email", "university_email": "a@evil-yru.ac.th.com", "password": PW})
    tc.post("/password/change", data={"action": "set_email", "university_email": "a@xyru.ac.th", "password": PW})
    tc.post("/password/change", data={"action": "set_email", "university_email": "406111011@yru.ac.th", "password": "wrong"})
    check(not repo().get("users", tu["id"]).get("university_email"), "bad domain or wrong password rejected")
    tc.post("/password/change", data={"action": "set_email", "university_email": "406111011@yru.ac.th", "password": PW})
    tc.post("/password/change", data={"action": "send_link"})
    tc.post("/password/change", data={"action": "send_link"})
    links = [re.search(r"/password/reset/\S+", o[2]).group(0) for o in outbox]
    check(len(links) == 2 and outbox[0][0] == "406111011@yru.ac.th", "link sent to university email")
    check(tc.get(links[0]).status_code == 410 and tc.get(links[1]).status_code == 200, "a new link cancels the old one")
    check("/login" in app.test_client().get(links[1]).headers.get("Location", ""), "first use of an address needs login")
    r = tc.post(links[1], data={"new_password": "newpass99", "new_password2": "newpass99"})
    check(r.status_code == 302 and tc.get("/app/").status_code == 302, "password set, signed out")
    check(app.test_client().get(links[1]).status_code == 410, "link works once")
    tc.post("/login", data={"identifier": "406111011", "password": "newpass99"})
    tc.post("/password/change", data={"action": "send_link"})
    tc.post("/password/change", data={"action": "send_link"})
    check(len(outbox) == 3, "at most 3 links per hour")
    link = re.search(r"/password/reset/\S+", outbox[-1][2]).group(0)
    g2 = app.test_client()
    check(g2.get(link).status_code == 200, "verified address: link works on another device")
    prid = [r for r in repo().where("password_resets", user_id=tu["id"]) if not r["used"]][0]["id"]
    repo().update("password_resets", prid, {"expires_at": "2020-01-01T00:00:00+07:00"})
    check(g2.get(link).status_code == 410, "expired link rejected")
    tc.post("/profile", data={"action": "password", "old_password": "newpass99", "new_password": PW})
    client_for("406111011")
    app.config["SMTP_HOST"] = ""
    auth_views.send_email = admin_views.send_email = real_send

    print("== profile photo feeds the org chart")
    from app.rbac import current_year as _cy
    su = repo().where("users", student_code="406865010")[0]
    om = repo().add("org_members", {"academic_year": _cy(), "position_id": "PRES_SEC", "first_name": "ก", "last_name": "ข",
                                    "student_code": "406865010", "photo_path": None, "order": 0})
    check(guest.get(f"/org/photo/{om}").status_code == 404, "no photo yet")
    stu.post("/profile", data={"action": "photo", "photo": (io.BytesIO(b"not an image"), "x.jpg")}, content_type="multipart/form-data")
    check(not repo().get("users", su["id"]).get("photo_path"), "fake image rejected")
    stu.post("/profile", data={"action": "photo", "photo": (io.BytesIO(jpg), "me.jpg")}, content_type="multipart/form-data")
    check(stu.get("/profile/photo").data == jpg and "/profile/photo?v=" in stu.get("/app/").get_data(as_text=True), "own photo in header")
    check(guest.get("/profile/photo").status_code == 302, "profile photo itself is not public")
    check(guest.get(f"/org/photo/{om}").data == jpg and f"/org/photo/{om}" in guest.get("/org/").get_data(as_text=True), "org chart uses the profile photo")
    asec.post("/org/manage", data={"action": "save", "year": _cy(), "member_id": om, "first_name": "ก", "last_name": "ข", "student_code": "406865010",
                                   "position_id": "PRES_SEC", "photo": (io.BytesIO(jpg + b"2"), "s.jpg")}, content_type="multipart/form-data")
    check(guest.get(f"/org/photo/{om}").data == jpg + b"2", "secretary's photo wins")
    stu.post("/profile", data={"action": "photo_delete"})
    check(stu.get("/profile/photo").status_code == 404 and not repo().get("org_members", om)["profile_photo_path"], "photo removed everywhere")
    ohtml = guest.get("/org/").get_data(as_text=True)
    check('<div class="oc-pos">เลขานุการ</div>' in ohtml and '<div class="oc-pos">เลขานุการนายก</div>' not in ohtml, "short label in the chart box")
    asec.post("/org/manage", data={"action": "delete", "year": _cy(), "member_id": om})

    print("== admin levels: owner / grantor / admin")
    from app.rbac import admin_rank
    U = lambda key, val: repo().where("users", **{key: val})[0]
    own = U("email", "admin@demo.local")
    ga, na, nb = (U("student_code", c) for c in ("406765003", "406765004", "406765005"))
    path = lambda x: f"/admin/users/{x['id']}"
    setlv = lambda c, x, lv: c.post(path(x), data={"action": "admin_level", "level": str(lv)}).status_code
    lvl = lambda x: admin_rank(repo().get("users", x["id"]))
    form = lambda x, **k: dict({f: x.get(f) or "" for f in ("first_name", "last_name", "account_type", "status", "student_status",
                                                          "program_code", "year_level")}, **k)
    check(lvl(own) == 3, "first admin is the owner")
    setlv(admin, ga, 2)
    gc, nc = client_for("406765003"), client_for("406765004")
    setlv(gc, na, 1)
    setlv(admin, nb, 1)
    check((lvl(ga), lvl(na), lvl(nb)) == (2, 1, 1), "owner makes a grantor, grantor makes an admin")
    check(any("สิทธิ์ผู้ดูแล" in n["title"] for n in repo().where("notifications", user_id=own["id"]))
          and any("สิทธิ์ผู้ดูแล" in n["title"] for n in repo().where("notifications", user_id=na["id"])), "owner and target notified")
    for c, who, targets in ((gc, "grantor", (own, ga)), (nc, "admin", (own, ga, na, nb))):
        for x in targets:
            before = repo().get("users", x["id"])
            codes = [setlv(c, x, 0), setlv(c, x, 1), c.post(path(x), data={"action": "temp_password"}).status_code,
                     c.post(path(x), data={"action": "transfer_owner", "password": PW}).status_code]
            if x["id"] not in (ga["id"] if who == "grantor" else na["id"],):
                codes.append(c.post(path(x), data=form(x, status="SUSPENDED")).status_code)
            check(set(codes) == {403} and repo().get("users", x["id"]) == before, f"{who} cannot touch an equal or higher account (rank {admin_rank(x)})")
    check(setlv(nc, tu, 1) == 403 and lvl(tu) == 0, "plain admin cannot grant")
    check(setlv(gc, tu, 2) == 403 and setlv(gc, tu, 3) == 403 and setlv(admin, tu, 3) == 403 and lvl(tu) == 0, "nobody grants their own level or owner")
    nc.post(path(tu), data=form(repo().get("users", tu["id"]), sys_admin="on", admin_level="3", system_roles="SYS_ADMIN"))
    check(lvl(tu) == 0, "ordinary edit form cannot grant admin")
    get_ok(nc, path(own), "admin may view the owner account")
    check("แก้ไขไม่ได้" in nc.get(path(own)).get_data(as_text=True) and "ตั้งรหัสผ่านชั่วคราว" not in nc.get(path(own)).get_data(as_text=True), "owner account is read-only")
    op, gp, np = (c.get("/admin/admins?q=4068").get_data(as_text=True) for c in (admin, gc, nc))
    check("406865010" in op and "ผู้ดูแลระบบที่มอบสิทธิ์ได้</option>" in op and "406865010" in gp and "ผู้ดูแลระบบที่มอบสิทธิ์ได้</option>" not in gp,
          "admin page: owner may pick ADMIN+, grantor only ADMIN")
    check("มอบสิทธิ์</button>" not in np and 'name="level"' not in np and "406765003" in np, "admin page is view-only for plain admins")
    check(stu.get("/admin/admins").status_code == 403 and "/admin/admins" in admin.get("/app/").get_data(as_text=True), "admin page in the menu, closed to others")
    r = admin.post(path(tu), data={"action": "admin_level", "level": "1", "back": "admins"})
    check(r.headers["Location"].endswith("/admin/admins") and lvl(tu) == 1, "grant from the admin page")
    admin.post(path(tu), data={"action": "admin_level", "level": "0", "back": "admins"})
    check(lvl(tu) == 0 and "ผู้ดูแลระบบ → ไม่ใช่ผู้ดูแลระบบ" in admin.get("/admin/admins").get_data(as_text=True), "revoke from the admin page, shown in history")
    o2 = repo().get("users", own["id"])
    admin.post(path(own), data=form(o2, status="SUSPENDED"))
    check(repo().get("users", own["id"])["status"] == "ACTIVE" and lvl(own) == 3, "cannot suspend or demote yourself")
    n0 = len(repo().where("notifications", user_id=na["id"]))
    guest.post("/password/forgot", data={"identifier": "406765005"})
    check(len(repo().where("notifications", user_id=na["id"])) == n0, "forgot-password alert skips admins who cannot handle it")
    for r in repo().where("password_requests", status="PENDING"):
        repo().delete("password_requests", r["id"])
    alist = admin.get("/admin/users?admins=1").get_data(as_text=True)
    check("เจ้าของระบบ" in alist and "406765004" in alist and "406865010" not in alist, "admin-only filter")
    admin.post(path(ga), data={"action": "transfer_owner", "password": "wrong"})
    check(lvl(own) == 3, "transfer needs the owner's password")
    check(admin.post(path(tu), data={"action": "transfer_owner", "password": PW}).status_code == 403, "transfer only to an admin")
    admin.post(path(ga), data={"action": "transfer_owner", "password": PW})
    check((lvl(own), lvl(ga)) == (2, 3) and setlv(admin, ga, 0) == 403, "ownership transferred, old owner cannot take it back")
    gc.post(path(own), data={"action": "transfer_owner", "password": PW})
    for x in (ga, na, nb):
        setlv(admin, x, 0)
    check((lvl(own), lvl(ga), lvl(na), lvl(nb)) == (3, 0, 0, 0) and nc.get("/admin/users").status_code == 403, "revoked at once")
    repo().update("users", own["id"], {"admin_level": None})
    check("set_owner.py" in admin.get("/admin/users").get_data(as_text=True) and setlv(admin, ga, 1) == 403, "no owner yet: notice, granting closed")
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "scripts", "set_owner.py"), "--local", "--yes", "admin@demo.local"], env=env)
    check(r.returncode == 0 and lvl(own) == 3, "set_owner script")
    get_ok(admin, "/admin/admins", "admin page with full history")

    print("== home hero editor (admin + ADMIN_SEC)")
    check("พื้นที่ของนักศึกษา" in app.test_client().get("/").get_data(as_text=True), "home hero shows default text")
    get_ok(asec, "/manage/banners", "ADMIN_SEC opens the home page editor")
    check(pres.get("/manage/banners").status_code == 403, "president cannot edit the home page")
    check("แก้ไขส่วนนี้" in asec.get("/").get_data(as_text=True) and "แก้ไขส่วนนี้" not in stu.get("/").get_data(as_text=True)
          and "แก้ไขส่วนนี้" not in app.test_client().get("/").get_data(as_text=True), "edit button on the hero only for editors")
    check("/manage/banners" in asec.get("/app/").get_data(as_text=True), "ADMIN_SEC sidebar has the home page editor")
    asec.post("/manage/banners", data={"action": "hero", "hero_title": "สโมสรของเรา", "hero_lead": "บรรทัดหนึ่ง" + chr(10) + "บรรทัดสอง",
                                       "hero_sub": "ยินดีต้อนรับ", "bg_dim": "40", "hero_bg": (io.BytesIO(jpg), "bg.jpg")},
              content_type="multipart/form-data")
    hh = repo().get("site_content", "home_hero")
    hp = app.test_client().get("/").get_data(as_text=True)
    check(hh and hh["bg_path"] and hh["bg_dim"] == 40 and "สโมสรของเรา" in hp and "บรรทัดหนึ่ง<br>บรรทัดสอง" in hp
          and "hero-bg-layer" in hp and "/hero-bg?v=" in hp, "save hero text + background image")
    check(app.test_client().get("/hero-bg").data == jpg, "hero background is public")
    asec.post("/manage/banners", data={"action": "hero", "hero_title": "สโมสรของเรา", "bg_dim": "30", "pos_x": "10", "pos_y": "70", "zoom": "200"})
    hh = repo().get("site_content", "home_hero")
    check(hh["bg_path"] and (hh["pos_x"], hh["pos_y"], hh["zoom"], hh["bg_dim"]) == (10, 70, 200, 30), "hero crop saved, image kept")
    check("background-position: 10% 70%; transform: scale(2.0)" in app.test_client().get("/").get_data(as_text=True), "home renders hero crop")
    asec.post("/manage/banners", data={"action": "hero", "hero_title": "สโมสรของเรา", "remove_bg": "on"})
    check(not repo().get("site_content", "home_hero")["bg_path"] and app.test_client().get("/hero-bg").status_code == 404, "remove hero background")
    check(pres.post("/manage/banners", data={"action": "hero_reset"}).status_code == 403, "president cannot reset hero")
    admin.post("/manage/banners", data={"action": "hero_reset"})
    check(not repo().get("site_content", "home_hero") and "พื้นที่ของนักศึกษา" in app.test_client().get("/").get_data(as_text=True),
          "reset hero to defaults")

    print("== organization chart")
    guest2 = app.test_client()
    check("ยังไม่มีข้อมูล" in get_ok(guest2, "/org/").get_data(as_text=True), "public org page, empty state")
    check(guest2.get("/org/manage").status_code == 302 and stu.get("/org/manage").status_code == 403
          and pres.get("/org/manage").status_code == 403, "only the two secretaries can edit the org chart")
    get_ok(psec, "/org/manage")
    get_ok(asec, "/org/manage")
    asec.post("/org/manage", data={"action": "save", "year": 2569, "first_name": "สมหญิง", "last_name": "ใจงาม", "position_id": "PRES",
                                   "program_code": "65", "student_code": "406765099", "photo": (io.BytesIO(jpg), "p.jpg")},
              content_type="multipart/form-data")
    om = repo().where("org_members", first_name="สมหญิง")[0]
    page = guest2.get("/org/").get_data(as_text=True)
    check(all(x in page for x in ["สมหญิง ใจงาม", "นายกสโมสร", "เทคโนโลยีสารสนเทศ", "406765099", f"/org/photo/{om['id']}"]),
          "public page shows name, position, program, student code and photo")
    check(guest2.get(f"/org/photo/{om['id']}").data == jpg, "org photo is public")
    asec.post("/org/manage", data={"action": "save", "year": 2569, "first_name": "x", "last_name": "y", "position_id": "NOPE"})
    asec.post("/org/manage", data={"action": "save", "year": 2569, "first_name": "x", "last_name": "y", "position_id": "PRES", "student_code": "abc"})
    check(len(repo().all("org_members")) == 1, "invalid position or student code rejected")
    psec.post("/org/manage", data={"action": "import", "year": 2569})
    imported = repo().where("org_members", academic_year=2569)
    check(len(imported) > 5 and all(set(x) <= {"id", "academic_year", "position_id", "position_title", "first_name", "last_name", "student_code",
                                                 "program_code", "photo_path", "profile_photo_path", "order", "created_by", "created_at"} for x in imported),
          "import from holders copies only the disclosable fields")
    page = guest2.get("/org/").get_data(as_text=True)
    check("กองบริหารและสัมพันธ์" in page and "@demo.local" not in page, "org page grouped by division, no account email")
    n_before = len(imported)
    psec.post("/org/manage", data={"action": "import", "year": 2569})
    check(len(repo().where("org_members", academic_year=2569)) == n_before, "importing twice adds no duplicates")
    get_ok(psec, f"/org/manage?edit={om['id']}")
    psec.post("/org/manage", data={"action": "delete", "year": 2569, "member_id": om["id"]})
    check(not repo().get("org_members", om["id"]) and "สมหญิง ใจงาม" not in guest2.get("/org/").get_data(as_text=True), "delete org member")
    check("ยังไม่มีข้อมูล" in guest2.get("/org/?year=2570").get_data(as_text=True), "other years are separate")

    print("== member roster import (CSV / Excel from Google Sheet)")
    from openpyxl import Workbook
    get_ok(asec, "/admin/roster/")
    check(stu.get("/admin/roster/").status_code == 403, "student cannot open the roster")
    csv_text = ("ลำดับการสมัคร,รหัสนักศึกษา,ชื่อ - นามสกุล,สาขาวิชา,ฝ่าย,ชั้นปี,สถานะในสโม,LineID\n"
                "1,406865010,นายนักศึกษา ทดสอบ,เทคโนโลยีสารสนเทศ,ฝ่ายกีฬา,2,ปกติ,line-secret-1\n"
                "2,406765555,นางสาวใหม่ ยังไม่สมัคร,คณิตศาสตร์,ฝ่ายสื่อ,1,ปกติ,line-secret-2\n"
                "3,406765556,นายลา ออกแล้ว,คณิตศาสตร์,ฝ่ายสื่อ,1,ลาออก,line-secret-3\n"
                "4,,ไม่มีรหัส,,,,,\n")
    r = asec.post("/admin/roster/", data={"action": "upload", "year": 2569, "member_type": "SUBCOMM",
                                          "file": (io.BytesIO(csv_text.encode("utf-8-sig")), "sub.csv")},
                  content_type="multipart/form-data")
    imp = repo().all("roster_imports")[0]
    check(r.status_code == 302 and len(imp["rows"]) == 3 and "line-secret" not in str(imp), "CSV parsed, LineID not kept")
    check(imp["rows"][0]["first_name"] == "นักศึกษา" and imp["rows"][1]["first_name"] == "ใหม่" and imp["rows"][1]["last_name"] == "ยังไม่สมัคร",
          "name prefix removed and name split")
    pv = get_ok(asec, f"/admin/roster/import/{imp['id']}").get_data(as_text=True)
    check("ฝ่ายกีฬา" in pv and "ลาออก" in pv and not repo().all("member_roster"), "preview shows units and statuses, nothing saved yet")
    check(psec.get(f"/admin/roster/import/{imp['id']}").status_code in (403, 404), "another user cannot open the pending import")
    units = sorted({x["unit"] for x in imp["rows"]})
    statuses = sorted({x["status"] for x in imp["rows"]})
    form = {"action": "confirm"}
    form.update({f"unit_{i}": ("ACTIVITY" if "กีฬา" in u else "PR") for i, u in enumerate(units)})
    form.update({f"status_{i}": "1" for i, s in enumerate(statuses) if s == "ปกติ"})
    asec.post(f"/admin/roster/import/{imp['id']}", data=form)
    ros = {x["student_code"]: x for x in repo().all("member_roster")}
    check(set(ros) == {"406865010", "406765555"} and ros["406865010"]["position_id"] == "SUB_ACTIVITY" and ros["406765555"]["position_id"] == "SUB_PR",
          "import saves chosen statuses with mapped divisions")
    check(ros["406865010"]["user_id"] == stu_id and repo().where("position_holders", user_id=stu_id, position_id="SUB_ACTIVITY", status="ACTIVE"),
          "existing account gets the position immediately")
    check(ros["406765555"]["user_id"] is None, "member without an account waits for registration")
    newc = app.test_client()
    newc.post("/register", data={"mode": "student", "student_code": "406765555", "first_name": "ใหม่", "last_name": "ยังไม่สมัคร",
                                 "gender": "F", "email": "new555@demo.local", "password": PW, "password2": PW, "consent": "1"})
    new_u = repo().where("users", student_code="406765555")[0]
    check(new_u["gender"] == "F", "gender saved at registration")
    check(repo().where("position_holders", user_id=new_u["id"], position_id="SUB_PR", status="ACTIVE")
          and repo().get("member_roster", ros["406765555"]["id"])["user_id"] == new_u["id"], "position attaches when the member registers")
    check("อนุกรรมการ" in newc.get("/team/my").get_data(as_text=True), "team recruitment recognises the imported member")
    wb = Workbook()
    ws = wb.active
    ws.append(["ลำดับ", "รหัสนักศึกษา", "ชื่อ - สกุล", "สาขาวิชา", "ฝ่ายเดิม", "ชั้นปี", "สถานะในสโม"])
    ws.append([1, 406865010, "นาย นักศึกษา ทดสอบ", "เทคโนโลยีสารสนเทศ", "ฝ่ายแผนและนโยบาย", 2, "ปกติ"])
    buf = io.BytesIO()
    wb.save(buf)
    asec.post("/admin/roster/", data={"action": "upload", "year": 2569, "member_type": "COMM", "file": (io.BytesIO(buf.getvalue()), "comm.xlsx")},
              content_type="multipart/form-data")
    imp2 = repo().all("roster_imports")[0]
    check(imp2["rows"][0]["student_code"] == "406865010" and imp2["rows"][0]["unit"] == "ฝ่ายแผนและนโยบาย", "Excel parsed with numeric student code")
    check('value="POLICY" selected' in asec.get(f"/admin/roster/import/{imp2['id']}").get_data(as_text=True), "division guessed from unit name")
    asec.post(f"/admin/roster/import/{imp2['id']}", data={"action": "confirm", "unit_0": "POLICY", "status_0": "1"})
    check(repo().where("position_holders", user_id=stu_id, position_id="COMM_POLICY", status="ACTIVE"), "committee import from Excel")
    n_h = len(repo().where("position_holders", user_id=stu_id))
    asec.post("/admin/roster/", data={"action": "upload", "year": 2569, "member_type": "COMM", "file": (io.BytesIO(buf.getvalue()), "comm.xlsx")},
              content_type="multipart/form-data")
    asec.post(f"/admin/roster/import/{repo().all('roster_imports')[0]['id']}", data={"action": "confirm", "unit_0": "POLICY", "status_0": "1"})
    check(len(repo().where("position_holders", user_id=stu_id)) == n_h and len(repo().where("member_roster", student_code="406865010")) == 2,
          "re-importing the same file creates no duplicates")
    r = asec.get("/export/member_roster?fmt=tsv&year=2569")
    check(r.status_code == 200 and "406765555" in r.get_data(as_text=True), "roster export")
    asec.post("/admin/roster/", data={"action": "upload", "year": 2569, "member_type": "COMM", "file": (io.BytesIO(b"not excel"), "x.xlsx")},
              content_type="multipart/form-data")
    check(not repo().all("roster_imports"), "broken file rejected")
    mv = get_ok(pres, "/members/", "members summary as board").get_data(as_text=True)
    check("กองแผนและนโยบาย" in mv and "406765555" in mv and "รวมทั้งหมด" in mv, "summary lists roster members grouped by division")
    check("406765555" not in pres.get("/members/?division=POLICY").get_data(as_text=True)
          and "406765555" in pres.get("/members/?division=PR&type=SUBCOMM").get_data(as_text=True), "summary filters by division and type")
    check("นำเข้า/แก้ไขทะเบียน" not in mv and "นำเข้า/แก้ไขทะเบียน" in asec.get("/members/").get_data(as_text=True),
          "only roster managers see the import link")
    check(newc.get("/members/").status_code == 403 and app.test_client().get("/members/").status_code == 302,
          "subcommittee members and guests cannot view the summary")
    r = pres.get("/export/members_summary?fmt=tsv&year=2569")
    check(r.status_code == 200 and "406765555" in r.get_data(as_text=True) and newc.get("/export/members_summary?fmt=tsv").status_code == 403,
          "summary export follows the same permission")
    asec.post("/admin/roster/", data={"action": "delete", "year": 2569, "roster_id": ros["406865010"]["id"]})
    check(not repo().where("position_holders", user_id=stu_id, position_id="SUB_ACTIVITY", status="ACTIVE"), "removing from roster ends that position")
    asec.post("/admin/roster/", data={"action": "clear", "year": 2569, "member_type": "COMM"})
    asec.post("/admin/roster/", data={"action": "clear", "year": 2569, "member_type": "SUBCOMM"})
    check(not repo().all("member_roster") and not repo().where("position_holders", user_id=new_u["id"], status="ACTIVE"), "clear roster ends roster positions")

    print("== edit buttons for admin and ADMIN_SEC")
    # ชื่อกอง
    admin.post("/admin/positions", data={"action": "rename_division", "year": 2569, "code": "SECRETARY", "name": "กองเลขานุการ"})
    check(repo().get("divisions", "SECRETARY")["name"] == "กองเลขานุการ", "admin renames a division")
    check("กองเลขานุการ" in admin.get("/admin/roster/").get_data(as_text=True), "new division name shows on other pages")
    asec.post("/admin/holders", data={"action": "rename_division", "year": 2569, "code": "SECRETARY", "name": "กองเลขา"})
    check(repo().get("divisions", "SECRETARY")["name"] == "กองเลขา", "ADMIN_SEC renames a division from the holders page")
    check(stu.post("/admin/holders", data={"action": "rename_division", "code": "SECRETARY", "name": "x"}).status_code == 403
          and asec.post("/admin/positions", data={"action": "rename_division", "code": "SECRETARY", "name": "x"}).status_code == 403,
          "others cannot rename divisions")
    admin.post("/admin/positions", data={"action": "delete_division", "year": 2569, "code": "ADMIN"})
    check(repo().get("divisions", "ADMIN"), "division in use cannot be deleted")
    admin.post("/admin/positions", data={"action": "division", "year": 2569, "code": "TEMPDIV", "name": "กองชั่วคราว"})
    admin.post("/admin/positions", data={"action": "delete_division", "year": 2569, "code": "TEMPDIV"})
    check(not repo().get("divisions", "TEMPDIV"), "unused division deleted")
    # ปีการศึกษา
    admin.post("/admin/years", data={"action": "add", "year": 2571})
    admin.post("/admin/years", data={"action": "edit", "year": "2571", "start_date": "2028-06-01", "end_date": "2029-05-31"})
    check(repo().get("academic_years", "2571")["end_date"] == "2029-05-31", "edit academic year dates")
    admin.post("/admin/years", data={"action": "delete", "year": "2569"})
    check(repo().get("academic_years", "2569"), "current academic year cannot be deleted")
    admin.post("/admin/years", data={"action": "delete", "year": "2571"})
    check(not repo().get("academic_years", "2571"), "unused academic year deleted")
    # ผู้ถือตำแหน่ง
    hh = repo().where("position_holders", position_id="PR_VP", academic_year=2569, status="ACTIVE")[0]
    check("แก้ไขผู้ถือตำแหน่ง" in get_ok(asec, f"/admin/holders?year=2569&edit={hh['id']}").get_data(as_text=True), "holder edit form")
    asec.post("/admin/holders", data={"action": "edit", "year": 2569, "holder_id": hh["id"], "position_id": "PRES", "start_date": "2026-06-01"})
    check(repo().get("position_holders", hh["id"])["position_id"] == "PR_VP", "cannot move a holder into an occupied single-holder position")
    asec.post("/admin/holders", data={"action": "edit", "year": 2569, "holder_id": hh["id"], "position_id": "PR_SEC", "start_date": "2026-06-15"})
    hh2 = repo().get("position_holders", hh["id"])
    check(hh2["position_id"] == "PR_SEC" and hh2["start_date"] == "2026-06-15", "ADMIN_SEC edits a holder's position and start date")
    asec.post("/admin/holders", data={"action": "edit", "year": 2569, "holder_id": hh["id"], "position_id": "PR_VP", "start_date": "2026-06-15"})
    # ทะเบียนกรรมการ/อนุกรรมการ
    repo().set("member_roster", "2569_SUBCOMM_406865010", {"academic_year": 2569, "member_type": "SUBCOMM", "student_code": "406865010",
               "first_name": "นักศึกษา", "last_name": "ทดสอบ", "program": "", "unit": "ฝ่ายสื่อ", "year_level": 2, "status_text": "ปกติ",
               "division_id": "PR", "position_id": "SUB_PR", "user_id": None, "holder_id": None})
    from app.views.roster import attach_user
    attach_user(repo().get("users", stu_id))
    check("แก้ไข: 406865010" in get_ok(asec, "/admin/roster/?year=2569&edit=2569_SUBCOMM_406865010").get_data(as_text=True), "roster edit form")
    asec.post("/admin/roster/", data={"action": "edit", "year": 2569, "roster_id": "2569_SUBCOMM_406865010", "first_name": "นักศึกษา",
                                      "last_name": "แก้แล้ว", "division_id": "SECRETARY", "unit": "ฝ่ายเอกสาร", "program": "ไอที",
                                      "year_level": 3, "status_text": "ปกติ"})
    re_ = repo().get("member_roster", "2569_SUBCOMM_406865010")
    check(re_["last_name"] == "แก้แล้ว" and re_["position_id"] == "SUB_SECRETARY" and re_["year_level"] == 3, "roster row edited")
    check(repo().where("position_holders", user_id=stu_id, position_id="SUB_SECRETARY", status="ACTIVE")
          and not repo().where("position_holders", user_id=stu_id, position_id="SUB_PR", status="ACTIVE"), "moving division moves the position")
    asec.post("/admin/roster/", data={"action": "delete", "year": 2569, "roster_id": "2569_SUBCOMM_406865010"})
    # หมวด FAQ
    fc = repo().add("faq_categories", {"name": "หมวดเดิม"})
    asec.post("/manage/faq", data={"action": "category_rename", "category_id": fc, "name": "หมวดใหม่"})
    check(repo().get("faq_categories", fc)["name"] == "หมวดใหม่", "rename FAQ category")
    asec.post("/manage/faq", data={"action": "category_delete", "category_id": fc})
    check(not repo().get("faq_categories", fc), "delete empty FAQ category")

    print("== media division rename, grouped positions page, org chart image")
    from app.seed import apply_renames
    check(repo().get("divisions", "PR")["name"] == "กองสื่อ" and repo().get("positions", "PR_VP")["name"] == "อุปนายกฝ่ายยุทธศาสตร์สื่อ"
          and repo().get("positions", "SUB_PR")["name"] == "อนุกรรมการกองสื่อ", "media division and VP use the new default names")
    repo().update("divisions", "PR", {"name": "กองประชาสัมพันธ์"})
    repo().update("positions", "PR_VP", {"name": "ชื่อที่ผู้ดูแลตั้งเอง"})
    admin.post("/admin/positions", data={"action": "seed_defaults", "year": 2569})
    check(repo().get("divisions", "PR")["name"] == "กองสื่อ" and repo().get("positions", "PR_VP")["name"] == "ชื่อที่ผู้ดูแลตั้งเอง",
          "update button renames old default names only, keeps custom names")
    repo().update("positions", "PR_VP", {"name": "อุปนายกฝ่ายยุทธศาสตร์สื่อ"})
    pg = get_ok(admin, "/admin/positions").get_data(as_text=True)
    check(pg.index("</i>ส่วนกลาง (ไม่สังกัดกอง)</span>") < pg.index("</i>กองบริหารและสัมพันธ์</span>") < pg.index("</i>กองสื่อ</span>")
          and "อุปนายกฝ่ายยุทธศาสตร์สื่อ" in pg,
          "positions page groups by division in chart order")
    check("pos-active" in admin.get("/admin/positions?edit=PR_VP").get_data(as_text=True), "edited position is highlighted")
    check(app.test_client().get("/org/chart/2569").status_code == 404, "no chart image yet")
    psec.post("/org/manage", content_type="multipart/form-data",
              data={"action": "chart_upload", "year": 2569, "caption": "ผังบอร์ด 69", "chart": (io.BytesIO(jpg), "chart.jpg")})
    oc = repo().get("org_charts", "2569")
    check(oc and oc["caption"] == "ผังบอร์ด 69" and app.test_client().get("/org/chart/2569").data == jpg, "org chart image uploaded and public")
    opg = app.test_client().get("/org/").get_data(as_text=True)
    check("/org/chart/2569" in opg and "ผังบอร์ด 69" in opg and "ผังโครงสร้างสโมสรนักศึกษา" in opg, "chart image embedded on the public org page")
    check(stu.post("/org/manage", data={"action": "chart_delete", "year": 2569}).status_code == 403 and repo().get("org_charts", "2569"),
          "only org managers change the chart image")
    psec.post("/org/manage", data={"action": "chart_delete", "year": 2569})
    check(not repo().get("org_charts", "2569") and "/org/chart/2569" not in app.test_client().get("/org/").get_data(as_text=True), "chart image removed")

    print("== board chart drawn from data")
    from app.views.org import board_tree
    tr = board_tree(2569, [])
    check(tr["root"]["id"] == "PRES" and {n["id"] for n in tr["aides"]} == {"PRES_SEC", "TREASURER"}
          and [n["id"] for n in tr["columns"]] == ["ADMIN_VP", "ACT_VP", "PR_VP", "POLICY_VP"], "chart: president, two aides, four VP columns in board order")
    col = {n["id"]: n for n in tr["columns"]}
    check({c["id"] for c in col["ADMIN_VP"]["children"]} == {"ADMIN_SEC", "PERSONNEL_HEAD", "FUNDRAISING_HEAD", "EQUIP_HEAD", "WELFARE_HEAD"}
          and {c["id"] for c in col["ACT_VP"]["children"]} == {"ACT_SEC", "ACADEMIC_HEAD", "SPORT_HEAD", "VOLUNTEER_HEAD", "CULTURE_HEAD"}
          and not col["POLICY_VP"]["children"], "chart: units under each VP match the whiteboard")
    media = col["PR_VP"]["children"]
    check([c["id"] for c in media] == ["PR_SEC", "MEDIA_HEAD"]
          and {c["id"] for c in media[1]["children"]} == {"CONTENT_TEAM", "PHOTO_HEAD", "VIDEO_HEAD", "BANNER_HEAD"}, "chart: media teams nested under the media head")
    psec.post("/org/manage", data={"action": "save", "year": 2569, "first_name": "อัง", "last_name": "ทดสอบ", "position_id": "PRES"})
    opg = app.test_client().get("/org/").get_data(as_text=True)
    check("ผังโครงสร้างบอร์ดบริหาร" in opg and "oc-root" in opg and opg.index("oc-root") < opg.index("อัง ทดสอบ") < opg.index("oc-aides"),
          "public page draws the chart with the holder's name in the box")
    check("ผังโครงสร้างบอร์ดบริหาร" in app.test_client().get("/org/?year=2570").get_data(as_text=True)
          and "ผังโครงสร้างบอร์ดบริหาร" not in app.test_client().get("/org/?year=2580").get_data(as_text=True), "chart follows each year's own board positions")
    for x in repo().where("org_members", first_name="อัง"):
        repo().delete("org_members", x["id"])

    print("== committee/subcommittee application module (ported from Apps Script)")
    guest3 = app.test_client()
    check(guest3.get("/join/").status_code == 302, "join pages are in the management system (login required)")
    check("ยังไม่มีรอบรับสมัคร" in get_ok(stu, "/join/").get_data(as_text=True), "join page, empty")
    check(stu.get("/join/manage").status_code == 403 and guest3.get("/join/manage").status_code == 302, "join management is staff only")
    check(eqh.get("/join/manage/new").status_code == 403, "only rec.manage creates rounds")
    ph.post("/join/manage/new", data={"title": "รับสมัครคณะกรรมการ 2569", "kind": "COMM", "academic_year": 2569, "min_year": 2, "max_year": 4,
                                      "interview_info": "สัมภาษณ์ 20 มิ.ย.", "units": "ฝ่ายสื่อ" + chr(10) + "ฝ่ายเอกสาร" + chr(10) + "ฝ่ายลึกลับ"})
    ph.post("/join/manage/new", data={"title": "รับสมัครอนุกรรมการ 2569", "kind": "SUBCOMM", "academic_year": 2569})
    jc = repo().where("join_rounds", kind="COMM")[0]
    js_ = repo().where("join_rounds", kind="SUBCOMM")[0]
    check(jc["status"] == "WAITING" and (js_["min_year"], js_["max_year"]) == (1, 1) and len(js_["units"]) == 12,
          "rounds created; subcommittee defaults to year 1 and the original 12 units")
    check(stu.get(f"/join/{jc['id']}").status_code == 404, "waiting round hidden from members")
    for rr in (jc, js_):
        ph.post(f"/join/manage/{rr['id']}/status", data={"action": "OPEN"})
    pg = get_ok(stu, "/join/").get_data(as_text=True)
    check("รับสมัครคณะกรรมการ 2569" in pg and "ชั้นปีที่ 2-4" in pg and "ชั้นปีที่ 1" in pg, "public page lists open rounds with year rules")
    check("รับสมัครคณะกรรมการ 2569" in guest3.get("/").get_data(as_text=True), "home shows open join rounds")
    check(guest3.get(f"/join/{jc['id']}").status_code == 302, "guest must log in to open the application form")
    guest3 = client_for("406111011")  # สมาชิกที่เข้าสู่ระบบแล้ว (ไม่ใช่ทีมงาน) เป็นผู้กรอกใบสมัคร
    get_ok(guest3, f"/join/{jc['id']}", "application form (member)")
    base_app = {"prefix": "นาย", "first_name": "สมชาย", "last_name": "ใจดี", "student_code": "406765101", "program_code": "65",
                "line_id": "somchai", "unit": "ฝ่ายสื่อ", "experience": "เคยเป็นประธานรุ่น", "consent": "1"}

    def japply(rid, **over):
        return guest3.post(f"/join/{rid}", data=dict(base_app, **over))

    def jcount(rid):
        return len(repo().where("join_applications", round_id=rid))
    japply(jc["id"], first_name="สมชาย123")
    japply(jc["id"], student_code="12345")
    japply(jc["id"], student_code="406111011")           # ต่างคณะ
    japply(jc["id"], student_code="406965103")           # ปี 1 สมัครกรรมการไม่ได้
    japply(jc["id"], unit="ฝ่ายที่ไม่มี")
    japply(jc["id"], consent="")
    japply(jc["id"], website="http://spam")
    check(jcount(jc["id"]) == 0, "invalid name, code, faculty, year, unit, consent and bot submissions are refused")
    japply(js_["id"], student_code="406765101", unit="ฝ่ายบุคลากร")   # ปี 3 สมัครอนุกรรมการไม่ได้
    check(jcount(js_["id"]) == 0, "subcommittee round accepts year 1 only")
    r = japply(jc["id"])
    ja = repo().get("join_applications", f"{jc['id']}_406765101")
    check(r.status_code == 302 and ja and ja["app_code"] == "APP-2569-K0001" and ja["year_level"] == 3 and ja["program"] == "เทคโนโลยีสารสนเทศ"
          and ja["result"] == "PENDING", "year 3 student applies for committee; app code issued; stored in the database")
    dn = guest3.get(f"/join/{jc['id']}/done").get_data(as_text=True)
    check("APP-2569-K0001" in dn and "นายสมชาย ใจดี" in dn and "สัมภาษณ์ 20 มิ.ย." in dn, "success page shows the application summary")
    check(app.test_client().get(f"/join/{jc['id']}/done").status_code == 302, "success page is only for the submitting browser")
    japply(jc["id"], first_name="คนอื่น")
    check(jcount(jc["id"]) == 1, "same student code cannot apply twice")
    japply(jc["id"], student_code="406865102", first_name="สมหญิง", last_name="รักเรียน", prefix="นางสาว", unit="ฝ่ายเอกสาร")
    japply(jc["id"], student_code="406665104", first_name="สมศักดิ์", last_name="ขยัน", unit="ฝ่ายลึกลับ")
    japply(js_["id"], student_code="406965103", first_name="น้องใหม่", last_name="ปีหนึ่ง", unit="ฝ่ายจิตอาสา")
    check(jcount(jc["id"]) == 3 and jcount(js_["id"]) == 1 and repo().get("join_applications", f"{js_['id']}_406965103")["app_code"] == "APP-2569-S0001",
          "year 1 student applies for subcommittee")
    stu.post(f"/join/{jc['id']}", data=dict(base_app, student_code="406865010", first_name="นักศึกษา", last_name="ทดสอบ"))
    mine = repo().get("join_applications", f"{jc['id']}_406865010")
    check(mine and mine["user_id"] == stu_id and any("สมัครคณะกรรมการสำเร็จ" in n["title"] for n in repo().where("notifications", user_id=stu_id)),
          "logged-in applicant is linked and gets a confirmation")
    # ตรวจสถานะ
    st = guest3.post("/join/status", data={"student_code": "406765101", "app_code": "app-2569-k0001"}).get_data(as_text=True)
    check("นายสมชาย ใจดี" in st and "อยู่ระหว่างการพิจารณา" in st and "ผ่านการคัดเลือก" not in st, "status check by student code + app code; no result before publishing")
    check("นายสมชาย" not in guest3.post("/join/status", data={"student_code": "406765101", "app_code": "APP-2569-K0009"}).get_data(as_text=True),
          "wrong app code reveals nothing")
    # ทีมงานกรอกคะแนนและสรุปผล
    pg = get_ok(pres, f"/join/manage/{jc['id']}", "applicants as board (scorer)").get_data(as_text=True)
    check("เคยเป็นประธานรุ่น" in pg and 'name="score_' in pg and 'name="result_' not in pg, "board can enter scores but not decide results")
    pres.post(f"/join/manage/{jc['id']}/scores", data={f"score_{jc['id']}_406765101": "82.5", f"note_{jc['id']}_406765101": "ตอบดี",
                                                       f"score_{jc['id']}_406865102": "55", f"result_{jc['id']}_406765101": "PASS"})
    ja = repo().get("join_applications", f"{jc['id']}_406765101")
    check(ja["score"] == 82.5 and ja["score_note"] == "ตอบดี" and ja["result"] == "PENDING", "scores saved; scorer cannot set results")
    check(stu.post(f"/join/manage/{jc['id']}/scores", data={f"score_{jc['id']}_406765101": "1"}).status_code == 403, "students cannot score")
    pres.post(f"/join/manage/{jc['id']}/scores", data={f"score_{jc['id']}_406765101": "85"})
    check(repo().get("join_applications", f"{jc['id']}_406765101")["score"] == 85, "score can be edited")
    ph.post(f"/join/manage/{jc['id']}/status", data={"action": "publish"})
    check(not repo().get("join_rounds", jc["id"]).get("results_published"), "cannot publish while results are pending")
    ph.post(f"/join/manage/{jc['id']}/scores", data={"cutoff": "60"})
    res = {a["student_code"]: a["result"] for a in repo().where("join_applications", round_id=jc["id"])}
    check(res["406765101"] == "PASS" and res["406865102"] == "FAIL" and res["406665104"] == "PENDING", "cutoff decides scored applicants only")
    ph.post(f"/join/manage/{jc['id']}/scores", data={f"result_{jc['id']}_406665104": "PASS", f"result_{jc['id']}_406865010": "RESERVE"})
    pg = ph.get(f"/join/manage/{jc['id']}").get_data(as_text=True)
    check("สรุปผู้ผ่านการสัมภาษณ์แยกตามฝ่าย" in pg and "ส่งผู้ผ่านเข้าทะเบียน" in pg, "summary of passers by unit")
    r = ph.get(f"/export/join_applicants?fmt=tsv&round_id={jc['id']}")
    check(r.status_code == 200 and "APP-2569-K0001" in r.get_data(as_text=True) and stu.get(f"/export/join_applicants?fmt=tsv&round_id={jc['id']}").status_code == 403,
          "applicant export for staff only")
    ph.post(f"/join/manage/{jc['id']}/status", data={"action": "publish"})
    check(repo().get("join_rounds", jc["id"])["results_published"], "results published")
    st = guest3.post("/join/status", data={"student_code": "406765101", "app_code": "APP-2569-K0001"}).get_data(as_text=True)
    check("ผ่านการคัดเลือก" in st, "applicant sees the result after publishing")
    check(any("ประกาศผลคณะกรรมการ" in n["title"] for n in repo().where("notifications", user_id=stu_id)), "linked applicant notified of the result")
    # เลขาฝ่ายบริหารฯ แก้ไขข้อมูลผู้สมัคร
    aid0 = f"{jc['id']}_406765101"
    check(ph.post(f"/join/application/{aid0}/edit", data={"action": "save"}).status_code == 403
          and "bi-pencil" not in pres.get(f"/join/manage/{jc['id']}?sort=name").get_data(as_text=True).split("ผู้สมัครและคะแนนสัมภาษณ์")[1],
          "only ADMIN_SEC (rec.edit) edits applicant data")
    check("แก้ไขข้อมูลผู้สมัคร: APP-2569-K0001" in get_ok(asec, f"/join/manage/{jc['id']}?edit={aid0}").get_data(as_text=True), "applicant edit form")
    fix = {"action": "save", "prefix": "นาย", "first_name": "สมชัย", "last_name": "ใจดีมาก", "student_code": "406765105", "program_code": "59",
           "unit": "ฝ่ายสื่อ", "line_id": "x", "experience": "", "reason": "เจ้าตัวแจ้งว่ากรอกผิด"}
    asec.post(f"/join/application/{aid0}/edit", data=dict(fix, student_code="406865102"))
    check(repo().get("join_applications", aid0)["first_name"] == "สมชาย", "cannot change to a student code already used in the round")
    asec.post(f"/join/application/{aid0}/edit", data=dict(fix, student_code="406965103"))
    check(repo().get("join_applications", aid0), "edited student code must still satisfy the year rule")
    asec.post(f"/join/application/{aid0}/edit", data=fix)
    moved = repo().get("join_applications", f"{jc['id']}_406765105")
    check(not repo().get("join_applications", aid0) and moved and moved["first_name"] == "สมชัย" and moved["app_code"] == "APP-2569-K0001"
          and moved["score"] == 85 and moved["result"] == "PASS" and moved["program"].startswith("วิทยาการคอมพิวเตอร์"),
          "ADMIN_SEC fixes name and student code; app code, score and result are kept")
    lg = [x for x in repo().where("audit_logs", action="join.application_edit")][-1]
    check(lg["old"]["student_code"] == "406765101" and "กรอกผิด" in (lg.get("note") or ""), "edit is audited with the reason")
    sub_id = f"{js_['id']}_406965103"
    asec.post(f"/join/application/{sub_id}/edit", data=dict(fix, student_code="406965103", first_name="น้องใหม่", last_name="แก้แล้ว", unit="ฝ่ายจิตอาสา"))
    check(repo().get("join_applications", sub_id)["last_name"] == "แก้แล้ว", "ADMIN_SEC also edits subcommittee applicants")
    # ส่งผู้ผ่านเข้าทะเบียน
    ph.post(f"/join/manage/{jc['id']}/to-roster")
    ro = {x["student_code"]: x for x in repo().where("member_roster", academic_year=2569) if x.get("source") == "JOIN"}
    check(set(ro) == {"406765105"} and ro["406765105"]["position_id"] == "COMM_PR" and ro["406765105"]["member_type"] == "COMM",
          "passers go to the roster with the division of their unit; unknown units are reported")
    for x in ro.values():
        repo().delete("member_roster", x["id"])
    ph.post(f"/join/manage/{jc['id']}/status", data={"action": "delete"})
    check(repo().get("join_rounds", jc["id"]), "round with applicants cannot be deleted")
    side = asec.get("/app/").get_data(as_text=True)
    check("/join/manage" in side and "/join/status" in side and 'href="/recruit/"' not in side, "menus point to the new module")

    print("== dashboard overview")
    oid = repo().add("equipment_requests", {"tracking_code": "E-HOME-1", "requester_id": stu_id, "status": "ISSUED",
                     "borrow_at": "2026-01-01T09:00:00+07:00", "due_at": "2026-01-02T09:00:00+07:00", "created_at": "2099-01-01T09:00:00+07:00"})
    hm = stu.get("/app/").get_data(as_text=True)
    check("E-HOME-1" in hm and "เลยกำหนด" in hm and "งานที่คุณดูแล" not in hm, "overdue loan is in my items, no staff tools for students")
    check("สิ่งที่คุณอาจสนใจ" in hm and "สิ่งที่ต้องทำ" not in hm and "เรื่องที่ต้องทำ" not in hm, "to-do list and counter are replaced by suggestions")
    repo().delete("equipment_requests", oid)
    check("E-HOME-1" not in stu.get("/app/").get_data(as_text=True), "closed item leaves the overview")
    sug = repo().add("team_events", {"title": "งานแนะนำทดสอบ", "start_date": "2099-02-01", "status": "OPEN", "created_at": "2099-01-01T00:00:00+07:00"})
    off = repo().add("team_events", {"title": "งานที่ปิดแล้วทดสอบ", "start_date": "2099-02-01", "status": "CLOSED", "created_at": "2099-01-02T00:00:00+07:00"})
    hm = stu.get("/app/").get_data(as_text=True)
    check("งานแนะนำทดสอบ" in hm and f"/team/{sug}" in hm and "งานที่ปิดแล้วทดสอบ" not in hm, "open events are suggested, closed ones are not")
    sap = repo().add("team_applications", {"event_id": sug, "position_id": "x", "user_id": stu_id, "status": "PENDING", "submitted_at": "2099-01-01T00:00:00+07:00"})
    box = re.search(r'aria-labelledby="h-like".*?</section>', stu.get("/app/").get_data(as_text=True), re.S).group(0)
    check("งานแนะนำทดสอบ" not in box, "events already applied for are not suggested again")
    repo().delete("team_applications", sap)

    print("== own division name on a position")
    hrc = client_for("406765006")
    own = lambda **kw: hrc.post(f"/team/manage/{sug}/positions", data={"name": "สวัสดิการ", "quota": "9", "applicant_type": "ALL", "gender": "ANY", "scope": "all", **kw})
    own(division_id="OTHER", division_text="  กองสวัสดิการ  พิเศษ ")
    op = repo().where("team_positions", event_id=sug)
    check(len(op) == 1 and op[0]["division_text"] == "กองสวัสดิการ พิเศษ" and not op[0]["division_id"], "typed division name is saved")
    check(all("กองสวัสดิการ พิเศษ" in get_ok(x, u).get_data(as_text=True) for x, u in ((stu, f"/team/{sug}"), (hrc, f"/team/manage/{sug}/edit?step=2"), (hrc, f"/team/manage/{sug}/applicants"))), "typed division shows on every page")
    own(division_id="OTHER", division_text="")
    check(len(repo().where("team_positions", event_id=sug)) == 1, "empty typed division is rejected")
    dn = repo().get("divisions", "PR")["name"]
    own(position_id=op[0]["id"], division_id="OTHER", division_text=dn)
    op = repo().get("team_positions", op[0]["id"])
    check(op["division_id"] == "PR" and not op["division_text"], "typing an existing division uses that division")
    repo().delete("team_positions", op["id"])
    for x in (sug, off):
        repo().delete("team_events", x)

    print("== committee unit under the name")
    sc = repo().get("users", stu_id)["student_code"]
    keep = [h for h in repo().where("position_holders", user_id=stu_id, status="ACTIVE")]
    for h in keep:
        repo().update("position_holders", h["id"], {"status": "ENDED"})
    from app.rbac import current_year as _cy
    with app.test_request_context():
        yr = _cy()
    rr = repo().add("member_roster", {"academic_year": yr, "member_type": "COMM", "student_code": sc, "unit": "กีฬาและนันทนาการ", "position_id": "COMM_ACTIVITY", "division_id": "ACTIVITY"})
    hh = repo().add("position_holders", {"user_id": stu_id, "position_id": "COMM_ACTIVITY", "academic_year": yr, "status": "ACTIVE", "roster_id": rr})
    check("กรรมการกองกิจกรรม · ฝ่ายกีฬาและนันทนาการ" in stu.get("/app/").get_data(as_text=True), "committee member sees division and unit")
    repo().update("member_roster", rr, {"unit": "กองกิจกรรม"})
    check("<span>กรรมการกองกิจกรรม</span>" in stu.get("/app/").get_data(as_text=True), "unit equal to the division is not repeated")
    repo().delete("member_roster", rr)
    repo().delete("position_holders", hh)
    for h in keep:
        repo().update("position_holders", h["id"], {"status": "ACTIVE"})

    print("== club logo and favicon")
    g = app.test_client()
    check('rel="icon" href="/static/img/logo-256.png"' in g.get("/").get_data(as_text=True) and g.get("/favicon.ico").headers["Location"] == "/static/img/logo-256.png", "default logo is the favicon")
    asec_l = client_for("406765004")
    asec_l.post("/manage/banners", data={"action": "logo", "logo": (io.BytesIO(b"not an image"), "x.png")})
    check("logo-256.png" in g.get("/").get_data(as_text=True), "invalid logo file is rejected")
    asec_l.post("/manage/banners", data={"action": "logo", "logo": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"L" * 90), "logo.png")})
    lp1 = g.get("/").get_data(as_text=True)
    lu = re.search(r'rel="icon" href="([^"]+)"', lp1).group(1)
    check(lu.startswith("/logo?v=") and lp1.count(lu) == 3 and g.get(lu).data.endswith(b"L" * 90) and g.get("/favicon.ico").headers["Location"] == lu, "new logo is used in the header and as the favicon")
    check(lu in stu.get("/app/").get_data(as_text=True), "system pages use the new logo")
    check(stu.post("/manage/banners", data={"action": "logo_reset"}).status_code == 403, "students cannot change the logo")
    asec_l.post("/manage/banners", data={"action": "logo_reset"})
    check("logo-256.png" in g.get("/").get_data(as_text=True), "logo can go back to the default")

    for who in ("406765001", "406765002", "406765003", "406765004", "406765005", "406765006", "406765008", "406765009", "406865010", "406111011"):
        wc = client_for(who)
        main = re.search(r'<section class="dash-hello">.*?</main>', wc.get("/app/").get_data(as_text=True), re.S).group(0)
        bad = [x for x in sorted(set(re.findall(r'href="(/[^"#]*)"', main))) if "/notifications/" not in x
               and wc.get(x.replace("&amp;", "&"), follow_redirects=True).status_code != 200]
        check(not bad, f"every overview link opens for {who} {bad}")
    check(admin.get("/app/").status_code == 200, "admin overview opens")

    print("== admin menu access")
    asec_c = client_for("406765004")
    check("ผู้ถือตำแหน่งตามวาระ" in get_ok(asec_c, "/admin/holders", "holders as ADMIN_SEC").get_data(as_text=True), "ADMIN_SEC uses holders page")
    home_html = asec_c.get("/app/").get_data(as_text=True)
    check("/admin/holders" in home_html and "/admin/users" not in home_html and "/admin/settings" not in home_html,
          "ADMIN_SEC side menu shows only holders")
    pub_html = admin.get("/").get_data(as_text=True)
    check("/admin/users" not in pub_html and "/equipment/manage" not in pub_html and "/app/" in pub_html,
          "public top menu has no staff/admin items, only a link into the portal")
    for u in ["/admin/users", "/admin/positions", "/admin/years", "/admin/programs", "/admin/settings", "/admin/permissions",
              "/admin/audit", "/export/audit?fmt=tsv"]:
        check(asec_c.get(u).status_code == 403, f"ADMIN_SEC blocked from {u}")
    get_ok(asec_c, "/admin/delegations", "delegations still open to ADMIN_SEC")
    pres_c = client_for("406765001")
    check(pres_c.get("/admin/audit").status_code == 403 and "/admin/audit" not in pres_c.get("/").get_data(as_text=True),
          "PRES no longer sees audit log")
    check(admin.post("/admin/permissions", data={"perm": "audit.view", "roles": ["PRES"]}).status_code == 403, "audit.view is locked")
    for who in ("406765001", "406765003", "406865010"):
        c = client_for(who)
        check(c.get("/admin/holders").status_code == 403 and c.get("/admin/users").status_code == 403, f"{who} blocked from admin menu")
        check("ผู้ดูแลระบบ</h6>" not in c.get("/").get_data(as_text=True), f"{who} does not see admin menu")
    r = admin.post("/admin/permissions", data={"perm": "admin.manage", "roles": ["PRES"]})
    check(r.status_code == 403, "admin.manage is locked")

    print("== permission editor")
    from app.rbac import PERMISSIONS, can, members_by_role, permission_roles
    stored = lambda: (repo().get("system_settings", "permission_extra") or {}).get("faq.manage") or []
    post = lambda **kw: admin.post("/admin/permissions", data=dict({"perm": "faq.manage"}, **kw), follow_redirects=True).get_data(as_text=True)
    page = get_ok(admin, "/admin/permissions", "permissions page").get_data(as_text=True)
    check("permData" in page and 'data-perm-edit="faq.manage"' in page and 'data-perm-edit="audit.view"' not in page, "only unlocked permissions can be edited")
    html = post(roles=["PERSONNEL_HEAD", "DIV_SEC", "NOPE"], was="")
    check(stored() == ["PERSONNEL_HEAD"] and "เพิ่ม หัวหน้าฝ่ายบุคลากร" in html, "extra role saved without base or unknown roles")
    post(roles=["COMM"], was="")
    check(stored() == ["PERSONNEL_HEAD"], "stale edit is rejected")
    post(roles=["PERSONNEL_HEAD", "STUDENT"], was="PERSONNEL_HEAD")
    check(stored() == ["PERSONNEL_HEAD"], "granting to all students needs confirmation")
    post(roles=["PERSONNEL_HEAD", "STUDENT"], was="PERSONNEL_HEAD", confirm_wide="1")
    check("STUDENT" in stored(), "confirmed wide grant saved")
    users, members = members_by_role()
    bad = [(u["id"], p) for p, v in PERMISSIONS.items() if not v[2] for u in users
           if can(p, u) != any(u["id"] in members.get(r, ()) for r in permission_roles(p))]
    check(not bad, f"preview members match real access {bad[:3]}")
    html = post(was="PERSONNEL_HEAD,STUDENT")
    check(stored() == [] and "ถอน" in html, "extra roles removed")

    print("== login lockout")
    lc = app.test_client()
    for _ in range(5):
        lc.post("/login", data={"identifier": "406765007", "password": "wrong"})
    r = lc.post("/login", data={"identifier": "406765007", "password": PW})
    check(r.status_code == 200 and "ล็อก" in r.get_data(as_text=True), "account locked after 5 failures")

    print("== render pages per role")
    pages = {
        "406765006": ["/recruit/", "/recruit/new", f"/recruit/{rid}/edit"],
        "406865010": ["/recruit/", "/activities/", "/tickets/", "/equipment/requests?mine=1", f"/equipment/request/{rid_}",
                      f"/tickets/{t1['id']}", "/recruit/my"],
        "406765009": ["/activities/new", f"/activities/{act['id']}/edit", f"/activities/{act['id']}",
                      f"/activities/batch/{sb['id']}", "/documents/", "/team/manage"],
        "406765008": ["/manage/announcements/new", "/manage/announcements?status=DRAFT"],
        "406765002": ["/manage/faq", "/tickets/", "/tickets/?status=CLOSED", "/manage/faq?edit=" + repo().all("faqs")[0]["id"]],
        "406765003": ["/app/approvals", "/admin/delegations", f"/equipment/request/{sr['id']}", "/tickets/", f"/recruit/batch/{bid}"],
        "406111011": ["/equipment/", "/equipment/request/new", "/app/", "/profile"],
        "admin@demo.local": ["/admin/positions?edit=PRES", "/admin/programs?edit=64", "/reports/?year=2569"],
    }
    for who, urls in pages.items():
        c = client_for(who)
        for u in urls:
            get_ok(c, u, f"{u} as {who}")

print("== Firestore chunked file storage (in-memory fake)")
import app.db as dbmod  # noqa: E402
from app import storage  # noqa: E402


class FakeFirestore:
    def __init__(self):
        self.d = {}

    def set(self, col, i, data, merge=False):
        self.d.setdefault(col, {})[i] = dict(data)

    def get(self, col, i):
        v = self.d.get(col, {}).get(i)
        return dict(v, id=i) if v is not None else None

    def delete(self, col, i):
        self.d.get(col, {}).pop(i, None)


with app.app_context():
    real, fake = dbmod._repo, FakeFirestore()
    dbmod._repo = fake
    app.config["DB_BACKEND"] = "firestore"
    try:
        blob = os.urandom(2 * 1024 * 1024 + 123)
        p = storage.save_bytes("t", blob, "pdf", "application/pdf", encrypt=True)
        meta = fake.get("files", p[3:].split(".")[0])
        check(p.startswith("fs:") and meta["chunks"] >= 3, f"split into {meta['chunks']} chunks")
        check(all(len(c["data"]) <= 900 * 1024 for c in fake.d["file_chunks"].values()), "each chunk under 1 MiB doc limit")
        check(storage.load_bytes(p) == blob, "chunks reassemble + decrypt")
        storage.delete_file(p)
        check(not fake.d["file_chunks"] and not fake.d["files"], "delete removes all chunks")
    finally:
        dbmod._repo = real
        app.config["DB_BACKEND"] = "local"

    print("== calendar + volunteer club")
    from datetime import date as _d
    from app.views.calendar import holidays as _hol
    h27 = dict((d, n) for d, n in _hol(2027))
    check(h27.get(_d(2027, 12, 6)) == "ชดเชยวันพ่อแห่งชาติ" and h27.get(_d(2027, 5, 3)) == "ชดเชยวันแรงงานแห่งชาติ"
          and _d(2027, 10, 25) in h27, "holidays on weekends get substitution days")
    check([d for d, n in _hol(2024) if n == "ชดเชยวันสงกรานต์"] == [_d(2024, 4, 16)], "songkran gets one substitution day")
    gcal = app.test_client()
    check("วันมาฆบูชา" in get_ok(gcal, "/calendar/?y=2027&m=2").get_data(as_text=True), "guest sees holidays")
    get_ok(gcal, "/calendar/?y=abc&m=99&view=list")
    acal = app.test_client()
    acal.post("/login", data={"identifier": "admin@demo.local", "password": PW})
    check(gcal.post("/calendar/entry", data={"title": "x", "start_date": "2027-02-10"}).status_code in (302, 403)
          and not repo().all("calendar_entries"), "guest cannot add calendar entry")
    acal.post("/calendar/entry", data={"title": "ค่ายทดสอบปฏิทิน", "kind": "EVENT", "start_date": "2027-02-10", "end_date": "2027-02-17"})
    ce = repo().all("calendar_entries")[0]
    pg = gcal.get("/calendar/?y=2027&m=2&view=list").get_data(as_text=True)
    check("ค่ายทดสอบปฏิทิน" in pg and "วันที่ 2/8" in pg, "entry shows on every day with day counter")
    acal.post("/calendar/entry", data={"id": ce["id"], "title": "ผิด", "start_date": "2027-02-10", "end_date": "2027-02-01"})
    check(repo().get("calendar_entries", ce["id"])["title"] == "ค่ายทดสอบปฏิทิน", "end before start rejected")
    get_ok(acal, f"/calendar/?edit={ce['id']}")
    acal.post("/calendar/entry", data={"id": ce["id"], "action": "delete"})
    check(not repo().all("calendar_entries"), "entry deleted")
    repo().set("team_events", "vev", {"title": "งานจิตอาสา", "status": "OPEN", "start_date": "2027-02-03", "created_at": "2027"})
    repo().set("team_positions", "vpos", {"event_id": "vev", "name": "สวัสดิการ", "quota": 5, "gender": "ANY", "applicant_type": "ALL", "created_at": "2027"})
    check("งานจิตอาสา" in gcal.get("/calendar/?y=2027&m=2").get_data(as_text=True), "team event shows in calendar")
    from app.views.team import member_info as _mi
    vu = next(u for u in repo().all("users") if u.get("status") == "ACTIVE" and u.get("student_code") and _mi(u)["type"]
              and not u.get("must_change_password"))
    vc = app.test_client()
    with vc.session_transaction() as ss, client_for("406765001").session_transaction() as src:
        ss.update({k: (vu["id"] if v == repo().where("users", student_code="406765001")[0]["id"] else v) for k, v in src.items()})
    n = lambda: len(repo().where("team_applications", event_id="vev"))
    vc.post("/team/position/vpos/apply", data={})
    check(n() == 0, "volunteer question must be answered")
    vc.post("/team/position/vpos/apply", data={"volunteer": "yes"})
    check(n() == 0, "club member must accept no hours")
    check("applyDialog" in vc.get("/team/vev").get_data(as_text=True), "apply dialog on page")
    vc.post("/team/position/vpos/apply", data={"volunteer": "yes", "accept_no_hours": "1"})
    check(n() == 1 and repo().where("team_applications", event_id="vev")[0]["no_hours"] is True, "club member applies without hours")
    va = repo().where("team_applications", event_id="vev")[0]["id"]
    pg = acal.get("/team/manage/vev/applicants").get_data(as_text=True)
    check(">ชมรมจิตอาสา<" in pg and "ไม่ได้ชั่วโมง" not in pg + vc.get("/team/my").get_data(as_text=True), "tag says volunteer club")
    repo().set("activity_staff", f"team_{va}", {"activity_id": "x", "user_id": vu["id"], "no_hours": True})
    check(client_for("406111011").post(f"/team/application/{va}/status", data={"action": "untag"}).status_code == 403, "only managers remove the tag")
    acal.post(f"/team/application/{va}/status", data={"action": "untag"})
    va_ = repo().get("team_applications", va)
    check(not va_["no_hours"] and va_["status"] == "PENDING" and not repo().get("activity_staff", f"team_{va}")["no_hours"], "manager removes the tag; hours count again")
    repo().delete("activity_staff", f"team_{va}")
    nsec = client_for("406765004")
    nsec.post("/manage/announcements/new", data={"title": "ประกาศจากเลขาบริหาร", "body": "x", "category_id": "NEWS", "target_group": "NONE"})
    na = repo().where("announcements", title="ประกาศจากเลขาบริหาร")[0]["id"]
    nsec.post(f"/manage/announcements/{na}/status", data={"action": "publish"})
    check(repo().get("announcements", na)["status"] == "PUBLISHED" and "จัดการประกาศ" in nsec.get("/app/").get_data(as_text=True), "admin secretary publishes an announcement")
    repo().delete("announcements", na)
    from app.views.activities import recompute_hours as _rh
    repo().set("activity_sessions", "vs", {"activity_id": "vact", "start_at": "2027-02-03T09:00", "end_at": "2027-02-03T12:00"})
    repo().set("attendance", "vs_vu", {"session_id": "vs", "activity_id": "vact", "user_id": "vu"})
    _rh("vu", "vact")
    check(repo().get("activity_hours", "vact_vu")["hours"] == 3, "normal staff gets hours")
    repo().set("activity_staff", "vst", {"activity_id": "vact", "user_id": "vu", "no_hours": True})
    _rh("vu", "vact")
    check(repo().get("activity_hours", "vact_vu")["hours"] == 0, "club member gets no hours")

    print("== after signing in")
    ac = app.test_client()
    go = lambda q="": ac.post("/login" + q, data={"identifier": "406765006", "password": PW}).headers.get("Location")
    check(go() == "/", "sign-in without a target opens the club website")
    check(go("?next=/team/manage") == "/team/manage" and go("?next=//evil.example") == "/" and go("?next=/%5Cevil.example") == "/",
          "sign-in returns to the page that asked for it, never to another site")
    check("/login?next=/app/" in app.test_client().get("/").get_data(as_text=True).replace("%2F", "/"), "system link in the footer still leads into the system")

    print("== english website")
    import glob
    import html as _html
    import re as _re
    from app import i18n
    from app.views import calendar as _cal, join as _join, public as _pub
    from app.seed import ANN_CATEGORIES, FAQ_CATEGORIES, chart_positions, DIVISIONS, PROGRAMS
    here = os.path.join(os.path.dirname(__file__), "..", "app")
    used = set()
    for p in glob.glob(os.path.join(here, "templates", "**", "*.html"), recursive=True):
        used |= set(_re.findall(r"\b_\('([^']+)'", open(p, encoding="utf-8").read()))
    used |= {n for *_x, n in _cal.FIXED} | {n for v in _cal.LUNAR.values() for _d, n in v if not n.startswith("ชดเชย")} | set(_cal.WEEKDAYS)
    used |= {k["label"] for k in _join.KINDS.values()} | {t for t, _i in _pub.COMING_SOON.values()} | {_pub.HERO_DEFAULT[k] for k in ("title", "lead", "sub")}
    used |= {n for _c, n in ANN_CATEGORIES + FAQ_CATEGORIES + DIVISIONS} | {n for _c, n, _f in PROGRAMS} | {p["name"] for _c, p in chart_positions(2569)}
    missing = sorted(t for t in used if t not in i18n.EN)
    check(not missing, f"every website text has an English version {missing[:5]}")
    js = open(os.path.join(here, "static", "js", "app.js"), encoding="utf-8").read()
    missing = sorted(t for t in _re.findall(r"\bT\('([^']+)'", js) if t not in i18n.EN_JS)
    check(not missing, f"every website script text has an English version {missing[:5]}")
    braces = lambda s: sorted(_re.findall(r"\{\w+\}", s))
    check(all(braces(k) == braces(v) for k, v in {**i18n.EN, **i18n.EN_JS}.items()), "placeholders match in every translation")

    en = app.test_client()
    en.set_cookie("sta-lang", "en")
    guest = app.test_client()
    repo().set("announcements", "en1", {"title": "ข่าวสองภาษา", "title_en": "Bilingual news", "body": "เนื้อหา", "body_en": "English body", "slug": "en1",
                                        "status": "PUBLISHED", "publish_at": "2027-01-05T09:00:00+07:00", "category_id": "NEWS", "created_at": "2027"})
    repo().set("faqs", "enf", {"question": "ถามอะไรดี", "question_en": "What to ask?", "answer": "ตอบ", "answer_en": "An answer", "status": "PUBLISHED",
                               "category_id": "GENERAL", "order": 0})
    en_pages = ["/", "/news", "/news/en1", "/faq", "/soon/shop", "/calendar/?y=2027&m=2", "/calendar/?view=list", "/org/", "/login", "/register",
                "/password/forgot", "/password/reset/x", "/tickets/anon", "/nowhere"]
    # เนื้อหาจากฐานข้อมูลที่ไม่มีช่องภาษาอังกฤษยังเป็นไทยได้ (ชื่อคน ชื่อกิจกรรม)
    data = set()
    for col in ("team_events", "announcements", "faqs", "org_members", "recruitment_rounds", "join_rounds", "calendar_entries", "activities",
                "activity_positions", "home_banners", "faq_categories", "positions", "divisions", "org_charts"):
        for row in repo().all(col):
            data |= {str(v).strip() for v in row.values() if isinstance(v, str)}
            data.add(f"{row.get('first_name', '')} {row.get('last_name', '')}".strip())
    data = sorted((d for d in data if _re.search("[ก-๙]", d)), key=len, reverse=True)
    for u in en_pages:
        pg = en.get(u).get_data(as_text=True)
        left = _re.sub(r"(?s)<script.*?</script>", "", pg)
        left = _html.unescape(left).replace('aria-label="ภาษาไทย"', "")
        for d in data:
            left = left.replace(d, "").replace(d[:120], "").replace(d[:140], "")
        left = [x.strip() for x in _re.findall(r"[^<>\n\"]*[ก-๙]{2,}[^<>\n\"]*", left)]
        check('<html lang="en">' in pg and not left, f"no Thai interface text left on {u} {left[:4]}")
    pg = en.get("/news/en1").get_data(as_text=True)
    check("Bilingual news" in pg and "English body" in pg and "5 Jan 2027, 09:00" in pg, "news uses the English fields and date")
    check("ข่าวสองภาษา" in guest.get("/news/en1").get_data(as_text=True) and "5 ม.ค. 2570" in guest.get("/news/en1").get_data(as_text=True), "Thai page unchanged")
    check("Bilingual" in en.get("/news?q=bilingual").get_data(as_text=True) and "What to ask?" in en.get("/faq?q=what").get_data(as_text=True), "search finds English text")
    check("The student ID/email or password is incorrect" in en.post("/login", data={"identifier": "1", "password": "x"}).get_data(as_text=True), "messages are translated")
    en.post("/login", data={"identifier": "406765006", "password": PW})
    hp, dash, cp = (en.get(u).get_data(as_text=True) for u in ("/", "/app/", "/calendar/"))
    check('<html lang="en">' in hp and "My profile" in hp, "website stays English after signing in")
    check('<html lang="th">' in dash and 'data-lang="en"' not in dash and "ภาพรวมของฉัน" in dash and '<html lang="th">' in cp, "pages in the system stay fully Thai without a language switch")
    pc = en.get("/api/parse-code?code=406765099").get_json()
    check(pc["program"] == "Information Technology" and pc["admit_year"] == 2024, "student ID details are in English")
    hr = client_for("406765006")
    hr.post("/team/manage/new", data={"title": "งานสองภาษา", "title_en": "Bilingual event", "start_date": "2027-02-06"})
    be = repo().where("team_events", title="งานสองภาษา")[0]["id"]
    repo().update("team_events", be, {"status": "OPEN"})
    check("Bilingual event" in en.get("/").get_data(as_text=True) or "Bilingual event" in app.test_client().get("/", headers={"Cookie": "sta-lang=en"}).get_data(as_text=True), "event English name shows on the website")
    adm = app.test_client()
    adm.post("/login", data={"identifier": "admin@demo.local", "password": PW})
    adm.post("/manage/banners", data={"action": "hero", "hero_title": "หัวเรื่อง", "hero_lead": "รอง", "hero_sub": "เล็ก", "hero_title_en": "Our headline"})
    check("Our headline" in en.get("/").get_data(as_text=True) and "หัวเรื่อง" in guest.get("/").get_data(as_text=True), "home headline has its own English text")
    get_ok(adm, "/manage/banners")
    pr = client_for("406765008")
    pr.post("/manage/announcements/en1/edit", data={"title": "ข่าวสองภาษา", "title_en": "Edited news", "body": "x", "body_en": "y", "category_id": "NEWS"})
    check("Edited news" in get_ok(pr, "/manage/announcements/en1/edit").get_data(as_text=True) and "Edited news" in en.get("/news").get_data(as_text=True), "English news saved from the form")
    fq = client_for("406765002")
    check("What to ask?" in get_ok(fq, "/manage/faq?edit=enf").get_data(as_text=True), "FAQ form shows the English fields")

    print("== notification panel")
    from datetime import timedelta as _td
    from app.utils import now as _now, to_iso as _iso
    nu = repo().where("users", student_code="406765006")[0]["id"]
    for n in repo().where("notifications", user_id=nu):
        repo().delete("notifications", n["id"])
    for nid, days, read in (("np1", 1, False), ("np2", 6, True), ("np3", 8, False)):
        repo().set("notifications", nid, {"user_id": nu, "title": f"เรื่องที่ {nid}", "body": "", "link": "/team/", "is_read": read, "created_at": _iso(_now() - _td(days=days))})
    nc = client_for("406765006")
    np = get_ok(nc, "/app/notifications/panel").get_data(as_text=True)
    check("np1" in np and "np2" in np and "np3" not in np and 'data-unread-now="2"' in np and "เก่ากว่า 7 วันอีก 1 รายการ" in np, "panel lists the last 7 days and counts older unread ones")
    allp = get_ok(nc, "/app/notifications").get_data(as_text=True)
    check("np3" in allp and "แจ้งเตือนทั้งหมด" in allp, "the full page still has older notifications")
    wb = nc.get("/").get_data(as_text=True)
    check("ระบบสโมสร" in wb and 'popovertarget="notePanel"' in wb and "panel?site=1" in wb and 'id="notePanel"' not in app.test_client().get("/").get_data(as_text=True), "website has the bell for members only")
    nc.set_cookie("sta-lang", "en")
    check("1 unread from more than 7 days ago" in nc.get("/app/notifications/panel?site=1").get_data(as_text=True) and "เก่ากว่า" in nc.get("/app/notifications/panel").get_data(as_text=True) and "Club System" in nc.get("/").get_data(as_text=True), "panel follows the language of the page")
    nc.post("/app/notifications")
    check('data-unread-now="0"' in nc.get("/app/notifications/panel").get_data(as_text=True), "mark all as read clears the count")
    check(app.test_client().get("/app/notifications/panel").status_code in (302, 401), "panel needs sign-in")

print()
print("FAILED:" if FAILS else "ALL PASSED", len(FAILS))
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
