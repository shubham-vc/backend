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
from reportlab.lib.colors import lightgrey, black, whitesmoke

from xml.sax.saxutils import escape as xml_escape

# Try modern pypdf first, fallback PyPDF2
try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    from PyPDF2 import PdfReader, PdfWriter

# Excel fallback renderer (no libreoffice needed for .xlsx)
try:
    import openpyxl
except Exception:
    openpyxl = None


def _read_file(file_field) -> bytes:
    """Storage-safe read (works with local + S3-like storage)."""
    if not file_field:
        return b""
    f = file_field
    f.open("rb")
    try:
        return f.read()
    finally:
        f.close()


def _is_pdf(name: str) -> bool:
    return (name or "").lower().endswith(".pdf")


def _is_image(name: str) -> bool:
    n = (name or "").lower()
    return n.endswith(".png") or n.endswith(".jpg") or n.endswith(".jpeg") or n.endswith(".webp")


def _is_xlsx(name: str) -> bool:
    n = (name or "").lower()
    return n.endswith(".xlsx")


def _is_office_other(name: str) -> bool:
    n = (name or "").lower()
    # excel .xlsx handled separately via openpyxl
    return (
        n.endswith(".doc") or n.endswith(".docx") or
        n.endswith(".xls") or
        n.endswith(".ppt") or n.endswith(".pptx")
    )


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
    """Create reportlab Image from bytes with aspect ratio preserved."""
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
    canvas.drawRightString(A4[0] - 30, 20, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()


def _validate_pdf_bytes(b: bytes) -> bool:
    if not b:
        return False
    try:
        PdfReader(BytesIO(b), strict=False)
        return True
    except Exception:
        return False


def _writer_add_attachment(writer, filename: str, data: bytes):
    """
    Embed file inside PDF (Adobe Reader shows in attachments panel).
    Chrome usually DOES NOT show embedded attachments.
    """
    if not data:
        return
    safe = (filename or "attachment").replace("\n", " ").replace("\r", " ").strip()
    if len(safe) > 140:
        safe = safe[:140]
    try:
        writer.add_attachment(safe, data)
        return
    except Exception:
        pass
    try:
        writer.addAttachment(safe, data)  # very old PyPDF2 fallback
    except Exception:
        pass


def _find_lo_binary() -> str:
    # robust: some servers have `soffice`, some have `libreoffice`
    for cmd in ("soffice", "libreoffice"):
        try:
            subprocess.run([cmd, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            return cmd
        except Exception:
            continue
    return ""


def _convert_office_bytes_to_pdf_bytes(original_name: str, original_bytes: bytes) -> bytes:
    """
    Convert office bytes into PDF bytes using LibreOffice headless.
    Returns b"" if conversion fails.
    """
    if not original_bytes:
        return b""

    lo = _find_lo_binary()
    if not lo:
        return b""

    safe_name = (original_name or "file").replace("/", "_").replace("\\", "_")

    ext = os.path.splitext(safe_name.lower())[1]
    # Better filters (especially for excel)
    if ext in (".xls",):
        convert_to = "pdf:calc_pdf_Export"
    elif ext in (".ppt", ".pptx"):
        convert_to = "pdf:impress_pdf_Export"
    elif ext in (".doc", ".docx"):
        convert_to = "pdf:writer_pdf_Export"
    else:
        convert_to = "pdf"

    with tempfile.TemporaryDirectory(prefix="mir_lo_") as tmp:
        in_path = os.path.join(tmp, safe_name)
        with open(in_path, "wb") as f:
            f.write(original_bytes)

        out_dir = tmp
        profile_dir = os.path.join(tmp, "lo_profile")
        os.makedirs(profile_dir, exist_ok=True)

        cmd = [
            lo,
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            f"-env:UserInstallation=file://{profile_dir}",
            "--convert-to",
            convert_to,
            "--outdir",
            out_dir,
            in_path,
        ]

        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except Exception:
            return b""

        base = os.path.splitext(os.path.basename(in_path))[0]
        out_path = os.path.join(out_dir, f"{base}.pdf")
        if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
            return b""

        with open(out_path, "rb") as f:
            return f.read()


def _image_bytes_to_pdf_bytes(img_bytes: bytes, title: str = "") -> bytes:
    """Make a 1-page PDF from an image (so Chrome me as a page dikhe)."""
    if not img_bytes:
        return b""

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=32, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = []

    if title:
        story.append(Paragraph(f"<b>{xml_escape(title)}</b>", styles["Heading3"]))
        story.append(Spacer(1, 10))

    img = _img_from_bytes(img_bytes, max_w=(A4[0] - 56), max_h=(A4[1] - 120))
    if not img:
        return b""
    story.append(img)

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return buf.getvalue()


def _xlsx_bytes_to_pdf_bytes(xlsx_bytes: bytes, title: str = "Excel Attachment") -> bytes:
    """
    Render XLSX into PDF pages using openpyxl + reportlab (NO LibreOffice required).
    """
    if not xlsx_bytes or openpyxl is None:
        return b""

    wb = openpyxl.load_workbook(BytesIO(xlsx_bytes), data_only=True)

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=32, bottomMargin=36)
    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle("cell", parent=styles["Normal"], fontSize=7, leading=8)
    hdr_style = ParagraphStyle("hdr", parent=styles["Normal"], fontSize=8, leading=9)

    story = []
    story.append(Paragraph(f"<b>{xml_escape(title)}</b>", styles["Heading2"]))
    story.append(Spacer(1, 10))

    # Limits to avoid mega PDFs accidentally
    MAX_ROWS = 200
    MAX_COLS = 20

    for si, ws in enumerate(wb.worksheets):
        sheet_name = ws.title or f"Sheet {si+1}"

        story.append(Paragraph(f"<b>Sheet:</b> {xml_escape(sheet_name)}", styles["Heading3"]))
        story.append(Spacer(1, 6))

        max_row = min(ws.max_row or 1, MAX_ROWS)
        max_col = min(ws.max_column or 1, MAX_COLS)

        data = []
        header = []
        for c in range(1, max_col + 1):
            col_letter = openpyxl.utils.get_column_letter(c)
            header.append(Paragraph(xml_escape(col_letter), hdr_style))
        data.append(header)

        for r in range(1, max_row + 1):
            row = []
            for c in range(1, max_col + 1):
                v = ws.cell(row=r, column=c).value
                s = "" if v is None else str(v)
                if len(s) > 200:
                    s = s[:200] + "…"
                row.append(Paragraph(xml_escape(s), cell_style))
            data.append(row)

        usable_w = A4[0] - 56
        col_w = usable_w / max_col if max_col else usable_w
        t = Table(
            data,
            colWidths=[col_w] * max_col,
            repeatRows=1,
            hAlign="LEFT",
        )
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
            ("TEXTCOLOR", (0, 0), (-1, 0), black),
            ("BOX", (0, 0), (-1, -1), 0.5, black),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [whitesmoke, None]),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(t)
        story.append(PageBreak())

    if story and isinstance(story[-1], PageBreak):
        story.pop()

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return buf.getvalue()


# -----------------------------
# FORM-LIKE MIR LAYOUT
# -----------------------------

def _mini_kv(rows, styles, col_widths):
    """
    Nested key-value grid (form style).
    rows: list[(k, v)]
    """
    data = []
    for k, v in rows:
        data.append([
            Paragraph(f"<b>{xml_escape(str(k))}</b>", styles["cell_label"]),
            Paragraph(xml_escape(str(v)) if v not in (None, "") else "&nbsp;", styles["cell_value"]),
        ])
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _cell(label: str, value: str, style):
    v = xml_escape(str(value)) if value not in (None, "") else "&nbsp;"
    return Paragraph(f"<b>{xml_escape(label)}</b><br/>{v}", style)


def _sig_cell(title, name, sign_bytes, sign_date, styles, max_w, max_h):
    img = None
    if sign_bytes:
        img = _img_from_bytes(sign_bytes, max_w=max_w, max_h=max_h)

    rows = [
        [Paragraph(f"<b>{xml_escape(title)}</b>", styles["cell_label"])],
        [Paragraph(f"Name: {xml_escape(str(name or ''))}", styles["cell_value"])],
    ]
    if img:
        rows.append([img])
    rows.append([Paragraph(f"Date: {_safe_date(sign_date)}", styles["cell_value"])])

    t = Table(rows, colWidths=[max_w], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _mir_form_table(mir, styles, logo_img=None):
    """
    One master table (systematic form layout like your sample MIR).
    """
    usable_w = A4[0] - 56
    col_w = usable_w / 6.0
    col_widths = [col_w] * 6

    doc_no = getattr(mir, "doc_no", None) or "ADL/QA/MIR/IMF/07"
    ims_title = mir.ims_title or "INTEGRATED MANAGEMENT SYSTEM"
    report_title = mir.report_title or "MATERIAL INSPECTION REPORT"
    company_name = mir.company_name or ""

    header_center = Paragraph(
        f"<b>{xml_escape(ims_title)}</b><br/>"
        f"<b>{xml_escape(report_title)}</b><br/>"
        f"{xml_escape(company_name)}",
        styles["hdr_center"]
    )

    doc_cell = Paragraph(f"<b>DOC NO:</b> {xml_escape(str(doc_no))}", styles["cell_value"])

    # BASIC DETAILS (left nested), right = Location big box
    left_basic = _mini_kv([
        ("Date", _safe_date(getattr(mir, "date", None))),
        ("MIR No", getattr(mir, "mir_number", "") or ""),
        ("Manufacturer Name", getattr(mir, "manufacturer_name", "") or ""),
        ("Certificate No", getattr(mir, "certificate_no", "") or ""),
        ("Certificate Date", _safe_date(getattr(mir, "certificate_date", None))),
    ], styles, col_widths=[col_w * 1.5, col_w * 1.5])

    right_location = _cell("Location", getattr(mir, "location", "") or "", styles["cell_big"])

    # MATERIAL 3 blocks
    mat_id = _cell("Material ID", getattr(mir, "material_id", "") or "", styles["cell_big"])
    mat_name = _cell("Material Name", getattr(mir, "material_name", "") or "", styles["cell_big"])
    mat_spec = _cell("Material Specification", getattr(mir, "material_specification", "") or "", styles["cell_big"])

    desc = _cell("Description of material", getattr(mir, "material_description", "") or "", styles["cell_big"])
    uniq = _cell("Material Unique ID / Serial / Type", getattr(mir, "material_unique_id", "") or "", styles["cell_big"])

    supplier_qc = _cell(
        "Supplier Internal Quality inspection Report No & Date",
        f"{getattr(mir,'supplier_qc_report_no','') or ''}  {_safe_date(getattr(mir,'supplier_qc_report_date', None))}",
        styles["cell_big"]
    )
    details_insp = _cell("Details of Inspection", getattr(mir, "details_of_inspection", "") or "", styles["cell_big"])

    # COMPARISON TABLE (nested)
    cmp_data = [
        [
            Paragraph("<b>As per Supplier Test certificate</b>", styles["cell_label_center"]),
            "",
            "",
            Paragraph("<b>As per Actual Inspection</b>", styles["cell_label_center"]),
            "",
            "",
        ],
        [
            Paragraph("<b>Parameter Name</b>", styles["cell_label_center"]),
            Paragraph("<b>Min. Limit</b>", styles["cell_label_center"]),
            Paragraph("<b>Max. Limit</b>", styles["cell_label_center"]),
            Paragraph("<b>Actual Value</b>", styles["cell_label_center"]),
            Paragraph("<b>Min. Limit</b>", styles["cell_label_center"]),
            Paragraph("<b>Max. Limit</b>", styles["cell_label_center"]),
        ],
        [
            Paragraph(xml_escape(getattr(mir, "stc_parameter_name", "") or ""), styles["cell_value"]),
            Paragraph(xml_escape(str(getattr(mir, "stc_min_limit", "") or "")), styles["cell_value"]),
            Paragraph(xml_escape(str(getattr(mir, "stc_max_limit", "") or "")), styles["cell_value"]),
            Paragraph(xml_escape(str(getattr(mir, "inspection_actual_value", "") or "")), styles["cell_value"]),
            Paragraph(xml_escape(str(getattr(mir, "inspection_min_limit", "") or "")), styles["cell_value"]),
            Paragraph(xml_escape(str(getattr(mir, "inspection_max_limit", "") or "")), styles["cell_value"]),
        ],
        [
            Paragraph(f"<b>Doc Reference:</b> {xml_escape(getattr(mir,'stc_doc_reference','') or '')}", styles["cell_value"]),
            "",
            "",
            Paragraph(f"<b>Doc Reference:</b> {xml_escape(getattr(mir,'inspection_doc_reference','') or '')}", styles["cell_value"]),
            "",
            "",
        ],
    ]
    cmp_tbl = Table(cmp_data, colWidths=col_widths, hAlign="LEFT")
    cmp_tbl.setStyle(TableStyle([
        ("SPAN", (0, 0), (2, 0)),
        ("SPAN", (3, 0), (5, 0)),
        ("SPAN", (0, 3), (2, 3)),
        ("SPAN", (3, 3), (5, 3)),
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, 1), (-1, 1), lightgrey),
    ]))

    proc = _cell("Test for in Process compatibility", getattr(mir, "process_compatibility_test", "") or "", styles["cell_big"])
    other = _cell("Other test required to comply and application", getattr(mir, "other_required_tests", "") or "", styles["cell_big"])

    visual = _cell("Visual Test Result", getattr(mir, "visual_test_result", "") or "", styles["cell_big"])
    criteria = _cell("Criterial test Result", getattr(mir, "criteria_test_result", "") or "", styles["cell_big"])

    qty_left = _mini_kv([
        ("Total Qty", getattr(mir, "total_qty", "") or ""),
        ("Accepted Qty", getattr(mir, "accepted_qty", "") or ""),
        ("Rejected Qty", getattr(mir, "rejected_qty", "") or ""),
        ("Min Qty", getattr(mir, "min_qty", "") or ""),
        ("Max Qty", getattr(mir, "max_qty", "") or ""),
    ], styles, col_widths=[col_w * 1.2, col_w * 1.8])

    rej_right = _cell("Rejection Reason", getattr(mir, "rejection_reason", "") or "", styles["cell_big"])

    # SIGNATURES (3 blocks)
    store_bytes = _read_file(getattr(mir, "store_team_sign", None)) if getattr(mir, "store_team_sign", None) else b""
    qc_bytes = _read_file(getattr(mir, "qc_team_sign", None)) if getattr(mir, "qc_team_sign", None) else b""
    pi_bytes = _read_file(getattr(mir, "project_incharge_sign", None)) if getattr(mir, "project_incharge_sign", None) else b""

    sig_w = usable_w / 3.0 - 12
    sig_store = _sig_cell("Store Team", getattr(mir, "store_team_name", "") or "", store_bytes, getattr(mir, "store_team_sign_date", None),
                          styles, max_w=sig_w, max_h=0.9 * inch)
    sig_qc = _sig_cell("QC Team", getattr(mir, "qc_team_name", "") or "", qc_bytes, getattr(mir, "qc_team_sign_date", None),
                       styles, max_w=sig_w, max_h=0.9 * inch)
    sig_pi = _sig_cell("Project Incharge", getattr(mir, "project_incharge_name", "") or "", pi_bytes, getattr(mir, "project_incharge_sign_date", None),
                       styles, max_w=sig_w, max_h=0.9 * inch)

    sig_row_tbl = Table([[sig_store, sig_qc, sig_pi]], colWidths=[usable_w / 3.0] * 3, hAlign="LEFT")
    sig_row_tbl.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))

    # OUTER MASTER FORM TABLE
    data = [
        # Row 0: DOC | Header | Logo
        [doc_cell, "", header_center, "", "", logo_img if logo_img else Paragraph("", styles["cell_value"])],
        # Row 1: Basic | Location
        [left_basic, "", "", right_location, "", ""],
        # Row 2: Material row 3 blocks
        [mat_id, "", mat_name, "", mat_spec, ""],
        # Row 3: Description full
        [desc, "", "", "", "", ""],
        # Row 4: Unique full
        [uniq, "", "", "", "", ""],
        # Row 5: Supplier QC | Details
        [supplier_qc, "", "", details_insp, "", ""],
        # Row 6: Comparison nested full
        [cmp_tbl, "", "", "", "", ""],
        # Row 7: Process compatibility full
        [proc, "", "", "", "", ""],
        # Row 8: Other tests full
        [other, "", "", "", "", ""],
        # Row 9: Visual | Criteria
        [visual, "", "", criteria, "", ""],
        # Row 10: Qty | Rejection reason
        [qty_left, "", "", rej_right, "", ""],
        # Row 11: Signatures full (nested 3 columns)
        [sig_row_tbl, "", "", "", "", ""],
    ]

    outer = Table(data, colWidths=col_widths, hAlign="LEFT")
    outer.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.9, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),

        # spans for header row
        ("SPAN", (0, 0), (1, 0)),  # DOC cell across col0-1
        ("SPAN", (2, 0), (4, 0)),  # center header across col2-4

        # spans for basic row
        ("SPAN", (0, 1), (2, 1)),  # left basic col0-2
        ("SPAN", (3, 1), (5, 1)),  # location col3-5

        # material 3 blocks
        ("SPAN", (0, 2), (1, 2)),
        ("SPAN", (2, 2), (3, 2)),
        ("SPAN", (4, 2), (5, 2)),

        # full width rows
        ("SPAN", (0, 3), (5, 3)),
        ("SPAN", (0, 4), (5, 4)),

        # supplier row
        ("SPAN", (0, 5), (2, 5)),
        ("SPAN", (3, 5), (5, 5)),

        # comparison full row
        ("SPAN", (0, 6), (5, 6)),
        ("SPAN", (0, 7), (5, 7)),
        ("SPAN", (0, 8), (5, 8)),

        # visual/criteria
        ("SPAN", (0, 9), (2, 9)),
        ("SPAN", (3, 9), (5, 9)),

        # qty/rejection
        ("SPAN", (0, 10), (2, 10)),
        ("SPAN", (3, 10), (5, 10)),

        # signatures full
        ("SPAN", (0, 11), (5, 11)),

        # paddings
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    return outer


def build_mir_pdf(mir, request=None, include_attachments: bool = True) -> bytes:
    """
    FINAL Behavior (WIR-style for Chrome):
    - Main MIR pages (systematic form layout like sample)
    - ✅ Material Photos section + Material Images appended as PAGES
    - Attachments table
    - ✅ Attachment content as PAGES:
        - PDF -> appended pages
        - Images -> converted to 1-page PDF and appended
        - XLSX -> rendered to PDF pages (openpyxl) and appended
        - Other office -> libreoffice convert and append (if installed)
    - ✅ Also embeds original files inside PDF (Adobe attachment panel).
    """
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

    story = []

    # --- styles for form layout ---
    styles = getSampleStyleSheet()
    styles["Title"].alignment = TA_CENTER

    styles.add(ParagraphStyle("hdr_center", parent=styles["Normal"], alignment=TA_CENTER, fontSize=10, leading=12))
    styles.add(ParagraphStyle("cell_label", parent=styles["Normal"], fontSize=8, leading=9))
    styles.add(ParagraphStyle("cell_label_center", parent=styles["Normal"], fontSize=8, leading=9, alignment=TA_CENTER))
    styles.add(ParagraphStyle("cell_value", parent=styles["Normal"], fontSize=8, leading=10))
    styles.add(ParagraphStyle("cell_big", parent=styles["Normal"], fontSize=8, leading=10))

    # Logo image for right-top cell
    logo_img = None
    if getattr(mir, "logo", None):
        try:
            logo_bytes = _read_file(mir.logo)
            logo_img = _img_from_bytes(logo_bytes, max_w=1.1 * inch, max_h=1.1 * inch)
        except Exception:
            logo_img = None

    # ✅ MAIN FORM TABLE
    story.append(_mir_form_table(mir, styles, logo_img=logo_img))

    # Collect these (used later while writing final PDF)
    embedded_files = []              # list[(filename, bytes)]
    append_pdf_bytes_list = []       # list[pdf_bytes] -> appended as pages at END

    # If user says include_attachments=0 -> return only main form
    if not include_attachments:
        doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
        return base_pdf.getvalue()

    # -----------------------------
    # ✅ MATERIAL PHOTOS (MIRMaterialImage)
    # -----------------------------
    material_images = list(mir.material_images.all())
    if material_images:
        story.append(PageBreak())
        story.append(Paragraph("<b>Material Photos</b>", styles["Heading2"]))
        story.append(Spacer(1, 10))

        mat_rows = [["Caption", "File", "Uploaded"]]

        for mi in material_images:
            img_field = getattr(mi, "image", None)
            fname_full = getattr(img_field, "name", "") or ""
            fname_only = fname_full.split("/")[-1] if fname_full else ""
            caption = (getattr(mi, "caption", "") or "").strip()
            display = caption or fname_only or f"Material Image {getattr(mi, 'id', '')}"

            mat_rows.append([
                display,
                fname_only,
                _safe_date(getattr(mi, "created_at", None)),
            ])

            # Read bytes once
            try:
                img_bytes = _read_file(img_field)
            except Exception:
                img_bytes = b""

            # Embed original material image as attachment (Adobe panel)
            embedded_files.append((display or fname_only, img_bytes))

            # Append as PDF PAGES (Chrome / print friendly)
            if img_bytes and (_is_image(fname_only) or not fname_only):
                img_pdf = _image_bytes_to_pdf_bytes(img_bytes, title=f"{display}")
                if _validate_pdf_bytes(img_pdf):
                    append_pdf_bytes_list.append(img_pdf)

        mat_table = Table(mat_rows, colWidths=[2.6 * inch, 2.6 * inch, 1.8 * inch])
        mat_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
            ("BOX", (0, 0), (-1, -1), 0.6, black),
            ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        story.append(mat_table)
        story.append(Spacer(1, 12))

    # -----------------------------
    # ATTACHMENTS (MIRAttachment)
    # -----------------------------
    attachments = list(mir.attachments.all())
    if attachments:
        story.append(PageBreak())
        story.append(Paragraph("<b>Attachments</b>", styles["Heading2"]))
        story.append(Spacer(1, 10))

        att_rows = [["Name", "Description", "File", "Uploaded"]]

        for a in attachments:
            fname_full = getattr(a.file, "name", "") or ""
            fname_only = fname_full.split("/")[-1] if fname_full else ""
            display = (a.name or fname_only or "Attachment").strip()

            att_rows.append([
                display,
                getattr(a, "description", "") or "",
                fname_only,
                _safe_date(getattr(a, "created_at", None)),
            ])

            # read bytes once
            try:
                original_bytes = _read_file(a.file)
            except Exception:
                original_bytes = b""

            # embed original file (Adobe me show hoga)
            embedded_files.append((display or fname_only, original_bytes))

            # also append content as pages (Chrome-friendly)
            if not original_bytes:
                continue

            if _is_pdf(fname_only) and _validate_pdf_bytes(original_bytes):
                append_pdf_bytes_list.append(original_bytes)
                continue

            if _is_image(fname_only):
                img_pdf = _image_bytes_to_pdf_bytes(original_bytes, title=f"{display}")
                if _validate_pdf_bytes(img_pdf):
                    append_pdf_bytes_list.append(img_pdf)
                continue

            if _is_xlsx(fname_only):
                # Prefer openpyxl renderer (no server dependency)
                xpdf = _xlsx_bytes_to_pdf_bytes(original_bytes, title=f"{display}")
                if _validate_pdf_bytes(xpdf):
                    append_pdf_bytes_list.append(xpdf)
                    continue

                # fallback to libreoffice if openpyxl missing/fails
                converted_pdf = _convert_office_bytes_to_pdf_bytes(fname_only, original_bytes)
                if _validate_pdf_bytes(converted_pdf):
                    append_pdf_bytes_list.append(converted_pdf)
                continue

            if _is_office_other(fname_only):
                converted_pdf = _convert_office_bytes_to_pdf_bytes(fname_only, original_bytes)
                if _validate_pdf_bytes(converted_pdf):
                    append_pdf_bytes_list.append(converted_pdf)
                continue

        t = Table(att_rows, colWidths=[2.0 * inch, 2.6 * inch, 1.6 * inch, 1.2 * inch])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
            ("BOX", (0, 0), (-1, -1), 0.6, black),
            ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        story.append(t)
        story.append(Spacer(1, 12))

    # Build base pdf (reportlab)
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    base_pdf_bytes = base_pdf.getvalue()

    # ✅ Build final writer (embed + append pages)
    writer = PdfWriter()

    reader_main = PdfReader(BytesIO(base_pdf_bytes), strict=False)
    for p in reader_main.pages:
        writer.add_page(p)

    # ✅ Embed originals (material images + attachments)
    for (display, b) in embedded_files:
        if b:
            _writer_add_attachment(writer, display, b)

    # ✅ Append rendered pages (material images + attachments content)
    for pdf_bytes in append_pdf_bytes_list:
        try:
            r = PdfReader(BytesIO(pdf_bytes), strict=False)
            for p in r.pages:
                writer.add_page(p)
        except Exception:
            continue

    out = BytesIO()
    writer.write(out)
    return out.getvalue()
