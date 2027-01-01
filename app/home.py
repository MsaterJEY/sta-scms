"""ข้อมูลของหน้า "ภาพรวมของฉัน": สิ่งที่ต้องทำ และเรื่องของฉันที่กำลังดำเนินอยู่

ทุกฟังก์ชันคืนรายการพร้อมแสดง (ไอคอน ข้อความ ลิงก์) หน้าเว็บจึงไม่ต้องรู้สถานะของแต่ละโมดูล
"""
from datetime import timedelta

from flask import current_app, url_for

from .db import repo
from .rbac import can
from .utils import THAI_MONTHS, now, parse_dt, thai_date

DUE_SOON_DAYS = 3
MINE_LIMIT = 6
WEEKDAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]

# สถานะการยืมในมุมของผู้ยืม
LOAN_STATUS = {"PENDING": ("รอพิจารณา", "warning"), "APPROVED": ("รอรับของ", "info"), "ISSUED": ("กำลังยืม", "primary"),
               "PARTIAL_RETURNED": ("คืนแล้วบางส่วน", "info"), "RETURNED": ("คืนครบแล้ว", "success")}


def today_text():
    d = now()
    return f"วัน{WEEKDAYS[d.weekday()]}ที่ {d.day} {THAI_MONTHS[d.month]} {d.year + 543}"


def _todo(tone, icon, title, note, url, action, count=None):
    return {"tone": tone, "icon": icon, "title": title, "note": note, "url": url, "action": action, "count": count}


def _staff_todo(user, approvals):
    """งานของทีมงานที่ค้างอยู่ แสดงเฉพาะเรื่องที่มีสิทธิ์และมีจำนวนจริง"""
    from .views.tickets import access
    out = []
    if approvals:
        out.append(_todo("gold", "check2-square", "รายการรออนุมัติ", "รอคุณพิจารณา", url_for("dashboard.approvals"), "ไปอนุมัติ", approvals))
    if can("eqp.manage"):
        n = len(repo().where("equipment_requests", status="PENDING"))
        if n:
            out.append(_todo("gold", "box-seam", "คำขอยืมอุปกรณ์", "รอพิจารณา", url_for("equipment.requests_list", status="PENDING"), "พิจารณา", n))
    if can("tkt.handle") or can("tkt.escalated"):
        n = sum(1 for t in repo().where("tickets", status="SUBMITTED")
                if t.get("submitter_id") != user["id"] and access(t, user) == "handle")
        if n:
            out.append(_todo("coral", "chat-left-text", "คำร้องใหม่", "รอรับเรื่อง", url_for("tickets.index", status="SUBMITTED"), "รับเรื่อง", n))
    if can("team.manage") or can("team.announce"):
        live = {e["id"]: e for e in repo().all("team_events")}
        apps = [a for a in repo().all("team_applications") if a.get("event_id") in live]
        if can("team.manage"):
            n = sum(1 for a in apps if a.get("status") == "PENDING")
            if n:
                out.append(_todo("blue", "people", "ใบสมัครทีมงาน", "รอพิจารณา", url_for("team.manage"), "พิจารณา", n))
        if can("team.announce"):
            waiting = {a["event_id"] for a in apps if a.get("status") == "PENDING"}
            ready = {a["event_id"] for a in apps if a.get("status") == "APPROVED" and not a.get("announced_round")
                     and live[a["event_id"]].get("status") == "CLOSED"} - waiting
            if ready:
                one = next(iter(ready)) if len(ready) == 1 else None
                out.append(_todo("blue", "megaphone", "รายชื่อทีมงานพร้อมประกาศ", live[one].get("title") if one else "กิจกรรมที่พิจารณาครบแล้ว",
                                 url_for("team.announce", eid=one) if one else url_for("team.announce_list"), "ไปประกาศ", len(ready)))
    return out


def _my_todo(loans, tickets, team_apps, events):
    """เรื่องส่วนตัวที่ต้องลงมือทำเอง เรียงจากด่วนที่สุด"""
    from .views.equipment import is_overdue
    from .views.team import can_decline, deadline_of
    out, soon = [], now() + timedelta(days=DUE_SOON_DAYS)
    for r in loans:
        url, due = url_for("equipment.request_detail", rid=r["id"]), parse_dt(r.get("due_at"))
        if is_overdue(r):
            out.append(_todo("red", "exclamation-triangle", "เลยกำหนดคืนอุปกรณ์", f"{r.get('tracking_code')} · ครบกำหนด {thai_date(r['due_at'])}", url, "ดูวิธีคืน"))
        elif r.get("status") in ("ISSUED", "PARTIAL_RETURNED") and due and due <= soon:
            out.append(_todo("gold", "alarm", "ใกล้ถึงกำหนดคืนอุปกรณ์", f"{r.get('tracking_code')} · คืนภายใน {thai_date(r['due_at'])}", url, "ดูรายการ"))
        elif r.get("status") == "APPROVED":
            out.append(_todo("green", "bag-check", "อุปกรณ์อนุมัติแล้ว ไปรับได้", f"{r.get('tracking_code')} · เริ่มยืม {thai_date(r.get('borrow_at'))}", url, "ดูรายการ"))
    for t in tickets:
        if t.get("status") == "WAITING_INFO":
            out.append(_todo("coral", "chat-left-text", "คำร้องรอข้อมูลเพิ่มจากคุณ", t.get("tracking_code"), url_for("tickets.detail", tid=t["id"]), "ตอบกลับ"))
    for a in team_apps:
        ev = events.get(a.get("event_id"))
        if ev and can_decline(ev, a):
            out.append(_todo("green", "trophy", f"คุณได้เป็นทีมงาน {ev.get('title')}", f"ไม่สะดวก สละสิทธิ์ได้ถึง {thai_date(deadline_of(ev, a))}", url_for("team.my"), "ดูรายละเอียด"))
    rank = {"red": 0, "gold": 1, "coral": 1, "green": 2}
    return sorted(out, key=lambda x: rank.get(x["tone"], 3))


def _mine(user, loans, tickets, team_apps, events):
    """เรื่องของฉันทุกโมดูลในรายการเดียว ใหม่สุดก่อน"""
    from .views.equipment import is_overdue
    from .views.join import KINDS, RESULTS
    from .views.team import shown_status
    from . import STATUS_LABELS
    rows = []

    def add(kind, icon, tone, title, note, badge, url, at):
        rows.append({"kind": kind, "icon": icon, "tone": tone, "title": title, "note": note, "badge": badge, "url": url, "at": at or ""})

    for r in loans:
        badge = ("เลยกำหนด", "danger") if is_overdue(r) else LOAN_STATUS.get(r.get("status"), (r.get("status"), "secondary"))
        add("ยืมอุปกรณ์", "box-seam", "green", r.get("tracking_code"), f"กำหนดคืน {thai_date(r.get('due_at'))}", badge,
            url_for("equipment.request_detail", rid=r["id"]), r.get("created_at"))
    for t in tickets:
        if t.get("status") != "CLOSED":
            add("คำร้อง", "chat-left-text", "coral", t.get("title") or t.get("tracking_code"), t.get("tracking_code"),
                ("รอรับเรื่อง", "warning") if t.get("status") == "SUBMITTED" else STATUS_LABELS.get(t.get("status"), (t.get("status"), "secondary")),
                url_for("tickets.detail", tid=t["id"]), t.get("created_at"))
    for a in team_apps:
        ev = events.get(a.get("event_id"))
        if ev:
            add("ทีมงาน", "people", "blue", ev.get("title"), f"สมัครเมื่อ {thai_date(a.get('submitted_at'), with_time=False)}", shown_status(a),
                url_for("team.my"), a.get("submitted_at"))
    rounds = {}
    for a in (repo().where("join_applications", student_code=user["student_code"]) if user.get("student_code") else []):
        rid = a.get("round_id")
        rounds.setdefault(rid, repo().get("join_rounds", rid) or {})
        badge = RESULTS.get(a.get("result"), RESULTS["PENDING"]) if rounds[rid].get("results_published") else ("กำลังพิจารณา", "warning")
        add(KINDS.get(a.get("kind"), {}).get("label") or "สมัครกรรมการ", "person-badge", "purple", rounds[rid].get("title") or a.get("app_code"),
            a.get("app_code"), badge, url_for("join.status"), a.get("submitted_at"))
    for a in repo().where("member_applications", user_id=user["id"]):
        add("สมัครกรรมการ", "person-badge", "purple", "ใบสมัครกรรมการ/อนุกรรมการ", "", ("ดูสถานะ", "secondary"), url_for("join.status"), a.get("created_at"))
    if current_app.config.get("ACTIVITIES_ENABLED"):
        n = len(repo().where("activity_applications", user_id=user["id"]))
        if n:
            add("กิจกรรม", "calendar-event", "blue", "ใบสมัครทีมงาน (โมดูลกิจกรรม)", f"{n} ใบ", ("ดูสถานะ", "secondary"), url_for("activities.my"), "")
    return sorted(rows, key=lambda x: x["at"], reverse=True)


def overview(user, approvals=0):
    uid = user["id"]
    loans = [r for r in repo().where("equipment_requests", requester_id=uid) if r.get("status") not in ("CLOSED", "REJECTED", "CANCELLED")]
    tickets = repo().where("tickets", submitter_id=uid)
    team_apps = repo().where("team_applications", user_id=uid)
    events = {eid: repo().get("team_events", eid) for eid in {a.get("event_id") for a in team_apps} if eid}
    mine = _mine(user, loans, tickets, team_apps, events)
    return {"today": today_text(), "todo": _my_todo(loans, tickets, team_apps, events) + _staff_todo(user, approvals),
            "mine": mine[:MINE_LIMIT], "mine_more": max(0, len(mine) - MINE_LIMIT)}
