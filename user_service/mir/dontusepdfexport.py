# mir/pdf_export.py
from io import BytesIO
from datetime import datetime
import os
import tempfile
import subprocess

from django.utils import timezone

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch
from reportlab.lib import utils
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
)
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.colors import lightgrey, black

try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    from PyPDF2 import PdfReader, PdfWriter


def _read_file(file_field) -> bytes:
    if not file_field:
        return b""
    f = file_field
    f.open("rb")
    try:
        return f.read()
    finally:
        f.close()


def _ext(name: str) -> str:
    return (os.path.splitext(name or "")[1] or "").lower()


def _is_pdf(name: str) -> bool:
    return _ext(name) == ".pdf"


def _is_image(name: str) -> bool:
    return _ext(name) in (".png", ".jpg", ".jpeg", ".webp")


def _is_office(name: str) -> bool:
    # add more if you want
    return _ext(name) in (".xlsx", ".xls", ".docx", ".doc", ".pptx", ".ppt")


def _safe_date(d):
    if not d:
        return ""
    if isinstance(d, datetime):
        try:
            return timezone.localtime(d).strftime("%d-%m-%Y %I:%M %p")
        except Exception:
            return d.strftime("%d-%m-%Y %I:%M %p")
    return str(d)


def _img_from_bytes(img_bytes, max_w, max_h):
    bio = BytesIO(img_bytes)
    img = utils.ImageReader(bio)
    iw, ih = img.getSize()
    if iw == 0 or ih == 0:
        return None

    scale = min(max_w / iw, max_h / ih)
    w = iw * scale
    h = ih * scale

    bio2 = BytesIO(img_bytes)
    return Image(bio2, width=w, height=h)


def _header_footer(canvas, doc, title=""):
    canvas.saveState()
    canvas.setFont("Helvetica", 9)
    canvas.drawString(30, 20, f"Generated on: {timezone.now().strftime('%d-%m-%Y %H:%M')}")
    canvas.drawRightString(A4[0] - 30, 20, f"Page {doc.page}")
    canvas.restoreState()


def _p(text, size=9):
    """Wrapped paragraph so long filenames don't overlap columns."""
    styles = getSampleStyleSheet()
    return Paragraph(
        (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        ParagraphStyle(
            "wrap",
            parent=styles["Normal"],
            fontSize=size,
            leading=size + 2,
            wordWrap="CJK",  # important for long tokens/filenames
        ),
    )


def _kv_table(rows):
    data = []
    for k, v in rows:
        data.append([_p(f"<b>{k}</b>", 9), _p(str(v or ""), 9)])

    table = Table(data, colWidths=[2.2 * inch, 4.8 * inch], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table


def _sign_block(title, name, sign_bytes, sign_date):
    items = [_p(f"<b>{title}</b>", 9)]
    items.append(_p(f"Name: {name or ''}", 9))
    items.append(_p(f"Date: {_safe_date(sign_date)}", 9))

    if sign_bytes:
        img = _img_from_bytes(sign_bytes, max_w=2.2 * inch, max_h=1.0 * inch)
        if img:
            items.append(Spacer(1, 6))
            items.append(img)

    t = Table([[i] for i in items], colWidths=[2.6 * inch])
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _xlsx_or_office_to_pdf_bytes(filename: str, file_bytes: bytes) -> bytes:
    """
    Converts office file to PDF via LibreOffice (soffice).
    Returns PDF bytes or b"".
    """
    if not file_bytes:
        return b""

    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, filename)
        with open(src, "wb") as f:
            f.write(file_bytes)

        # libreoffice creates output in same dir
        cmd = [
            "soffice",
            "--headless",
            "--nologo",
            "--nolockcheck",
            "--nodefault",
            "--norestore",
            "--convert-to", "pdf",
            "--outdir", td,
            src,
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        except Exception:
            return b""

        out_pdf = os.path.splitext(src)[0] + ".pdf"
        if not os.path.exists(out_pdf):
            # sometimes it keeps original name but .pdf
            alt = os.path.join(td, os.path.basename(os.path.splitext(filename)[0]) + ".pdf")
            if os.path.exists(alt):
                out_pdf = alt
            else:
                return b""

        try:
            with open(out_pdf, "rb") as f:
                return f.read()
        except Exception:
            return b""


def build_mir_pdf(mir, request=None, include_attachments: bool = True) -> bytes:
    base_pdf = BytesIO()

    doc = SimpleDocTemplate(
        base_pdf,
        pagesize=A4,
        rightMargin=28,
        leftMargin=28,
        topMargin=32,
        bottomMargin=36,
        title=f"MIR {mir.mir_number or mir.id}",
    )
    styles = getSampleStyleSheet()
    styles["Title"].alignment = TA_CENTER

    story = []

    ims_title = mir.ims_title or "INTEGRATED MANAGEMENT SYSTEM"
    report_title = mir.report_title or "MATERIAL INSPECTION REPORT"
    company_name = mir.company_name or ""

    story.append(Paragraph(f"<b>{ims_title}</b>", styles["Title"]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"<b>{report_title}</b>", styles["Title"]))
    if company_name:
        story.append(Spacer(1, 4))
        story.append(Paragraph(company_name, styles["Title"]))
    story.append(Spacer(1, 12))

    if mir.logo:
        try:
            logo_bytes = _read_file(mir.logo)
            logo_img = _img_from_bytes(logo_bytes, max_w=1.2 * inch, max_h=1.2 * inch)
            if logo_img:
                logo_tbl = Table([[logo_img]], colWidths=[A4[0] - 56], hAlign="RIGHT")
                logo_tbl.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "RIGHT")]))
                story.insert(0, logo_tbl)
        except Exception:
            pass

    story.append(Paragraph("<b>Basic Details</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Project ID", str(mir.project_id)),
        ("MIR No", mir.mir_number),
        ("Date", _safe_date(mir.date)),
        ("Location", mir.location),
        ("Source Type", mir.source_type),
        ("Status", mir.status),
    ]))
    story.append(Spacer(1, 12))

    # signatures
    story.append(Paragraph("<b>Signatures</b>", styles["Heading3"]))
    story.append(Spacer(1, 8))

    store_bytes = _read_file(mir.store_team_sign) if mir.store_team_sign else b""
    qc_bytes = _read_file(mir.qc_team_sign) if mir.qc_team_sign else b""
    pi_bytes = _read_file(mir.project_incharge_sign) if mir.project_incharge_sign else b""

    sign_tbl = Table([[
        _sign_block("Store Team", mir.store_team_name, store_bytes, mir.store_team_sign_date),
        _sign_block("QC Team", mir.qc_team_name, qc_bytes, mir.qc_team_sign_date),
        _sign_block("Project Incharge", mir.project_incharge_name, pi_bytes, mir.project_incharge_sign_date),
    ]], colWidths=[(A4[0] - 56) / 3] * 3)
    sign_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(sign_tbl)

    # attachments
    pdf_append_bytes = []

    if include_attachments:
        attachments = list(mir.attachments.all())
        if attachments:
            story.append(PageBreak())
            story.append(Paragraph("<b>Attachments</b>", styles["Heading2"]))
            story.append(Spacer(1, 10))

            att_rows = [[_p("Name", 9), _p("Description", 9), _p("File", 9), _p("Uploaded", 9)]]
            image_attachments = []

            for a in attachments:
                fname = getattr(a.file, "name", "") or ""
                basename = fname.split("/")[-1] if fname else ""
                display = a.name or basename or "Attachment"

                att_rows.append([
                    _p(display, 8),
                    _p(a.description or "", 8),
                    _p(basename, 8),
                    _p(_safe_date(a.created_at), 8),
                ])

                # append content as pages if possible
                try:
                    b = _read_file(a.file)
                except Exception:
                    b = b""

                if _is_pdf(fname) and b:
                    pdf_append_bytes.append(b)

                elif _is_office(fname) and b:
                    # ✅ convert excel/doc/ppt to pdf and append pages
                    converted = _xlsx_or_office_to_pdf_bytes(basename or "file", b)
                    if converted:
                        pdf_append_bytes.append(converted)

                elif _is_image(fname):
                    image_attachments.append(a)

            t = Table(att_rows, colWidths=[2.0*inch, 2.3*inch, 2.1*inch, 1.0*inch])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
                ("BOX", (0, 0), (-1, -1), 0.6, black),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]))
            story.append(t)
            story.append(Spacer(1, 14))

            # show image attachments
            if image_attachments:
                story.append(Paragraph("<b>Attachment Images</b>", styles["Heading3"]))
                story.append(Spacer(1, 8))

                grid, row = [], []
                per_row = 2
                for a in image_attachments:
                    try:
                        img_bytes = _read_file(a.file)
                        img = _img_from_bytes(img_bytes, max_w=3.2*inch, max_h=3.2*inch)
                        label = a.name or (getattr(a.file, "name", "").split("/")[-1])
                        cell = [img] if img else []
                        if label:
                            cell.append(Spacer(1, 4))
                            cell.append(_p(label, 9))
                        row.append(Table([[c] for c in cell], colWidths=[3.3*inch]))
                    except Exception:
                        row.append(_p("Attachment image load failed", 9))

                    if len(row) == per_row:
                        grid.append(row)
                        row = []

                if row:
                    while len(row) < per_row:
                        row.append("")
                    grid.append(row)

                story.append(Table(grid, colWidths=[(A4[0]-56)/2]*2))

    # build base
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    base_pdf_bytes = base_pdf.getvalue()

    # append converted/pdf attachments as pages
    if not pdf_append_bytes:
        return base_pdf_bytes

    writer = PdfWriter()
    reader_main = PdfReader(BytesIO(base_pdf_bytes))
    for p in reader_main.pages:
        writer.add_page(p)

    for pdf_bytes in pdf_append_bytes:
        try:
            r = PdfReader(BytesIO(pdf_bytes))
            for p in r.pages:
                writer.add_page(p)
        except Exception:
            continue

    out = BytesIO()
    writer.write(out)
    return out.getvalue()
