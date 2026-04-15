# mir/pdf_export.py
from io import BytesIO
from datetime import datetime

from django.utils import timezone

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch
from reportlab.lib import utils
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
)
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.colors import lightgrey, black

# Try modern pypdf first, fallback PyPDF2
try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    from PyPDF2 import PdfReader, PdfWriter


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
    canvas.drawRightString(A4[0] - 30, 20, f"Page {doc.page}")
    canvas.restoreState()


def _kv_table(rows):
    data = []
    for k, v in rows:
        data.append([f"<b>{k}</b>", v or ""])
    styles = getSampleStyleSheet()
    table = Table(
        [[Paragraph(r[0], styles["Normal"]), Paragraph(str(r[1]), styles["Normal"])] for r in data],
        colWidths=[2.2 * inch, 4.8 * inch],
        hAlign="LEFT",
    )
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
    ]))
    return table


def _sign_block(title, name, sign_bytes, sign_date):
    styles = getSampleStyleSheet()
    items = [Paragraph(f"<b>{title}</b>", styles["Normal"])]
    items.append(Paragraph(f"Name: {name or ''}", styles["Normal"]))
    items.append(Paragraph(f"Date: {_safe_date(sign_date)}", styles["Normal"]))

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


def _validate_pdf_bytes(b: bytes) -> bool:
    """Return True if bytes look like a readable PDF for PdfReader (pypdf/PyPDF2)."""
    if not b:
        return False
    try:
        # pypdf
        PdfReader(BytesIO(b))
        return True
    except TypeError:
        # some PyPDF2 versions accept strict kwarg
        try:
            PdfReader(BytesIO(b), strict=False)
            return True
        except Exception:
            return False
    except Exception:
        # try strict=False once
        try:
            PdfReader(BytesIO(b), strict=False)
            return True
        except Exception:
            return False


def build_mir_pdf(mir, request=None, include_attachments: bool = True) -> bytes:
    """
    Builds one combined PDF:
    - Main MIR pages (fields + signatures)
    - Material images section (embedded)
    - Attachments section (optional):
        - image attachments embedded
        - pdf attachments appended at end (full pages)
        - other files listed as rows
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
    styles = getSampleStyleSheet()
    styles["Title"].alignment = TA_CENTER

    story = []

    # --- Header ---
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

    # Logo (top-right)
    if getattr(mir, "logo", None):
        try:
            logo_bytes = _read_file(mir.logo)
            logo_img = _img_from_bytes(logo_bytes, max_w=1.2 * inch, max_h=1.2 * inch)
            if logo_img:
                logo_tbl = Table([[logo_img]], colWidths=[A4[0] - 56], hAlign="RIGHT")
                logo_tbl.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "RIGHT")]))
                story.insert(0, logo_tbl)
        except Exception:
            pass

    # --- Basic details ---
    story.append(Paragraph("<b>Basic Details</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Project ID", str(mir.project_id)),
        ("MIR No", mir.mir_number),
        ("Date", _safe_date(getattr(mir, "date", None))),
        ("Location", getattr(mir, "location", "") or ""),
        ("Source Type", getattr(mir, "source_type", "") or ""),
        ("Status", getattr(mir, "status", "") or ""),
    ]))
    story.append(Spacer(1, 12))

    # --- Material details ---
    story.append(Paragraph("<b>Material Details</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Manufacturer Name", getattr(mir, "manufacturer_name", "") or ""),
        ("Certificate No", getattr(mir, "certificate_no", "") or ""),
        ("Certificate Date", _safe_date(getattr(mir, "certificate_date", None))),
        ("Material ID", getattr(mir, "material_id", "") or ""),
        ("Material Name", getattr(mir, "material_name", "") or ""),
        ("Unique ID / Serial", getattr(mir, "material_unique_id", "") or ""),
        ("Specification", getattr(mir, "material_specification", "") or ""),
        ("Description", getattr(mir, "material_description", "") or ""),
    ]))
    story.append(Spacer(1, 12))

    # --- Inspection / QC ---
    story.append(Paragraph("<b>Inspection / QC</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Supplier QC Report No", getattr(mir, "supplier_qc_report_no", "") or ""),
        ("Supplier QC Report Date", _safe_date(getattr(mir, "supplier_qc_report_date", None))),
        ("Details of Inspection", getattr(mir, "details_of_inspection", "") or ""),
        ("Visual Test Result", getattr(mir, "visual_test_result", "") or ""),
        ("Criteria Test Result", getattr(mir, "criteria_test_result", "") or ""),
        ("Process Compatibility Test", getattr(mir, "process_compatibility_test", "") or ""),
        ("Other Required Tests", getattr(mir, "other_required_tests", "") or ""),
    ]))
    story.append(Spacer(1, 12))

    # --- Quantity / Result ---
    story.append(Paragraph("<b>Quantity & Result</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Total Qty", str(getattr(mir, "total_qty", "") or "")),
        ("Min Qty", str(getattr(mir, "min_qty", "") or "")),
        ("Max Qty", str(getattr(mir, "max_qty", "") or "")),
        ("Accepted Qty", str(getattr(mir, "accepted_qty", "") or "")),
        ("Rejected Qty", str(getattr(mir, "rejected_qty", "") or "")),
        ("Rejection Reason", getattr(mir, "rejection_reason", "") or ""),
    ]))
    story.append(Spacer(1, 12))

    # --- Supplier TC vs Actual Inspection ---
    story.append(Paragraph("<b>Supplier Test Certificate vs Actual Inspection</b>", styles["Heading3"]))
    story.append(Spacer(1, 6))
    story.append(_kv_table([
        ("Parameter Name", getattr(mir, "stc_parameter_name", "") or ""),
        ("STC Min Limit", str(getattr(mir, "stc_min_limit", "") or "")),
        ("STC Max Limit", str(getattr(mir, "stc_max_limit", "") or "")),
        ("STC Doc Reference", getattr(mir, "stc_doc_reference", "") or ""),
        ("Inspection Min Limit", str(getattr(mir, "inspection_min_limit", "") or "")),
        ("Inspection Max Limit", str(getattr(mir, "inspection_max_limit", "") or "")),
        ("Inspection Actual Value", str(getattr(mir, "inspection_actual_value", "") or "")),
        ("Inspection Doc Reference", getattr(mir, "inspection_doc_reference", "") or ""),
    ]))
    story.append(Spacer(1, 16))

    # --- Signatures ---
    story.append(Paragraph("<b>Signatures</b>", styles["Heading3"]))
    story.append(Spacer(1, 8))

    store_bytes = _read_file(getattr(mir, "store_team_sign", None)) if getattr(mir, "store_team_sign", None) else b""
    qc_bytes = _read_file(getattr(mir, "qc_team_sign", None)) if getattr(mir, "qc_team_sign", None) else b""
    pi_bytes = _read_file(getattr(mir, "project_incharge_sign", None)) if getattr(mir, "project_incharge_sign", None) else b""

    sign_tbl = Table([[
        _sign_block("Store Team", getattr(mir, "store_team_name", "") or "", store_bytes, getattr(mir, "store_team_sign_date", None)),
        _sign_block("QC Team", getattr(mir, "qc_team_name", "") or "", qc_bytes, getattr(mir, "qc_team_sign_date", None)),
        _sign_block("Project Incharge", getattr(mir, "project_incharge_name", "") or "", pi_bytes, getattr(mir, "project_incharge_sign_date", None)),
    ]], colWidths=[(A4[0] - 56) / 3] * 3)

    sign_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(sign_tbl)

    # --- Material Images ---
    material_imgs = list(mir.material_images.all())
    if material_imgs:
        story.append(PageBreak())
        story.append(Paragraph("<b>Material Images</b>", styles["Heading2"]))
        story.append(Spacer(1, 10))

        row = []
        grid = []
        per_row = 2
        for mi in material_imgs:
            try:
                img_bytes = _read_file(mi.image)
                img = _img_from_bytes(img_bytes, max_w=3.2 * inch, max_h=3.2 * inch)
                caption = getattr(mi, "caption", "") or ""
                cell = [img] if img else []
                if caption:
                    cell.append(Spacer(1, 4))
                    cell.append(Paragraph(caption, styles["Normal"]))
                cell_tbl = Table([[c] for c in cell], colWidths=[3.3 * inch])
                cell_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
                row.append(cell_tbl)
            except Exception:
                row.append(Paragraph("Image load failed", styles["Normal"]))

            if len(row) == per_row:
                grid.append(row)
                row = []

        if row:
            while len(row) < per_row:
                row.append("")
            grid.append(row)

        img_table = Table(grid, colWidths=[(A4[0] - 56) / 2] * 2)
        img_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ]))
        story.append(img_table)

    # --- Attachments section ---
    pdf_attachments_valid = []
    pdf_attachments_failed = []

    if include_attachments:
        attachments = list(mir.attachments.all())
        if attachments:
            story.append(PageBreak())
            story.append(Paragraph("<b>Attachments</b>", styles["Heading2"]))
            story.append(Spacer(1, 10))

            att_rows = [["Name", "Description", "File", "Uploaded"]]
            image_attachments = []

            for a in attachments:
                fname = getattr(a.file, "name", "") or ""
                display = a.name or fname.split("/")[-1] or "Attachment"
                created_at_val = getattr(a, "created_at", None)

                att_rows.append([
                    display,
                    getattr(a, "description", "") or "",
                    fname.split("/")[-1],
                    _safe_date(created_at_val),
                ])

                if _is_pdf(fname):
                    try:
                        b = _read_file(a.file)
                        if _validate_pdf_bytes(b):
                            pdf_attachments_valid.append(b)
                        else:
                            pdf_attachments_failed.append(display)
                    except Exception:
                        pdf_attachments_failed.append(display)

                elif _is_image(fname):
                    image_attachments.append(a)

            t = Table(att_rows, colWidths=[2.0 * inch, 2.6 * inch, 1.6 * inch, 1.2 * inch])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), lightgrey),
                ("BOX", (0, 0), (-1, -1), 0.6, black),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]))
            story.append(t)
            story.append(Spacer(1, 14))

            # ✅ If some PDFs are corrupt/encrypted, show note (otherwise silently skip)
            if pdf_attachments_failed:
                story.append(Paragraph("<b>Note:</b> Some PDF attachments could not be appended (corrupt/encrypted).", styles["Normal"]))
                for n in pdf_attachments_failed:
                    story.append(Paragraph(f"- {n}", styles["Normal"]))
                story.append(Spacer(1, 10))

            # Embed image attachments
            if image_attachments:
                story.append(Paragraph("<b>Attachment Images</b>", styles["Heading3"]))
                story.append(Spacer(1, 8))

                grid = []
                row = []
                per_row = 2
                for a in image_attachments:
                    try:
                        img_bytes = _read_file(a.file)
                        img = _img_from_bytes(img_bytes, max_w=3.2 * inch, max_h=3.2 * inch)
                        label = a.name or (getattr(a.file, "name", "").split("/")[-1])
                        cell = [img] if img else []
                        if label:
                            cell.append(Spacer(1, 4))
                            cell.append(Paragraph(label, styles["Normal"]))
                        row.append(Table([[c] for c in cell], colWidths=[3.3 * inch]))
                    except Exception:
                        row.append(Paragraph("Attachment image load failed", styles["Normal"]))

                    if len(row) == per_row:
                        grid.append(row)
                        row = []

                if row:
                    while len(row) < per_row:
                        row.append("")
                    grid.append(row)

                story.append(Table(grid, colWidths=[(A4[0] - 56) / 2] * 2))

    # Build base PDF (without appended PDF attachments)
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    base_pdf_bytes = base_pdf.getvalue()

    # Append PDF attachments at end
    if not include_attachments or not pdf_attachments_valid:
        return base_pdf_bytes

    writer = PdfWriter()
    reader_main = PdfReader(BytesIO(base_pdf_bytes))
    for p in reader_main.pages:
        writer.add_page(p)

    for pdf_bytes in pdf_attachments_valid:
        try:
            r = PdfReader(BytesIO(pdf_bytes))
            for p in r.pages:
                writer.add_page(p)
        except TypeError:
            try:
                r = PdfReader(BytesIO(pdf_bytes), strict=False)
                for p in r.pages:
                    writer.add_page(p)
            except Exception:
                continue
        except Exception:
            continue

    out = BytesIO()
    writer.write(out)
    return out.getvalue()
