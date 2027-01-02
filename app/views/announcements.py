"""8.0 ประกาศและ FAQ (ANN-02..06, FAQ-01)"""
from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for

from .. import branding
from ..db import repo
from ..exports import dataset
from ..rbac import can, current_user, permission_required
from ..services import approval_state, audit, notify
from ..storage import UploadError, delete_file, load_bytes, mimetype_for, save_bytes, validate_upload
from ..utils import form_dt, now_iso, slugify
from .public import is_published

bp = Blueprint("announcements", __name__, url_prefix="/manage")


def _ann(aid):
    a = repo().get("announcements", aid)
    if not a:
        abort(404)
    return a


def results_blocked(a):
    """ANN-04 ประกาศผลคัดเลือกเผยแพร่ไม่ได้จนกว่าชุดผลอนุมัติครบ"""
    if not a.get("approval_request_id"):
        return False
    return not approval_state(repo().get("approval_requests", a["approval_request_id"]))["approved"]


def draft_only():
    """ทีมสื่อ (ann.draft): สร้าง/แก้ได้เฉพาะร่าง เผยแพร่ไม่ได้ (SRS v3 หัวข้อ 8)"""
    return not can("ann.manage")


@bp.route("/announcements")
@permission_required("ann.manage", "ann.draft")
def manage():
    st = request.args.get("status")
    items = sorted(repo().all("announcements"), key=lambda a: a.get("created_at", ""), reverse=True)
    if st:
        items = [a for a in items if a.get("status") == st]
    cats = {c["id"]: c for c in repo().all("announcement_categories")}
    for a in items:
        a["blocked"] = results_blocked(a)
        a["live"] = is_published(a)
    return render_template("ann/manage.html", items=items, cats=cats, status=st, draft_only=draft_only())


@bp.route("/announcements/new", methods=["GET", "POST"])
@bp.route("/announcements/<aid>/edit", methods=["GET", "POST"])
@permission_required("ann.manage", "ann.draft")
def form(aid=None):
    a = _ann(aid) if aid else None
    if a and draft_only() and a.get("status") != "DRAFT":
        abort(403)
    if request.method == "POST":
        f = request.form
        data = {"title": f.get("title", "").strip(), "body": f.get("body", ""),
                "title_en": f.get("title_en", "").strip(), "body_en": f.get("body_en", "").strip(), "category_id": f.get("category_id"),
                "is_pinned": bool(f.get("is_pinned")) and not draft_only(), "target_group": f.get("target_group", "ALL")}
        if not data["title"]:
            flash("กรุณาระบุหัวข้อ", "danger")
            return redirect(request.url)
        cover = request.files.get("cover")
        if cover and cover.filename:
            try:
                b, ext, ctype = validate_upload(cover, images_only=True, allow_pdf=False)
                data["cover_path"] = save_bytes("covers", b, ext, ctype)
            except UploadError as e:
                flash(str(e), "danger")
        if a:
            repo().update("announcements", aid, data)
        else:
            data.update({"slug": slugify(data["title"]), "status": "DRAFT", "publish_at": None,
                         "author_id": current_user()["id"], "source_type": None, "source_id": None,
                         "approval_request_id": None, "created_at": now_iso()})
            aid = repo().add("announcements", data)
        audit("announcement.save", "announcement", aid)
        flash("บันทึกแล้ว", "success")
        return redirect(url_for("announcements.form", aid=aid))
    cats = repo().all("announcement_categories")
    return render_template("ann/form.html", a=a, cats=cats, blocked=results_blocked(a) if a else False,
                           draft_only=draft_only())


@bp.route("/announcements/<aid>/status", methods=["POST"])
@permission_required("ann.manage")
def set_status(aid):
    a = _ann(aid)
    action = request.form.get("action")
    upd = {}
    if action in ("publish", "schedule"):
        if results_blocked(a):
            flash("ประกาศผลคัดเลือกเผยแพร่ไม่ได้จนกว่าชุดผลจะอนุมัติครบ", "danger")
            return redirect(url_for("announcements.form", aid=aid))
        if action == "publish":
            upd = {"status": "PUBLISHED", "publish_at": now_iso(), "published_by": current_user()["id"]}
        else:
            t = form_dt(request.form.get("publish_at"))
            if not t:
                flash("กรุณาระบุเวลาเผยแพร่", "danger")
                return redirect(url_for("announcements.form", aid=aid))
            upd = {"status": "SCHEDULED", "publish_at": t, "published_by": current_user()["id"]}
    elif action == "archive":
        upd = {"status": "ARCHIVED", "archived_at": now_iso()}
    elif action == "draft":
        upd = {"status": "DRAFT"}
    elif action == "pin":
        upd = {"is_pinned": not a.get("is_pinned")}
    else:
        abort(400)
    repo().update("announcements", aid, upd)
    audit(f"announcement.{action}", "announcement", aid, new=upd)
    if action == "publish":
        _notify_publish(repo().get("announcements", aid))
    flash("บันทึกแล้ว", "success")
    return redirect(url_for("announcements.manage"))


def _notify_publish(a):
    """ANN-05 แจ้งเตือนกลุ่มเป้าหมาย"""
    if a.get("notified"):
        return
    group = a.get("target_group", "ALL")
    users = [u for u in repo().all("users") if u.get("status") == "ACTIVE"]
    if group == "SCI":
        users = [u for u in users if u.get("account_type") == "SCI"]
    elif group == "NONE":
        users = []
    notify([u["id"] for u in users], a["title"], "", url_for("public.news_detail", slug=a["slug"]))
    repo().update("announcements", a["id"], {"notified": True})


@bp.route("/cover/<aid>")
def cover(aid):
    a = _ann(aid)
    if not a.get("cover_path") or not (is_published(a) or can("ann.manage") or can("ann.draft")):
        abort(404)
    return Response(load_bytes(a["cover_path"], keep=True), mimetype=mimetype_for(a["cover_path"]),
                    headers={"Cache-Control": "public, max-age=86400"})


def publish_scheduled():
    """งาน cron: เปลี่ยนสถานะประกาศที่ถึงเวลา และแจ้งเตือน"""
    n = 0
    for a in repo().where("announcements", status="SCHEDULED"):
        if is_published(a):
            repo().update("announcements", a["id"], {"status": "PUBLISHED"})
            _notify_publish(a)
            n += 1
    return n


# ---------- Banner หน้าแรก ----------
MAX_BANNERS = 8


def _safe_link(url):
    """ลิงก์ของ Banner: ภายในเว็บ (/...) หรือ https:// เท่านั้น"""
    url = (url or "").strip()
    return url if url.startswith("https://") or (url.startswith("/") and not url.startswith("//")) else ""


@bp.route("/banners", methods=["GET", "POST"])
@permission_required("admin.manage", "ann.manage", "site.manage")
def banners():
    from .public import banner_url, focus_of, home_hero, uploaded_banners
    rows = uploaded_banners(only_active=False)
    if request.method == "POST":
        f = request.form
        action = f.get("action")
        b = repo().get("home_banners", f.get("banner_id")) if f.get("banner_id") else None
        if action == "hero":
            old = repo().get("site_content", "home_hero") or {}
            try:
                dim = max(0, min(90, int(f.get("bg_dim") or 55)))
            except ValueError:
                dim = 55
            data = {"title": f.get("hero_title", "").strip()[:80], "lead": f.get("hero_lead", "").strip()[:200],
                    "sub": f.get("hero_sub", "").strip()[:200],
                    "title_en": f.get("hero_title_en", "").strip()[:80], "lead_en": f.get("hero_lead_en", "").strip()[:200],
                    "sub_en": f.get("hero_sub_en", "").strip()[:200], "bg_path": old.get("bg_path"),
                    "bg_dim": dim, **focus_of(f),
                    "updated_by": current_user()["id"], "updated_at": now_iso()}
            fs = request.files.get("hero_bg")
            ok = True
            if fs and fs.filename:
                try:
                    blob, ext, ctype = validate_upload(fs, images_only=True, allow_pdf=False)
                except UploadError as e:
                    flash(f"รูปพื้นหลัง: {e}", "danger")
                    ok = False
                else:
                    if old.get("bg_path"):
                        delete_file(old["bg_path"])
                    data["bg_path"] = save_bytes("banners", blob, ext, ctype)
            elif f.get("remove_bg") and old.get("bg_path"):
                delete_file(old["bg_path"])
                data["bg_path"] = None
            if ok:
                repo().set("site_content", "home_hero", data)
                audit("site.hero_update", "site_content", "home_hero")
                flash("บันทึกส่วนหัวหน้าแรกแล้ว", "success")
            return redirect(url_for("announcements.banners"))
        if action in ("logo", "logo_reset"):
            old = branding.logo_path()
            path = None
            if action == "logo":
                try:
                    path = save_bytes("branding", *validate_upload(request.files.get("logo"), images_only=True, allow_pdf=False))
                except UploadError as e:
                    flash(f"โลโก้: {e}", "danger")
                    return redirect(url_for("announcements.banners"))
            repo().set(*branding.DOC, {"logo_path": path, "updated_by": current_user()["id"], "updated_at": now_iso()})
            if old:
                delete_file(old)
            audit("site.logo_update" if path else "site.logo_reset", "site_content", "branding")
            flash("เปลี่ยนโลโก้และไอคอนบนแท็บเว็บแล้ว" if path else "กลับไปใช้โลโก้ตั้งต้นแล้ว", "success")
            return redirect(url_for("announcements.banners"))
        if action == "hero_reset":
            old = repo().get("site_content", "home_hero") or {}
            if old.get("bg_path"):
                delete_file(old["bg_path"])
            repo().delete("site_content", "home_hero")
            audit("site.hero_reset", "site_content", "home_hero")
            flash("คืนค่าส่วนหัวหน้าแรกเป็นค่าตั้งต้นแล้ว", "info")
            return redirect(url_for("announcements.banners"))
        if action == "add":
            files = [x for x in request.files.getlist("image") if x and x.filename]
            if not files:
                flash("กรุณาเลือกรูป", "danger")
            elif len(rows) + len(files) > MAX_BANNERS:
                flash(f"มี Banner ได้ไม่เกิน {MAX_BANNERS} รูป (ตอนนี้มี {len(rows)} รูป)", "danger")
            else:
                order = max([int(x.get("order") or 0) for x in rows] or [0])
                for fs in files:
                    try:
                        data, ext, ctype = validate_upload(fs, images_only=True, allow_pdf=False)
                    except UploadError as e:
                        flash(f"{fs.filename}: {e}", "danger")
                        continue
                    order += 1
                    bid = repo().add("home_banners", {
                        "file_path": save_bytes("banners", data, ext, ctype), "title": f.get("title", "").strip()[:120],
                        "link": _safe_link(f.get("link")), "order": order, "is_active": True, **focus_of(f),
                        "created_by": current_user()["id"], "created_at": now_iso()})
                    audit("banner.add", "home_banner", bid)
                    flash(f"เพิ่ม Banner แล้ว: {fs.filename}", "success")
        elif not b:
            abort(404)
        elif action == "save":
            repo().update("home_banners", b["id"], {"title": f.get("title", "").strip()[:120], "link": _safe_link(f.get("link")),
                                                    "is_active": bool(f.get("is_active")), **focus_of(f)})
            audit("banner.update", "home_banner", b["id"])
            flash("บันทึกแล้ว", "success")
        elif action in ("up", "down"):
            ids = [x["id"] for x in rows]
            i = ids.index(b["id"])
            k = i - 1 if action == "up" else i + 1
            if 0 <= k < len(ids):
                ids[i], ids[k] = ids[k], ids[i]
                for n, bid in enumerate(ids, start=1):
                    repo().update("home_banners", bid, {"order": n})
        elif action == "delete":
            delete_file(b["file_path"])
            repo().delete("home_banners", b["id"])
            audit("banner.delete", "home_banner", b["id"], old={"title": b.get("title")})
            flash("ลบ Banner แล้ว", "info")
        else:
            abort(400)
        return redirect(url_for("announcements.banners"))
    for x in rows:
        x["url"] = banner_url(x)
        x.update(focus_of(x))
    return render_template("ann/banners.html", rows=rows, max_banners=MAX_BANNERS, hero=home_hero(), has_logo=bool(branding.logo_path()))


# ---------- FAQ (FAQ-01) ----------
@bp.route("/faq", methods=["GET", "POST"])
@permission_required("faq.manage")
def faq_manage():
    if request.method == "POST":
        f = request.form
        action = f.get("action")
        if action == "save":
            data = {"category_id": f.get("category_id"), "question": f.get("question", "").strip(),
                    "answer": f.get("answer", ""), "question_en": f.get("question_en", "").strip(),
                    "answer_en": f.get("answer_en", "").strip(), "status": "PUBLISHED" if f.get("published") else "DRAFT",
                    "order": int(f.get("order") or 0), "updated_by": current_user()["id"], "updated_at": now_iso()}
            if f.get("faq_id"):
                repo().update("faqs", f["faq_id"], data)
            else:
                repo().add("faqs", data)
        elif action == "delete":
            repo().delete("faqs", f.get("faq_id"))
        elif action == "category" and f.get("name", "").strip():
            repo().add("faq_categories", {"name": f["name"].strip()})
        elif action == "category_rename" and f.get("name", "").strip() and repo().get("faq_categories", f.get("category_id")):
            repo().update("faq_categories", f["category_id"], {"name": f["name"].strip()[:60]})
        elif action == "category_delete":
            if repo().where("faqs", category_id=f.get("category_id")):
                flash("หมวดนี้ยังมีคำถามอยู่ ย้ายหรือลบคำถามก่อน", "danger")
                return redirect(url_for("announcements.faq_manage"))
            repo().delete("faq_categories", f.get("category_id"))
        audit(f"faq.{action}", "faq", f.get("faq_id"))
        flash("บันทึกแล้ว", "success")
        return redirect(url_for("announcements.faq_manage"))
    cats = repo().all("faq_categories")
    faqs = sorted(repo().all("faqs"), key=lambda x: (x.get("category_id") or "", x.get("order", 0)))
    edit = repo().get("faqs", request.args.get("edit")) if request.args.get("edit") else None
    return render_template("ann/faq_manage.html", cats=cats, faqs=faqs, edit=edit)


@dataset("announcement")
def ds_announcement(args):
    """คัดลอกข้อมูลดิบของประกาศรายการเดียว"""
    if not (can("ann.manage") or can("ann.draft")):
        abort(403)
    a = _ann(args.get("id"))
    cat = repo().get("announcement_categories", a.get("category_id")) or {}
    return "announcement", ["หัวข้อ", "หมวด", "เนื้อหา", "ลิงก์"], [[a["title"], cat.get("name"), a.get("body"),
                                                                     url_for("public.news_detail", slug=a["slug"], _external=True)]]
