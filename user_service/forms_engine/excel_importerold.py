# forms/excel_importer.py
import openpyxl
from typing import Any, Dict, List



# forms_engine/excel_importer.py
import re

def infer_field_type_from_label(label: str) -> str:
    """
    Try to guess field type based on label text.
    Returns one of: TEXT, NUMBER, DATE, EMAIL, PHONE, FILE
    (FILE is used for logo / signature / stamp uploads.)
    """
    if not label:
        return "TEXT"

    t = str(label).strip().lower()

    # --- Date-ish ---
    if (
        "date" in t
        or "dt." in t
        or "dd/mm" in t
        or "dd-mm" in t
        or "yyyy" in t
    ):
        return "DATE"

    # --- Email ---
    if "email" in t or "e-mail" in t or "mail id" in t:
        return "EMAIL"

    # --- Phone / mobile ---
    if (
        "mobile" in t
        or "phone" in t
        or "contact no" in t
        or "contact no." in t
        or "whatsapp" in t
        or "whats app" in t
    ):
        return "PHONE"

    # --- Amount / numeric fields ---
    number_keywords = [
        "amount",
        "amt",
        "value",
        "no.",
        "number",
        "qty",
        "quantity",
        "age",
        "pincode",
        "pin code",
        "%",
        "percent",
        "percentage",
    ]
    if any(k in t for k in number_keywords) or "₹" in t or "rs." in t or "rs " in t:
        return "NUMBER"

    # --- Signature / logo / stamp -> FILE upload ---
    file_keywords = ["signature", "sign", "sig.", "stamp", "seal", "logo"]
    if any(k in t for k in file_keywords):
        return "FILE"

    # Default
    return "TEXT"




"""

def excel_to_schema(file_obj) -> Dict[str, Any]:
    Simple version:
    - Active sheet lo
    - Har non-empty row ko ek 'row'
    - Har non-empty cell ko ek 'column' with TEXT_STATIC block
    - Column width 12-grid me distribute
    wb = openpyxl.load_workbook(file_obj, data_only=True)
    sheet = wb.active

    rows: List[Dict[str, Any]] = []
    row_counter = 0

    for row in sheet.iter_rows(values_only=True):
        # pura row empty? skip
        if all((cell is None or str(cell).strip() == "") for cell in row):
            continue

        row_counter += 1

        # non-empty cells count
        non_empty_cells = [c for c in row if c not in (None, "")]
        num_non_empty = len(non_empty_cells) or 1
        width_per_col = max(1, 12 // num_non_empty)

        columns: List[Dict[str, Any]] = []
        used_cols = 0

        for cell in row:
            text = "" if cell is None else str(cell).strip()
            if not text:
                continue

            used_cols += 1

            # last column ka width adjust karo taki sum ~ 12 ho
            if used_cols == num_non_empty:
                width = 12 - width_per_col * (num_non_empty - 1)
                if width <= 0:
                    width = width_per_col
            else:
                width = width_per_col

            columns.append(
                {
                    "width": width,
                    "blocks": [
                        {
                            "block_type": "TEXT_STATIC",
                            "text": text,
                            "style": "BODY",
                        }
                    ],
                }
            )

        if not columns:
            continue

        rows.append(
            {
                "id": f"row_{row_counter}",
                "columns": columns,
            }
        )

    schema: Dict[str, Any] = {
        "title": sheet.title or "",
        "sections": [
            {
                "id": "sec_1",
                "title": "",
                "rows": rows,
            }
        ],
    }
    return schema
"""
# forms_engine/excel_importer.py

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries

"""

def excel_to_schema(file_obj):
    Excel → schema:
      - Active sheet
      - Every row/column preserved
      - Merged cells = single wide cell
      - col.width ≈ Excel column widths ka sum
      - row.height preserve
    wb = openpyxl.load_workbook(file_obj, data_only=True)
    ws = wb.active

    # Used range detect
    dim = ws.calculate_dimension()  # e.g. "A1:K48"
    min_col, min_row, max_col, max_row = range_boundaries(dim)

    # --- Column widths (Excel se) ---
    excel_col_widths = {}
    for ci in range(min_col, max_col + 1):
        col_letter = get_column_letter(ci)
        dim_obj = ws.column_dimensions.get(col_letter)
        w = getattr(dim_obj, "width", None)
        if w is None:
            w = 10.0
        excel_col_widths[ci] = float(w)

    # --- Merged cells handling ---
    merged_top_left = {}  # (row, col) -> (row_span, col_span)
    skip_cells = set()

    for merged in ws.merged_cells.ranges:
        m_min_col, m_min_row, m_max_col, m_max_row = range_boundaries(str(merged))
        row_span = m_max_row - m_min_row + 1
        col_span = m_max_col - m_min_col + 1
        merged_top_left[(m_min_row, m_min_col)] = (row_span, col_span)

        for r in range(m_min_row, m_max_row + 1):
            for c in range(m_min_col, m_max_col + 1):
                if (r, c) == (m_min_row, m_min_col):
                    continue
                skip_cells.add((r, c))

    rows_schema = []
    row_counter = 1

    for r in range(min_row, max_row + 1):
        columns_schema = []

        # Row height
        row_dim = ws.row_dimensions.get(r)
        row_height = getattr(row_dim, "height", None)
        if row_height is None:
            row_height = 15.0  # default approx

        for c in range(min_col, max_col + 1):
            if (r, c) in skip_cells:
                # inside merged cell, skip
                continue

            cell = ws.cell(row=r, column=c)
            value = cell.value

            # Check if this is top-left of merged
            if (r, c) in merged_top_left:
                row_span, col_span = merged_top_left[(r, c)]
            else:
                row_span, col_span = 1, 1

            # Column width = sum of excel widths for spanned columns
            width_units = 0.0
            for ci in range(c, min(c + col_span, max_col + 1)):
                width_units += excel_col_widths.get(ci, 10.0)
            if width_units <= 0:
                width_units = 10.0

            # Block: initially everything static text (field baad me FE se)
            blocks = []
            if value not in (None, ""):
                text = str(value)
                block = {
                    "block_type": "TEXT_STATIC",
                    "text": text,
                    "style": "HEADER" if r <= 3 else "BODY",
                }
                blocks.append(block)

            col_schema = {
                "width": width_units,
                "blocks": blocks,
            }
            columns_schema.append(col_schema)

        if not columns_schema:
            # completely empty row -> skip
            continue

        rows_schema.append(
            {
                "id": f"row_{row_counter}",
                "height": row_height,
                "columns": columns_schema,
            }
        )
        row_counter += 1

    section = {
        "id": "sec_1",
        "title": "",
        "rows": rows_schema,
    }

    schema = {
        "title": ws.title or "",
        "sections": [section],
    }
    return schema

"""
# forms_engine/excel_importer.py

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries

"""

def excel_to_schema(file_obj):
    Excel → schema:
      - Active sheet
      - Har physical row/column ko preserve karo
      - Merges sirf itna use honge ke top-left me hi text dikhe,
        layout completely 'cell by cell' hoga.
    wb = openpyxl.load_workbook(file_obj, data_only=True)
    ws = wb.active

    # Used range detect (e.g. "A1:K48")
    dim = ws.calculate_dimension()
    min_col, min_row, max_col, max_row = range_boundaries(dim)

    # --- Column widths (Excel se) ---
    excel_col_widths = {}
    for ci in range(min_col, max_col + 1):
        col_letter = get_column_letter(ci)
        dim_obj = ws.column_dimensions.get(col_letter)
        w = getattr(dim_obj, "width", None)
        if w is None:
            w = 10.0  # default approx
        excel_col_widths[ci] = float(w)

    # --- Merged cells map (sirf text duplication avoid karne ke liye) ---
    merged_map = {}       # (r, c) -> (top_row, top_col)
    merged_top_left = {}  # (top_row, top_col) -> (row_span, col_span)

    for merged in ws.merged_cells.ranges:
        m_min_col, m_min_row, m_max_col, m_max_row = range_boundaries(str(merged))
        top = (m_min_row, m_min_col)
        row_span = m_max_row - m_min_row + 1
        col_span = m_max_col - m_min_col + 1
        merged_top_left[top] = (row_span, col_span)
        for r in range(m_min_row, m_max_row + 1):
            for c in range(m_min_col, m_max_col + 1):
                merged_map[(r, c)] = top

    rows_schema = []
    row_counter = 1

    for r in range(min_row, max_row + 1):
        # Row height
        row_dim = ws.row_dimensions.get(r)
        row_height = getattr(row_dim, "height", None)
        if row_height is None:
            row_height = 15.0

        columns_schema = []

        for c in range(min_col, max_col + 1):
            cell = ws.cell(row=r, column=c)
            value = cell.value

RMNPEQ@ndwfg796            # merged handling: sirf top-left par text, baaki blank
            tl = merged_map.get((r, c))
            is_top_left = (tl is None) or (tl == (r, c))

            text = None
            if is_top_left and value not in (None, ""):
                text = str(value)

            blocks = []
            if text is not None:
                blocks.append(
                    {
                        "block_type": "TEXT_STATIC",
                        "text": text,
                        "style": "HEADER" if r <= 3 else "BODY",
                    }
                )

            col_schema = {
                "width": float(excel_col_widths.get(c, 10.0)),  # pure Excel width
                "blocks": blocks,
            }
            columns_schema.append(col_schema)

        # yeh row hamesha add karo, chahe poori blank ho – spacing ke liye
        rows_schema.append(
            {
                "id": f"row_{row_counter}",
                "height": row_height,
                "columns": columns_schema,
            }
        )
        row_counter += 1

    section = {
        "id": "sec_1",
        "title": "",
        "rows": rows_schema,
    }

    schema = {
        "title": ws.title or "",
        "sections": [section],
    }
    return schema

"""
# forms_engine/excel_importer.py

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries


"""

def excel_to_schema(file_obj):
    Excel → schema:
      - Active sheet
      - Har physical row/column ko preserve karo
      - Merged cells ke liye:
          * har cell me merge info hota hai
          * sirf top-left cell me text dikhate hain
      - excel_meta:
          * column widths, min/max row/col – FE ko EXACT grid banane ke liye
    wb = load_workbook(file_obj, data_only=True)
    ws = wb.active

    # e.g. "A1:J45"
    dim = ws.calculate_dimension()
    min_col, min_row, max_col, max_row = range_boundaries(dim)

    # --- Column widths (Excel se) ---
    excel_col_widths = {}
    for ci in range(min_col, max_col + 1):
        col_letter = get_column_letter(ci)
        dim_obj = ws.column_dimensions.get(col_letter)
        w = getattr(dim_obj, "width", None)
        if w is None:
            w = 10.0
        excel_col_widths[ci] = float(w)

    # --- Merged cells: top-left + lookup map ---
    merged_top = {}      # (top_row, top_col) -> (row_span, col_span)
    merged_lookup = {}   # (r, c) -> (top_row, top_col)

    for merged in ws.merged_cells.ranges:
        m_min_col, m_min_row, m_max_col, m_max_row = range_boundaries(str(merged))
        top = (m_min_row, m_min_col)
        row_span = m_max_row - m_min_row + 1
        col_span = m_max_col - m_min_col + 1
        merged_top[top] = (row_span, col_span)
        for r in range(m_min_row, m_max_row + 1):
            for c in range(m_min_col, m_max_col + 1):
                merged_lookup[(r, c)] = top

    rows_schema = []

    for r in range(min_row, max_row + 1):
        row_dim = ws.row_dimensions.get(r)
        row_height = getattr(row_dim, "height", None)
        if row_height is None:
            row_height = 15.0

        columns_schema = []

        for c in range(min_col, max_col + 1):
            cell = ws.cell(row=r, column=c)
            value = cell.value

            top = merged_lookup.get((r, c))
            if top:
                top_row, top_col = top
                row_span, col_span = merged_top[top]
                is_top_left = (r == top_row and c == top_col)
                is_merged = True
            else:
                top_row, top_col = r, c
                row_span, col_span = 1, 1
                is_top_left = True
                is_merged = False

            text = None
            if is_top_left and value not in (None, ""):
                text = str(value)

            blocks = []
            if text is not None:
                blocks.append(
                    {
                        "block_type": "TEXT_STATIC",
                        "text": text,
                        "style": "HEADER" if r <= 3 else "BODY",
                    }
                )

            columns_schema.append(
                {
                    # ye individual Excel column ki width hai
                    "width": float(excel_col_widths.get(c, 10.0)),
                    "blocks": blocks,
                    "merge": {
                        "is_merged": is_merged,
                        "is_top_left": is_top_left,
                        "row_span": int(row_span),
                        "col_span": int(col_span),
                        "top_row": int(top_row),
                        "top_col": int(top_col),
                    },
                    "excel_row": int(r),
                    "excel_col": int(c),
                }
            )

        rows_schema.append(
            {
                "id": f"row_{r}",
                "height": row_height,
                "columns": columns_schema,
                "excel_row": int(r),
            }
        )

    section = {
        "id": "sec_1",
        "title": "",
        "rows": rows_schema,
    }

    total_width_units = sum(excel_col_widths.values())
    excel_meta = {
        "min_col": int(min_col),
        "max_col": int(max_col),
        "min_row": int(min_row),
        "max_row": int(max_row),
        "total_width_units": float(total_width_units),
        "col_widths": [
            float(excel_col_widths[ci]) for ci in range(min_col, max_col + 1)
        ],
    }

    schema = {
        "title": ws.title or "",
        "sections": [section],
        "excel_meta": excel_meta,
    }
    return schema

"""
# forms_engine/excel_importer.py

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries


def excel_to_schema(file_obj):
    """
    Excel → schema:
      - Active sheet
      - Har physical row/column ko preserve karo
      - Merged cells ke liye:
          * har cell me merge info hota hai
          * sirf top-left cell me text dikhate hain
      - excel_meta:
          * column widths, min/max row/col – FE ko EXACT grid banane ke liye

      EXTRA:
      - AUTO FIELD:
        Blank cell jiske LEFT me label text ho (TEXT_STATIC, non-HEADER)
        → waha hum ek FIELD block inject karte hain (TEXT type).
    """
    wb = load_workbook(file_obj, data_only=True)
    ws = wb.active

    # e.g. "A1:J45"
    dim = ws.calculate_dimension()
    min_col, min_row, max_col, max_row = range_boundaries(dim)

    # --- Column widths (Excel se) ---
    excel_col_widths = {}
    for ci in range(min_col, max_col + 1):
        col_letter = get_column_letter(ci)
        dim_obj = ws.column_dimensions.get(col_letter)
        w = getattr(dim_obj, "width", None)
        if w is None:
            w = 10.0
        excel_col_widths[ci] = float(w)

    # --- Merged cells: top-left + lookup map ---
    merged_top = {}      # (top_row, top_col) -> (row_span, col_span)
    merged_lookup = {}   # (r, c) -> (top_row, top_col)

    for merged in ws.merged_cells.ranges:
        m_min_col, m_min_row, m_max_col, m_max_row = range_boundaries(str(merged))
        top = (m_min_row, m_min_col)
        row_span = m_max_row - m_min_row + 1
        col_span = m_max_col - m_min_col + 1
        merged_top[top] = (row_span, col_span)
        for r in range(m_min_row, m_max_row + 1):
            for c in range(m_min_col, m_max_col + 1):
                merged_lookup[(r, c)] = top

    rows_schema = []

    # --------- 1st pass: plain TEXT_STATIC + blank cells ---------
    for r in range(min_row, max_row + 1):
        row_dim = ws.row_dimensions.get(r)
        row_height = getattr(row_dim, "height", None)
        if row_height is None:
            row_height = 15.0

        columns_schema = []

        for c in range(min_col, max_col + 1):
            cell = ws.cell(row=r, column=c)
            value = cell.value

            top = merged_lookup.get((r, c))
            if top:
                top_row, top_col = top
                row_span, col_span = merged_top[top]
                is_top_left = (r == top_row and c == top_col)
                is_merged = True
            else:
                top_row, top_col = r, c
                row_span, col_span = 1, 1
                is_top_left = True
                is_merged = False

            text = None
            if is_top_left and value not in (None, ""):
                text = str(value)

            blocks = []
            if text is not None:
                blocks.append(
                    {
                        "block_type": "TEXT_STATIC",
                        "text": text,
                        "style": "HEADER" if r <= 3 else "BODY",
                    }
                )

            columns_schema.append(
                {
                    "width": float(excel_col_widths.get(c, 10.0)),
                    "blocks": blocks,
                    "merge": {
                        "is_merged": is_merged,
                        "is_top_left": is_top_left,
                        "row_span": int(row_span),
                        "col_span": int(col_span),
                        "top_row": int(top_row),
                        "top_col": int(top_col),
                    },
                    "excel_row": int(r),
                    "excel_col": int(c),
                }
            )

        rows_schema.append(
            {
                "id": f"row_{r}",
                "height": row_height,
                "columns": columns_schema,
                "excel_row": int(r),
            }
        )

    # --------- 2nd pass: AUTO FIELD generation ---------
    #
    # Rule:
    #   - current cell: blank (no blocks)
    #   - instantly LEFT side me koi TEXT_STATIC label ho, style != HEADER
    #   → is blank cell me FIELD block inject karo (TEXT type)
    #
    for row in rows_schema:
        cols = row.get("columns", []) or []
        for idx, col in enumerate(cols):
            # blank cell chahiye
            if col.get("blocks"):
                continue
            if idx == 0:
                continue

            # LEFT me label dhundo (pehla non-blank TEXT_STATIC)
            label_block = None
            search_idx = idx - 1
            while search_idx >= 0:
                left_col = cols[search_idx]
                left_blocks = left_col.get("blocks") or []
                if left_blocks:
                    # yahin rukna hai, yahi label ho sakta hai
                    for b in left_blocks:
                        bt = (b.get("block_type") or "").upper()
                        if bt in ("TEXT_STATIC", "TEXT") and b.get("text"):
                            label_block = b
                            break
                    break  # koi bhi non-empty mila, ab aage left nahi jayenge
                search_idx -= 1

            if not label_block:
                continue

            text = str(label_block.get("text") or "").strip()
            if not text:
                continue

            style = (label_block.get("style") or "").upper()
            # header rows / big headings ko field mat banao
            if style == "HEADER":
                continue

            row_tag = row.get("excel_row") or row.get("id") or ""
            col_tag = col.get("excel_col") or (idx + 1)

            key = f"cell_{row_tag}_{col_tag}"

            # Abhi sabko simple TEXT field bana dete hain
            # (Agar future me logo ke liye IMAGE chahiye ho:
            #  if "logo" in text.lower(): field_type = "IMAGE")
            field_type = "TEXT"

            col.setdefault("blocks", []).append(
                {
                    "block_type": "FIELD",
                    "field": {
                        "key": key,
                        "label": text,
                        "type": field_type,
                        "config": {
                            # label left wale cell me dikh raha hai
                            "hideLabel": True,
                        },
                    },
                }
            )

    # --------- Final section + meta ---------
    section = {
        "id": "sec_1",
        "title": "",
        "rows": rows_schema,
    }

    total_width_units = sum(excel_col_widths.values())
    excel_meta = {
        "min_col": int(min_col),
        "max_col": int(max_col),
        "min_row": int(min_row),
        "max_row": int(max_row),
        "total_width_units": float(total_width_units),
        "col_widths": [
            float(excel_col_widths[ci]) for ci in range(min_col, max_col + 1)
        ],
    }

    schema = {
        "title": ws.title or "",
        "sections": [section],
        "excel_meta": excel_meta,
    }
    return schema

