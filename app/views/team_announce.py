"""ประกาศรายชื่อทีมงาน สละสิทธิ์ และไฟล์ Word (เพิ่ม route ให้ blueprint team)

ลำดับงาน: ปิดรับสมัคร -> พิจารณาครบทุกคน -> เลขาฝ่ายบริหารและสัมพันธ์กำหนดเวลาสละสิทธิ์
-> เลขาฝ่ายบริหารฯ / เลขาฝ่ายประชาสัมพันธ์ / เลขานุการนายก (คนใดคนหนึ่ง) กดประกาศ -> แจ้งผู้สมัครทุกคน
-> ผู้ที่มีรายชื่อสละสิทธิ์ได้ถึงเวลาที่กำหนด -> เลขาฝ่ายบริหารฯ แนบลิงก์/คิวอาร์โค้ดกลุ่ม ผู้ที่ไม่สละสิทธิ์เห็นเมื่อหมดเวลา
-> ถ้ามีที่ว่าง เปิดรอบเก็บตก (ไม่มีตัวสำรอง) แล้วประกาศอีกครั้ง

ข้อมูล: team_events.round / announced_round / announced_at / announced_by_name / deadlines {รอบ: เวลา}
        group_link / group_qr_path (กลุ่มของทีมงาน) / group_told [รอบที่แจ้งลิงก์แล้ว]
        team_applications.result_hidden (พิจารณาแล้ว ยังไม่ประกาศ) / announced_round / announced_at / declined_at
"""
from flask import Response, abort, flash, redirect, render_template, request, url_for

from ..db import repo
from ..docx_form import DOCX_MIME, team_announcement
from ..rbac import can, current_user, holders_of_role, login_required, permission_required
from ..services import audit, display_name, notify, notify_each
from ..storage import UploadError, delete_file, load_bytes, mimetype_for, save_bytes, validate_upload
from ..utils import form_dt, now_iso, sort_thai, thai_date
from .team import (APP_STATUS, _event, bp, can_decline, can_join, date_range, deadline_of, is_manager, positions_of, round_name, round_no,
                   sync_staff)

ANNOUNCERS = ("ADMIN_SEC", "PR_SEC", "PRES_SEC")


def _rows(eid, apps=None):
    """ใบสมัครพร้อมชื่อกอง ฝ่าย และตำแหน่ง เรียงตามกอง ฝ่าย ตำแหน่ง ชื่อ"""
    div_names = {d["id"]: d.get("name") or "" for d in repo().all("divisions")}
    pos = {p["id"]: p for p in repo().where("team_positions", event_id=eid)}
    rows = repo().where("team_applications", event_id=eid) if apps is None else apps
    for a in rows:
        p = pos.get(a.get("position_id"), {})
        a["position_name"] = p.get("name") or "-"
        a["division"] = div_names.get(p.get("division_id"), "")
        a["unit"] = p.get("unit_name") or ""
    for key in ("full_name", "position_name", "unit", "division"):
        rows = sort_thai(rows, lambda a, k=key: a.get(k) or "")
    return rows


def _by_division(rows):
    groups = {}
    for a in rows:
        groups.setdefault((a["division"], a["unit"]), []).append(a)
    return list(groups.items())


def announced_groups(eid, apps):
    """รายชื่อที่ประกาศแล้ว (ไม่รวมผู้สละสิทธิ์) แยกตามกอง/ฝ่าย สำหรับหน้ากิจกรรม"""
    return _by_division(_rows(eid, [a for a in apps if a.get("status") == "APPROVED" and a.get("announced_round")]))


def tell_groups():
    """หมดเวลาสละสิทธิ์แล้วและมีลิงก์กลุ่ม: แจ้งผู้ที่ไม่สละสิทธิ์ 1 ครั้งต่อรอบ ตรวจเมื่อมีคนเปิดหน้ารับสมัครทีมงานและในงานรายวัน"""
    n = 0
    for ev in repo().where("team_events", status="CLOSED") + repo().where("team_events", status="OPEN"):
        if _rounds_to_tell(ev):
            n += _tell_group(repo().fresh("team_events", ev["id"]) or {})
    return n


def _rounds_to_tell(ev):
    """รอบที่ประกาศแล้ว หมดเวลาสละสิทธิ์แล้ว และยังไม่ได้แจ้งลิงก์กลุ่ม"""
    if not (ev.get("group_link") or ev.get("group_qr_path")):
        return []
    return [int(k) for k, until in (ev.get("deadlines") or {}).items()
            if int(k) <= int(ev.get("announced_round") or 0) and until < now_iso() and int(k) not in (ev.get("group_told") or [])]


def _tell_group(ev):
    rounds = _rounds_to_tell(ev)  # ตรวจซ้ำกับค่าล่าสุด กันแจ้งสองครั้ง
    if not rounds:
        return 0
    repo().update("team_events", ev["id"], {"group_told": (ev.get("group_told") or []) + rounds})
    people = [a for a in repo().fresh_where("team_applications", event_id=ev["id"])
              if a.get("user_id") and a.get("announced_round") in rounds and can_join(ev, a)]
    notify_each([(a["user_id"], f"เข้ากลุ่มทีมงาน {ev.get('title')}", "เปิดดูลิงก์หรือคิวอาร์โค้ดของกลุ่มได้ในสถานะการสมัครทีมงาน", url_for("team.my"))
                 for a in people], event="TEAM")
    return len(people)


def tell_ready(eid, system=False):
    """ปิดรับสมัครแล้วและพิจารณาครบ: แจ้งผู้ที่ประกาศได้ 1 ครั้งต่อรอบ (system = ปิดเองตามเวลา จึงแจ้งทุกคน)"""
    ev = repo().get("team_events", eid)
    if not ev or ev.get("status") != "CLOSED" or ev.get("ready_round") == round_no(ev):
        return
    apps = repo().where("team_applications", event_id=eid)
    if any(a.get("status") == "PENDING" for a in apps) or not any(
            a.get("status") == "APPROVED" and not a.get("announced_round") for a in apps):
        return
    repo().update("team_events", eid, {"ready_round": round_no(ev)})
    ids = set().union(*(holders_of_role(r) for r in ANNOUNCERS)) - ({current_user()["id"]} if not system else set())
    notify(list(ids), f"รายชื่อทีมงานพร้อมประกาศ: {ev.get('title')}", "ตรวจรายชื่อ กำหนดเวลาสละสิทธิ์ แล้วกดประกาศ",
           url_for("team.announce", eid=eid))


def _access(eid):
    """ผู้จัดกิจกรรมดูได้ ผู้ประกาศดูและกดประกาศได้"""
    if not (is_manager() or can("team.announce")):
        abort(403)
    return _event(eid)


@bp.route("/announce")
@login_required
def announce_list():
    if not (is_manager() or can("team.announce")):
        abort(403)
    apps = repo().all("team_applications")
    events = []
    for ev in repo().where("team_events", status="CLOSED"):
        mine = [a for a in apps if a.get("event_id") == ev["id"]]
        ev["pending"] = sum(1 for a in mine if a.get("status") == "PENDING")
        ev["ready"] = sum(1 for a in mine if a.get("status") == "APPROVED" and not a.get("announced_round"))
        ev["listed"] = sum(1 for a in mine if a.get("status") == "APPROVED" and a.get("announced_round"))
        ev["declined"] = sum(1 for a in mine if a.get("status") == "DECLINED")
        ev["dates"] = date_range(ev)
        events.append(ev)
    events.sort(key=lambda e: e.get("created_at") or "", reverse=True)
    return render_template("team/announce_list.html", waiting=[e for e in events if e["ready"] or not e.get("announced_at")],
                           done=[e for e in events if e.get("announced_at") and not e["ready"]])


@bp.route("/manage/<eid>/announce")
@login_required
def announce(eid):
    ev = _access(eid)
    rows = _rows(eid)
    fresh = [a for a in rows if a.get("status") == "APPROVED" and not a.get("announced_round")]
    listed = [a for a in rows if a.get("status") == "APPROVED" and a.get("announced_round")]
    declined = [a for a in rows if a.get("status") == "DECLINED"]
    pending = sum(1 for a in rows if a.get("status") == "PENDING")
    until = deadline_of(ev)
    block = None
    if ev.get("status") != "CLOSED":
        block = "ต้องปิดรับสมัครก่อน จึงจะประกาศรายชื่อได้"
    elif pending:
        block = f"ยังมีผู้สมัครรอพิจารณา {pending} คน"
    elif not fresh:
        block = "ประกาศครบทุกคนแล้ว" if listed else "ยังไม่มีผู้ผ่านการคัดเลือก"
    elif not until or until <= now_iso():
        block = ("กรุณากำหนดเวลาสละสิทธิ์ในข้อ 1 ก่อน" if can("team.deadline") else "รอเลขาฝ่ายบริหารและสัมพันธ์กำหนดเวลาสละสิทธิ์") if not until else "เวลาสละสิทธิ์ที่กำหนดไว้ผ่านไปแล้ว ต้องกำหนดใหม่"
    vacant = [p for p in positions_of(eid, rows) if not p["full"]]
    for p in vacant:
        p["left"] = int(p.get("quota") or 0) - p["tally"]["count"]
    return render_template("team/announce.html", ev=ev, fresh=_by_division(fresh), n_fresh=len(fresh), listed=_by_division(listed),
                           n_listed=len(listed), declined=declined, pending=pending, until=until, block=block, vacant=vacant,
                           n_rejected=sum(1 for a in rows if a.get("status") == "REJECTED" and a.get("result_hidden")),
                           dates=date_range(ev), now=now_iso(), manager=is_manager(),
                           group_open=sum(1 for a in listed if a.get("user_id") and can_join(ev, a)),
                           outsiders=sum(1 for a in listed if not a.get("user_id")),
                           extra_ok=ev.get("status") == "CLOSED" and bool(listed) and not fresh and not pending)


@bp.route("/manage/<eid>/deadline", methods=["POST"])
@permission_required("team.deadline")
def deadline(eid):
    """เฉพาะเลขาฝ่ายบริหารและสัมพันธ์ แก้หลังประกาศแล้วได้ ระบบแจ้งเวลาใหม่ให้ผู้ที่มีรายชื่อรอบนั้น"""
    ev = _event(eid)
    back = redirect(url_for("team.announce", eid=eid))
    until = form_dt(request.form.get("until"))
    if not until or until <= now_iso():
        flash("กรุณาเลือกวันเวลาที่ยังมาไม่ถึง", "danger")
        return back
    n, old = str(round_no(ev)), deadline_of(ev)
    if until == old:
        return back
    repo().update("team_events", eid, {"deadlines": dict(ev.get("deadlines") or {}, **{n: until})})
    audit("team.deadline", "team_event", eid, old=old, new=until)
    people = [a for a in repo().where("team_applications", event_id=eid)
              if a.get("status") == "APPROVED" and str(a.get("announced_round") or "") == n]
    notify_each([(a.get("user_id"), f"เปลี่ยนเวลาสละสิทธิ์ทีมงาน {ev.get('title')}", f"สละสิทธิ์ได้ถึง {thai_date(until)}", url_for("team.my"))
                 for a in people], event="TEAM")
    flash(f"กำหนดให้สละสิทธิ์ได้ถึง {thai_date(until)}", "success")
    return back


@bp.route("/manage/<eid>/announce", methods=["POST"])
@permission_required("team.announce")
def announce_post(eid):
    ev = _event(eid)
    back = redirect(url_for("team.announce", eid=eid))
    apps = repo().where("team_applications", event_id=eid)
    until = deadline_of(ev)
    fresh = [a for a in apps if a.get("status") == "APPROVED" and not a.get("announced_round")]
    if ev.get("status") != "CLOSED" or any(a.get("status") == "PENDING" for a in apps) or not fresh or not until or until <= now_iso():
        flash("ยังประกาศไม่ได้ กรุณาดูสิ่งที่ยังขาดในหน้านี้", "danger")
        return back
    if request.form.get("count") != str(len(fresh)):  # รายชื่อเปลี่ยนระหว่างที่เปิดหน้าค้างไว้
        flash("รายชื่อมีการเปลี่ยนแปลง กรุณาตรวจอีกครั้งก่อนกดประกาศ", "warning")
        return back
    u, at, n = current_user(), now_iso(), round_no(ev)
    failed = [a for a in apps if a.get("status") == "REJECTED" and a.get("result_hidden")]
    names = {p["id"]: p.get("name") for p in repo().where("team_positions", event_id=eid)}
    repo().set_many([("team_applications", a["id"], dict(a, result_hidden=False, announced_round=n, announced_at=at)) for a in fresh]
                    + [("team_applications", a["id"], dict(a, result_hidden=False)) for a in failed])
    repo().update("team_events", eid, {"announced_round": n, "announced_at": at, "announced_by": u["id"], "announced_by_name": display_name(u)})
    audit("team.announce", "team_event", eid, new={"round": n, "approved": len(fresh), "rejected": len(failed), "decline_until": until})
    title = f"ผลการสมัครทีมงาน {ev.get('title')}"
    notify_each([(a.get("user_id"), title, f"คุณผ่านการคัดเลือก ตำแหน่ง {names.get(a.get('position_id')) or '-'} · สละสิทธิ์ได้ถึง {thai_date(until)}",
                  url_for("team.my")) for a in fresh]
                + [(a.get("user_id"), title, APP_STATUS["REJECTED"][0] + (" · ดูเหตุผลได้ที่หน้าใบสมัครของคุณ" if a.get("reject_reason") else ""),
                    url_for("team.my")) for a in failed], event="TEAM")
    flash(f"ประกาศรายชื่อ{round_name(n)}แล้ว {len(fresh)} คน และแจ้งผู้สมัครทุกคนแล้ว", "success")
    return back


@bp.route("/manage/<eid>/group", methods=["POST"])
@permission_required("team.group")
def group(eid):
    """เลขาฝ่ายบริหารและสัมพันธ์แนบลิงก์และ/หรือรูปคิวอาร์โค้ดของกลุ่ม แก้หลังแจ้งไปแล้ว ระบบแจ้งให้ใหม่"""
    ev = _event(eid)
    back = redirect(url_for("team.announce", eid=eid))
    if not ev.get("announced_round"):
        flash("ต้องประกาศรายชื่อก่อน จึงจะแนบลิงก์กลุ่มได้", "danger")
        return back
    f, old_qr = request.form, ev.get("group_qr_path")
    if f.get("action") == "clear":
        data = {"group_link": None, "group_qr_path": None, "group_told": []}
    else:
        link = f.get("link", "").strip()
        if link and (not link.startswith("https://") or len(link) > 500 or any(c.isspace() for c in link)):
            flash("ลิงก์กลุ่มต้องขึ้นต้นด้วย https://", "danger")
            return back
        data = {"group_link": link or None, "group_qr_path": None if f.get("remove_qr") else old_qr}
        fs = request.files.get("qr")
        if fs and fs.filename:
            try:
                data["group_qr_path"] = save_bytes("team", *validate_upload(fs, images_only=True, allow_pdf=False))
            except UploadError as e:
                flash(f"คิวอาร์โค้ด: {e}", "danger")
                return back
        if not data["group_link"] and not data["group_qr_path"]:
            flash("กรุณาใส่ลิงก์หรือรูปคิวอาร์โค้ดของกลุ่มอย่างน้อย 1 อย่าง", "danger")
            return back
        if data["group_link"] == ev.get("group_link") and data["group_qr_path"] == old_qr:
            return back
        data["group_told"] = []
    repo().update("team_events", eid, data)
    if old_qr and old_qr != data["group_qr_path"]:
        delete_file(old_qr)
    audit("team.group_link", "team_event", eid, old={"link": ev.get("group_link")}, new={"link": data["group_link"], "qr": bool(data["group_qr_path"])})
    if f.get("action") == "clear":
        flash("ลบลิงก์กลุ่มแล้ว", "info")
        return back
    n = _tell_group(dict(ev, **data))
    flash(f"บันทึกลิงก์กลุ่มแล้ว และแจ้งทีมงาน {n} คน" if n else "บันทึกลิงก์กลุ่มแล้ว ระบบจะแจ้งทีมงานเมื่อหมดเวลาสละสิทธิ์", "success")
    return back


@bp.route("/<eid>/group-qr")
@login_required
def group_qr(eid):
    """รูปคิวอาร์โค้ดกลุ่ม ดูได้เฉพาะทีมงานที่ไม่สละสิทธิ์หลังหมดเวลา ผู้จัด และผู้แนบ"""
    ev = repo().fresh("team_events", eid) or abort(404)
    if not ev.get("group_qr_path"):
        abort(404)
    if not (is_manager() or can("team.announce") or any(
            can_join(ev, a) for a in repo().fresh_where("team_applications", event_id=eid, user_id=current_user()["id"]))):
        abort(403)
    return Response(load_bytes(ev["group_qr_path"]), mimetype=mimetype_for(ev["group_qr_path"]),
                    headers={"Cache-Control": "private, max-age=86400"})


@bp.route("/application/<aid>/decline", methods=["POST"])
@login_required
def decline(aid):
    """เจ้าของใบสมัครสละสิทธิ์เอง ภายในเวลาที่กำหนด"""
    u = current_user()
    a = repo().get("team_applications", aid)
    if not a or a.get("user_id") != u["id"]:
        abort(404)
    ev = _event(a["event_id"])
    if not can_decline(ev, a):
        flash("หมดเวลาสละสิทธิ์แล้ว หรือใบสมัครนี้ยังสละสิทธิ์ไม่ได้", "danger")
        return redirect(url_for("team.my"))
    reason = request.form.get("reason", "").strip()[:300]
    repo().update("team_applications", aid, {"status": "DECLINED", "declined_at": now_iso(), "decline_reason": reason})
    audit("team.decline", "team_application", aid, old="APPROVED", new="DECLINED")
    sync_staff(ev, dict(a, status="DECLINED"))
    pos = repo().get("team_positions", a.get("position_id")) or {}
    notify(list(holders_of_role("ADMIN_SEC") | {ev.get("created_by")} - {u["id"]}), f"มีผู้สละสิทธิ์ทีมงาน {ev.get('title')}",
           f"{a.get('full_name')} ตำแหน่ง {pos.get('name') or '-'}", url_for("team.announce", eid=ev["id"]))
    flash(f"สละสิทธิ์แล้ว: {ev.get('title')}", "info")
    return redirect(url_for("team.my"))


@bp.route("/manage/<eid>/announcement.docx")
@login_required
def announcement_docx(eid):
    """ฟอร์ม Word ของสโมสร กรอกรายชื่อให้แล้ว ใช้ผู้ที่ผ่านทั้งหมด (ประกาศแล้วและกำลังจะประกาศ) ไม่รวมผู้สละสิทธิ์"""
    ev = _access(eid)
    n = request.args.get("round", "")
    rows = [a for a in _rows(eid) if a.get("status") == "APPROVED"]
    if n.isdigit():
        rows = [a for a in rows if int(a.get("announced_round") or round_no(ev)) == int(n)]
    if not rows:
        flash("ยังไม่มีผู้ผ่านการคัดเลือก", "warning")
        return redirect(url_for("team.announce", eid=eid))
    programs = {p["id"]: p.get("name_th") for p in repo().all("programs")}
    groups = []
    for (division, unit), people in _by_division(rows):
        table = []
        for i, a in enumerate(people, 1):
            u = repo().get("users", a.get("user_id")) or {}
            table.append([i, a.get("student_code") or u.get("student_code") or "", a.get("full_name"),
                          programs.get(u.get("program_code")) or "", a["position_name"]])
        groups.append((division[3:].strip() if division.startswith("กอง") else division, unit, table))
    until = (ev.get("deadlines") or {}).get(n) if n.isdigit() else deadline_of(ev)
    audit("team.announcement_docx", "team_event", eid, new={"count": len(rows)})
    data = team_announcement(ev.get("title") or "", groups, thai_date(until) if until else "")
    from urllib.parse import quote
    name = quote(f"ประกาศรายชื่อทีมงาน {ev.get('title') or ''}.docx".replace("/", "-"))
    return Response(data, mimetype=DOCX_MIME, headers={
        "Content-Disposition": f"attachment; filename=\"team-announcement.docx\"; filename*=UTF-8''{name}", "Cache-Control": "no-store"})
