"""โครงสร้างองค์กร: หน้าสาธารณะแสดงทำเนียบสโมสรตามปีการศึกษา และหน้าใส่ข้อมูล

ผู้ใส่ข้อมูล: เลขานุการนายก และเลขาฝ่ายบริหารและสัมพันธ์ (สิทธิ์ org.manage)
ข้อมูลที่เปิดเผยต่อสาธารณะมีเฉพาะ ชื่อ นามสกุล สาขา รหัสนักศึกษา ตำแหน่ง และรูปภาพ — ไม่ดึงข้อมูลอื่นของบัญชีมาแสดง
"""
import hashlib

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for

from ..db import repo
from ..rbac import can, current_user, current_year, in_year, permission_required
from ..services import audit
from ..storage import UploadError, delete_file, load_bytes, mimetype_for, save_bytes, validate_upload
from ..utils import now_iso, sort_thai

bp = Blueprint("org", __name__, url_prefix="/org")
DIVISION_ORDER = ["ADMIN", "SECRETARY", "ACTIVITY", "PR", "POLICY"]
LEVEL_ORDER = {"BOARD": 0, "COMMITTEE": 1, "SUBCOMMITTEE": 2, "STAFF": 3}
LEVEL_LABELS = {"BOARD": "คณะกรรมการบริหาร", "COMMITTEE": "กรรมการ", "SUBCOMMITTEE": "อนุกรรมการ", "STAFF": "อาจารย์ที่ปรึกษา"}


# ชื่อย่อเฉพาะในกล่องของผัง (ชื่อตำแหน่งเต็มยังใช้ที่อื่นตามเดิม)
CHART_NAMES = {"เลขานุการนายก": "เลขานุการ"}


def member_photo_path(m):
    """รูปที่เลขานุการใส่ไว้มาก่อน ถ้าไม่มีใช้รูปโปรไฟล์ที่เจ้าตัวอัปโหลด"""
    return m.get("photo_path") or m.get("profile_photo_path")


def sync_profile_photo(user, path):
    """คัดลอกตำแหน่งรูปโปรไฟล์ไปยังรายชื่อในผังที่รหัสนักศึกษาตรงกัน (หน้าสาธารณะจึงไม่ต้องอ่านบัญชีผู้ใช้)"""
    if not user.get("student_code"):
        return
    for m in repo().where("org_members", student_code=user["student_code"]):
        repo().update("org_members", m["id"], {"profile_photo_path": path})


def _profile_photo_of(student_code):
    found = repo().where("users", student_code=student_code) if student_code else []
    return found[0].get("photo_path") if found else None


def photo_url(m):
    """URL รูปพร้อมรุ่น (v) ตามไฟล์ เพราะรูปถูกแคชที่เบราว์เซอร์"""
    path = member_photo_path(m)
    if not path:
        return None
    v = hashlib.md5(path.encode()).hexdigest()[:8]
    return url_for("org.photo", mid=m["id"], v=v)


def chart_image(year):
    """รูปผังโครงสร้างของปีนั้น (อัปโหลดโดยผู้มีสิทธิ์ org.manage) คืน dict พร้อม url หรือ None"""
    c = repo().get("org_charts", str(year))
    if not c or not c.get("file_path"):
        return None
    v = hashlib.md5(c["file_path"].encode()).hexdigest()[:8]
    return dict(c, url=url_for("org.chart", year=year, v=v))


def _depth(pos, by_id):
    """ลำดับชั้นของตำแหน่งในผัง (นายก = 0)"""
    d, seen = 0, set()
    while pos and pos.get("parent_id") and pos["parent_id"] not in seen:
        seen.add(pos["id"])
        pos = by_id.get(pos["parent_id"])
        d += 1
    return d


def chart(year):
    """สมาชิกของปีนั้นพร้อมข้อมูลตำแหน่ง/กอง/สาขา เรียงตามลำดับชั้นในผัง"""
    positions = {p["id"]: p for p in repo().all("positions")}
    divisions = {d["id"]: d for d in repo().all("divisions")}
    programs = {p["id"]: p for p in repo().all("programs")}
    rows = repo().where("org_members", academic_year=year)
    for m in rows:
        pos = positions.get(m.get("position_id")) or {}
        m["position_name"] = m.get("position_title") or pos.get("name") or "-"
        m["level"] = pos.get("level") or "BOARD"
        m["division_id"] = pos.get("division_id")
        m["division_name"] = (divisions.get(pos.get("division_id")) or {}).get("name")
        m["depth"] = _depth(pos, positions)
        m["program_name"] = (programs.get(m.get("program_code")) or {}).get("name_th") or ""
        m["full_name"] = f"{m.get('first_name', '')} {m.get('last_name', '')}".strip()
        m["photo"] = photo_url(m)
    rows = sort_thai(rows, lambda m: m["full_name"])
    rows.sort(key=lambda m: (LEVEL_ORDER.get(m["level"], 9), m["depth"], int(m.get("order") or 0), m["position_name"]))
    return rows, divisions


def board_tree(year, rows):
    """ผังบอร์ดวาดจากข้อมูล: ตำแหน่งระดับบอร์ดของปีนั้นตามช่อง "ขึ้นกับตำแหน่ง" พร้อมรายชื่อที่ใส่ไว้

    คืน {root, aides, columns}: root = ตำแหน่งบนสุด, aides = ตำแหน่งที่ขึ้นตรงและไม่สังกัดกอง (เลขา เหรัญญิก),
    columns = ตำแหน่งที่ขึ้นตรงและสังกัดกอง (อุปนายกแต่ละกอง) พร้อมตำแหน่งใต้สังกัดเป็นชั้น ๆ
    """
    positions = [p for p in repo().all("positions") if p.get("level") == "BOARD" and in_year(p, year)]
    if not positions:
        return None
    ids = {p["id"] for p in positions}
    people = {}
    for m in rows:
        people.setdefault(m.get("position_id"), []).append(m)
    order = {d: i for i, d in enumerate(DIVISION_ORDER)}

    def node(p):
        kids = [c for c in positions if c.get("parent_id") == p["id"]]
        # ตำแหน่งที่มีผู้ใต้สังกัดอยู่ท้าย (เช่น ฝ่ายสื่อ) ตามแบบที่วาด; ที่เหลือคงลำดับตามผัง
        kids.sort(key=lambda c: (order.get(c.get("division_id"), 99), any(x.get("parent_id") == c["id"] for x in positions)))
        return {"id": p["id"], "name": CHART_NAMES.get(p.get("name"), p.get("name")), "division_id": p.get("division_id"), "members": people.get(p["id"], []),
                "children": [node(c) for c in kids]}

    roots = [p for p in positions if p.get("parent_id") not in ids]
    roots.sort(key=lambda p: (p.get("division_id") is not None, p.get("name") or ""))
    root = node(roots[0])
    extra = [node(p) for p in roots[1:]]  # ตำแหน่งที่ยังไม่ได้กำหนดว่าขึ้นกับใคร
    return {"root": root, "aides": [c for c in root["children"] if not c["division_id"]],
            "columns": [c for c in root["children"] if c["division_id"]] + extra}


def sections(rows, divisions):
    """จัดกลุ่มสำหรับแสดงผล: ส่วนกลาง (ไม่สังกัดกอง) แล้วตามด้วยกองตามลำดับผัง"""
    top = [m for m in rows if not m["division_id"] and m["level"] == "BOARD"]
    advisors = [m for m in rows if m["level"] == "STAFF"]
    order = DIVISION_ORDER + sorted(d for d in divisions if d not in DIVISION_ORDER)
    groups = []
    for d in order:
        members = [m for m in rows if m["division_id"] == d]
        if members:
            groups.append({"name": divisions.get(d, {}).get("name", d),
                           "board": [m for m in members if m["level"] == "BOARD"],
                           "others": [(LEVEL_LABELS[lv], [m for m in members if m["level"] == lv])
                                      for lv in ("COMMITTEE", "SUBCOMMITTEE") if any(m["level"] == lv for m in members)]})
    loose = [m for m in rows if not m["division_id"] and m["level"] in ("COMMITTEE", "SUBCOMMITTEE")]
    return top, advisors, groups, loose


def _years_with_data():
    years = {int(y["id"]) for y in repo().all("academic_years") if str(y["id"]).isdigit()}
    return sorted(years | {current_year()}, reverse=True)


@bp.route("/")
def index():
    year = int(request.args.get("year") or current_year())
    rows, divisions = chart(year)
    top, advisors, groups, loose = sections(rows, divisions)
    return render_template("org/index.html", year=year, years=_years_with_data(), total=len(rows), top=top,
                           chart_img=chart_image(year), tree=board_tree(year, rows),
                           advisors=advisors, groups=groups, loose=loose,
                           can_manage=bool(current_user()) and can("org.manage"))


@bp.route("/chart/<int:year>", endpoint="chart")
def chart_file(year):
    c = repo().get("org_charts", str(year))
    if not c or not c.get("file_path"):
        abort(404)
    return Response(load_bytes(c["file_path"], keep=True), mimetype=mimetype_for(c["file_path"]),
                    headers={"Cache-Control": "public, max-age=86400"})


@bp.route("/photo/<mid>")
def photo(mid):
    m = repo().get("org_members", mid)
    path = member_photo_path(m) if m else None
    if not path:
        abort(404)
    return Response(load_bytes(path, keep=True), mimetype=mimetype_for(path),
                    headers={"Cache-Control": "public, max-age=86400"})


@bp.route("/manage", methods=["GET", "POST"])
@permission_required("org.manage")
def manage():
    year = int(request.values.get("year") or current_year())
    positions = sorted([p for p in repo().all("positions") if in_year(p, year)],
                       key=lambda p: (LEVEL_ORDER.get(p.get("level"), 9), p.get("division_id") or "", p.get("name") or ""))
    pos_ids = {p["id"] for p in positions}
    programs = sorted(repo().all("programs"), key=lambda p: p["id"])
    if request.method == "POST":
        f = request.form
        action = f.get("action")
        m = repo().get("org_members", f.get("member_id")) if f.get("member_id") else None
        if m and m.get("academic_year") != year:
            abort(404)
        if action in ("chart_upload", "chart_delete"):
            old = repo().get("org_charts", str(year))
            if action == "chart_upload":
                try:
                    blob, ext, ctype = validate_upload(request.files.get("chart"), images_only=True, allow_pdf=False)
                except UploadError as e:
                    flash(f"รูปผัง: {e}", "danger")
                    return redirect(url_for("org.manage", year=year))
                repo().set("org_charts", str(year), {"academic_year": year, "file_path": save_bytes("org_chart", blob, ext, ctype),
                                                     "caption": f.get("caption", "").strip()[:200],
                                                     "updated_by": current_user()["id"], "updated_at": now_iso()})
                audit("org.chart_upload", "org_chart", str(year))
                flash("อัปโหลดรูปผังแล้ว แสดงในหน้าโครงสร้างองค์กรทันที", "success")
            elif old:
                repo().delete("org_charts", str(year))
                audit("org.chart_delete", "org_chart", str(year))
                flash("ลบรูปผังแล้ว", "info")
            if old and old.get("file_path"):
                delete_file(old["file_path"])
        elif action == "save":
            data = {"first_name": f.get("first_name", "").strip()[:80], "last_name": f.get("last_name", "").strip()[:80],
                    "student_code": f.get("student_code", "").strip()[:20], "program_code": f.get("program_code") or None,
                    "position_id": f.get("position_id"), "position_title": f.get("position_title", "").strip()[:120],
                    "order": int(f.get("order") or 0) if (f.get("order") or "0").lstrip("-").isdigit() else 0}
            error = None
            if not data["first_name"] or not data["last_name"]:
                error = "กรุณากรอกชื่อและนามสกุล"
            elif data["position_id"] not in pos_ids:
                error = "กรุณาเลือกตำแหน่ง"
            elif data["student_code"] and not data["student_code"].isdigit():
                error = "รหัสนักศึกษาต้องเป็นตัวเลข"
            elif data["program_code"] and data["program_code"] not in {p["id"] for p in programs}:
                error = "ไม่พบสาขาที่เลือก"
            fs = request.files.get("photo")
            if not error and fs and fs.filename:
                try:
                    blob, ext, ctype = validate_upload(fs, images_only=True, allow_pdf=False)
                    data["photo_path"] = save_bytes("org", blob, ext, ctype)
                except UploadError as e:
                    error = f"รูปภาพ: {e}"
            elif not error and m and f.get("remove_photo"):
                data["photo_path"] = None
            if error:
                flash(error, "danger")
                return redirect(url_for("org.manage", year=year, edit=m["id"] if m else None))
            data["profile_photo_path"] = _profile_photo_of(data["student_code"])
            if m:
                if "photo_path" in data and m.get("photo_path"):
                    delete_file(m["photo_path"])
                repo().update("org_members", m["id"], data)
                audit("org.member_update", "org_member", m["id"])
            else:
                data.update({"academic_year": year, "created_by": current_user()["id"], "created_at": now_iso()})
                data.setdefault("photo_path", None)
                mid = repo().add("org_members", data)
                audit("org.member_add", "org_member", mid, new={"position": data["position_id"]})
            flash("บันทึกแล้ว", "success")
        elif action == "delete" and m:
            if m.get("photo_path"):
                delete_file(m["photo_path"])
            repo().delete("org_members", m["id"])
            audit("org.member_delete", "org_member", m["id"], old={"name": f"{m.get('first_name')} {m.get('last_name')}"})
            flash("ลบรายการแล้ว", "info")
        elif action == "import":
            # ดึงผู้ถือตำแหน่งระดับบอร์ดของปีนั้นมาเป็นรายการตั้งต้น (เฉพาะ ชื่อ นามสกุล สาขา รหัสนักศึกษา ตำแหน่ง)
            have = {(x.get("position_id"), x.get("student_code") or x.get("first_name")) for x in repo().where("org_members", academic_year=year)}
            n = 0
            for h in repo().where("position_holders", academic_year=year, status="ACTIVE"):
                pos = next((p for p in positions if p["id"] == h["position_id"]), None)
                u = repo().get("users", h["user_id"]) if pos else None
                if not u or pos.get("level") != "BOARD" or (pos["id"], u.get("student_code") or u.get("first_name")) in have:
                    continue
                repo().add("org_members", {"academic_year": year, "position_id": pos["id"], "position_title": "",
                                           "first_name": u.get("first_name") or "", "last_name": u.get("last_name") or "",
                                           "student_code": u.get("student_code") or "", "program_code": u.get("program_code"),
                                           "photo_path": None, "profile_photo_path": u.get("photo_path"), "order": 0, "created_by": current_user()["id"],
                                           "created_at": now_iso()})
                n += 1
            audit("org.import_holders", "academic_year", str(year), new={"count": n})
            flash(f"นำเข้าจากผู้ถือตำแหน่ง {n} รายการ" if n else "ไม่มีรายการใหม่ให้นำเข้า", "success" if n else "info")
        else:
            abort(400)
        return redirect(url_for("org.manage", year=year))
    rows, _ = chart(year)
    edit = repo().get("org_members", request.args.get("edit")) if request.args.get("edit") else None
    if edit:
        edit["photo"] = photo_url(edit)
        edit["photo_from_profile"] = not edit.get("photo_path") and bool(edit["photo"])
    return render_template("org/manage.html", year=year, years=_years_with_data(), rows=rows, positions=positions,
                           chart_img=chart_image(year),
                           programs=programs, edit=edit if edit and edit.get("academic_year") == year else None)
