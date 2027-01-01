"""ตั้งรหัสผ่านใหม่ให้บัญชีผู้ใช้ (เช่น admin ที่ลืมรหัสผ่าน) และปลดล็อกบัญชี

รันในเครื่องของผู้ดูแลเท่านั้น รหัสผ่านใหม่พิมพ์ใน terminal แบบซ่อนตัวอักษร ไม่ต้องใส่ในคำสั่ง

ใช้งาน (ฐานข้อมูลจริงบน Firestore ใช้ไฟล์ service account ที่เก็บไว้ในเครื่อง):
  python scripts/reset_password.py --cred sta-scms-firebase-adminsdk-xxxx.json --list-admins
  python scripts/reset_password.py --cred sta-scms-firebase-adminsdk-xxxx.json admin@example.com
  python scripts/reset_password.py --cred sta-scms-firebase-adminsdk-xxxx.json 406765001

ทดสอบกับฐานข้อมูลไฟล์ในเครื่อง (LOCAL_DB_PATH) ให้ใส่ --local แทน --cred
"""
import argparse
import getpass
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

MIN_LEN = 8


def main():
    ap = argparse.ArgumentParser(description="ตั้งรหัสผ่านใหม่และปลดล็อกบัญชีผู้ใช้")
    ap.add_argument("identifier", nargs="?", help="อีเมล หรือรหัสนักศึกษา ของบัญชีที่จะตั้งรหัสผ่านใหม่")
    ap.add_argument("--cred", help="ไฟล์ service account ของ Firebase (.json) เพื่อต่อฐานข้อมูลจริง")
    ap.add_argument("--local", action="store_true", help="ใช้ฐานข้อมูลไฟล์ในเครื่องแทน Firestore (สำหรับทดสอบ)")
    ap.add_argument("--list-admins", action="store_true", help="แสดงบัญชีผู้ดูแลระบบทั้งหมด (กรณีจำอีเมลไม่ได้)")
    ap.add_argument("--yes", action="store_true", help="ไม่ต้องถามยืนยัน")
    args = ap.parse_args()

    if args.cred:
        try:
            with open(args.cred, encoding="utf-8") as fh:
                os.environ["FIREBASE_CREDENTIALS"] = fh.read()
        except OSError as e:
            sys.exit(f"เปิดไฟล์ service account ไม่ได้: {e}")
    elif not os.environ.get("FIREBASE_CREDENTIALS") and not args.local:
        sys.exit("ยังไม่ได้ระบุฐานข้อมูล: ใส่ --cred <ไฟล์ service account .json> เพื่อแก้ข้อมูลจริง หรือ --local เพื่อทดสอบในเครื่อง")
    if args.local:
        os.environ["FIREBASE_CREDENTIALS"] = ""
    if not args.identifier and not args.list_admins:
        ap.error("ระบุอีเมลหรือรหัสนักศึกษา หรือใช้ --list-admins")

    from werkzeug.security import generate_password_hash

    from app import create_app
    from app.db import repo
    from app.rbac import ADMIN_LEVELS, admin_rank
    from app.services import audit

    app = create_app(**({"FIREBASE_CREDENTIALS": ""} if args.local else {}))
    with app.test_request_context():
        print("ฐานข้อมูล:", app.config.get("DB_BACKEND"))
        if args.list_admins:
            admins = [u for u in repo().all("users") if "SYS_ADMIN" in (u.get("system_roles") or [])]
            if not admins:
                print("ไม่พบบัญชีผู้ดูแลระบบ (สร้างคนแรกได้ที่หน้า /setup?token=...)")
            for u in admins:
                print(f"  - {u.get('email') or u.get('student_code')}  ({u.get('first_name', '')} {u.get('last_name', '')}, {u.get('status')}) — {ADMIN_LEVELS[admin_rank(u)]}")
            if not args.identifier:
                return

        ident = args.identifier.strip()
        key = "student_code" if ident.isdigit() else "email"
        found = repo().where("users", **{key: ident.lower() if key == "email" else ident})
        if not found:
            sys.exit(f"ไม่พบบัญชี: {ident}")
        u = found[0]
        roles = ", ".join(u.get("system_roles") or []) or "-"
        print(f"บัญชี: {u.get('first_name', '')} {u.get('last_name', '')} · {u.get('email') or u.get('student_code')} · สิทธิ์ระบบ: {roles} · สถานะ: {u.get('status')}")
        if u.get("status") != "ACTIVE":
            print("หมายเหตุ: บัญชีนี้ถูกระงับอยู่ ตั้งรหัสผ่านใหม่แล้วก็ยังเข้าระบบไม่ได้ จนกว่าจะเปิดใช้งานในหน้าบัญชีผู้ใช้")
        if not args.yes and input("ตั้งรหัสผ่านใหม่ให้บัญชีนี้? (y/N): ").strip().lower() not in ("y", "yes"):
            sys.exit("ยกเลิก")

        while True:
            pw = getpass.getpass(f"รหัสผ่านใหม่ (อย่างน้อย {MIN_LEN} ตัว, ตัวอักษรจะไม่แสดง): ")
            if len(pw) < MIN_LEN:
                print(f"รหัสผ่านต้องยาวอย่างน้อย {MIN_LEN} ตัวอักษร")
                continue
            if getpass.getpass("พิมพ์รหัสผ่านใหม่อีกครั้ง: ") != pw:
                print("รหัสผ่านสองครั้งไม่ตรงกัน ลองใหม่")
                continue
            break

        repo().update("users", u["id"], {"password_hash": generate_password_hash(pw), "failed_logins": 0, "locked_until": None})
        audit("user.password_reset", "user", u["id"], actor_id=u["id"], note="ตั้งรหัสผ่านใหม่ด้วยสคริปต์ในเครื่อง (scripts/reset_password.py)")
        print("ตั้งรหัสผ่านใหม่และปลดล็อกบัญชีแล้ว เข้าสู่ระบบด้วยรหัสผ่านใหม่ได้เลย")


if __name__ == "__main__":
    main()
