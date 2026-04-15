# forms_engine/pdf_exporter.py
from __future__ import annotations

from io import BytesIO
import os
from datetime import datetime

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    LongTable,
    TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def _try_register_font() -> str:
    """
    Try to register a unicode-friendly font if available.
    Returns the font name to use.
    """
    # Common on Ubuntu/Debian
    candidates = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf", "DejaVuSansCondensed"),
    ]
    for path, name in candidates:
        try:
            if os.path.exists(path):
                pdfmetrics.registerFont(TTFont(name, path))
                return name
        except Exception:
            continue
    return "Helvetica"


def _sanitize_text(x) -> str:
    if x is None:
        return ""
    s = str(x)
    # ReportLab default fonts sometimes struggle with ₹; replace safely if needed.
    s = s.replace("₹", "Rs.")
    return s


def _format_answer(val) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "Yes" if val else "No"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (list, tuple, set)):
        return ", ".join(_sanitize_text(v) for v in val if v is not None)
    if isinstance(val, dict):
        # common patterns: {"url": "..."} or {"file": "..."}
        url = val.get("url") or val.get("file") or val.get("path")
        if url:
            return _sanitize_text(url)
        # fallback compact
        return _sanitize_text(val)
    return _sanitize_text(val)


def _extract_fields_fallback(schema: dict) -> list[tuple[str, str]]:
    """
    If grid/table rendering is not possible, we still export all fields as label-value list.
    Returns list of (label, key).
    """
    out = []
    seen = set()
    for sec in (schema.get("sections") or []):
        for row in (sec.get("rows") or []):
            for col in (row.get("columns") or []):
                for b in (col.get("blocks") or []):
                    if (b.get("block_type") or "").upper() == "FIELD":
                        f = b.get("field") or {}
                        key = f.get("key") or ""
                        label = f.get("label") or key
                        if key and key not in seen:
                            seen.add(key)
                            out.append((str(label), str(key)))
    return out


def render_form_response_pdf(response_obj, mode: str = "grid") -> bytes:
    """
    Build PDF bytes for a FormResponse.
    mode:
      - "grid" : tries to render excel-like grid using schema rows/cols/merges
      - "list" : simple label: value list (safe for very large/complex forms)
    """
    font_name = _try_register_font()
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "title",
        parent=styles["Heading2"],
        fontName=font_name,
        fontSize=14,
        leading=18,
        spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "meta",
        parent=styles["Normal"],
        fontName=font_name,
        fontSize=9,
        leading=12,
        textColor=colors.grey,
        spaceAfter=8,
    )
    cell_style = ParagraphStyle(
        "cell",
        parent=styles["Normal"],
        fontName=font_name,
        fontSize=8.8,
        leading=11,
    )
    cell_style_bold = ParagraphStyle(
        "cell_bold",
        parent=cell_style,
        fontName=font_name,
    )

    schema = (getattr(response_obj.template_version, "schema", None) or {}) if getattr(response_obj, "template_version", None) else {}
    answers = getattr(response_obj, "answers", {}) or {}

    # Title best-effort
    template = getattr(response_obj.template_version, "template", None) if getattr(response_obj, "template_version", None) else None
    template_name = getattr(template, "name", "") if template else ""
    template_code = getattr(template, "code", "") if template else ""
    schema_title = schema.get("title") or ""
    doc_title = schema_title or template_name or f"Form Response #{getattr(response_obj, 'id', '')}"

    # Choose page orientation (wide tables -> landscape)
    sections = schema.get("sections") or []
    first_rows = (sections[0].get("rows") if sections else []) or []
    first_cols_count = len(first_rows[0].get("columns") or []) if first_rows else 0
    page_size = landscape(A4) if first_cols_count > 8 else A4

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=_sanitize_text(doc_title),
    )

    story = []

    story.append(Paragraph(_sanitize_text(doc_title), title_style))

    created_at = getattr(response_obj, "created_at", None)
    status = getattr(response_obj, "status", "")
    resp_id = getattr(response_obj, "id", "")
    meta_line = f"Response ID: {resp_id} &nbsp;&nbsp;|&nbsp;&nbsp; Status: {_sanitize_text(status)}"
    if template_code:
        meta_line += f" &nbsp;&nbsp;|&nbsp;&nbsp; Template: {_sanitize_text(template_code)}"
    if created_at:
        try:
            meta_line += f" &nbsp;&nbsp;|&nbsp;&nbsp; Created: {_sanitize_text(created_at)}"
        except Exception:
            pass
    story.append(Paragraph(meta_line, meta_style))
    story.append(Spacer(1, 6))

    # -------- LIST MODE (always safe) --------
    if mode == "list":
        fields = _extract_fields_fallback(schema)
        if not fields:
            story.append(Paragraph("No fields found in schema.", cell_style))
        else:
            for label, key in fields:
                val = _format_answer(answers.get(key))
                # clickable link if looks like URL
                if isinstance(val, str) and (val.startswith("http://") or val.startswith("https://")):
                    val_html = f'<link href="{val}">{_sanitize_text(val)}</link>'
                else:
                    val_html = _sanitize_text(val)
                story.append(Paragraph(f"<b>{_sanitize_text(label)}:</b> {val_html}", cell_style))
                story.append(Spacer(1, 2))
        doc.build(story)
        return buf.getvalue()

    # -------- GRID MODE (excel-like) --------
    excel_meta = schema.get("excel_meta") or {}
    total_units = float(excel_meta.get("total_width_units") or 0.0)

    # If schema doesn't have grid info, fallback to list
    if not sections or not total_units:
        return render_form_response_pdf(response_obj, mode="list")

    available_width = doc.width

    for si, sec in enumerate(sections, start=1):
        sec_title = (sec.get("title") or "").strip()
        if sec_title:
            story.append(Paragraph(_sanitize_text(sec_title), styles["Heading4"]))
            story.append(Spacer(1, 6))

        rows = sec.get("rows") or []
        if not rows:
            continue

        num_cols = len(rows[0].get("columns") or [])
        if num_cols <= 0:
            continue

        # column widths from schema (use first row)
        raw_widths = []
        for col in (rows[0].get("columns") or []):
            raw_widths.append(float(col.get("width") or 10.0))

        # normalize to page width
        raw_total = sum(raw_widths) or 1.0
        col_widths = [(w / raw_total) * available_width for w in raw_widths]

        data = []
        spans = []

        for r_idx, row in enumerate(rows):
            row_cells = []
            cols = row.get("columns") or []
            for c_idx, col in enumerate(cols):
                blocks = col.get("blocks") or []
                merge = col.get("merge") or {}

                is_top_left = bool(merge.get("is_top_left", True))
                is_merged = bool(merge.get("is_merged", False))
                row_span = int(merge.get("row_span") or 1)
                col_span = int(merge.get("col_span") or 1)

                if is_merged and is_top_left and (row_span > 1 or col_span > 1):
                    spans.append((c_idx, r_idx, c_idx + col_span - 1, r_idx + row_span - 1))

                if is_merged and not is_top_left:
                    row_cells.append("")  # will be covered by SPAN
                    continue

                # Build cell text
                parts = []
                is_headerish = False

                for b in blocks:
                    bt = (b.get("block_type") or "").upper()

                    if bt in ("TEXT_STATIC", "TEXT"):
                        txt = _sanitize_text(b.get("text") or "")
                        if txt:
                            parts.append(txt)
                        if (b.get("style") or "").upper() == "HEADER":
                            is_headerish = True

                    elif bt == "FIELD":
                        f = b.get("field") or {}
                        key = f.get("key") or ""
                        label = _sanitize_text(f.get("label") or key)
                        ftype = (f.get("type") or "").upper()
                        config = f.get("config") or {}
                        hide_label = bool(config.get("hideLabel", False))

                        val = _format_answer(answers.get(key))

                        # If file/url, make it clickable
                        if isinstance(val, str) and (val.startswith("http://") or val.startswith("https://")):
                            val_html = f'<link href="{val}">{_sanitize_text(val)}</link>'
                        else:
                            val_html = _sanitize_text(val)

                        if hide_label:
                            parts.append(val_html)
                        else:
                            parts.append(f"{label}: {val_html}")

                        # if header-like (rare), bump
                        if (f.get("style") or "").upper() == "HEADER":
                            is_headerish = True

                cell_html = "<br/>".join([p for p in parts if p is not None and str(p) != ""])
                if not cell_html:
                    cell_html = ""

                style_to_use = cell_style_bold if is_headerish else cell_style
                row_cells.append(Paragraph(cell_html, style_to_use))

            # ensure consistent cols
            while len(row_cells) < num_cols:
                row_cells.append("")
            data.append(row_cells)

        table = LongTable(data, colWidths=col_widths, repeatRows=0)

        ts = TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])

        for (c1, r1, c2, r2) in spans:
            ts.add("SPAN", (c1, r1), (c2, r2))

        table.setStyle(ts)
        story.append(table)
        story.append(Spacer(1, 10))

    doc.build(story)
    return buf.getvalue()
