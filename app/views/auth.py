"""บัญชีผู้ใช้: ลงทะเบียน เข้าสู่ระบบ ความยินยอม (AUTH-01..06)"""
import hashlib
import re
import secrets
from datetime import timedelta

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import i18n, presence
from ..db import repo
from ..rbac import OWNER, admin_fields, can_manage_account, current_user, login_required, user_holdings
from ..seed import run_seed
from ..services import audit, display_name, notify, send_email
from ..storage import UploadError, delete_file, load_bytes, mimetype_for, save_bytes, validate_upload
from ..utils import now, now_iso, parse_dt, parse_student_code, plus_days, setting, to_iso

bp = Blueprint("auth", __name__)

CONSENT_PURPOSES = {
    "REGISTER": "ลงทะเบียนและใช้งานระบบสโมสรนักศึกษา",
}
MAX_FAILED = 5
LOCK_MINUTES = 15
RESET_MINUTES = 30        # อายุลิงก์ยืนยันเปลี่ยนรหัสผ่าน
RESET_PER_HOUR = 3        # จำนวนลิงก์ที่ขอได้ต่อบัญชีต่อชั่วโมง
EMAIL_RE = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


def _find_user(identifier):
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    key = "student_code" if identifier.isdigit() else "email"
    found = repo().where("users", **{key: identifier.lower() if key == "email" else identifier})
    return found[0] if found else None


def _safe_next(nxt):
    """หน้าที่เปิดค้างไว้ก่อนเข้าสู่ระบบ ถ้าไม่มีไปหน้าเว็บไซต์สโมสร"""
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith(("//", "/\\")) else url_for("public.home")


@bp.route("/register", methods=["GET", "POST"])
def register():
    allow_external = bool(setting("allow_external_borrowers"))
    form = request.form
    if request.method == "POST":
        mode = form.get("mode", "student")
        errors = []
        email = (form.get("email") or "").strip().lower()
        pw = form.get("password") or ""
        data = {
            "first_name": (form.get("first_name") or "").strip(),
            "last_name": (form.get("last_name") or "").strip(),
            "email": email,
            "phone": (form.get("phone") or "").strip(),
            "line_id": (form.get("line_id") or "").strip(),
            "gender": form.get("gender") if form.get("gender") in ("M", "F") else None,  # N = ไม่ประสงค์ระบุ
        }
        if form.get("gender") not in ("M", "F", "N"):
            errors.append("กรุณาเลือกเพศ")
        if not data["first_name"] or not data["last_name"]:
            errors.append("กรุณากรอกชื่อและนามสกุล")
        if "@" not in email:
            errors.append("อีเมลไม่ถูกต้อง")
        elif repo().where("users", email=email):
            errors.append("อีเมลนี้ลงทะเบียนแล้ว")
        if len(pw) < 8:
            errors.append("รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร")
        if pw != form.get("password2"):
            errors.append("ยืนยันรหัสผ่านไม่ตรงกัน")
        if not form.get("consent"):
            errors.append("กรุณายินยอมให้เก็บและใช้ข้อมูลส่วนบุคคล")
        if mode == "external":
            if not allow_external:
                errors.append("ระบบยังไม่เปิดให้บุคคลภายนอกลงทะเบียน")
            data.update({"student_code": None, "account_type": "EXTERNAL"})
        else:
            parsed = parse_student_code(form.get("student_code"))
            if not parsed:
                errors.append("รหัสนักศึกษาต้องเป็นตัวเลข 9 หลัก")
            elif repo().where("users", student_code=parsed["student_code"]):
                errors.append("รหัสนักศึกษานี้ลงทะเบียนแล้ว")
            else:
                data.update({
                    "student_code": parsed["student_code"], "account_type": parsed["account_type"],
                    "level_code": parsed["level_code"], "admit_year": parsed["admit_year"],
                    "program_code": parsed["program_code"], "year_level": parsed["year_level"],
                    "program_source": "AUTO", "needs_review": parsed["needs_review"],
                    "over_duration": parsed["over_duration"],
                })
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", form=form, allow_external=allow_external)
        data.update({
            "password_hash": generate_password_hash(pw), "status": "ACTIVE", "student_status": "STUDYING",
            "gpa": None, "system_roles": [], "failed_logins": 0, "locked_until": None, "created_at": now_iso(),
        })
        uid = repo().add("users", data)
        repo().add("consents", {"user_id": uid, "purpose": "REGISTER", "text": CONSENT_PURPOSES["REGISTER"],
                                "granted_at": now_iso(), "expires_at": plus_days(int(setting("consent_valid_days")))})
        audit("user.register", "user", uid, new={"account_type": data["account_type"]}, actor_id=uid)
        from .roster import attach_user
        attach_user(dict(data, id=uid))
        if data.get("needs_review") or data.get("over_duration"):
            admins = [u["id"] for u in repo().all("users") if "SYS_ADMIN" in (u.get("system_roles") or [])]
            notify(admins, "มีบัญชีรอตรวจสาขา/ชั้นปี", f"{data.get('student_code')}", url_for("admin.users", review=1))
        session.clear()
        session["uid"] = uid
        session.permanent = True
        flash("ลงทะเบียนสำเร็จ", "success")
        return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/register.html", form={}, allow_external=allow_external)


@bp.route("/api/parse-code")
def parse_code():
    p = parse_student_code(request.args.get("code"))
    if not p:
        return {"ok": False}
    return {"ok": True, "program": i18n.t(p["program_name"]), "year_level": p["year_level"],
            "account_type": p["account_type"], "admit_year": i18n.academic_year(p["admit_year"]), "needs_review": p["needs_review"]}


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = _find_user(request.form.get("identifier"))
        pw = request.form.get("password") or ""
        if u:
            locked = parse_dt(u.get("locked_until"))
            if locked and locked > now():
                flash("บัญชีถูกล็อกชั่วคราวเนื่องจากใส่รหัสผ่านผิดหลายครั้ง กรุณาลองใหม่ภายหลัง", "danger")
                return render_template("auth/login.html")
        if not u or not check_password_hash(u.get("password_hash", ""), pw):
            if u:
                n = int(u.get("failed_logins") or 0) + 1
                upd = {"failed_logins": n}
                if n >= MAX_FAILED:
                    upd.update({"failed_logins": 0, "locked_until": to_iso(now() + timedelta(minutes=LOCK_MINUTES))})
                    audit("user.locked", "user", u["id"], actor_id=u["id"])
                repo().update("users", u["id"], upd)
            flash("รหัสนักศึกษา/อีเมล หรือรหัสผ่านไม่ถูกต้อง", "danger")
            return render_template("auth/login.html")
        if u.get("status") != "ACTIVE":
            flash("บัญชีนี้ถูกระงับการใช้งาน", "danger")
            return render_template("auth/login.html")
        repo().update("users", u["id"], {"failed_logins": 0, "locked_until": None, "last_login_at": now_iso()})
        session.clear()
        session["uid"] = u["id"]
        session.permanent = True
        audit("user.login", "user", u["id"], actor_id=u["id"])
        from .roster import attach_user
        attach_user(u)
        if u.get("must_change_password"):  # หน้าเว็บไซต์ไม่บังคับตั้งรหัสใหม่ จึงพาไปตั้งก่อน
            return redirect(url_for("auth.new_password", next=request.args.get("next")))
        return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/login.html")


@bp.route("/password/new", methods=["GET", "POST"])
@login_required
def new_password():
    """หลังเข้าสู่ระบบด้วยรหัสผ่านชั่วคราวที่ผู้ดูแลตั้งให้ ต้องตั้งรหัสผ่านใหม่ก่อนใช้งาน"""
    u = current_user()
    if not u.get("must_change_password"):
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        pw = request.form.get("new_password") or ""
        if len(pw) < 8:
            flash("รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร", "danger")
        elif pw != request.form.get("new_password2"):
            flash("รหัสผ่านสองช่องไม่ตรงกัน", "danger")
        elif check_password_hash(u.get("password_hash", ""), pw):
            flash("ห้ามใช้รหัสผ่านชั่วคราวเป็นรหัสผ่านใหม่", "danger")
        else:
            repo().update("users", u["id"], {"password_hash": generate_password_hash(pw), "must_change_password": False,
                                             "temp_password_at": None})
            audit("user.change_password", "user", u["id"], note="ตั้งรหัสใหม่แทนรหัสชั่วคราว")
            flash("ตั้งรหัสผ่านใหม่แล้ว", "success")
            return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/new_password.html")


# ---------- เปลี่ยนรหัสผ่านโดยยืนยันทางเมลมหาวิทยาลัย ----------
def is_university_email(email):
    host = (email or "").lower().rpartition("@")[2]
    domain = current_app.config["UNIVERSITY_EMAIL_DOMAIN"]
    return bool(EMAIL_RE.match(email or "")) and (host == domain or host.endswith("." + domain))


def university_email(u):
    if u.get("university_email"):
        return u["university_email"]
    return u["email"] if is_university_email(u.get("email")) else None


def mask_email(email):
    name, _, host = (email or "").partition("@")
    return f"{name[:3]}{'•' * max(2, len(name) - 4)}{name[-1:] if len(name) > 4 else ''}@{host}"


def site_link(path):
    """ลิงก์เต็มสำหรับใส่ในอีเมล"""
    return (current_app.config.get("SITE_URL") or request.url_root).rstrip("/") + path


def _hash(text):
    return hashlib.sha256((text or "").encode()).hexdigest()


def _send_reset_link(u, email):
    """คืนข้อความผิดพลาด หรือ None ถ้าส่งแล้ว"""
    hour_ago = now() - timedelta(hours=1)
    recent = [r for r in repo().where("password_resets", user_id=u["id"]) if parse_dt(r["created_at"]) > hour_ago]
    if len(recent) >= RESET_PER_HOUR:
        return "ขอลิงก์บ่อยเกินไป กรุณารอ 1 ชั่วโมงแล้วลองใหม่ (ตรวจกล่องจดหมายขยะด้วย)"
    token = secrets.token_urlsafe(32)
    for r in recent:
        repo().update("password_resets", r["id"], {"used": True})  # ลิงก์เก่าใช้ไม่ได้เมื่อขอใหม่
    # เก็บเฉพาะ hash ของ token และผูกกับรหัสผ่านปัจจุบัน: รหัสเปลี่ยนเมื่อใด ลิงก์ที่ค้างใช้ไม่ได้ทันที
    repo().set("password_resets", _hash(token), {
        "user_id": u["id"], "email": email, "pw_tag": _hash(u.get("password_hash")), "used": False,
        "created_at": now_iso(), "expires_at": to_iso(now() + timedelta(minutes=RESET_MINUTES))})
    ok = send_email(email, "ยืนยันการเปลี่ยนรหัสผ่าน ระบบบริหารสโมสรนักศึกษา",
                    f"สวัสดี {display_name(u)}\n\nมีคำขอเปลี่ยนรหัสผ่านของบัญชีคุณ เปิดลิงก์นี้เพื่อตั้งรหัสผ่านใหม่ (ใช้ได้ครั้งเดียว ภายใน {RESET_MINUTES} นาที)\n\n"
                    f"{site_link(url_for('auth.reset_password', token=token))}\n\n"
                    "ถ้าคุณไม่ได้เป็นผู้ขอ ไม่ต้องทำอะไร รหัสผ่านเดิมยังใช้ได้ตามปกติ")
    if not ok:
        repo().delete("password_resets", _hash(token))
        return "ส่งอีเมลไม่สำเร็จ กรุณาลองใหม่ภายหลัง หรือเปลี่ยนด้วยรหัสผ่านเดิม"
    audit("user.reset_link", "user", u["id"])
    return None


@bp.route("/password/change", methods=["GET", "POST"])
@login_required
def change_password():
    u = current_user()
    mail_ready = bool(current_app.config.get("SMTP_HOST"))
    if request.method == "POST":
        action = request.form.get("action")
        if action == "set_email":
            email = (request.form.get("university_email") or "").strip().lower()
            if not check_password_hash(u["password_hash"], request.form.get("password", "")):
                flash("รหัสผ่านปัจจุบันไม่ถูกต้อง", "danger")
            elif not is_university_email(email):
                flash(f"ต้องเป็นเมลมหาวิทยาลัยที่ลงท้ายด้วย {current_app.config['UNIVERSITY_EMAIL_DOMAIN']}", "danger")
            elif any(x["id"] != u["id"] for x in repo().where("users", email=email) + repo().where("users", university_email=email)):
                flash("เมลนี้ผูกกับบัญชีอื่นแล้ว", "danger")
            else:
                repo().update("users", u["id"], {"university_email": email})
                audit("user.university_email", "user", u["id"])
                flash("บันทึกเมลมหาวิทยาลัยแล้ว", "success")
        elif action == "send_link" and mail_ready and university_email(u):
            error = _send_reset_link(u, university_email(u))
            flash(error or f"ส่งลิงก์ยืนยันไปที่ {mask_email(university_email(u))} แล้ว ลิงก์ใช้ได้ภายใน {RESET_MINUTES} นาที",
                  "danger" if error else "success")
        else:
            abort(400)
        return redirect(url_for("auth.change_password"))
    email = university_email(u)
    return render_template("auth/change_password.html", mail_ready=mail_ready, masked=mask_email(email) if email else None,
                           domain=current_app.config["UNIVERSITY_EMAIL_DOMAIN"], minutes=RESET_MINUTES)


@bp.route("/password/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    r = repo().get("password_resets", _hash(token))
    u = repo().get("users", r["user_id"]) if r else None
    expires = parse_dt(r["expires_at"]) if r else None
    if (not u or r.get("used") or expires < now() or r["pw_tag"] != _hash(u.get("password_hash"))
            or r["email"] != university_email(u) or u.get("status") != "ACTIVE"):
        return render_template("auth/reset_password.html", valid=False), 410
    me = current_user()
    if u.get("verified_email") != r["email"] and (not me or me["id"] != u["id"]):
        # เมลที่ยังไม่เคยยืนยันอาจพิมพ์ผิดเป็นของคนอื่น ครั้งแรกจึงต้องเข้าสู่ระบบบัญชีนั้นอยู่ด้วย
        flash("ใช้เมลนี้ยืนยันครั้งแรก กรุณาเข้าสู่ระบบด้วยบัญชีของคุณก่อน แล้วระบบจะพาไปตั้งรหัสผ่านใหม่", "info")
        return redirect(url_for("auth.login", next=request.path))
    if request.method == "POST":
        pw = request.form.get("new_password") or ""
        if len(pw) < 8:
            flash("รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร", "danger")
        elif pw != request.form.get("new_password2"):
            flash("รหัสผ่านสองช่องไม่ตรงกัน", "danger")
        else:
            repo().update("password_resets", r["id"], {"used": True})
            repo().update("users", u["id"], {"password_hash": generate_password_hash(pw), "must_change_password": False,
                                             "temp_password_at": None, "failed_logins": 0, "locked_until": None,
                                             "verified_email": r["email"]})
            audit("user.change_password", "user", u["id"], note="ยืนยันทางเมลมหาวิทยาลัย", actor_id=u["id"])
            notify(u["id"], "รหัสผ่านของคุณถูกเปลี่ยนแล้ว", "เปลี่ยนผ่านลิงก์ทางเมลมหาวิทยาลัย หากไม่ใช่คุณ กรุณาแจ้งผู้ดูแลระบบทันที",
                   url_for("auth.profile"))
            session.clear()
            flash("ตั้งรหัสผ่านใหม่แล้ว กรุณาเข้าสู่ระบบด้วยรหัสผ่านใหม่", "success")
            return redirect(url_for("auth.login"))
    resp = current_app.make_response(render_template("auth/reset_password.html", valid=True, masked=mask_email(r["email"])))
    resp.headers["Referrer-Policy"] = "same-origin"  # ไม่ให้ token ในลิงก์หลุดไปเว็บอื่น
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------- ยื่นคำขอลืมรหัสผ่าน (ผู้ดูแลสร้างรหัสชั่วคราว ระบบส่งไปที่อีเมลที่ลงทะเบียนไว้เท่านั้น) ----------
# ไม่รับอีเมลหรือเบอร์โทรจากผู้ขอ เพราะยังไม่ได้ยืนยันตัวตน ผู้แอบอ้างอาจกรอกของตัวเองได้
@bp.route("/password/forgot", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        u = _find_user(request.form.get("identifier"))
        if u and not repo().where("password_requests", user_id=u["id"], status="PENDING"):
            repo().add("password_requests", {"user_id": u["id"], "status": "PENDING", "created_at": now_iso()})
            audit("user.forgot_password", "user", u["id"], actor_id=None)
            admins = [a["id"] for a in repo().all("users") if can_manage_account(a, u)]
            notify(admins, "มีคำขอลืมรหัสผ่าน", f"{display_name(u)} ({u.get('student_code') or u.get('email')})",
                   url_for("admin.user_edit", uid=u["id"]) + "#password")
        # ตอบเหมือนกันทุกกรณี เพื่อไม่บอกว่ามีบัญชีนี้ในระบบหรือไม่
        return render_template("auth/forgot_password.html", sent=True)
    return render_template("auth/forgot_password.html")


# ---------- รูปโปรไฟล์ ----------
def profile_photo_url(u):
    if not u or not u.get("photo_path"):
        return None
    return url_for("auth.my_photo", v=_hash(u["photo_path"])[:8])


@bp.route("/profile/photo")
@login_required
def my_photo():
    path = current_user().get("photo_path")
    if not path:
        abort(404)
    return Response(load_bytes(path), mimetype=mimetype_for(path), headers={"Cache-Control": "private, max-age=86400"})


def _save_photo(u, path):
    from .org import sync_profile_photo
    repo().update("users", u["id"], {"photo_path": path})
    sync_profile_photo(u, path)
    if u.get("photo_path"):
        delete_file(u["photo_path"])
    audit("user.photo", "user", u["id"], note="เปลี่ยนรูป" if path else "ลบรูป")


@bp.route("/logout", methods=["POST"])
def logout():
    presence.forget(session.get("uid"))
    session.clear()
    flash("ออกจากระบบแล้ว", "info")
    return redirect(url_for("public.home"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "contact":
            upd = {"phone": request.form.get("phone", "").strip(), "line_id": request.form.get("line_id", "").strip()}
            if request.form.get("gender") in ("M", "F"):
                upd["gender"] = request.form["gender"]
            repo().update("users", u["id"], upd)
            audit("user.update_contact", "user", u["id"])
            flash("บันทึกแล้ว", "success")
        elif action == "photo":
            try:
                blob, ext, ctype = validate_upload(request.files.get("photo"), images_only=True, allow_pdf=False)
                _save_photo(u, save_bytes("profile", blob, ext, ctype))
                flash("บันทึกรูปโปรไฟล์แล้ว", "success")
            except UploadError as e:
                flash(f"รูปโปรไฟล์: {e}", "danger")
        elif action == "photo_delete":
            _save_photo(u, None)
            flash("ลบรูปโปรไฟล์แล้ว", "info")
        elif action == "password":
            if not check_password_hash(u["password_hash"], request.form.get("old_password", "")):
                flash("รหัสผ่านเดิมไม่ถูกต้อง", "danger")
            elif len(request.form.get("new_password", "")) < 8:
                flash("รหัสผ่านใหม่ต้องยาวอย่างน้อย 8 ตัวอักษร", "danger")
            else:
                repo().update("users", u["id"], {"password_hash": generate_password_hash(request.form["new_password"]),
                                                 "must_change_password": False, "temp_password_at": None})
                audit("user.change_password", "user", u["id"])
                flash("เปลี่ยนรหัสผ่านแล้ว", "success")
            return redirect(url_for("auth.change_password"))
        return redirect(url_for("auth.profile"))
    program = repo().get("programs", u.get("program_code")) if u.get("program_code") else None
    consents = repo().where("consents", user_id=u["id"])
    holdings = repo().where("position_holders", user_id=u["id"])
    positions = {p["id"]: p for p in repo().all("positions")}
    return render_template("auth/profile.html", u=u, program=program, consents=consents,
                           holdings=holdings, positions=positions, current=user_holdings(u["id"]))


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    """ตั้งค่าครั้งแรก: seed ข้อมูลตั้งต้น และสร้างผู้ดูแลระบบคนแรก (ต้องมี SETUP_TOKEN)"""
    token = current_app.config.get("SETUP_TOKEN")
    if not token or request.values.get("token") != token:
        abort(404)
    has_admin = any("SYS_ADMIN" in (u.get("system_roles") or []) for u in repo().all("users"))
    if request.method == "POST":
        # สร้างผู้ดูแลระบบก่อน seed: ถ้า seed ช้าจนหมดเวลา บัญชียังอยู่ และรัน seed ซ้ำได้
        msg = "seed ข้อมูลตั้งต้นแล้ว"
        if not has_admin and request.form.get("email"):
            email = request.form["email"].strip().lower()
            if len(request.form.get("password", "")) < 8:
                flash("รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร", "danger")
                return redirect(url_for("auth.setup", token=token))
            uid = repo().add("users", {
                "email": email, "student_code": None, "first_name": request.form.get("first_name", "ผู้ดูแล"),
                "last_name": request.form.get("last_name", "ระบบ"), "account_type": "EXTERNAL", "status": "ACTIVE",
                "password_hash": generate_password_hash(request.form["password"]), **admin_fields(OWNER),
                "failed_logins": 0, "created_at": now_iso(),
            })
            audit("setup.create_admin", "user", uid, actor_id=uid)
            msg += " และสร้างผู้ดูแลระบบแล้ว"
        run_seed(int(request.form.get("year") or 2569))
        flash(msg, "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/setup.html", token=token, has_admin=has_admin)
