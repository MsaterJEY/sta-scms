"""ยอดเข้าชมเว็บไซต์: นับ 1 ครั้งต่อเบราว์เซอร์ต่อวัน เก็บเฉพาะจำนวน ไม่เก็บว่าใครเข้าหรือเปิดหน้าไหน

- เอกสารเดียว site_stats/visits = {total, days: {"2027-01-02": จำนวน}} การนับ 1 ครั้งใช้ 1 เขียน ไม่ต้องอ่าน
- เบราว์เซอร์เป็นผู้แจ้ง (app.js) จึงไม่นับโปรแกรมที่เก็บข้อมูลเว็บ และไม่เพิ่มงานให้การเปิดหน้า
- ตัวเลขที่แสดงอาจช้าได้ถึง db.CACHE_SECONDS
"""
from datetime import timedelta

from flask import Blueprint, current_app, session

from .db import repo
from .utils import now

bp = Blueprint("visits", __name__)
CHART_DAYS = 30


@bp.route("/api/visit", methods=["POST"])
def visit():
    today = now().strftime("%Y-%m-%d")
    if session.get("visit") != today:
        try:
            repo().bump("site_stats", "visits", {"total": 1, "days": {today: 1}})
            session["visit"] = today
        except Exception:  # นับไม่ได้ (เช่น โควตาเต็ม) ต้องไม่กระทบผู้ใช้
            current_app.logger.warning("visit not counted", exc_info=True)
    return "", 204


def summary():
    """{today, month, total, since, chart: [(วันที่, จำนวน)]} since = วันแรกที่เริ่มนับ"""
    doc = repo().get("site_stats", "visits") or {}
    days, t = doc.get("days") or {}, now()
    dates = [(t - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(CHART_DAYS - 1, -1, -1)]
    return {"today": days.get(dates[-1], 0), "month": sum(n for d, n in days.items() if d[:7] == dates[-1][:7]),
            "total": doc.get("total") or 0, "since": min(days) if days else None,
            "chart": [(d, days.get(d, 0)) for d in dates]}
