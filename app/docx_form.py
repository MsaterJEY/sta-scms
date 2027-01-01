"""เติมข้อมูลลงฟอร์ม Word ของสโมสร (app/assets/team_announcement.docx) โดยคงหน้าตาฟอร์มเดิม

ไฟล์ .docx คือ zip ของ XML จึงแก้เฉพาะข้อความใน word/document.xml ไม่ต้องใช้ไลบรารีเพิ่ม
ฟอร์ม 1 หน้ามีช่อง กิจกรรม / กอง / ฝ่าย และตารางรายชื่อ ถ้ามีหลายกองจะทำซ้ำทั้งหน้าต่อหนึ่งกอง/ฝ่าย
"""
import io
import os
import re
import zipfile
from xml.sax.saxutils import escape

TEMPLATE = os.path.join(os.path.dirname(__file__), "assets", "team_announcement.docx")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NBSP = "\u00a0"
RPR = re.compile(r"<w:rPr>.*?</w:rPr>", re.S)
RUN_TAB = re.compile(r"<w:r(?: [^>]*)?>(<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)<w:tab/></w:r>", re.S)


def _text(value):
    return escape(re.sub(r"[\x00-\x1f\ufffe\uffff]", " ", str(value or "")))


def _run(rpr, value):
    return f'<w:r>{rpr}<w:t xml:space="preserve">{_text(value)}</w:t></w:r>'


def _paragraph_of(xml, marker):
    """(เริ่ม, จบ) ของย่อหน้าที่มีข้อความ marker"""
    at = xml.index(marker)
    start = max(xml.rfind("<w:p ", 0, at), xml.rfind("<w:p>", 0, at))
    return start, xml.index("</w:p>", at) + len("</w:p>")


def _fill_dotted(xml, marker, value):
    """แทนเส้นประ (แท็บขีดเส้นใต้) ในย่อหน้าด้วยข้อความบนเส้นประ ไม่มีค่า = คงเส้นประว่างไว้ให้เขียนเอง"""
    if not value:
        return xml
    a, b = _paragraph_of(xml, marker)
    para = xml[a:b]
    first = RUN_TAB.search(para)
    new = para[:first.start()] + _run(first.group(1), NBSP * 3 + str(value) + NBSP * 3) + RUN_TAB.sub("", para[first.end():])
    return xml[:a] + new + xml[b:]


def _fill_row(row, values):
    cells = iter(values)

    def cell(m):
        tc = m.group(0)
        end = tc.rindex("</w:p>")
        return tc[:end] + _run(RPR.search(tc).group(0), next(cells)) + tc[end:]

    return re.sub(r"<w:tc>.*?</w:tc>", cell, row, flags=re.S)


def _page(body, title, division, unit, rows, until, first):
    at, end = body.index("<w:tbl>"), body.index("</w:tbl>")
    head, table, tail = body[:at], body[at:end], body[end:]
    head = _fill_dotted(head, ">กิจกรรม", title)
    head = _fill_dotted(head, ">กอง<", division)
    head = _fill_dotted(head, ">ฝ่าย<", unit)
    if not first:
        head = head.replace("<w:pPr>", "<w:pPr><w:pageBreakBefore/>", 1)
    trs = re.findall(r"<w:tr(?: [^>]*)?>.*?</w:tr>", table, re.S)
    top = trs[0].replace("<w:trPr>", "<w:trPr><w:tblHeader/>", 1)  # ตารางยาวเกินหน้า: พิมพ์หัวตารางซ้ำ
    table = table[:table.index(trs[0])] + top + "".join(_fill_row(trs[-1], r) for r in rows)
    if until:
        a, b = _paragraph_of(tail, ">หมายเหตุ<")
        rpr = RPR.search(tail[tail.index("<w:r", tail.index("</w:pPr>", a)):]).group(0)
        ppr = re.search(r"<w:pPr>.*?</w:pPr>", tail[a:b], re.S).group(0)
        tail = tail[:b] + f"<w:p>{ppr}{_run(rpr, 'สละสิทธิ์ได้ถึง: ' + until)}</w:p>" + tail[b:]
    return head + table + tail


def team_announcement(title, groups, until=""):
    """groups = [(ชื่อกองไม่มีคำว่า "กอง" นำหน้า, ชื่อฝ่าย, [[ลำดับ, รหัส, ชื่อ-สกุล, สาขา, หมายเหตุ], ...])] คืน bytes ของ .docx"""
    with zipfile.ZipFile(TEMPLATE) as src:
        files = {i.filename: src.read(i.filename) for i in src.infolist()}
    xml = files["word/document.xml"].decode("utf-8")
    a = xml.index("<w:body>") + len("<w:body>")
    b = xml.rindex("<w:sectPr")
    body = re.sub(r' w14:(?:paraId|textId)="[^"]*"', "", xml[a:b])
    pages = "".join(_page(body, title, d, u, rows, until, n == 0) for n, (d, u, rows) in enumerate(groups))
    ids = iter(range(1, 10 ** 6))  # รหัสรูปต้องไม่ซ้ำกันทั้งเอกสาร
    pages = re.sub(r'(<wp:docPr id=")\d+', lambda m: m.group(1) + str(next(ids)), pages)
    files["word/document.xml"] = (xml[:a] + pages + xml[b:]).encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
