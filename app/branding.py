"""โลโก้สโมสร: แสดงที่หัวเว็บ หน้าภาพรวม และเป็น favicon ของเว็บ (เปลี่ยนได้ที่หน้าจัดการหน้าแรก)

ไฟล์เดียวใช้ทุกที่ จึงเปลี่ยนครั้งเดียวได้ครบ ถ้ายังไม่เคยอัปโหลดใช้ static/img/logo-256.png
"""
import hashlib

from flask import request, url_for

from .db import repo

DOC = ("site_content", "branding")
DEFAULT_LOGO = "img/logo-256.png"


def logo_path():
    """ไฟล์โลโก้ที่อัปโหลดไว้ (None = ใช้โลโก้ตั้งต้น) อ่านฐานข้อมูลครั้งเดียวต่อหนึ่งหน้า"""
    if "sta.logo" not in request.environ:
        request.environ["sta.logo"] = (repo().get(*DOC) or {}).get("logo_path")
    return request.environ["sta.logo"]


def logo_url():
    """URL โลโก้พร้อมรุ่น (v) ที่เปลี่ยนเมื่อเปลี่ยนรูป เบราว์เซอร์จึงเห็นโลโก้และ favicon ใหม่ทันที"""
    path = logo_path()
    if not path:
        return url_for("static", filename=DEFAULT_LOGO)
    return url_for("public.logo", v=hashlib.md5(path.encode()).hexdigest()[:8])
