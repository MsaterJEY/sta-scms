"""ตั้งเจ้าของระบบ (ระดับสูงสุด มีได้ 1 คน) รันในเครื่องของเจ้าของโปรเจกต์เท่านั้น

ใช้ตั้งครั้งแรก หรือกู้คืนเมื่อเจ้าของเดิมเข้าระบบไม่ได้ เจ้าของเดิม (ถ้ามี) จะเหลือระดับผู้ดูแลที่มอบสิทธิ์ได้

  python scripts/set_owner.py --cred sta-scms-firebase-adminsdk-xxxx.json admin@example.com
  python scripts/set_owner.py --local admin@demo.local      (ทดสอบกับฐานข้อมูลไฟล์ LOCAL_DB_PATH)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def main():
    ap = argparse.ArgumentParser(description="ตั้งเจ้าของระบบ")
    ap.add_argument("identifier", help="อีเมล หรือรหัสนักศึกษา ของบัญชีที่จะเป็นเจ้าของระบบ")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--cred", help="ไฟล์ service account ของ Firebase (.json) เพื่อต่อฐานข้อมูลจริง")
    src.add_argument("--local", action="store_true", help="ใช้ฐานข้อมูลไฟล์ในเครื่อง (สำหรับทดสอบ)")
    ap.add_argument("--yes", action="store_true", help="ไม่ต้องถามยืนยัน")
    args = ap.parse_args()
    if args.cred:
        try:
            with open(args.cred, encoding="utf-8") as fh:
                os.environ["FIREBASE_CREDENTIALS"] = fh.read()
        except OSError as e:
            sys.exit(f"เปิดไฟล์ service account ไม่ได้: {e}")
    else:
        os.environ["FIREBASE_CREDENTIALS"] = ""

    from app import create_app
    from app.db import repo
    from app.rbac import ADMIN_LEVELS, GRANTOR, OWNER, admin_fields, admin_rank
    from app.services import audit, display_name

    app = create_app(**({"FIREBASE_CREDENTIALS": ""} if args.local else {}))
    with app.test_request_context():
        print("ฐานข้อมูล:", app.config.get("DB_BACKEND"))
        ident = args.identifier.strip()
        key = "student_code" if ident.isdigit() else "email"
        found = repo().where("users", **{key: ident.lower() if key == "email" else ident})
        if not found:
            sys.exit(f"ไม่พบบัญชี: {ident}")
        u = found[0]
        if u.get("status") != "ACTIVE":
            sys.exit("บัญชีนี้ถูกระงับอยู่ ตั้งเป็นเจ้าของไม่ได้")
        old = [o for o in repo().where("users", admin_level=OWNER) if o["id"] != u["id"]]
        print(f"บัญชี: {display_name(u)} · {u.get('email')} · ตอนนี้เป็น: {ADMIN_LEVELS[admin_rank(u)]}")
        for o in old:
            print(f"เจ้าของเดิม: {display_name(o)} · {o.get('email')} จะเหลือระดับ: {ADMIN_LEVELS[GRANTOR]}")
        if not args.yes and input("ตั้งบัญชีนี้เป็นเจ้าของระบบ? (y/N): ").strip().lower() not in ("y", "yes"):
            sys.exit("ยกเลิก")
        repo().update("users", u["id"], admin_fields(OWNER))
        for o in old:
            repo().update("users", o["id"], admin_fields(GRANTOR))
        audit("user.owner_set", "user", u["id"], actor_id=u["id"], note="ตั้งด้วยสคริปต์ในเครื่อง (scripts/set_owner.py)")
        print("ตั้งเจ้าของระบบแล้ว")


if __name__ == "__main__":
    main()
