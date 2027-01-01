"""สิทธิ์ตามตำแหน่งบอร์ด: ตารางว่าตำแหน่งไหนได้สิทธิ์อะไร และปรับผู้ถือตำแหน่งให้ตรงกับโครงสร้างองค์กร

- สิทธิ์ตามตำแหน่งที่ถือ (rbac) จึงได้ทันทีเมื่อเป็นผู้ถือตำแหน่ง และหายทันทีเมื่อสิ้นสุด
- หน้านี้เทียบรายชื่อบอร์ดในโครงสร้างองค์กร (จับคู่ด้วยรหัสนักศึกษา) กับผู้ถือตำแหน่งจริง แสดงผลก่อน แล้วปรับเมื่อกดยืนยันเท่านั้น
- โครงสร้างองค์กรแก้ได้โดยคนที่ไม่มีสิทธิ์แต่งตั้ง จึงไม่ปรับสิทธิ์ให้เองโดยไม่มีคนยืนยัน และไม่มีทางได้สิทธิ์ผู้ดูแลระบบจากตำแหน่ง
"""
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ..db import repo
from ..rbac import LEVEL_ROLES, PERMISSIONS, current_year, in_year, permission_required, position_roles
from ..services import audit, display_name, notify
from ..utils import now_iso

bp = Blueprint("rights", __name__, url_prefix="/admin/position-rights")


def _perms():
    """{รหัสสิทธิ์: (ชื่อ, บทบาททั้งหมดที่ได้)} รวมบทบาทที่ผู้ดูแลเพิ่มไว้ อ่านค่าที่เพิ่มครั้งเดียว"""
    extra = repo().get("system_settings", "permission_extra") or {}
    return {k: (name, set(base) | set([] if locked else extra.get(k) or []))
            for k, (name, base, locked) in PERMISSIONS.items()
            if current_app.config.get("ACTIVITIES_ENABLED") or not k.startswith("act.")}


def board_rows(year):
    """ตำแหน่งบอร์ดของปีนั้น พร้อมสิทธิ์ ผู้ถือ และส่วนที่ไม่ตรงกับโครงสร้างองค์กร"""
    from .org import DIVISION_ORDER
    perms = _perms()
    order = {d: i for i, d in enumerate(DIVISION_ORDER)}
    divisions = {d["id"]: d.get("name") for d in repo().all("divisions")}
    positions = [p for p in repo().all("positions") if p.get("level") == "BOARD" and in_year(p, year)]
    positions.sort(key=lambda p: (order.get(p.get("division_id"), -1 if not p.get("division_id") else 99),
                                  "HEAD" in p["id"] or "TEAM" in p["id"], p["id"].split("-")[0].endswith("SEC"), p.get("name") or ""))
    users = repo().all("users")
    by_id = {u["id"]: u for u in users}
    by_code = {u["student_code"]: u for u in users if u.get("student_code") and u.get("status") == "ACTIVE"}
    held, chart = {}, {}
    for h in repo().where("position_holders", academic_year=year, status="ACTIVE"):
        held.setdefault(h["position_id"], []).append(h)
    for m in repo().where("org_members", academic_year=year):
        chart.setdefault(m.get("position_id"), []).append(m)
    base = LEVEL_ROLES["BOARD"]
    rows = []
    for p in positions:
        special = position_roles(p) - {base}
        row = {"id": p["id"], "name": p.get("name"), "division": divisions.get(p.get("division_id")) or "ส่วนกลาง",
               "perms": [name for name, roles in perms.values() if roles & special and base not in roles],
               "holders": [], "add": [], "end": [], "no_account": []}
        in_chart = {m.get("student_code") for m in chart.get(p["id"], []) if m.get("student_code")}
        holder_ids = {h["user_id"] for h in held.get(p["id"], [])}
        for h in held.get(p["id"], []):
            u = by_id.get(h["user_id"])
            # ผังยังไม่มีใครในตำแหน่งนี้ = ยังไม่ได้กรอก ไม่ถือว่าพ้นตำแหน่ง
            gone = bool(in_chart) and (u or {}).get("student_code") not in in_chart
            (row["end"] if gone else row["holders"]).append({"id": h["id"], "name": display_name(u)})
        for m in chart.get(p["id"], []):
            u = by_code.get(m.get("student_code"))
            name = f"{m.get('first_name', '')} {m.get('last_name', '')}".strip()
            if not u:
                row["no_account"].append({"name": name, "why": "ยังไม่มีบัญชีในระบบ" if m.get("student_code") else "ในผังยังไม่ใส่รหัสนักศึกษา"})
            elif u["id"] not in holder_ids:
                row["add"].append({"id": u["id"], "name": display_name(u)})
        rows.append(row)
    return rows, [name for name, roles in perms.values() if base in roles]


@bp.route("/", methods=["GET", "POST"])
@permission_required("admin.holders")
def index():
    year = int(request.values.get("year") or current_year())
    rows, common = board_rows(year)
    if request.method == "POST":
        # คำนวณส่วนต่างใหม่จากข้อมูลล่าสุด แล้วทำเฉพาะรายการที่ติ๊กและยังเป็นส่วนต่างอยู่จริง
        picked_add, picked_end = set(request.form.getlist("add")), set(request.form.getlist("end"))
        positions = {p["id"]: p for p in repo().all("positions")}
        added = ended = 0
        blocked = []
        for r in rows:
            left = [h for h in r["end"] if h["id"] not in picked_end]
            for h in r["end"]:
                if h["id"] in picked_end:
                    repo().update("position_holders", h["id"], {"status": "ENDED", "end_date": now_iso()[:10]})
                    audit("holder.end", "position_holder", h["id"], note="ปรับตามโครงสร้างองค์กร")
                    ended += 1
            pos = positions[r["id"]]
            busy = len(r["holders"]) + len(left)
            for u in r["add"]:
                if f"{r['id']}:{u['id']}" not in picked_add:
                    continue
                if pos.get("single_holder") and busy:
                    blocked.append(f"{u['name']} ({r['name']})")
                    continue
                busy += 1
                hid = repo().add("position_holders", {
                    "user_id": u["id"], "position_id": r["id"], "position_code": pos.get("code") or r["id"], "academic_year": year,
                    "start_date": now_iso()[:10], "end_date": None, "status": "ACTIVE", "source": "ORG", "created_at": now_iso()})
                audit("holder.add", "position_holder", hid, new={"user": u["id"], "position": r["id"], "year": year}, note="ปรับตามโครงสร้างองค์กร")
                notify(u["id"], "คุณได้รับการแต่งตั้งเป็น " + (r["name"] or ""), f"ปีการศึกษา {year}", url_for("auth.profile"))
                added += 1
        if blocked:
            flash("ตำแหน่งมีผู้ถือได้คนเดียวและยังมีผู้ถืออยู่ จึงยังไม่ได้เพิ่ม: " + ", ".join(blocked), "warning")
        if added or ended:
            flash(f"ปรับแล้ว: ได้ตำแหน่งและสิทธิ์ {added} คน · สิ้นสุดตำแหน่ง {ended} คน", "success")
        elif not blocked:
            flash("ไม่ได้เลือกรายการที่จะปรับ", "info")
        return redirect(url_for("rights.index", year=year))
    return render_template("admin/position_rights.html", rows=rows, common=common, year=year,
                           n_add=sum(len(r["add"]) for r in rows), n_end=sum(len(r["end"]) for r in rows),
                           years=sorted(repo().all("academic_years"), key=lambda y: y["id"]))
