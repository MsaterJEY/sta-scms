"""ข้อมูลของหน้า "ภาพรวมของฉัน": กิจกรรมที่น่าสนใจ และเรื่องของฉันที่กำลังดำเนินอยู่

ทุกฟังก์ชันคืนรายการพร้อมแสดง (ไอคอน ข้อความ ลิงก์) หน้าเว็บจึงไม่ต้องรู้สถานะของแต่ละโมดูล
"""
from flask import current_app, url_for

from .db import repo
from .utils import THAI_MONTHS, now, thai_date

SUGGEST_LIMIT = 3
MINE_LIMIT = 6
WEEKDAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]

# สถานะการยืมในมุมของผู้ยืม
LOAN_STATUS = {"PENDING": ("รอพิจารณา", "warning"), "APPROVED": ("รอรับของ", "info"), "ISSUED": ("กำลังยืม", "primary"),
               "PARTIAL_RETURNED": ("คืนแล้วบางส่วน", "info"), "RETURNED": ("คืนครบแล้ว", "success")}


def today_text():
    d = now()
    return f"วัน{WEEKDAYS[d.weekday()]}ที่ {d.day} {THAI_MONTHS[d.month]} {d.year + 543}"


def role_labels(user, holdings):
    """ตำแหน่งที่แสดงใต้ชื่อ กรรมการและอนุกรรมการแสดงทั้งกองและฝ่าย (ฝ่ายอ่านจากทะเบียนกรรมการ/อนุกรรมการ)"""
    rows = repo().where("member_roster", student_code=user["student_code"]) if user.get("student_code") else []
    out = []
    for h in holdings:
        pos = h["position"]
        name = pos.get("name") or "-"
        if pos.get("level") in ("COMMITTEE", "SUBCOMMITTEE"):
            entry = next((r for r in rows if r["id"] == h.get("roster_id")), None) or next(
                (r for r in rows if r.get("position_id") == pos["id"] and r.get("academic_year") == h.get("academic_year")), {})
            unit = (entry.get("unit") or "").strip()
            if unit and unit not in name:
                name += " · " + (unit if unit.startswith(("ฝ่าย", "กอง", "ทีม")) else "ฝ่าย" + unit)
        out.append(name)
    return out


def suggested(team_apps):
    """กิจกรรมที่กำลังเปิดรับสมัครและผู้ใช้ยังไม่ได้สมัคร งานที่ปักหมุดขึ้นก่อน"""
    from .views.team import is_open_to, open_events
    applied = {a.get("event_id") for a in team_apps if is_open_to(a)}
    return [e for e in open_events() if e["id"] not in applied][:SUGGEST_LIMIT]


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


def overview(user, holdings):
    uid = user["id"]
    loans = [r for r in repo().where("equipment_requests", requester_id=uid) if r.get("status") not in ("CLOSED", "REJECTED", "CANCELLED")]
    tickets = repo().where("tickets", submitter_id=uid)
    team_apps = repo().fresh_where("team_applications", user_id=uid)  # ผลประกาศต้องขึ้นทันที ไม่รอ 5 นาที
    events = {eid: repo().get("team_events", eid) for eid in {a.get("event_id") for a in team_apps} if eid}
    mine = _mine(user, loans, tickets, team_apps, events)
    return {"today": today_text(), "roles": role_labels(user, holdings), "suggested": suggested(team_apps),
            "mine": mine[:MINE_LIMIT], "mine_more": max(0, len(mine) - MINE_LIMIT)}
