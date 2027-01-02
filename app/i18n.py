"""ภาษาอังกฤษของหน้าเว็บไซต์สโมสร (หน้าหลังเข้าสู่ระบบยังเป็นภาษาไทยทั้งหน้า)

วิธีใช้ในเทมเพลต
  {{ _('ข้อความไทย') }}            ใช้ข้อความไทยเป็นกุญแจ คำแปลอยู่ใน EN ด้านล่าง ถ้าไม่มีคำแปลจะแสดงภาษาไทย
  {{ _('มี {n} รายการ', n=3) }}     ข้อความที่มีค่าแทรก
  {{ loc(a, 'title') }}            เนื้อหาที่ทีมงานพิมพ์เอง: ใช้ช่อง title_en ถ้ากรอกไว้ ไม่งั้นใช้ข้อความไทย
เพิ่มหน้าใหม่ให้แปลได้: ใส่ endpoint ใน PAGES แล้วครอบข้อความด้วย _() (smoke test ตรวจว่าทุกข้อความมีคำแปล)
"""
from flask import has_request_context, request

COOKIE = "sta-lang"
# หน้าเว็บไซต์ที่แปลครบแล้ว (นอกจาก blueprint public ทั้งหมด) และใช้เฉพาะตอนแสดงแบบเว็บไซต์ ไม่มีแถบเมนูระบบ
PAGES = {"org.index", "calendar.index", "auth.login", "auth.register", "auth.parse_code",
         "auth.forgot_password", "auth.reset_password", "tickets.anon"}

EN_MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]

EN = {
    # ---------- ชื่อหน่วยงาน ----------
    "สโมสรนักศึกษา": "Student Club",
    "สโมสรนักศึกษาคณะวิทยาศาสตร์ เทคโนโลยีและการเกษตร": "Student Club, Faculty of Science Technology and Agriculture",
    "ระบบบริหารสโมสรนักศึกษา": "Student Club Management System", "ระบบสโมสร": "Club System",
    "แจ้งเตือน": "Notifications", "7 วันล่าสุด": "Last 7 days", "อ่านทั้งหมด": "Mark all as read", "ใหม่": "New",
    "ไม่มีแจ้งเตือนใน 7 วันที่ผ่านมา": "No notifications in the last 7 days",
    "มีที่ยังไม่อ่านเก่ากว่า 7 วันอีก {n} รายการ": "{n} unread from more than 7 days ago",
    "คณะวิทยาศาสตร์ เทคโนโลยีและการเกษตร": "Faculty of Science Technology and Agriculture",
    "มหาวิทยาลัยราชภัฏยะลา": "Yala Rajabhat University",
    "มหาวิทยาลัยราชภัฏยะลา 133 ถนนเทศบาล 3 ตำบลสะเตง อำเภอเมือง จังหวัดยะลา 95000":
        "Yala Rajabhat University, 133 Thetsaban 3 Road, Sateng, Mueang, Yala 95000",
    "© {year} สโมสรนักศึกษาคณะวิทยาศาสตร์ เทคโนโลยีและการเกษตร มหาวิทยาลัยราชภัฏยะลา":
        "© {year} Student Club, Faculty of Science Technology and Agriculture, Yala Rajabhat University",

    # ---------- หัวและท้ายเว็บ ----------
    "หน้าหลัก": "Home", "ข่าวประกาศ": "News", "ปฏิทิน": "Calendar", "โครงสร้างองค์กร": "Organization", "คำถามที่พบบ่อย": "FAQ",
    "สมัครสมาชิก": "Sign up", "เข้าสู่ระบบ": "Sign in", "ออกจากระบบ": "Sign out", "เมนู": "Menu",
    "ข้อมูลของฉัน": "My profile", "เปลี่ยนรหัสผ่าน": "Change password", "แจ้งเตือนทาง LINE": "LINE notifications",
    "หน้าเว็บไซต์สโมสร": "Club website", "ขนาดตัวอักษรและภาษา": "Text size and language",
    "ปรับขนาดตัวอักษร": "Text size", "ตัวอักษรเล็ก": "Small text", "ตัวอักษรปกติ": "Normal text", "ตัวอักษรใหญ่": "Large text",
    "เปลี่ยนภาษา": "Language", "ปิด": "Close",
    "ติดต่อเรา": "Contact us", "ติดตามข่าวสาร": "Follow us", "เว็บไซต์มหาวิทยาลัย": "University website",
    "โหมดพัฒนา: ใช้ฐานข้อมูลไฟล์ในเครื่อง (ยังไม่ได้ตั้งค่า FIREBASE_CREDENTIALS)":
        "Development mode: using a local file database (FIREBASE_CREDENTIALS is not set)",

    # ---------- กล่องถามก่อนเข้าระบบ ----------
    "ไปที่ {system}?": "Go to the {system}?",
    "คุณกำลังจะ": "You are about to ", "เพื่อใช้": " to use the ",
    "ซึ่งเป็นระบบสำหรับทีมงานสโมสรและนักศึกษาที่ใช้บริการสโมสร": ", which is for club staff and students who use club services.",
    "ระบบบริหารสโมสรนักศึกษาคณะวิทยาศาสตร์ฯ (STA-SCMS)": "Student Club Management System (STA-SCMS)",
    "ยืม-คืนอุปกรณ์": "Borrow equipment",
    "สมัครกรรมการ/อนุกรรมการ และทีมงานกิจกรรม": "Apply to be a committee member or activity staff",
    "ยื่นคำร้อง/ร้องเรียน และติดตามสถานะ": "Submit requests or complaints and track them",
    "งานของทีมงานสโมสรและผู้ดูแลระบบ": "Work for club staff and administrators",
    "ถ้าต้องการอ่านข่าวสารหรือดูข้อมูลสโมสร ไม่ต้องเข้าสู่ระบบ": "You can read news and club information without signing in.",
    "ใช่ ไปหน้าเข้าสู่ระบบ": "Yes, go to sign in", "ใช่ ไปหน้าสมัครสมาชิก": "Yes, go to sign up",
    "ไม่ใช่ ดูหน้าเว็บไซต์ต่อ": "No, stay on the website",

    # ---------- หน้าแรก ----------
    "แก้ไขส่วนนี้": "Edit this section", "สำรวจกิจกรรม": "Explore activities", "บริการนักศึกษา": "Student services",
    "ภาพกิจกรรม {n}": "Activity photo {n}", "ภาพที่ {n}": "Photo {n}", "พื้นที่สำหรับภาพกิจกรรมนักศึกษา": "Space for student activity photos",
    "บริการสำหรับนักศึกษา": "Student services",
    "บริการที่มีไอคอน": "Services with the", "ใช้งานผ่าน {system} (ต้องเข้าสู่ระบบ)": "icon are in the {system} (sign-in required)",
    "สมัครทีมงาน": "Join activity staff", "ภาพรวมของฉัน": "My overview", "ร้านค้าสโมสร": "Club shop", "ส่งคำร้องออนไลน์": "Online requests",
    "รับสมัครกรรมการ": "Join the committee", "จองใช้ห้อง": "Room booking", "ช่วยเหลือ": "Help", "ต้องเข้าสู่ระบบ": "Sign-in required",
    "ยอดเข้าชมเว็บไซต์": "Website visits", "เริ่มนับ {date}": "Counting since {date}", "เดือนนี้": "This month", "ยอดรวม": "All time",
    "ข่าวสารและประชาสัมพันธ์": "News and announcements", "ดูข่าวทั้งหมด": "View all news", "ข่าว": "News", "อ่านเพิ่มเติม": "Read more",
    "ยังไม่มีประกาศ": "No announcements yet", "กำลังเปิดรับสมัครทีมงานกิจกรรม": "Now recruiting activity staff",
    "ดูรายละเอียด {title}": "View details: {title}", "ปิดรับ {date}": "Closes {date}",
    "กำลังเปิดรับสมัครกรรมการ/อนุกรรมการ": "Now recruiting committee and subcommittee members",
    "ยังไม่มีรายการเปิดรับสมัคร": "No open applications",
    "ติดตามประกาศรับสมัครทีมงานและกรรมการได้ที่นี่": "Staff and committee openings will be posted here",
    "กำลังเปิดรับสมัคร": "Open for applications", "ทีมงานกิจกรรม": "Activity staff", "คณะกรรมการ": "Committee", "กรรมการ": "Committee members",
    "ทีมงาน": "Staff", "ไม่มีรายการในขณะนี้": "Nothing at the moment", "ประกาศ": "Notices", "ดูปฏิทินเต็ม": "View full calendar",
    "ถึง {date} ({n} วัน)": "Until {date} ({n} days)", "ยังไม่มีรายการใน 60 วันนี้": "Nothing in the next 60 days",
    "ภาพกิจกรรมที่ผ่านมา": "Past activities", "ดูทั้งหมด": "View all",
    # ข้อความส่วนหัวหน้าแรก (ใช้เมื่อยังไม่ได้กรอกช่องภาษาอังกฤษในหน้าจัดการหน้าแรก)
    "พื้นที่ของนักศึกษา": "A space for students",
    "ร่วมสร้างสรรค์กิจกรรม พัฒนาศักยภาพ\nเติบโตไปด้วยกันในรั้ว STA YRU": "Create activities, build your skills\nand grow together at STA YRU",
    "ร่วมสร้างสรรค์กิจกรรม พัฒนาศักยภาพ\nเติบโตไปด้วยกันในรั้ว YRU คณะวิทย์ของเรา":
        "Create activities, build your skills\nand grow together at our Science Faculty, YRU",
    "เชื่อมโยงข่าวสาร กิจกรรม และบริการสำหรับนักศึกษาทุกคน": "News, activities and services for every student",
    "เชื่อมโยงข่าวสาร กิจกรรม และบริการสำหรับนักศึกษาคณะวิทย์ทุกคน": "News, activities and services for every Science Faculty student",

    # ---------- เร็ว ๆ นี้ / ข้อผิดพลาด ----------
    "องค์กรและโครงสร้างสโมสร": "Club organization and structure",
    "บริการนี้กำลังจัดทำ จะเปิดให้ใช้งานเร็ว ๆ นี้": "This service is being prepared and will open soon.",
    "กลับหน้าหลัก": "Back to home", "คุณไม่มีสิทธิ์เข้าถึงหน้านี้": "You do not have access to this page.",
    "ไม่พบหน้าที่ต้องการ": "Page not found.", "ไฟล์ใหญ่เกินกำหนด": "The file is too large.",

    # ---------- ข่าว / FAQ ----------
    "ข่าวและประกาศ": "News and announcements", "ค้นหาข่าว": "Search news", "ทุกหมวด": "All categories", "ค้นหา": "Search",
    "ไม่พบข่าว": "No news found", "เผยแพร่ {date}": "Published {date}", "คัดลอกลิงก์": "Copy link", "คัดลอกลิงก์แล้ว": "Link copied",
    "รับสมัคร": "Recruitment", "กิจกรรม": "Activities",
    "คำถามที่พบบ่อย (FAQ)": "Frequently asked questions (FAQ)", "ค้นหาคำถาม": "Search questions", "ยังไม่มีคำถาม": "No questions yet",
    "ไม่พบคำตอบ?": "Can't find an answer?", "ส่งคำร้องถึงสโมสร": "Send a request to the club",
    "ทั่วไป": "General", "การรับสมัคร": "Applications", "คำร้อง": "Requests",

    # ---------- ปฏิทิน ----------
    "ปฏิทินกิจกรรม": "Activity calendar", "วันหยุดตามปฏิทินไทยและกิจกรรมของสโมสร": "Thai public holidays and club activities",
    "เดือนก่อนหน้า": "Previous month", "เดือนถัดไป": "Next month", "วันนี้": "Today", "รูปแบบการแสดงผล": "View",
    "ตารางเดือน": "Month", "กำลังจะมาถึง": "Upcoming", "รายการที่กำลังจะมาถึง": "Upcoming items", "ยังไม่มีรายการในช่วงนี้": "Nothing in this period",
    "แสดงถึงวันที่ {date}": "Showing items until {date}", "วันหยุด": "Holiday", "กิจกรรมที่รับทีมงาน": "Activity recruiting staff",
    "กิจกรรมอื่นของสโมสร": "Other club activity",
    "ปี {year} ยังไม่มีวันพระใหญ่ (มาฆบูชา วิสาขบูชา อาสาฬหบูชา เข้าพรรษา) เพราะต้องรอประกาศทางการ":
        "Major Buddhist holidays (Makha Bucha, Visakha Bucha, Asanha Bucha, Khao Phansa) are not shown for {year} yet because the official dates have not been announced.",
    "วันที่ {n}/{total}": "Day {n}/{total}", "เปิดรับทีมงาน": "Recruiting staff", "{date} มี {n} รายการ": "{date}, {n} items",
    "(วันนี้)": "(today)", "รายการของวัน": "Items for this day",
    "อา.": "Sun", "จ.": "Mon", "อ.": "Tue", "พ.": "Wed", "พฤ.": "Thu", "ศ.": "Fri", "ส.": "Sat",
    "วันขึ้นปีใหม่": "New Year's Day", "วันจักรี": "Chakri Memorial Day", "วันสงกรานต์": "Songkran Festival",
    "วันแรงงานแห่งชาติ": "Labour Day", "วันฉัตรมงคล": "Coronation Day",
    "วันเฉลิมพระชนมพรรษาสมเด็จพระราชินี": "H.M. Queen Suthida's Birthday",
    "วันเฉลิมพระชนมพรรษาพระบาทสมเด็จพระเจ้าอยู่หัว": "H.M. King Maha Vajiralongkorn's Birthday",
    "วันแม่แห่งชาติ": "National Mother's Day", "วันนวมินทรมหาราช": "King Bhumibol Adulyadej Memorial Day",
    "วันปิยมหาราช": "King Chulalongkorn Day", "วันพ่อแห่งชาติ": "National Father's Day", "วันรัฐธรรมนูญ": "Constitution Day",
    "วันสิ้นปี": "New Year's Eve", "วันมาฆบูชา": "Makha Bucha Day", "วันวิสาขบูชา": "Visakha Bucha Day",
    "วันอาสาฬหบูชา": "Asanha Bucha Day", "วันเข้าพรรษา": "Khao Phansa (Buddhist Lent) Day",
    "วันเข้าพรรษา / ชดเชยวันอาสาฬหบูชา": "Khao Phansa Day / Asanha Bucha Day (substitute)",
    "ยังไม่ระบุ": "To be announced",

    # ---------- โครงสร้างองค์กร ----------
    "รูป {name}": "Photo of {name}", "สาขา{name}": "{name}", "รหัสนักศึกษา {code}": "Student ID {code}", "ปีการศึกษา": "Academic year",
    "{site} · ปีการศึกษา {year}": "{site} · Academic year {year}", "ใส่ข้อมูล": "Edit data",
    "ผังโครงสร้างสโมสรนักศึกษา": "Student Club structure", "ผังโครงสร้างสโมสรนักศึกษา ปีการศึกษา {year}": "Student Club structure, academic year {year}",
    "เปิดรูปขนาดเต็ม": "Open full-size image", "ผังโครงสร้างบอร์ดบริหาร ปีการศึกษา {year}": "Executive board structure, academic year {year}",
    "ผังโครงสร้างบอร์ดบริหาร: {name} มีตำแหน่งขึ้นตรง {n} ตำแหน่ง": "Executive board structure: {name} with {n} positions reporting directly",
    "ยังไม่มีข้อมูลรายชื่อของปีการศึกษา {year}": "No member list for academic year {year} yet",
    "รายชื่อและรายละเอียด": "Members", "อาจารย์ที่ปรึกษา": "Advisors", "คณะกรรมการบริหารสโมสร": "Club executive board",
    "กรรมการและอนุกรรมการ": "Committee and subcommittee members", "อนุกรรมการ": "Subcommittee members",
    "กองบริหารและสัมพันธ์": "Administration and Relations Division", "กองกิจกรรม": "Activities Division", "กองสื่อ": "Media Division",
    "กองแผนและนโยบาย": "Planning and Policy Division", "กองเลขา": "Secretariat",
    "นายกสโมสร": "President", "เลขานุการนายก": "Secretary to the President", "เลขานุการ": "Secretary", "เหรัญญิก": "Treasurer",
    "อุปนายกฝ่ายบริหารและสัมพันธ์": "Vice President for Administration and Relations",
    "เลขาฝ่ายบริหารและสัมพันธ์": "Secretary, Administration and Relations",
    "หัวหน้าฝ่ายบุคลากร": "Head of Personnel", "หัวหน้าฝ่ายจัดหาทุน": "Head of Fundraising",
    "หัวหน้าฝ่ายอุปกรณ์และสถานที่": "Head of Equipment and Venues", "หัวหน้าฝ่ายสวัสดิการและพยาบาล": "Head of Welfare and First Aid",
    "อุปนายกฝ่ายกิจกรรม": "Vice President for Activities", "เลขาฝ่ายกิจกรรม": "Secretary, Activities",
    "หัวหน้าฝ่ายวิชาการและพิธีกร": "Head of Academics and MCs", "หัวหน้าฝ่ายกีฬาและนันทนาการ": "Head of Sports and Recreation",
    "หัวหน้าฝ่ายจิตอาสา": "Head of Volunteering", "หัวหน้าฝ่ายวัฒนธรรม": "Head of Culture",
    "อุปนายกฝ่ายยุทธศาสตร์สื่อ": "Vice President for Media Strategy", "เลขาฝ่ายยุทธศาสตร์สื่อ": "Secretary, Media Strategy",
    "เลขาฝ่ายประชาสัมพันธ์": "Secretary, Public Relations", "หัวหน้าฝ่ายสื่อ": "Head of Media", "ทีม Reels/คอนเทนต์": "Reels and Content Team",
    "หัวหน้าฝ่ายรูปภาพ": "Head of Photography", "หัวหน้าฝ่ายวิดีโอ": "Head of Video", "หัวหน้าฝ่ายแบนเนอร์": "Head of Banner Design",
    "อุปนายกฝ่ายแผนและนโยบาย": "Vice President for Planning and Policy",
    # สาขาวิชา
    "คณิตศาสตร์": "Mathematics", "คอมพิวเตอร์ศึกษา": "Computer Education", "วิทยาศาสตร์ทั่วไป": "General Science",
    "นวัตกรรมและธุรกิจอาหาร": "Food Innovation and Business", "เคมีประยุกต์": "Applied Chemistry", "ชีววิทยาประยุกต์": "Applied Biology",
    "เทคโนโลยีการผลิตพืชและธุรกิจเกษตร": "Plant Production Technology and Agribusiness",
    "วิทยาการคอมพิวเตอร์และเทคโนโลยีดิจิทัล": "Computer Science and Digital Technology",
    "จุลชีววิทยาทางการแพทย์และอุตสาหกรรม": "Medical and Industrial Microbiology", "ฟิสิกส์ประยุกต์": "Applied Physics",
    "เทคโนโลยีสารสนเทศ": "Information Technology", "การประกอบอาหารฮาลาลและโภชนาการ": "Halal Culinary Arts and Nutrition",
    "สัตวศาสตร์และธุรกิจปศุสัตว์": "Animal Science and Livestock Business", "พลังงานทดแทน": "Renewable Energy",

    # ---------- เข้าสู่ระบบ / สมัครสมาชิก ----------
    "คุณกำลังเข้าสู่ระบบเพื่อใช้ ระบบบริหารสโมสรนักศึกษาคณะวิทยาศาสตร์ฯ (STA-SCMS)":
        "You are signing in to the Student Club Management System (STA-SCMS)",
    "คุณกำลังสมัครสมาชิกเพื่อใช้ ระบบบริหารสโมสรนักศึกษาคณะวิทยาศาสตร์ฯ (STA-SCMS)":
        "You are signing up for the Student Club Management System (STA-SCMS)",
    "ระบบนี้สำหรับทีมงานสโมสรและนักศึกษาที่ใช้บริการ เช่น ยืม-คืนอุปกรณ์ สมัครกรรมการ/ทีมงาน และยื่นคำร้อง":
        "This system is for club staff and students who use club services, such as borrowing equipment, applying for committee or staff roles, and submitting requests.",
    "หน้าหลังเข้าสู่ระบบยังเป็นภาษาไทย": "Pages after you sign in are in Thai only for now.",
    "หน้าที่คุณเปิดอยู่ในระบบบริหารสโมสร กรุณาเข้าสู่ระบบก่อน": "The page you opened is in the management system. Please sign in first.",
    "ถ้าต้องการดูข่าวสารเท่านั้น": "Only here to read news?", "กลับหน้าเว็บไซต์สโมสร": "Back to the club website",
    "รหัสนักศึกษา หรืออีเมล": "Student ID or email", "รหัสผ่าน": "Password", "ยังไม่มีบัญชี?": "No account yet?", "ลืมรหัสผ่าน?": "Forgot password?",
    "สร้างบัญชีเพื่อใช้ {system}": "Create an account for the {system}", "มีบัญชีแล้ว?": "Already have an account?",
    "นักศึกษา มรย.": "YRU student", "บุคคลภายนอก": "External person", "รหัสนักศึกษา (9 หลัก)": "Student ID (9 digits)",
    "ระบบจะแยกสาขาและชั้นปีให้อัตโนมัติ": "Your program and year are detected automatically",
    "ชื่อ": "First name", "นามสกุล": "Last name", "อีเมล": "Email", "เบอร์โทร": "Phone", "LINE ID (ไม่บังคับ)": "LINE ID (optional)",
    "ใช้ตรวจเงื่อนไขตำแหน่งทีมงานที่จำกัดเพศ": "Used to check staff positions limited by gender",
    "เพศ": "Gender", "เลือกเพศ": "Select gender", "ชาย": "Male", "หญิง": "Female", "ไม่ประสงค์ระบุ": "Prefer not to say",
    "รหัสผ่าน (อย่างน้อย 8 ตัว)": "Password (at least 8 characters)", "ยืนยันรหัสผ่าน": "Confirm password",
    "การคุ้มครองข้อมูลส่วนบุคคล (PDPA)": "Personal data protection (PDPA)",
    "สโมสรนักศึกษาจะเก็บรหัสนักศึกษา ชื่อ เพศ สาขา ชั้นปี อีเมล เบอร์โทร และ LINE ID เพื่อใช้ยืนยันตัวตน จัดกลุ่มสิทธิ์ ตรวจเงื่อนไขการสมัครทีมงาน และติดต่อเรื่องการสมัคร การยืมอุปกรณ์ และคำร้อง":
        "The Student Club collects your student ID, name, gender, program, year, email, phone and LINE ID to verify your identity, set your access, check staff application conditions, and contact you about applications, equipment loans and requests.",
    "เบอร์โทรและ LINE ID จะเห็นเฉพาะผู้ที่ต้องติดต่อเท่านั้น ระบบเก็บเวลาเริ่มใช้และเวลาใช้งานล่าสุดเพื่อดูแลความปลอดภัย (ไม่เก็บว่าเปิดหน้าไหน) คุณขอดู แก้ไข หรือลบข้อมูลได้ผ่านผู้ดูแลระบบ":
        "Your phone and LINE ID are shown only to people who need to contact you. The system records when you started using it and when you were last active, for security (not which pages you open). You can ask an administrator to view, correct or delete your data.",
    "ข้าพเจ้ายินยอมให้เก็บและใช้ข้อมูลตามวัตถุประสงค์ข้างต้น": "I consent to the collection and use of my data for the purposes above",
    "กรุณาเลือกเพศ": "Please select a gender", "กรุณากรอกชื่อและนามสกุล": "Please enter your first and last name",
    "อีเมลไม่ถูกต้อง": "The email address is not valid", "อีเมลนี้ลงทะเบียนแล้ว": "This email is already registered",
    "รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร": "The password must be at least 8 characters", "ยืนยันรหัสผ่านไม่ตรงกัน": "The passwords do not match",
    "กรุณายินยอมให้เก็บและใช้ข้อมูลส่วนบุคคล": "Please consent to the collection and use of your personal data",
    "ระบบยังไม่เปิดให้บุคคลภายนอกลงทะเบียน": "Registration is not open to external people yet",
    "รหัสนักศึกษาต้องเป็นตัวเลข 9 หลัก": "The student ID must be 9 digits", "รหัสนักศึกษานี้ลงทะเบียนแล้ว": "This student ID is already registered",
    "บัญชีถูกล็อกชั่วคราวเนื่องจากใส่รหัสผ่านผิดหลายครั้ง กรุณาลองใหม่ภายหลัง":
        "This account is temporarily locked after several wrong passwords. Please try again later.",
    "รหัสนักศึกษา/อีเมล หรือรหัสผ่านไม่ถูกต้อง": "The student ID/email or password is incorrect", "บัญชีนี้ถูกระงับการใช้งาน": "This account is suspended",
    "ออกจากระบบแล้ว": "You have signed out", "ลงทะเบียนสำเร็จ": "Your account has been created",
    "ตั้งรหัสผ่านใหม่แล้ว": "Your new password is set",

    # ---------- ลืมรหัสผ่าน / ตั้งรหัสใหม่ ----------
    "ลืมรหัสผ่าน": "Forgot password", "รับคำขอแล้ว": "Request received",
    "ถ้าข้อมูลตรงกับบัญชีในระบบ ผู้ดูแลจะตรวจสอบและสร้างรหัสผ่านชั่วคราวให้ แล้วส่งไปที่อีเมลที่ลงทะเบียนไว้ (ตรวจกล่องจดหมายขยะด้วย)":
        "If the details match an account, an administrator will review it, create a temporary password and send it to your registered email (check your spam folder too).",
    "ถ้าใช้อีเมลนั้นไม่ได้แล้ว กรุณาติดต่อผู้ดูแลระบบด้วยตนเองพร้อมบัตรนักศึกษา":
        "If you can no longer use that email, please see an administrator in person with your student card.",
    "ผู้ดูแลจะสร้างรหัสผ่านชั่วคราวและส่งไปที่อีเมลที่ลงทะเบียนไว้ จากนั้นเข้าสู่ระบบเพื่อตั้งรหัสผ่านใหม่":
        "An administrator will create a temporary password and send it to your registered email. Then sign in to set a new password.",
    "รหัสนักศึกษา หรืออีเมลที่ลงทะเบียน": "Student ID or registered email", "ส่งคำขอ": "Send request", "กลับไปหน้าเข้าสู่ระบบ": "Back to sign in",
    "ตั้งรหัสผ่านใหม่": "Set a new password", "ยืนยันผ่าน {email} แล้ว": "Verified through {email}",
    "รหัสผ่านใหม่ (อย่างน้อย 8 ตัว)": "New password (at least 8 characters)", "ยืนยันรหัสผ่านใหม่": "Confirm new password",
    "บันทึกรหัสผ่านใหม่": "Save new password", "ลิงก์นี้หมดอายุหรือถูกใช้ไปแล้ว": "This link has expired or has already been used",
    "ขอลิงก์ใหม่": "Request a new link", "ไปหน้าเข้าสู่ระบบ": "Go to sign in",
    "ใช้เมลนี้ยืนยันครั้งแรก กรุณาเข้าสู่ระบบด้วยบัญชีของคุณก่อน แล้วระบบจะพาไปตั้งรหัสผ่านใหม่":
        "This is the first time this email is used for verification. Please sign in to your account first, then you can set a new password.",
    "รหัสผ่านสองช่องไม่ตรงกัน": "The two passwords do not match",
    "ตั้งรหัสผ่านใหม่แล้ว กรุณาเข้าสู่ระบบด้วยรหัสผ่านใหม่": "Your new password is set. Please sign in with it.",

    # ---------- ติดตามเรื่องนิรนาม ----------
    "ติดตามเรื่องนิรนาม": "Track an anonymous request",
    "ใช้รหัสติดตามและ PIN ที่ได้รับตอนส่งเรื่อง ไม่ต้องเข้าสู่ระบบ": "Use the tracking code and PIN you received. No sign-in needed.",
    "รหัสติดตาม": "Tracking code", "PIN 6 หลัก": "6-digit PIN", "เปิดดูเรื่อง": "View request",
    "ใส่ PIN ผิดหลายครั้งรหัสติดตามจะถูกล็อกชั่วคราว ถ้า PIN หาย ระบบกู้คืนให้ไม่ได้เพราะไม่ทราบว่าใครเป็นผู้ส่ง":
        "Several wrong PINs will lock the tracking code temporarily. A lost PIN cannot be recovered because the system does not know who sent the request.",
    "รหัสติดตามหรือ PIN ไม่ถูกต้อง": "The tracking code or PIN is incorrect",
    "ใส่ PIN ผิดหลายครั้ง รหัสติดตามนี้ถูกล็อกชั่วคราว 15 นาที": "Too many wrong PINs. This tracking code is locked for 15 minutes.",
}
for _div in ("กองบริหารและสัมพันธ์", "กองกิจกรรม", "กองสื่อ", "กองแผนและนโยบาย", "กองเลขา"):
    EN["กรรมการ" + _div] = "Committee Member, " + EN[_div]
    EN["อนุกรรมการ" + _div] = "Subcommittee Member, " + EN[_div]

# ข้อความที่ app.js ใช้บนหน้าเว็บไซต์ (ส่งไปกับหน้าเฉพาะตอนแสดงภาษาอังกฤษ)
EN_JS = {
    "ยืนยัน": "Confirm", "ยกเลิก": "Cancel", "ตกลง": "OK",
    "กรุณาทำเครื่องหมายในช่องนี้": "Please tick this box", "กรุณาเลือกไฟล์": "Please choose a file", "กรุณาเลือกคำตอบ": "Please choose an option",
    "กรุณากรอกช่องนี้": "Please fill in this field", "รูปแบบอีเมลไม่ถูกต้อง": "The email format is not valid",
    "รูปแบบลิงก์ไม่ถูกต้อง": "The link format is not valid", "ค่าต้องไม่น้อยกว่า {n}": "The value must be at least {n}",
    "ค่าต้องไม่เกิน {n}": "The value must be at most {n}", "ต้องยาวอย่างน้อย {n} ตัวอักษร": "Must be at least {n} characters",
    "ข้อมูลไม่ถูกต้อง": "This value is not valid", "ยังกรอกข้อมูลไม่ครบ: {text}": "The form is not complete: {text}",
    "อัปเดตผลการค้นหาแล้ว": "Search results updated", "โหลดผลไม่สำเร็จ ลองใหม่อีกครั้ง": "Could not load the results. Please try again.",
    "รหัสนักศึกษา 9 หลัก": "9-digit student ID", "รูปแบบไม่ถูกต้อง": "The format is not valid",
    "นักศึกษาคณะวิทยาศาสตร์ฯ": "Science Faculty student", "นักศึกษา มรย. ต่างคณะ": "YRU student from another faculty",
    "ชั้นปี {n}": "Year {n}", "ปีเข้า {n}": "Admitted {n}", "(รอผู้ดูแลตรวจสาขา)": "(program to be checked by an administrator)",
    "ใช่ ไปหน้าสมัครสมาชิก": "Yes, go to sign up", "ใช่ ไปหน้าเข้าสู่ระบบ": "Yes, go to sign in",
    "คัดลอกแล้ว": "Copied", "โหลดแจ้งเตือนไม่สำเร็จ ลองใหม่อีกครั้ง": "Could not load notifications. Please try again.", "มีการแจ้งเตือนใหม่": "You have a new notification",
    "เปลี่ยนภาษา? ข้อมูลที่กรอกค้างไว้จะหาย": "Change language? What you have typed will be lost", "เปลี่ยนภาษา": "Change language",
}


def available():
    """หน้านี้มีภาษาอังกฤษหรือไม่ (ใช้ตัดสินว่าจะแสดงปุ่ม TH/EN ไหม)"""
    if not has_request_context():
        return False
    ok = request.environ.get("sta.i18n")
    if ok is None:
        ep = request.endpoint
        if ep == "calendar.index":  # ผู้ที่เข้าสู่ระบบแล้วเห็นปฏิทินในหน้าตาของระบบ ซึ่งยังเป็นภาษาไทย
            from .rbac import current_user
            ok = not current_user()
        elif ep == "dashboard.notification_panel":  # กล่องแจ้งเตือนเปิดจากหน้าเว็บไซต์ (?site=1) หรือจากหน้าระบบ
            ok = bool(request.args.get("site"))
        else:
            ok = ep is None or ep.split(".")[0] == "public" or ep in PAGES
        request.environ["sta.i18n"] = ok
    return ok


def lang():
    return "en" if available() and request.cookies.get(COOKIE) == "en" else "th"


def t(text, **values):
    """ข้อความตามภาษาของหน้า ไม่มีคำแปลคืนข้อความไทยเดิม"""
    if text and lang() == "en":
        text = EN.get(text) or EN.get(str(text).replace("\r\n", "\n").strip()) or text
    return text.format(**values) if values else text


def loc(obj, field):
    """เนื้อหาที่ทีมงานพิมพ์เอง: ภาษาอังกฤษใช้ช่อง <field>_en ถ้ากรอกไว้"""
    obj = obj or {}
    return (lang() == "en" and obj.get(field + "_en")) or t(obj.get(field))


def holiday(name):
    """ชื่อวันหยุด รวมวันชดเชยที่ระบบคำนวณเอง"""
    if lang() == "en" and name.startswith("ชดเชย"):
        return t(name[len("ชดเชย"):]) + " (substitute)"
    return t(name)


# ---------- วันที่ ----------
def months(thai, short=False):
    """รายชื่อเดือน (ช่องที่ 0 ว่าง) ตามภาษาของหน้า"""
    return [m[:3] if short else m for m in EN_MONTHS] if lang() == "en" else thai


def year(y):
    """ปี ค.ศ. -> ปีที่แสดง (ไทยใช้ พ.ศ.)"""
    return y if lang() == "en" else y + 543


def academic_year(y):
    """ปีการศึกษาเก็บเป็น พ.ศ. ภาษาอังกฤษแสดง ค.ศ."""
    return int(y) - 543 if lang() == "en" else y


def date(value, with_time=True):
    from .utils import TZ, parse_dt, thai_date
    dt = parse_dt(value)
    if not dt or lang() != "en":
        return thai_date(value, with_time=with_time)
    dt = dt.astimezone(TZ)
    return f"{dt.day} {EN_MONTHS[dt.month][:3]} {dt.year}" + (f", {dt:%H:%M}" if with_time else "")


def init_app(app):
    app.jinja_env.globals.update(_=t, loc=loc, year_label=year, academic_year=academic_year)
    app.jinja_env.filters["thaidate"] = date
    app.jinja_env.filters["thaiday"] = lambda v: date(v, with_time=False)

    @app.context_processor
    def inject():
        en = lang() == "en"
        return {"lang": "en" if en else "th", "has_english": available(), "JS_TEXT": EN_JS if en else None}
