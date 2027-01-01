"""ปฏิทินกลางของสโมสร: วันหยุดไทย + กิจกรรมรับสมัครทีมงาน + รายการที่ผู้ดูแลเพิ่มเอง

แสดงได้ 2 แบบ: ตารางเดือน (ค่าเริ่มต้น) และรายการที่กำลังจะมาถึง (view=list)
"""
import calendar as pycal
from datetime import date, timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from .. import i18n
from ..db import repo
from ..rbac import can, current_user
from ..services import audit
from ..utils import THAI_MONTHS, now, now_iso, parse_dt
from .team import is_manager, open_due

bp = Blueprint("calendar", __name__, url_prefix="/calendar")

MONTHS = ["", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน",
          "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
WEEKDAYS = ["อา.", "จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส."]  # สัปดาห์เริ่มวันอาทิตย์
KINDS = {"EVENT": "กิจกรรม", "HOLIDAY": "วันหยุด"}
LIST_DAYS = 92  # แบบรายการแสดงล่วงหน้าประมาณ 3 เดือน
MAX_SPAN = 366
MIN_YEAR, MAX_YEAR = 2020, 2100

# วันหยุดที่วันที่ตายตัวทุกปี: (เดือน, วัน, ชื่อ)
FIXED = [
    (1, 1, "วันขึ้นปีใหม่"), (4, 6, "วันจักรี"), (4, 13, "วันสงกรานต์"), (4, 14, "วันสงกรานต์"), (4, 15, "วันสงกรานต์"),
    (5, 1, "วันแรงงานแห่งชาติ"), (5, 4, "วันฉัตรมงคล"), (6, 3, "วันเฉลิมพระชนมพรรษาสมเด็จพระราชินี"),
    (7, 28, "วันเฉลิมพระชนมพรรษาพระบาทสมเด็จพระเจ้าอยู่หัว"), (8, 12, "วันแม่แห่งชาติ"),
    (10, 13, "วันนวมินทรมหาราช"), (10, 23, "วันปิยมหาราช"), (12, 5, "วันพ่อแห่งชาติ"), (12, 10, "วันรัฐธรรมนูญ"),
    (12, 31, "วันสิ้นปี"),
]
# วันหยุดทางจันทรคติ เปลี่ยนทุกปี ต้องเพิ่มเมื่อมีประกาศ (ปี ค.ศ.) ปี 2027 อ้างอิงประกาศวันหยุดของธนาคารแห่งประเทศไทย
LUNAR = {
    2026: [("2026-03-03", "วันมาฆบูชา"), ("2026-05-31", "วันวิสาขบูชา"), ("2026-06-01", "ชดเชยวันวิสาขบูชา"),
           ("2026-07-29", "วันอาสาฬหบูชา"), ("2026-07-30", "วันเข้าพรรษา")],
    2027: [("2027-02-21", "วันมาฆบูชา"), ("2027-02-22", "ชดเชยวันมาฆบูชา"), ("2027-05-20", "วันวิสาขบูชา"),
           ("2027-07-18", "วันอาสาฬหบูชา"), ("2027-07-19", "วันเข้าพรรษา / ชดเชยวันอาสาฬหบูชา")],
}


def to_date(value):
    dt = parse_dt(value)
    return dt.date() if dt else None


def holidays(year):
    """วันหยุดไทยของปี ค.ศ. นั้น [(date, ชื่อ)] รวมวันชดเชยเมื่อวันหยุดตายตัวตรงกับเสาร์-อาทิตย์"""
    days = [(date.fromisoformat(d), name) for d, name in LUNAR.get(year, [])]
    days += [(date(year, m, d), name) for m, d, name in FIXED]
    taken = {d for d, _ in days} | {date(year + 1, 1, 1)}
    out, songkran_done = list(days), False
    for m, d, name in FIXED:
        day = date(year, m, d)
        if day.weekday() < 5 or (name == "วันสงกรานต์" and songkran_done):
            continue  # สงกรานต์ชดเชยได้ 1 วัน แม้ตรงทั้งเสาร์และอาทิตย์
        songkran_done = songkran_done or name == "วันสงกรานต์"
        sub = day
        while sub.weekday() >= 5 or sub in taken:
            sub += timedelta(days=1)
        taken.add(sub)
        out.append((sub, f"ชดเชย{name}"))
    return sorted(out, key=lambda x: x[0])


def _span(start, end):
    end = end if end and end >= start else start
    return start, min(end, start + timedelta(days=MAX_SPAN))


def items_between(first, last):
    """ทุกรายการที่คาบเกี่ยวช่วงวันที่: dict(title, kind, start, end, url, ...)"""
    out = []
    for y in range(first.year - 1, last.year + 1):  # ปีก่อนหน้า: วันชดเชยสิ้นปีอาจล้ำมาปีนี้
        out += [{"id": None, "title": i18n.holiday(name), "kind": "HOLIDAY", "start": d, "end": d} for d, name in holidays(y)]
    manager = is_manager()
    open_due()
    for ev in repo().all("team_events"):
        start = to_date(ev.get("start_date"))
        if not start or (ev.get("status") == "WAITING" and not manager):
            continue
        s, e = _span(start, to_date(ev.get("end_date")))
        out.append({"id": None, "title": i18n.loc(ev, "title") or "-", "kind": "TEAM", "start": s, "end": e,
                    "location": ev.get("location"), "note": ev.get("description"), "status": ev.get("status"),
                    "url": url_for("team.detail", eid=ev["id"])})
    if current_app.config.get("ACTIVITIES_ENABLED"):
        linked = {ev.get("activity_id") for ev in repo().all("team_events")}
        for a in repo().all("activities"):
            start = to_date(a.get("start_at"))
            if not start or a["id"] in linked or a.get("status") in ("DRAFT", "CANCELLED"):
                continue
            s, e = _span(start, to_date(a.get("end_at")))
            out.append({"id": None, "title": a.get("title") or "-", "kind": "EVENT", "start": s, "end": e,
                        "location": a.get("location"), "url": url_for("activities.detail", aid=a["id"])})
    for c in repo().all("calendar_entries"):
        start = to_date(c.get("start_date"))
        if start:
            s, e = _span(start, to_date(c.get("end_date")))
            out.append({"id": c["id"], "title": i18n.loc(c, "title") or "-", "kind": c.get("kind") or "EVENT", "start": s, "end": e,
                        "location": c.get("location"), "note": c.get("note"), "time": c.get("time")})
    out = [x for x in out if x["start"] <= last and x["end"] >= first]
    for x in out:
        x["days"] = (x["end"] - x["start"]).days + 1
    # วันหยุดก่อน แล้วรายการที่ยาวกว่าก่อน เพื่อให้แถบในตารางเรียงสวย
    out.sort(key=lambda x: (x["start"], x["kind"] != "HOLIDAY", -x["days"], x["title"]))
    return out


def month_weeks(year, month, items, max_lanes=3):
    """สัปดาห์ของเดือน พร้อมตำแหน่งแถบ (คอลัมน์ ความยาว ชั้น) แบบไม่ทับกัน"""
    weeks = []
    for days in pycal.Calendar(firstweekday=6).monthdatescalendar(year, month):
        lanes, bars, more = [], [], {}
        for x in items:
            if x["start"] > days[-1] or x["end"] < days[0]:
                continue
            a, b = max(x["start"], days[0]), min(x["end"], days[-1])
            c1, c2 = (a - days[0]).days, (b - days[0]).days
            lane = next((i for i, end in enumerate(lanes) if end < c1), len(lanes))
            if lane == len(lanes):
                lanes.append(c2)
            else:
                lanes[lane] = c2
            if lane >= max_lanes:
                for c in range(c1, c2 + 1):
                    more[c] = more.get(c, 0) + 1
                continue
            bars.append({"item": x, "col": c1 + 1, "span": c2 - c1 + 1, "lane": lane + 2,
                         "head": a == x["start"], "tail": b == x["end"]})
        weeks.append({"days": days, "bars": bars, "more": more})
    return weeks


def _by_day(items, first, last):
    days = {}
    for x in items:
        d, stop = max(x["start"], first), min(x["end"], last)
        while d <= stop:
            days.setdefault(d, []).append(dict(x, nth=(d - x["start"]).days + 1))
            d += timedelta(days=1)
    return dict(sorted(days.items()))


def _int(value, lo, hi, default):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


def home_calendar():
    """ปฏิทินย่อหน้าแรก: ตารางเดือนนี้ + รายการที่กำลังจะมาถึง (รายการหลายวันแสดงครั้งเดียว)"""
    today = now().date()
    grid = pycal.Calendar(firstweekday=6).monthdatescalendar(today.year, today.month)
    until = today + timedelta(days=60)
    items = items_between(grid[0][0], max(until, grid[-1][-1]))
    return {"cal_today": today, "weeks": month_weeks(today.year, today.month, items, max_lanes=2),
            "day_items": _by_day(items, grid[0][0], grid[-1][-1]), "MONTHS": i18n.months(MONTHS), "WEEKDAYS": WEEKDAYS,
            "SHORT": i18n.months(THAI_MONTHS, short=True),
            "upcoming": [x for x in items if x["end"] >= today and x["start"] <= until]}


@bp.route("/")
def index():
    today = now().date()
    year = _int(request.args.get("y"), MIN_YEAR, MAX_YEAR, today.year)
    month = _int(request.args.get("m"), 1, 12, today.month)
    view = "list" if request.args.get("view") == "list" else "month"
    first = date(year, month, 1)
    prev, nxt = first - timedelta(days=1), first + timedelta(days=32)
    grid = pycal.Calendar(firstweekday=6).monthdatescalendar(year, month)
    start = today if (year, month) == (today.year, today.month) else first
    list_end = start + timedelta(days=LIST_DAYS)
    lo, hi = min(grid[0][0], start), max(grid[-1][-1], list_end)
    items = items_between(lo, hi)
    agenda = {}
    for d, rows in _by_day(items, start, list_end).items():
        agenda.setdefault((d.year, d.month), []).append((d, rows))
    manage = can("cal.manage")
    edit = repo().get("calendar_entries", request.args.get("edit")) if manage and request.args.get("edit") else None
    return render_template("calendar/index.html", view=view, year=year, month=month, today=today,
                           MONTHS=i18n.months(MONTHS), WEEKDAYS=WEEKDAYS, KINDS=KINDS, weeks=month_weeks(year, month, items),
                           day_items=_by_day(items, grid[0][0], grid[-1][-1]), agenda=agenda, manage=manage, edit=edit,
                           prev=prev, next=nxt, lunar_missing=year not in LUNAR, list_end=list_end)


@bp.route("/entry", methods=["POST"])
def entry():
    """เพิ่ม/แก้ไข/ลบ รายการในปฏิทิน"""
    if not can("cal.manage"):
        abort(403)
    f = request.form
    cid = f.get("id") or None
    old = repo().get("calendar_entries", cid) if cid else None
    if cid and not old:
        abort(404)
    if f.get("action") == "delete":
        if not old:
            abort(400)
        repo().delete("calendar_entries", cid)
        audit("calendar.delete", "calendar_entry", cid, old={"title": old.get("title")})
        flash("ลบรายการออกจากปฏิทินแล้ว", "info")
        d = to_date(old.get("start_date"))
    else:
        d, end = to_date(f.get("start_date")), to_date(f.get("end_date"))
        title = f.get("title", "").strip()[:150]
        error = None
        if not title or not d:
            error = "กรุณากรอกชื่อและวันที่เริ่ม"
        elif not MIN_YEAR <= d.year <= MAX_YEAR:
            error = "ปีของวันที่เริ่มไม่ถูกต้อง"
        elif end and end < d:
            error = "วันที่สิ้นสุดต้องไม่ก่อนวันที่เริ่ม"
        elif end and (end - d).days > MAX_SPAN:
            error = "ช่วงเวลายาวเกิน 1 ปี"
        if error:
            flash(error, "danger")
            return redirect(url_for("calendar.index"))
        data = {"title": title, "title_en": f.get("title_en", "").strip()[:150], "kind": f.get("kind") if f.get("kind") in KINDS else "EVENT", "start_date": d.isoformat(),
                "end_date": end.isoformat() if end else None, "time": f.get("time", "").strip()[:40],
                "location": f.get("location", "").strip()[:150], "note": f.get("note", "").strip()[:500]}
        if old:
            repo().update("calendar_entries", cid, data)
            audit("calendar.update", "calendar_entry", cid, new=data)
        else:
            cid = repo().add("calendar_entries", dict(data, created_by=current_user()["id"], created_at=now_iso()))
            audit("calendar.add", "calendar_entry", cid, new=data)
        flash("บันทึกลงปฏิทินแล้ว", "success")
    return redirect(url_for("calendar.index", y=d.year, m=d.month, view="list" if f.get("view") == "list" else None))
