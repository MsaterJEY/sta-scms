"""หน้าหลักหลังล็อกอิน แจ้งเตือน และศูนย์รวมรายการรออนุมัติ"""
from datetime import timedelta

from flask import Blueprint, current_app, redirect, render_template, request, url_for

from .. import home
from ..db import repo
from ..rbac import can, current_user, login_required, user_holdings
from ..services import approval_state, approver_role_for
from ..utils import now, parse_dt

bp = Blueprint("dashboard", __name__, url_prefix="/app")


def pending_approvals_for(user):
    out = []
    for req in repo().all("approval_requests"):
        if req.get("status") not in ("PENDING",):
            continue
        if not approver_role_for(user, req):
            continue
        st = approval_state(req)
        if st["approved"]:
            continue
        mine_done = bool(set(approver_role_for(user, req)) <= st["approved_roles"])
        out.append({"req": req, "state": st, "mine_done": mine_done})
    out.sort(key=lambda x: x["req"].get("created_at", ""), reverse=True)
    return out


@bp.route("/")
@login_required
def index():
    u = current_user()
    activities_on = bool(current_app.config.get("ACTIVITIES_ENABLED"))
    approvals_n = 0
    if can("rec.approve") or can("eqp.self_approve") or (activities_on and can("act.approve")):
        approvals_n = len([x for x in pending_approvals_for(u) if not x["mine_done"]])
    my_hours = sum(float(h.get("hours") or 0) for h in repo().where("activity_hours", user_id=u["id"])) if activities_on else 0
    from .. import line
    line_banner = line.configured() and not u.get("line_banner_dismissed") and not line.link_of(u["id"])
    notes = sorted(repo().where("notifications", user_id=u["id"]), key=lambda n: n.get("created_at", ""), reverse=True)[:5]
    return render_template("dashboard/index.html", **home.overview(u, approvals_n), my_hours=my_hours, line_banner=line_banner,
                           notes=notes, holdings=user_holdings(u["id"]))


@bp.route("/notifications", methods=["GET", "POST"])
@login_required
def notifications():
    u = current_user()
    items = sorted(repo().where("notifications", user_id=u["id"]), key=lambda n: n.get("created_at", ""), reverse=True)
    if request.method == "POST":
        for n in items:
            if not n.get("is_read"):
                repo().update("notifications", n["id"], {"is_read": True})
        return redirect(url_for("dashboard.notifications"))
    return render_template("dashboard/notifications.html", items=items[:200])


PANEL_DAYS = 7


@bp.route("/notifications/panel")
@login_required
def notification_panel():
    """เนื้อในกล่องที่ไอคอนกระดิ่ง (app.js ดึงมาตอนกดเปิด) แสดงเฉพาะ 7 วันล่าสุด"""
    since = now() - timedelta(days=PANEL_DAYS)
    items = sorted(repo().where("notifications", user_id=current_user()["id"]), key=lambda n: n.get("created_at", ""), reverse=True)
    recent = [n for n in items if (parse_dt(n.get("created_at")) or since) > since]
    unread = sum(not n.get("is_read") for n in items)
    return render_template("dashboard/_note_panel.html", items=recent, unread=unread,
                           older_unread=unread - sum(not n.get("is_read") for n in recent))


@bp.route("/notifications/<nid>")
@login_required
def open_notification(nid):
    n = repo().get("notifications", nid)
    if not n or n["user_id"] != current_user()["id"]:
        return redirect(url_for("dashboard.notifications"))
    repo().update("notifications", nid, {"is_read": True})
    link = n.get("link") or url_for("dashboard.notifications")
    return redirect(link if link.startswith("/") else url_for("dashboard.notifications"))


@bp.route("/approvals")
@login_required
def approvals():
    u = current_user()
    items = pending_approvals_for(u)
    return render_template("dashboard/approvals.html", items=items)
