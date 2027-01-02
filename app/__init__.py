"""STA-SCMS ระบบบริหารจัดการสโมสรนักศึกษาคณะวิทยาศาสตร์เทคโนโลยีและการเกษตร"""

from flask import Flask, make_response, render_template, request, session
from flask.sessions import SecureCookieSessionInterface
from flask_wtf.csrf import CSRFProtect
from werkzeug.exceptions import HTTPException

from .config import Config
from .db import init_repo, note_writes, quota_exceeded, repo

csrf = CSRFProtect()

SITE_NAME = "สโมสรนักศึกษาคณะวิทยาศาสตร์ เทคโนโลยีและการเกษตร"
SYSTEM_NAME = "ระบบบริหารสโมสรนักศึกษา"

# หน้าที่ใช้หน้าตาเว็บไซต์สโมสร (ไม่มีแถบเมนูระบบ) นอกจาก blueprint public ทั้งหมด
WEBSITE_ENDPOINTS = {"org.index", "auth.login", "auth.register", "auth.setup", "auth.forgot_password", "auth.reset_password", "tickets.anon"}
# เปิดได้โดยไม่ต้องเข้าสู่ระบบ: หน้าเว็บไซต์ รูปที่หน้าเว็บใช้ และ endpoint ที่ตรวจสิทธิ์เอง (webhook, cron, เรื่องนิรนาม)
OPEN_BLUEPRINTS = {"public", "static"}
OPEN_ENDPOINTS = WEBSITE_ENDPOINTS | {
    "static", "auth.parse_code", "auth.logout", "org.chart", "org.photo", "announcements.cover", "team.cover",
    "tickets.detail", "tickets.action", "line.webhook", "cron.daily", "calendar.index", "presence.ping", "visits.visit",
}


FAILED_PAGE = """<!doctype html><html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }}</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f5f9f6;color:#123b2b;font-family:Kanit,"Leelawadee UI",Tahoma,sans-serif}
main{max-width:30rem;margin:1rem;padding:2rem;text-align:center;background:#fff;border:1px solid #dce8e1;border-radius:1.25rem}h1{font-size:1.4rem;margin:0 0 .75rem}p{line-height:1.7;margin:.4rem 0}
small{color:#5d6f66}a{display:inline-block;margin-top:1rem;padding:.6rem 1.4rem;border-radius:.75rem;background:#07553b;color:#fff;text-decoration:none}</style></head>
<body><main><h1>{{ title }}</h1>
{% if quota %}<p>ระบบจะกลับมาใช้ได้อีกครั้งประมาณ <b>{{ back_th }}</b><br>ข้อมูลและใบสมัครที่ส่งสำเร็จแล้วยังอยู่ครบ</p><small lang="en">The site will be back at about {{ back_en }} (Thailand time).</small>
{% else %}<p>ระบบทำรายการนี้ไม่สำเร็จ กรุณาลองใหม่อีกครั้ง ถ้ายังไม่ได้ให้แจ้งผู้ดูแลระบบ</p><small lang="en">Something went wrong. Please try again.</small>{% endif %}
<br><a href="{{ home }}">ลองใหม่</a></main></body></html>"""


class SiteSession(SecureCookieSessionInterface):
    """รูปที่ให้เครือข่าย Vercel เก็บไว้เหมือนกันทุกคน จึงไม่ผูกกับ cookie (ถ้ามี Vary: Cookie จะเก็บร่วมกันไม่ได้)"""

    def save_session(self, app, session, response):
        if "Vercel-CDN-Cache-Control" in response.headers and not session.modified:
            return
        super().save_session(app, session, response)


def create_app(config_object=Config, **overrides):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_object)
    app.config.update(overrides)
    app.session_interface = SiteSession()
    csrf.init_app(app)
    init_repo(app)

    from . import branding, exports, i18n, presence, rbac, utils, visits
    from .services import display_name
    from .views import (activities, admin, announcements, auth, calendar, cron, dashboard, documents, equipment,
                        public, recruitment, reports, team, tickets)
    from .views import line as line_view
    from .views import join, org, rights, roster, team_announce  # noqa: F401 (team_announce เพิ่ม route ให้ team.bp)

    for mod in (public, auth, dashboard, admin, recruitment, activities, team, equipment, tickets,
                announcements, calendar, documents, reports, cron, line_view, org, roster, join, rights):
        app.register_blueprint(mod.bp)
    app.register_blueprint(roster.members_bp)
    app.register_blueprint(presence.bp)
    app.register_blueprint(visits.bp)
    csrf.exempt(line_view.webhook)  # LINE เรียกเข้ามาเอง ตรวจด้วยลายเซ็นแทน CSRF
    app.register_blueprint(exports.bp)
    csrf.exempt(cron.bp)

    i18n.init_app(app)  # รวมตัวกรองวันที่ thaidate / thaiday
    app.jinja_env.filters["inputdt"] = utils.input_dt
    app.jinja_env.filters["uname"] = display_name
    app.jinja_env.filters["extract"] = lambda key, mapping: mapping.get(key, key)

    @app.before_request
    def system_gate():
        """แยก 2 ระบบ: หน้าเว็บไซต์สโมสร (ใครก็ดูได้) กับระบบบริหารสโมสร (ต้องเข้าสู่ระบบ)"""
        ep = request.endpoint
        if ep is None or ep in OPEN_ENDPOINTS or ep.split(".")[0] in OPEN_BLUEPRINTS:
            return None
        u = rbac.current_user()
        if not u:
            return rbac._to_login()
        if u.get("must_change_password") and ep not in ("auth.new_password", "auth.logout"):
            from flask import redirect, url_for
            return redirect(url_for("auth.new_password", next=request.full_path if request.method == "GET" else None))
        return None

    app.before_request(presence.touch)

    @app.context_processor
    def inject():
        u = rbac.current_user()
        ep = request.endpoint or ""
        unread = 0
        if u:
            unread = repo().count("notifications", user_id=u["id"], is_read=False)
        return {
            "me": u,
            "my_photo": auth.profile_photo_url(u),
            "my_roles": rbac.roles(),
            "activities_on": bool(app.config.get("ACTIVITIES_ENABLED")),
            "can": rbac.can,
            "has_role": rbac.has_role,
            "ROLE_LABELS": rbac.ROLE_LABELS,
            "unread_count": unread,
            "visits": visits.summary,
            "db_backend": app.config.get("DB_BACKEND"),
            "STATUS": STATUS_LABELS,
            "footer_year": utils.now().year,
            # web = หน้าเว็บไซต์สโมสร, system = ระบบบริหารสโมสร (มีแถบเมนูด้านข้าง)
            "site_mode": "system" if u and ep and ep not in WEBSITE_ENDPOINTS and ep.split(".")[0] != "public" else "web",
            "SITE_NAME": SITE_NAME,
            "SYSTEM_NAME": SYSTEM_NAME,
            "logo_url": branding.logo_url,
        }

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, message="คุณไม่มีสิทธิ์เข้าถึงหน้านี้"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="ไม่พบหน้าที่ต้องการ"), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("error.html", code=413, message="ไฟล์ใหญ่เกินกำหนด"), 413

    @app.errorhandler(Exception)
    def failed(e):
        """หน้าแจ้งปัญหาที่ไม่อ่านฐานข้อมูลเลย (หน้าปกติใช้ไม่ได้ถ้าฐานข้อมูลล่มหรือโควตาเต็ม)"""
        if isinstance(e, HTTPException):
            return e
        if app.testing and app.config.get("PROPAGATE_EXCEPTIONS") is not False:
            raise e
        quota = quota_exceeded(e)
        app.logger.exception("quota exceeded" if quota else "unhandled error")
        code = 503 if quota else 500
        if "text/html" not in request.headers.get("Accept", "text/html") and "*/*" not in request.headers.get("Accept", ""):
            return {"ok": False, "error": "unavailable"}, code
        back_th, back_en = utils.quota_back()
        resp = make_response(app.jinja_env.from_string(FAILED_PAGE).render(
            quota=quota, home="/", back_th=back_th, back_en=back_en,
            title="ขณะนี้มีผู้ใช้งานจำนวนมาก" if quota else "เกิดข้อผิดพลาด"), code)
        resp.headers["Cache-Control"] = "no-store"
        if quota:
            resp.headers["Retry-After"] = "600"
        return resp

    @app.after_request
    def remember_write(resp):
        """ผู้ที่เพิ่งบันทึกข้อมูลจะอ่านค่าสดช่วงหนึ่ง จึงเห็นผลทันที (ดู db.CachedRepo)"""
        if request.method not in ("GET", "HEAD", "OPTIONS") and session.get("uid") and request.endpoint not in ("presence.ping", "visits.visit", "auth.login"):
            note_writes()
        return resp

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    return app


STATUS_LABELS = {
    # ทั่วไป
    "DRAFT": ("ร่าง", "secondary"), "OPEN": ("เปิดรับ", "success"), "CLOSED": ("ปิดรับ", "dark"),
    "PENDING": ("รออนุมัติ", "warning"), "APPROVED": ("อนุมัติ", "success"), "REJECTED": ("ปฏิเสธ", "danger"),
    "CANCELLED": ("ยกเลิก", "secondary"), "RECONSIDER": ("รอพิจารณาใหม่", "warning"),
    # ใบสมัคร
    "SUBMITTED": ("ส่งแล้ว", "info"), "QUALIFIED": ("ผ่านคุณสมบัติ", "primary"), "UNQUALIFIED": ("ไม่ผ่านคุณสมบัติ", "danger"),
    "INTERVIEW": ("รอสัมภาษณ์", "info"), "IN_BATCH": ("รออนุมัติ", "warning"), "PASS": ("ผ่าน", "success"),
    "RESERVE": ("สำรอง", "info"), "FAIL": ("ไม่ผ่าน", "danger"), "CONFIRMED": ("ยืนยันแล้ว", "success"),
    "DECLINED": ("สละสิทธิ์", "secondary"), "APPOINTED": ("แต่งตั้งแล้ว", "success"),
    "SCREEN_PASS": ("ผ่านคัดกรอง", "primary"), "SCREEN_FAIL": ("ไม่ผ่านคัดกรอง", "danger"),
    "WORKING": ("ปฏิบัติงาน", "primary"), "DONE": ("เสร็จสิ้น", "success"), "ABSENT": ("ขาด", "danger"),
    "ANNOUNCED": ("ประกาศผลแล้ว", "success"),
    # อุปกรณ์
    "ISSUED": ("จ่ายแล้ว", "primary"), "PARTIAL_RETURNED": ("คืนบางส่วน", "info"), "RETURNED": ("คืนครบ", "success"),
    "AVAILABLE": ("ว่าง", "success"), "BORROWED": ("ถูกยืม", "primary"), "REPAIR": ("ซ่อม", "warning"),
    "LOST": ("สูญหาย", "danger"), "DISPOSED": ("ตัดจำหน่าย", "secondary"), "PAID": ("ชำระแล้ว", "success"),
    "WAIVED": ("ยกเว้น", "secondary"), "IN_PROGRESS": ("กำลังดำเนินการ", "info"), "COMPLETED": ("เสร็จแล้ว", "success"),
    # คำร้อง
    "CLAIMED": ("รับเรื่องแล้ว", "primary"), "WAITING_INFO": ("รอข้อมูลเพิ่ม", "warning"),
    "ANSWERED": ("ตอบกลับแล้ว", "info"),
    # ประกาศ
    "SCHEDULED": ("ตั้งเวลา", "info"), "PUBLISHED": ("เผยแพร่", "success"), "ARCHIVED": ("เก็บถาวร", "secondary"),
    # ผู้ใช้
    "ACTIVE": ("ใช้งาน", "success"), "SUSPENDED": ("ระงับ", "danger"), "ENDED": ("หมดวาระ", "secondary"),
}
