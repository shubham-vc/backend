# wir/views.py

import json

# ✅ NEW (PDF export deps + utils)
import io
import os
import tempfile
import subprocess
import shutil
from pathlib import Path

from django.http import FileResponse
from django.conf import settings
from django.utils.html import escape

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.contrib.auth import get_user_model

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response

from .models import (
    WorkInspectionRequest,
    WIRWorkflowAction,
    WIRAttachment,
    WIRStatus,
    WIRDecision,
    WIRAttachmentCategory,
)
from .serializers import (
    WorkInspectionRequestSerializer,
    WIRWorkflowActionSerializer,
    WIRAttachmentSerializer,
    WIRContractorSignSerializer,
    WIRInspectorSignSerializer,
)

User = get_user_model()

# ✅ NEW: optional imports (keep view usable even if deps missing)
try:
    from weasyprint import HTML
except Exception:
    HTML = None

try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    PdfReader = None
    PdfWriter = None

try:
    from PIL import Image
except Exception:
    Image = None

try:
    import img2pdf
except Exception:
    img2pdf = None


# =========================
# ✅ NEW: PDF helper funcs
# =========================
def _safe_filename(name: str) -> str:
    name = (name or "WIR").strip().replace("/", "-").replace("\\", "-")
    return "".join(c for c in name if c.isalnum() or c in ("-", "_", ".", " ")).strip() or "WIR"


def _file_uri(file_field):
    """
    Prefer local filesystem path (best for WeasyPrint).
    Fallback to public URL if storage supports it.
    """
    if not file_field:
        return None
    try:
        p = file_field.path
        if p and os.path.exists(p):
            return Path(p).as_uri()  # file:///...
    except Exception:
        pass
    try:
        return file_field.url
    except Exception:
        return None


def _fmt_date(d):
    """
    Returns 'DD-Mon-YYYY' similar to frontend.
    Accepts date or datetime or string.
    """
    if not d:
        return ""
    try:
        if isinstance(d, str):
            # If ISO string
            try:
                dt = timezone.datetime.fromisoformat(d.replace("Z", "+00:00"))
                d = dt.date()
            except Exception:
                # maybe YYYY-MM-DD
                try:
                    dd = timezone.datetime.strptime(d[:10], "%Y-%m-%d").date()
                    d = dd
                except Exception:
                    return d[:10]
        if isinstance(d, timezone.datetime):
            d = d.date()
        mon = d.strftime("%b")
        return f"{d.day:02d}-{mon}-{d.year}"
    except Exception:
        return str(d)[:10]


def _cover_page_pdf_bytes(title: str, subtitle: str = "") -> bytes:
    if HTML is None:
        raise RuntimeError("WeasyPrint not installed. pip install weasyprint + system libs.")
    title = escape(title or "")
    subtitle = escape(subtitle or "")
    html = f"""
    <html>
      <head>
        <meta charset="utf-8"/>
        <style>
          @page {{ size: A4; margin: 16mm; }}
          body {{ font-family: Arial, sans-serif; }}
          .box {{ border: 2px solid #000; padding: 16px; }}
          h1 {{ font-size: 18px; margin: 0 0 10px 0; }}
          p {{ font-size: 12px; margin: 0; }}
        </style>
      </head>
      <body>
        <div class="box">
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
      </body>
    </html>
    """
    return HTML(string=html).write_pdf()




def _render_wir_html_to_pdf_bytes(wir, request) -> bytes:
    """
    Builds a single-page WIR PDF (the WIR sheet only) using WeasyPrint.
    ✅ Update: fixed-size logo boxes + applies FE saved extra_data.logo_adjustments (x/y/scale/fit)
    """
    if HTML is None:
        raise RuntimeError("WeasyPrint not installed. pip install weasyprint + system libs.")

    extra = getattr(wir, "extra_data", None) or {}
    project_display_name = (extra.get("project_display_name") or "").strip() or "—"
    wir_title = (extra.get("wir_title") or "").strip() or "WORK INSPECTION REQUEST (WIR)"
    request_note = (extra.get("request_note") or "").strip()
    contractor_required_actions = (extra.get("contractor_required_actions") or "").strip()

    client_logo_uri = _file_uri(getattr(wir, "client_logo", None))
    pmc_logo_uri = _file_uri(getattr(wir, "pmc_logo", None))
    contractor_logo_uri = _file_uri(getattr(wir, "contractor_logo", None))

    contractor_sign_uri = _file_uri(getattr(wir, "contractor_rep_sign", None))
    inspector_sign_uri = _file_uri(getattr(wir, "inspector_sign", None))

    # ✅ escape everything that is text
    project_display_name_e = escape(project_display_name)
    wir_title_e = escape(wir_title)
    request_note_e = escape(request_note)
    contractor_required_actions_e = escape(contractor_required_actions)

    description_e = escape(getattr(wir, "description_of_work", "") or "")
    comments_e = escape(getattr(wir, "consultant_comments", "") or "")

    location_gridlines_e = escape(getattr(wir, "location_gridlines", "") or " ")
    approved_wms_ref_no_e = escape(getattr(wir, "approved_wms_ref_no", "") or " ")
    zone_area_e = escape(getattr(wir, "zone_area", "") or " ")
    element_e = escape(getattr(wir, "element", "") or " ")
    att_other_text_e = escape(getattr(wir, "att_other_text", "") or "")

    time_of_inspection_e = escape(getattr(wir, "time_of_inspection", "") or "—")
    inspection_request_no_e = escape(getattr(wir, "inspection_request_no", "") or "—")

    contractor_rep_name_e = escape(getattr(wir, "contractor_rep_name", "") or "")
    inspector_name_e = escape(getattr(wir, "inspector_name", "") or "")

    # ✅ FIX: decision should show label, not dropdown/options
    decision_code = (getattr(wir, "decision", "") or "").strip().upper()
    try:
        decision_label = dict(WIRDecision.choices).get(decision_code, "")
    except Exception:
        decision_label = ""
    decision_display = f"{decision_code} - {decision_label}" if decision_label else decision_code
    decision_e = escape(decision_display)

    # flags safe
    att_key_plan = bool(getattr(wir, "att_key_plan", False))
    att_checklist = bool(getattr(wir, "att_checklist", False))
    att_clearance = bool(getattr(wir, "att_clearance", False))
    att_drawing = bool(getattr(wir, "att_drawing", False))
    att_other = bool(getattr(wir, "att_other", False))

    # ==========================
    # ✅ NEW: logo adjustments
    # ==========================
    logo_adj = extra.get("logo_adjustments")
    if not isinstance(logo_adj, dict):
        logo_adj = {}

    def _f(v, d):
        try:
            return float(v)
        except Exception:
            return d

    def _img_tag(uri: str, key: str) -> str:
        if not uri:
            return ""
        adj = logo_adj.get(key) if isinstance(logo_adj.get(key), dict) else {}

        fit = (adj.get("fit") or "contain").strip()
        if fit not in ("contain", "cover", "fill", "none", "scale-down"):
            fit = "contain"

        scale = _f(adj.get("scale"), 1.0)
        x = _f(adj.get("x"), 0.0)
        y = _f(adj.get("y"), 0.0)

        # safety clamps
        if scale < 0.2:
            scale = 0.2
        if scale > 5:
            scale = 5

        # NOTE: keep width/height 100% so it stays inside the box
        return (
            f"<img src=\"{escape(uri)}\" "
            f"style=\"width:100%;height:100%;display:block;"
            f"object-fit:{fit};"
            f"transform:translate({x}px,{y}px) scale({scale});"
            f"transform-origin:center;\"/>"
        )

    client_img = _img_tag(client_logo_uri, "client") or "<div class='muted'>LOGO</div>"
    pmc_img = _img_tag(pmc_logo_uri, "pmc") or "<div class='muted'>PMC&#39;s<br/>Logo</div>"
    contractor_img = _img_tag(contractor_logo_uri, "contractor") or "<div class='muted'>Contractor&#39;s<br/>Logo</div>"

    html = f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        @page {{ size: A4 portrait; margin: 6mm; }}
        * {{ box-sizing: border-box; }}
        html, body {{ margin: 0; padding: 0; }}
        body {{
          font-family: Arial, sans-serif;
          -webkit-print-color-adjust: exact;
          print-color-adjust: exact;
          color: #000;
        }}
        table {{ width: 100%; border-collapse: collapse; }}
        td {{
          border: 1px solid #000;
          font-size: 9px;
          padding: 3px 4px;
          vertical-align: top;
        }}
        .thick {{ border: 2px solid #000; }}
        .label {{
          font-weight: 900;
          background: #f3f4f6;
        }}
        .title {{
          font-weight: 900;
          font-size: 12px;
          text-align: center;
        }}

        /* old class kept (no harm) */
        .hdrLogo {{
          max-height: 52px;
          max-width: 140px;
          object-fit: contain;
        }}

        /* ✅ NEW: fixed-size logo boxes */
        .logoBoxSm {{
          width: 62px;
          height: 52px;
          border: 2px solid #000;
          border-radius: 8px;
          overflow: hidden;
          background: #fff;
          display: flex;
          align-items: center;
          justify-content: center;
        }}
        .logoBox {{
          width: 140px;
          height: 70px;
          border: 2px solid #000;
          border-radius: 8px;
          overflow: hidden;
          background: #fff;
          display: flex;
          align-items: center;
          justify-content: center;
          margin: 0 auto;
        }}

        .muted {{
          font-weight: 900;
          color: #6b7280;
          font-size: 10px;
          text-align: center;
        }}
        .pre {{
          white-space: pre-wrap;
          font-weight: 800;
        }}
        .signImg {{
          max-width: 180px;
          max-height: 55px;
          object-fit: contain;
        }}
        .underline {{
          text-decoration: underline;
          font-weight: 900;
        }}
      </style>
    </head>
    <body>
      <div id="wir-pdf-sheet" style="border:2px solid #000; padding:0; margin:0;">
        <table>
          <colgroup>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
          </colgroup>

          <tbody>
            <!-- Top logos row -->
            <tr>
              <td colspan="2">
                <div style="display:flex; align-items:center; gap:10px;">
                  <div class="logoBoxSm">
                    {client_img}
                  </div>
                  <div style="line-height:1.05;">
                    <div style="font-weight:900; font-size:16px;"></div>
                    <div style="font-weight:800; font-size:10px; opacity:0.9;"></div>
                  </div>
                </div>
              </td>

              <td style="text-align:center;">
                <div class="logoBox">
                  {pmc_img}
                </div>
              </td>

              <td style="text-align:center;">
                <div class="logoBox">
                  {contractor_img}
                </div>
              </td>
            </tr>

            <!-- Project + Title -->
            <tr>
              <td class="thick" colspan="2" style="font-weight:900;">
                <div style="display:flex; gap:8px; align-items:center;">
                  <div style="min-width:70px;">Project:</div>
                  <div style="font-weight:900;">{project_display_name_e}</div>
                </div>
              </td>
              <td class="thick title" colspan="2">{wir_title_e}</td>
            </tr>

            <!-- Dates + No -->
            <tr>
              <td class="label">Date of Submission:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</span></td>
              <td class="label">Inspection Request No. :</td>
              <td><span style="font-weight:900;">{inspection_request_no_e}</span></td>
            </tr>

            <tr>
              <td class="label">Date Of Inspection:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_inspection", None))}</span></td>
              <td class="label">Time Of Inspection:</td>
              <td><span style="font-weight:900;">{time_of_inspection_e}</span></td>
            </tr>

            <!-- Description -->
            <tr>
              <td colspan="4" style="font-weight:900;">Description of Work to be Inspected</td>
            </tr>
            <tr>
              <td colspan="4" style="height:80px;">
                <div class="pre">{description_e}</div>
              </td>
            </tr>

            <!-- Location / Approved -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Location/Gridlines</span>
                <span class="underline" style="margin-left:8px;">{location_gridlines_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Approved WMS Ref. No:</span>
                <span class="underline" style="margin-left:8px;">{approved_wms_ref_no_e or " "}</span>
              </td>
            </tr>

            <!-- Zone/Element -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Zone/Area</span>
                <span class="underline" style="margin-left:8px;">{zone_area_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Element</span>
                <span class="underline" style="margin-left:8px;">{element_e or " "}</span>
              </td>
            </tr>

            <!-- Note + attachments flags -->
            <tr>
              <td colspan="4" style="height:170px;">
                <div style="font-weight:900; margin-bottom:8px;">
                  We request for inspection (note):
                  <span class="underline" style="margin-left:8px;">{request_note_e or " "}</span>
                </div>

                <div style="display:flex; gap:16px;">
                  <div style="flex:1;">
                    <div style="font-weight:900; margin-bottom:6px;">Attachments:</div>
                    <div style="font-weight:800;">1. Key Plan: {"YES" if att_key_plan else "NO"}</div>
                    <div style="font-weight:800;">2. Checklist: {"YES" if att_checklist else "NO"}</div>
                    <div style="font-weight:800;">3. Clearance: {"YES" if att_clearance else "NO"}</div>
                    <div style="font-weight:800;">4. Drawing: {"YES" if att_drawing else "NO"}</div>
                    <div style="font-weight:800;">5. Other: {"YES" if att_other else "NO"} {att_other_text_e}</div>
                  </div>

                  <div style="width:150px; display:flex; justify-content:flex-end; align-items:flex-end;">
                    <div style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</div>
                  </div>
                </div>
              </td>
            </tr>

            <!-- Contractor sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">Contractor Rep Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{contractor_rep_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + contractor_sign_uri + "'/>" if contractor_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "contractor_rep_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

            <!-- Consultant comments -->
            <tr>
              <td colspan="4" class="label">Consultant's Comments (Response)</td>
            </tr>
            <tr>
              <td colspan="4" style="height:190px; padding:8px;">
                <div class="pre">{comments_e}</div>
                <div style="margin-top:10px; font-weight:900;">Decision:</div>
                <div class="underline">{decision_e}</div>
              </td>
            </tr>

            <!-- Required actions -->
            <tr>
              <td colspan="4" style="font-weight:900;">Required Action(s) By The Contractor:</td>
            </tr>
            <tr>
              <td colspan="4" style="height:70px;">
                <div class="pre">{contractor_required_actions_e}</div>
              </td>
            </tr>

            <!-- Inspector sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">PMC/Inspector Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{inspector_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + inspector_sign_uri + "'/>" if inspector_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "inspector_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

          </tbody>
        </table>
      </div>
    </body>
    </html>
    """

    base_url = str(getattr(settings, "BASE_DIR", os.getcwd()))
    return HTML(string=html, base_url=base_url).write_pdf()





"""

def _render_wir_html_to_pdf_bytes(wir, request) -> bytes:
    Builds a single-page WIR PDF (the WIR sheet only) using WeasyPrint.
    if HTML is None:
        raise RuntimeError("WeasyPrint not installed. pip install weasyprint + system libs.")

    extra = getattr(wir, "extra_data", None) or {}
    project_display_name = (extra.get("project_display_name") or "").strip() or "—"
    wir_title = (extra.get("wir_title") or "").strip() or "WORK INSPECTION REQUEST (WIR)"
    request_note = (extra.get("request_note") or "").strip()
    contractor_required_actions = (extra.get("contractor_required_actions") or "").strip()

    client_logo_uri = _file_uri(getattr(wir, "client_logo", None))
    pmc_logo_uri = _file_uri(getattr(wir, "pmc_logo", None))
    contractor_logo_uri = _file_uri(getattr(wir, "contractor_logo", None))

    contractor_sign_uri = _file_uri(getattr(wir, "contractor_rep_sign", None))
    inspector_sign_uri = _file_uri(getattr(wir, "inspector_sign", None))

    # ✅ escape everything that is text
    project_display_name_e = escape(project_display_name)
    wir_title_e = escape(wir_title)
    request_note_e = escape(request_note)
    contractor_required_actions_e = escape(contractor_required_actions)

    description_e = escape(getattr(wir, "description_of_work", "") or "")
    comments_e = escape(getattr(wir, "consultant_comments", "") or "")

    location_gridlines_e = escape(getattr(wir, "location_gridlines", "") or " ")
    approved_wms_ref_no_e = escape(getattr(wir, "approved_wms_ref_no", "") or " ")
    zone_area_e = escape(getattr(wir, "zone_area", "") or " ")
    element_e = escape(getattr(wir, "element", "") or " ")
    att_other_text_e = escape(getattr(wir, "att_other_text", "") or "")

    time_of_inspection_e = escape(getattr(wir, "time_of_inspection", "") or "—")
    inspection_request_no_e = escape(getattr(wir, "inspection_request_no", "") or "—")

    contractor_rep_name_e = escape(getattr(wir, "contractor_rep_name", "") or "")
    inspector_name_e = escape(getattr(wir, "inspector_name", "") or "")

    decision_e = escape((getattr(wir, "decision", "") or "").upper())

    # flags safe
    att_key_plan = bool(getattr(wir, "att_key_plan", False))
    att_checklist = bool(getattr(wir, "att_checklist", False))
    att_clearance = bool(getattr(wir, "att_clearance", False))
    att_drawing = bool(getattr(wir, "att_drawing", False))
    att_other = bool(getattr(wir, "att_other", False))

    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        @page {{ size: A4 portrait; margin: 6mm; }}
        * {{ box-sizing: border-box; }}
        html, body {{ margin: 0; padding: 0; }}
        body {{
          font-family: Arial, sans-serif;
          -webkit-print-color-adjust: exact;
          print-color-adjust: exact;
          color: #000;
        }}
        table {{ width: 100%; border-collapse: collapse; }}
        td {{
          border: 1px solid #000;
          font-size: 9px;
          padding: 3px 4px;
          vertical-align: top;
        }}
        .thick {{ border: 2px solid #000; }}
        .label {{
          font-weight: 900;
          background: #f3f4f6;
        }}
        .title {{
          font-weight: 900;
          font-size: 12px;
          text-align: center;
        }}
        .hdrLogo {{
          max-height: 52px;
          max-width: 140px;
          object-fit: contain;
        }}
        .muted {{
          font-weight: 900;
          color: #6b7280;
          font-size: 10px;
          text-align: center;
        }}
        .pre {{
          white-space: pre-wrap;
          font-weight: 800;
        }}
        .signImg {{
          max-width: 180px;
          max-height: 55px;
          object-fit: contain;
        }}
        .underline {{
          text-decoration: underline;
          font-weight: 900;
        }}
      </style>
    </head>
    <body>
      <div id="wir-pdf-sheet" style="border:2px solid #000; padding:0; margin:0;">
        <table>
          <colgroup>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
          </colgroup>

          <tbody>
            <!-- Top logos row -->
            <tr>
              <td colspan="2">
                <div style="display:flex; align-items:center; gap:10px;">
                  <div style="width:62px; height:44px; display:flex; align-items:center; justify-content:center;">
                    {"<img class='hdrLogo' src='" + client_logo_uri + "'/>" if client_logo_uri else "<div class='muted'>LOGO</div>"}
                  </div>
                  <div style="line-height:1.05;">
                    <div style="font-weight:900; font-size:16px;">HORIZON</div>
                    <div style="font-weight:800; font-size:10px; opacity:0.9;">INDUSTRIAL PARKS</div>
                  </div>
                </div>
              </td>

              <td style="text-align:center;">
                {"<img class='hdrLogo' src='" + pmc_logo_uri + "'/>" if pmc_logo_uri else "<div class='muted'>PMC's<br/>Logo</div>"}
              </td>

              <td style="text-align:center;">
                {"<img class='hdrLogo' src='" + contractor_logo_uri + "'/>" if contractor_logo_uri else "<div class='muted'>Contractor's<br/>Logo</div>"}
              </td>
            </tr>

            <!-- Project + Title -->
            <tr>
              <td class="thick" colspan="2" style="font-weight:900;">
                <div style="display:flex; gap:8px; align-items:center;">
                  <div style="min-width:70px;">Project:</div>
                  <div style="font-weight:900;">{project_display_name_e}</div>
                </div>
              </td>
              <td class="thick title" colspan="2">{wir_title_e}</td>
            </tr>

            <!-- Dates + No -->
            <tr>
              <td class="label">Date of Submission:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</span></td>
              <td class="label">Inspection Request No. :</td>
              <td><span style="font-weight:900;">{inspection_request_no_e}</span></td>
            </tr>

            <tr>
              <td class="label">Date Of Inspection:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_inspection", None))}</span></td>
              <td class="label">Time Of Inspection:</td>
              <td><span style="font-weight:900;">{time_of_inspection_e}</span></td>
            </tr>

            <!-- Description -->
            <tr>
              <td colspan="4" style="font-weight:900;">Description of Work to be Inspected</td>
            </tr>
            <tr>
              <td colspan="4" style="height:80px;">
                <div class="pre">{description_e}</div>
              </td>
            </tr>

            <!-- Location / Approved -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Location/Gridlines</span>
                <span class="underline" style="margin-left:8px;">{location_gridlines_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Approved WMS Ref. No:</span>
                <span class="underline" style="margin-left:8px;">{approved_wms_ref_no_e or " "}</span>
              </td>
            </tr>

            <!-- Zone/Element -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Zone/Area</span>
                <span class="underline" style="margin-left:8px;">{zone_area_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Element</span>
                <span class="underline" style="margin-left:8px;">{element_e or " "}</span>
              </td>
            </tr>

            <!-- Note + attachments flags -->
            <tr>
              <td colspan="4" style="height:170px;">
                <div style="font-weight:900; margin-bottom:8px;">
                  We request for inspection (note):
                  <span class="underline" style="margin-left:8px;">{request_note_e or " "}</span>
                </div>

                <div style="display:flex; gap:16px;">
                  <div style="flex:1;">
                    <div style="font-weight:900; margin-bottom:6px;">Attachments:</div>
                    <div style="font-weight:800;">1. Key Plan: {"YES" if att_key_plan else "NO"}</div>
                    <div style="font-weight:800;">2. Checklist: {"YES" if att_checklist else "NO"}</div>
                    <div style="font-weight:800;">3. Clearance: {"YES" if att_clearance else "NO"}</div>
                    <div style="font-weight:800;">4. Drawing: {"YES" if att_drawing else "NO"}</div>
                    <div style="font-weight:800;">5. Other: {"YES" if att_other else "NO"} {att_other_text_e}</div>
                  </div>

                  <div style="width:150px; display:flex; justify-content:flex-end; align-items:flex-end;">
                    <div style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</div>
                  </div>
                </div>
              </td>
            </tr>

            <!-- Contractor sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">Contractor Rep Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{contractor_rep_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + contractor_sign_uri + "'/>" if contractor_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "contractor_rep_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

            <!-- Consultant comments -->
            <tr>
              <td colspan="4" class="label">Consultant's Comments (Response)</td>
            </tr>
            <tr>
              <td colspan="4" style="height:190px; padding:8px;">
                <div class="pre">{comments_e}</div>
                <div style="margin-top:10px; font-weight:900;">Decision:</div>
                <div class="underline">{decision_e}</div>
              </td>
            </tr>

            <!-- Required actions -->
            <tr>
              <td colspan="4" style="font-weight:900;">Required Action(s) By The Contractor:</td>
            </tr>
            <tr>
              <td colspan="4" style="height:70px;">
                <div class="pre">{contractor_required_actions_e}</div>
              </td>
            </tr>

            <!-- Inspector sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">PMC/Inspector Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{inspector_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + inspector_sign_uri + "'/>" if inspector_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "inspector_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

          </tbody>
        </table>
      </div>
    </body>
    </html>

    # base_url: use BASE_DIR (local assets) - logos/signatures are file:// already
    base_url = str(getattr(settings, "BASE_DIR", os.getcwd()))
    return HTML(string=html, base_url=base_url).write_pdf()

"""

"""

def _render_wir_html_to_pdf_bytes(wir, request) -> bytes:
    Builds a single-page WIR PDF (the WIR sheet only) using WeasyPrint.
    if HTML is None:
        raise RuntimeError("WeasyPrint not installed. pip install weasyprint + system libs.")

    extra = getattr(wir, "extra_data", None) or {}
    project_display_name = (extra.get("project_display_name") or "").strip() or "—"
    wir_title = (extra.get("wir_title") or "").strip() or "WORK INSPECTION REQUEST (WIR)"
    request_note = (extra.get("request_note") or "").strip()
    contractor_required_actions = (extra.get("contractor_required_actions") or "").strip()

    client_logo_uri = _file_uri(getattr(wir, "client_logo", None))
    pmc_logo_uri = _file_uri(getattr(wir, "pmc_logo", None))
    contractor_logo_uri = _file_uri(getattr(wir, "contractor_logo", None))

    contractor_sign_uri = _file_uri(getattr(wir, "contractor_rep_sign", None))
    inspector_sign_uri = _file_uri(getattr(wir, "inspector_sign", None))

    # ✅ escape everything that is text
    project_display_name_e = escape(project_display_name)
    wir_title_e = escape(wir_title)
    request_note_e = escape(request_note)
    contractor_required_actions_e = escape(contractor_required_actions)

    description_e = escape(getattr(wir, "description_of_work", "") or "")
    comments_e = escape(getattr(wir, "consultant_comments", "") or "")

    location_gridlines_e = escape(getattr(wir, "location_gridlines", "") or " ")
    approved_wms_ref_no_e = escape(getattr(wir, "approved_wms_ref_no", "") or " ")
    zone_area_e = escape(getattr(wir, "zone_area", "") or " ")
    element_e = escape(getattr(wir, "element", "") or " ")
    att_other_text_e = escape(getattr(wir, "att_other_text", "") or "")

    time_of_inspection_e = escape(getattr(wir, "time_of_inspection", "") or "—")
    inspection_request_no_e = escape(getattr(wir, "inspection_request_no", "") or "—")

    contractor_rep_name_e = escape(getattr(wir, "contractor_rep_name", "") or "")
    inspector_name_e = escape(getattr(wir, "inspector_name", "") or "")

    # ✅ FIX: decision should show label, not dropdown/options
    decision_code = (getattr(wir, "decision", "") or "").strip().upper()
    try:
        decision_label = dict(WIRDecision.choices).get(decision_code, "")
    except Exception:
        decision_label = ""
    decision_display = f"{decision_code} - {decision_label}" if decision_label else decision_code
    decision_e = escape(decision_display)

    # flags safe
    att_key_plan = bool(getattr(wir, "att_key_plan", False))
    att_checklist = bool(getattr(wir, "att_checklist", False))
    att_clearance = bool(getattr(wir, "att_clearance", False))
    att_drawing = bool(getattr(wir, "att_drawing", False))
    att_other = bool(getattr(wir, "att_other", False))

    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        @page {{ size: A4 portrait; margin: 6mm; }}
        * {{ box-sizing: border-box; }}
        html, body {{ margin: 0; padding: 0; }}
        body {{
          font-family: Arial, sans-serif;
          -webkit-print-color-adjust: exact;
          print-color-adjust: exact;
          color: #000;
        }}
        table {{ width: 100%; border-collapse: collapse; }}
        td {{
          border: 1px solid #000;
          font-size: 9px;
          padding: 3px 4px;
          vertical-align: top;
        }}
        .thick {{ border: 2px solid #000; }}
        .label {{
          font-weight: 900;
          background: #f3f4f6;
        }}
        .title {{
          font-weight: 900;
          font-size: 12px;
          text-align: center;
        }}
        .hdrLogo {{
          max-height: 52px;
          max-width: 140px;
          object-fit: contain;
        }}
        .muted {{
          font-weight: 900;
          color: #6b7280;
          font-size: 10px;
          text-align: center;
        }}
        .pre {{
          white-space: pre-wrap;
          font-weight: 800;
        }}
        .signImg {{
          max-width: 180px;
          max-height: 55px;
          object-fit: contain;
        }}
        .underline {{
          text-decoration: underline;
          font-weight: 900;
        }}
      </style>
    </head>
    <body>
      <div id="wir-pdf-sheet" style="border:2px solid #000; padding:0; margin:0;">
        <table>
          <colgroup>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
            <col style="width:25%"/>
          </colgroup>

          <tbody>
            <!-- Top logos row -->
            <tr>
              <td colspan="2">
                <div style="display:flex; align-items:center; gap:10px;">
                  <div style="width:62px; height:52px; overflow:hidden;  display:flex; align-items:center; justify-content:center;">
                    {"<img class='hdrLogo' src='" + client_logo_uri + "'/>" if client_logo_uri else "<div class='muted'>LOGO</div>"}
                  </div>
                  <div style="line-height:1.05;">
                    <div style="font-weight:900; font-size:16px;"></div>
                    <div style="font-weight:800; font-size:10px; opacity:0.9;"></div>
                  </div>
                </div>
              </td>

              <td style="text-align:center;">
                {"<img class='hdrLogo' src='" + pmc_logo_uri + "'/>" if pmc_logo_uri else "<div class='muted'>PMC's<br/>Logo</div>"}
              </td>

              <td style="text-align:center;">
                {"<img class='hdrLogo' src='" + contractor_logo_uri + "'/>" if contractor_logo_uri else "<div class='muted'>Contractor's<br/>Logo</div>"}
              </td>
            </tr>

            <!-- Project + Title -->
            <tr>
              <td class="thick" colspan="2" style="font-weight:900;">
                <div style="display:flex; gap:8px; align-items:center;">
                  <div style="min-width:70px;">Project:</div>
                  <div style="font-weight:900;">{project_display_name_e}</div>
                </div>
              </td>
              <td class="thick title" colspan="2">{wir_title_e}</td>
            </tr>

            <!-- Dates + No -->
            <tr>
              <td class="label">Date of Submission:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</span></td>
              <td class="label">Inspection Request No. :</td>
              <td><span style="font-weight:900;">{inspection_request_no_e}</span></td>
            </tr>

            <tr>
              <td class="label">Date Of Inspection:</td>
              <td><span style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_inspection", None))}</span></td>
              <td class="label">Time Of Inspection:</td>
              <td><span style="font-weight:900;">{time_of_inspection_e}</span></td>
            </tr>

            <!-- Description -->
            <tr>
              <td colspan="4" style="font-weight:900;">Description of Work to be Inspected</td>
            </tr>
            <tr>
              <td colspan="4" style="height:80px;">
                <div class="pre">{description_e}</div>
              </td>
            </tr>

            <!-- Location / Approved -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Location/Gridlines</span>
                <span class="underline" style="margin-left:8px;">{location_gridlines_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Approved WMS Ref. No:</span>
                <span class="underline" style="margin-left:8px;">{approved_wms_ref_no_e or " "}</span>
              </td>
            </tr>

            <!-- Zone/Element -->
            <tr>
              <td colspan="2">
                <span style="font-weight:900;">Zone/Area</span>
                <span class="underline" style="margin-left:8px;">{zone_area_e or " "}</span>
              </td>
              <td colspan="2">
                <span style="font-weight:900;">Element</span>
                <span class="underline" style="margin-left:8px;">{element_e or " "}</span>
              </td>
            </tr>

            <!-- Note + attachments flags -->
            <tr>
              <td colspan="4" style="height:170px;">
                <div style="font-weight:900; margin-bottom:8px;">
                  We request for inspection (note):
                  <span class="underline" style="margin-left:8px;">{request_note_e or " "}</span>
                </div>

                <div style="display:flex; gap:16px;">
                  <div style="flex:1;">
                    <div style="font-weight:900; margin-bottom:6px;">Attachments:</div>
                    <div style="font-weight:800;">1. Key Plan: {"YES" if att_key_plan else "NO"}</div>
                    <div style="font-weight:800;">2. Checklist: {"YES" if att_checklist else "NO"}</div>
                    <div style="font-weight:800;">3. Clearance: {"YES" if att_clearance else "NO"}</div>
                    <div style="font-weight:800;">4. Drawing: {"YES" if att_drawing else "NO"}</div>
                    <div style="font-weight:800;">5. Other: {"YES" if att_other else "NO"} {att_other_text_e}</div>
                  </div>

                  <div style="width:150px; display:flex; justify-content:flex-end; align-items:flex-end;">
                    <div style="font-weight:900;">{_fmt_date(getattr(wir, "date_of_submission", None) or getattr(wir, "created_at", None))}</div>
                  </div>
                </div>
              </td>
            </tr>

            <!-- Contractor sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">Contractor Rep Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{contractor_rep_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + contractor_sign_uri + "'/>" if contractor_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "contractor_rep_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

            <!-- Consultant comments -->
            <tr>
              <td colspan="4" class="label">Consultant's Comments (Response)</td>
            </tr>
            <tr>
              <td colspan="4" style="height:190px; padding:8px;">
                <div class="pre">{comments_e}</div>
                <div style="margin-top:10px; font-weight:900;">Decision:</div>
                <div class="underline">{decision_e}</div>
              </td>
            </tr>

            <!-- Required actions -->
            <tr>
              <td colspan="4" style="font-weight:900;">Required Action(s) By The Contractor:</td>
            </tr>
            <tr>
              <td colspan="4" style="height:70px;">
                <div class="pre">{contractor_required_actions_e}</div>
              </td>
            </tr>

            <!-- Inspector sign -->
            <tr>
              <td colspan="3">
                <div style="font-weight:900;">PMC/Inspector Name(Signature)</div>
                <div style="margin-top:6px; font-weight:900;">{inspector_name_e}</div>
                <div style="margin-top:8px; min-height:55px;">
                  {"<img class='signImg' src='" + inspector_sign_uri + "'/>" if inspector_sign_uri else "<div style='border-bottom:1px solid #000; height:34px;'></div>"}
                </div>
              </td>
              <td>
                <div style="font-weight:900;">Date</div>
                <div style="margin-top:18px; text-align:right; font-weight:900;">
                  {_fmt_date(getattr(wir, "inspector_sign_date", None))}
                </div>
                <div style="margin-top:6px; border-bottom:1px solid #000;"></div>
              </td>
            </tr>

          </tbody>
        </table>
      </div>
    </body>
    </html>

    base_url = str(getattr(settings, "BASE_DIR", os.getcwd()))
    return HTML(string=html, base_url=base_url).write_pdf()

"""



def _pdf_bytes_to_writer(pdf_bytes: bytes, writer):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    for page in reader.pages:
        writer.add_page(page)


def _image_to_pdf_bytes(image_path: str) -> bytes:
    if img2pdf:
        with open(image_path, "rb") as f:
            return img2pdf.convert(f.read())

    if Image is None:
        raise RuntimeError("Pillow not installed. pip install pillow")

    img = Image.open(image_path)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    out = io.BytesIO()
    img.save(out, format="PDF")
    return out.getvalue()

"""

def _office_to_pdf_path(input_path: str, out_dir: str) -> str:
    Convert office file to PDF using LibreOffice headless.
    Tries: soffice -> libreoffice
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice/soffice not installed on server.")

    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--convert-to", "pdf",
        "--outdir", out_dir,
        input_path,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"LibreOffice convert failed: {proc.stderr.strip() or proc.stdout.strip()}")

    base = os.path.splitext(os.path.basename(input_path))[0]
    out_pdf = os.path.join(out_dir, f"{base}.pdf")
    if os.path.exists(out_pdf):
        return out_pdf

    # fallback: pick newest pdf
    pdfs = sorted(
        [os.path.join(out_dir, x) for x in os.listdir(out_dir) if x.lower().endswith(".pdf")],
        key=lambda p: os.path.getmtime(p),
        reverse=True,
    )
    if not pdfs:
        raise RuntimeError("LibreOffice did not produce any PDF output.")
    return pdfs[0]
"""


import uuid
from pathlib import Path
import os, shutil, subprocess
"""

def _office_to_pdf_path(input_path: str, out_dir: str) -> str:
    Convert office file to PDF using LibreOffice headless (www-data safe).
    Uses unique UserInstallation to avoid profile lock issues.
    # robust soffice detection (PATH mismatch under supervisor)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice and os.path.exists("/usr/bin/soffice"):
        soffice = "/usr/bin/soffice"
    if not soffice:
        raise RuntimeError("LibreOffice/soffice not installed on server (PATH issue).")

    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(f"source file missing: {input_path}")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # copy file into out_dir to avoid permission/space/path issues
    safe_src = out_dir / src.name
    try:
        shutil.copy2(str(src), str(safe_src))
    except Exception:
        # if same filesystem etc.
        safe_src = src

    # choose better filter for calc files (xlsx/xls)
    ext = safe_src.suffix.lower()
    if ext in [".xls", ".xlsx"]:
        convert_to = "pdf:calc_pdf_Export"
    elif ext in [".doc", ".docx"]:
        convert_to = "pdf:writer_pdf_Export"
    elif ext in [".ppt", ".pptx"]:
        convert_to = "pdf:impress_pdf_Export"
    else:
        convert_to = "pdf"

    profile_dir = out_dir / f"lo_profile_{uuid.uuid4().hex}"

    env = os.environ.copy()
    # important for headless + dconf/cache permissions
    env.update({
        "HOME": str(out_dir),
        "TMPDIR": str(out_dir),
        "XDG_CACHE_HOME": str(out_dir / "cache"),
        "XDG_CONFIG_HOME": str(out_dir / "config"),
    })

    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--norestore",
        f"-env:UserInstallation=file://{profile_dir}",
        "--convert-to", convert_to,
        "--outdir", str(out_dir),
        str(safe_src),
    ]

    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )

    # LibreOffice output name is based on input base name
    out_pdf = out_dir / f"{safe_src.stem}.pdf"
    if not out_pdf.exists():
        # show last logs for real debugging (instead of fake "not installed")
        raise RuntimeError("LibreOffice convert failed: " + (proc.stdout or "")[-2000:])

    return str(out_pdf)

"""
import uuid
from pathlib import Path
import os, shutil, subprocess
"""

def _office_to_pdf_path(input_path: str, out_dir: str) -> str:
    Convert office file to PDF using LibreOffice headless (www-data safe).
    Fixes supervisor PATH issues (dirname/basename/grep/sed not found).
    Uses unique UserInstallation to avoid profile lock issues.
    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(f"source file missing: {input_path}")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ✅ robust soffice detection (PATH mismatch under supervisor)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice and Path("/usr/bin/soffice").exists():
        soffice = "/usr/bin/soffice"
    if not soffice:
        raise RuntimeError("LibreOffice/soffice not installed on server (PATH issue).")

    # ✅ copy into temp dir (avoids weird perms/paths/spaces)
    safe_src = out_dir / src.name
    try:
        shutil.copy2(str(src), str(safe_src))
    except Exception:
        safe_src = src

    # ✅ better export filters
    ext = safe_src.suffix.lower()
    if ext in [".xls", ".xlsx"]:
        convert_to = "pdf:calc_pdf_Export"
    elif ext in [".doc", ".docx"]:
        convert_to = "pdf:writer_pdf_Export"
    elif ext in [".ppt", ".pptx"]:
        convert_to = "pdf:impress_pdf_Export"
    else:
        convert_to = "pdf"

    # ✅ per-conversion LO profile to avoid lock
    profile_dir = out_dir / f"lo_profile_{uuid.uuid4().hex}"
    profile_dir.mkdir(parents=True, exist_ok=True)

    # ✅ CRITICAL: gunicorn/supervisor PATH may miss core utils -> wrapper breaks
    env = os.environ.copy()
    base_path = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    env["PATH"] = base_path + (":" + env.get("PATH", "") if env.get("PATH") else "")

    # ✅ headless cache/config dirs (avoid dconf permission issues)
    env.update({
        "HOME": str(out_dir),
        "TMPDIR": str(out_dir),
        "XDG_CACHE_HOME": str(out_dir / "cache"),
        "XDG_CONFIG_HOME": str(out_dir / "config"),
    })
    (out_dir / "cache").mkdir(parents=True, exist_ok=True)
    (out_dir / "config").mkdir(parents=True, exist_ok=True)

    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--norestore",
        f"-env:UserInstallation=file://{profile_dir}",
        "--convert-to", convert_to,
        "--outdir", str(out_dir),
        str(safe_src),
    ]

    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
        cwd=str(out_dir),
    )

    out_pdf = out_dir / f"{safe_src.stem}.pdf"
    if out_pdf.exists():
        return str(out_pdf)

    # ✅ fallback: LO sometimes changes name; pick newest pdf
    pdfs = sorted(
        out_dir.glob("*.pdf"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if pdfs:
        return str(pdfs[0])

    raise RuntimeError(
        "LibreOffice convert failed. Output:\n" + (proc.stdout or "")[-3000:]
    )

"""
import os
import shutil
import subprocess
import uuid
from pathlib import Path

# optional: for XLSX print settings fix
try:
    import openpyxl
except Exception:
    openpyxl = None


def _xlsx_force_fit_to_one_page(xlsx_path: Path) -> None:
    """
    Modify XLSX in-place:
    - Fit to 1 page (width=1, height=1)
    - Landscape
    - Clear manual page breaks
    """
    if openpyxl is None:
        return  # no-op if openpyxl not installed

    wb = openpyxl.load_workbook(str(xlsx_path))
    for ws in wb.worksheets:
        # enable fit-to-page
        try:
            ws.sheet_properties.pageSetUpPr.fitToPage = True
        except Exception:
            pass

        # scaling + orientation
        try:
            ws.page_setup.fitToWidth = 1
            ws.page_setup.fitToHeight = 1
            ws.page_setup.orientation = "landscape"
        except Exception:
            pass

        # remove manual breaks that cause splitting
        try:
            ws.row_breaks.brk = []
            ws.col_breaks.brk = []
        except Exception:
            pass

        # optional: nicer margins / centering
        try:
            ws.print_options.horizontalCentered = True
        except Exception:
            pass

    wb.save(str(xlsx_path))


def _office_to_pdf_path(input_path: str, out_dir: str) -> str:
    """
    Convert office file to PDF using LibreOffice headless (www-data safe).
    - Forces PATH so /usr/bin/dirname, basename etc are found under supervisor.
    - Uses unique UserInstallation to avoid profile lock.
    - For XLSX: applies "fit to one page" so wide sheets won't split into 2 pages.
    """
    # robust soffice detection
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice and os.path.exists("/usr/bin/soffice"):
        soffice = "/usr/bin/soffice"
    if not soffice:
        raise RuntimeError("LibreOffice/soffice not installed on server.")

    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(f"source file missing: {input_path}")

    out_dir_p = Path(out_dir)
    out_dir_p.mkdir(parents=True, exist_ok=True)

    # copy into out_dir (avoids perms + spaces + storage path issues)
    safe_src = out_dir_p / src.name
    if safe_src.resolve() != src.resolve():
        shutil.copy2(str(src), str(safe_src))

    # choose filter by type
    ext = safe_src.suffix.lower()
    if ext in [".xls", ".xlsx"]:
        convert_to = "pdf:calc_pdf_Export"
    elif ext in [".doc", ".docx"]:
        convert_to = "pdf:writer_pdf_Export"
    elif ext in [".ppt", ".pptx"]:
        convert_to = "pdf:impress_pdf_Export"
    else:
        convert_to = "pdf"

    # ✅ IMPORTANT: prevent horizontal split for XLSX
    if ext == ".xlsx":
        _xlsx_force_fit_to_one_page(safe_src)

    profile_dir = out_dir_p / f"lo_profile_{uuid.uuid4().hex}"

    env = os.environ.copy()

    # ✅ CRITICAL: supervisor/daemon PATH sometimes misses /usr/bin,/bin
    env["PATH"] = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:" + env.get("PATH", "")

    # permissions-safe cache/config for www-data
    env.update({
        "HOME": str(out_dir_p),
        "TMPDIR": str(out_dir_p),
        "XDG_CACHE_HOME": str(out_dir_p / "cache"),
        "XDG_CONFIG_HOME": str(out_dir_p / "config"),
    })

    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--norestore",
        f"-env:UserInstallation=file://{profile_dir}",
        "--convert-to", convert_to,
        "--outdir", str(out_dir_p),
        str(safe_src),
    ]

    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )

    out_pdf = out_dir_p / f"{safe_src.stem}.pdf"
    if not out_pdf.exists():
        raise RuntimeError(
            "LibreOffice convert failed:\n" + (proc.stdout or "")[-3000:]
        )

    return str(out_pdf)


def _guess_kind(path: str) -> str:
    p = (path or "").lower()
    ext = os.path.splitext(p)[1]
    if ext == ".pdf":
        return "pdf"
    if ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"]:
        return "image"
    if ext in [".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"]:
        return "office"
    return "unknown"


# ==================================
# Existing ViewSets (NO OLD LOGIC CHANGED)
# ==================================
"""

class WorkInspectionRequestViewSet(viewsets.ModelViewSet):
    queryset = (
        WorkInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "attachments")
    )
    serializer_class = WorkInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        only_assigned = self.request.query_params.get("only_assigned")
        if only_assigned == "1":
            qs = qs.filter(
                Q(created_by=user)
                | Q(current_assignee=user)
                | Q(actions__from_user=user)
                | Q(actions__to_user=user)
            ).distinct()

        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def _create_action(
        self,
        wir,
        action,
        from_user,
        to_user=None,
        previous_status="",
        new_status="",
        previous_decision="",
        new_decision="",
        comment="",
    ):
        return WIRWorkflowAction.objects.create(
            wir=wir,
            action=action,
            from_user=from_user,
            to_user=to_user,
            previous_status=previous_status or "",
            new_status=new_status or "",
            previous_decision=previous_decision or "",
            new_decision=new_decision or "",
            comment=comment or "",
        )

    def _get_last_forward_from(self, wir, current_user):
        return (
            wir.actions.filter(
                action=WIRWorkflowAction.ActionType.FORWARDED,
                to_user=current_user,
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def _parse_dt(value):
        Accepts 'YYYY-MM-DD' or ISO datetime.
        if not value:
            return None
        try:
            dt = timezone.datetime.fromisoformat(str(value))
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            return dt
        except Exception:
            # fallback: if it was date-only
            try:
                d = timezone.datetime.strptime(str(value), "%Y-%m-%d")
                d = timezone.make_aware(d, timezone.get_current_timezone())
                return d
            except Exception:
                return None

    # ✅ NEW: Export merged PDF (Option B)
    @action(detail=True, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request, pk=None):
        GET /wir/{id}/export-pdf/?include_attachments=1
        Returns: application/pdf (WIR + merged attachments)
        if HTML is None or PdfReader is None or PdfWriter is None:
            return Response(
                {"detail": "PDF export deps missing. Install: weasyprint + pypdf (+ pillow optional)."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        wir = self.get_object()
        include_attachments = request.query_params.get("include_attachments", "1") == "1"

        try:
            writer = PdfWriter()

            # 1) Main WIR page
            main_pdf = _render_wir_html_to_pdf_bytes(wir, request)
            _pdf_bytes_to_writer(main_pdf, writer)

            # 2) Merge attachments as extra pages
            if include_attachments:
                atts = wir.attachments.all().order_by("category", "created_at", "id")
                for att in atts:
                    try:
                        # prefer local file path
                        try:
                            path = att.file.path
                        except Exception:
                            path = None

                        if not path or not os.path.exists(path):
                            cover = _cover_page_pdf_bytes(
                                title=f"Attachment: {att.name or 'File'}",
                                subtitle=f"File not on local disk. URL: {getattr(att.file, 'url', '')}",
                            )
                            _pdf_bytes_to_writer(cover, writer)
                            continue

                        kind = _guess_kind(path)

                        if kind == "pdf":
                            with open(path, "rb") as f:
                                r = PdfReader(f)
                                for page in r.pages:
                                    writer.add_page(page)

                        elif kind == "image":
                            img_pdf = _image_to_pdf_bytes(path)
                            _pdf_bytes_to_writer(img_pdf, writer)

                        elif kind == "office":
                            with tempfile.TemporaryDirectory() as tmp:
                                out_pdf_path = _office_to_pdf_path(path, tmp)
                                with open(out_pdf_path, "rb") as f:
                                    r = PdfReader(f)
                                    for page in r.pages:
                                        writer.add_page(page)

                        else:
                            cover = _cover_page_pdf_bytes(
                                title=f"Attachment: {att.name or os.path.basename(path)}",
                                subtitle="Unsupported format. Stored as file only.",
                            )
                            _pdf_bytes_to_writer(cover, writer)

                    except Exception as e:
                        cover = _cover_page_pdf_bytes(
                            title=f"Attachment: {att.name or 'File'}",
                            subtitle=f"Could not render attachment. Reason: {str(e)}",
                        )
                        _pdf_bytes_to_writer(cover, writer)

            # 3) output
            out = io.BytesIO()
            writer.write(out)
            out.seek(0)

            display_no = getattr(wir, "inspection_request_no", None) or str(wir.id)
            filename = f"{_safe_filename('WIR_' + str(display_no))}.pdf"

            resp = FileResponse(out, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{filename}"'
            return resp

        except Exception as e:
            return Response(
                {"detail": f"PDF export failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    # ✅ NEW: upload/update header logos (works with your WIRDetailPage uploadWIRLogos)
    @action(detail=True, methods=["post"], url_path="logos")
    def upload_logos(self, request, pk=None):
        POST /wir/{id}/logos/
        multipart/form-data:
          - client_logo (optional)
          - pmc_logo (optional)
          - contractor_logo (optional)
        wir = self.get_object()

        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        if not any([client_logo, pmc_logo, contractor_logo]):
            return Response(
                {"detail": "Send at least one of: client_logo, pmc_logo, contractor_logo"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if client_logo:
            wir.client_logo = client_logo
        if pmc_logo:
            wir.pmc_logo = pmc_logo
        if contractor_logo:
            wir.contractor_logo = contractor_logo

        wir.save()
        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def forward(self, request, pk=None):
        Body:
        {
          "to_user_id": 123,
          "comment": "please inspect"
        }
        wir = self.get_object()
        to_user_id = request.data.get("to_user_id")
        if not to_user_id:
            return Response({"detail": "to_user_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            to_user = User.objects.get(id=to_user_id)
        except User.DoesNotExist:
            return Response({"detail": "Target user not found"}, status=status.HTTP_404_NOT_FOUND)

        prev_status = wir.status
        prev_decision = wir.decision

        if wir.status in [WIRStatus.DRAFT, WIRStatus.COMPLETED, WIRStatus.CLOSED]:
            wir.status = WIRStatus.PENDING
        else:
            wir.status = WIRStatus.UNDER_REVIEW

        wir.current_assignee = to_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.FORWARDED,
            from_user=request.user,
            to_user=to_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", ""),
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        Inspector/assignee submits decision + comments.
        Body:
        {
          "decision": "A|B|C|D",
          "consultant_comments": "....",
          "comment": "workflow note (optional)"
        }
        wir = self.get_object()

        if wir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this WIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        decision = (request.data.get("decision") or "").strip().upper()
        if decision not in dict(WIRDecision.choices):
            return Response(
                {"detail": "decision must be one of: A, B, C, D"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prev_status = wir.status
        prev_decision = wir.decision

        wir.decision = decision
        wir.consultant_comments = request.data.get("consultant_comments", "") or wir.consultant_comments
        wir.status = WIRStatus.COMPLETED

        last_forward = self._get_last_forward_from(wir, request.user)
        back_user = last_forward.from_user if last_forward and last_forward.from_user else wir.created_by
        wir.current_assignee = back_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.DECIDED,
            from_user=request.user,
            to_user=back_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", "") or "",
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-contractor")
    def sign_contractor(self, request, pk=None):
        POST /wir/{id}/sign-contractor/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.contractor_rep_name = name
        wir.contractor_rep_sign = sig_file
        wir.contractor_rep_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-inspector")
    def sign_inspector(self, request, pk=None):
        POST /wir/{id}/sign-inspector/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.inspector_name = name
        wir.inspector_sign = sig_file
        wir.inspector_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="attachments")
    def upload_attachments(self, request, pk=None):
        POST /wir/{id}/attachments/
        multipart/form-data:
          - category: KEY_PLAN|CHECKLIST|CLEARANCE|DRAWING|OTHER
          - files: multiple files
          - name, description optional (applies to all)
        wir = self.get_object()

        category = (request.data.get("category") or "").strip().upper()
        if category not in dict(WIRAttachmentCategory.choices):
            return Response(
                {"detail": "category must be one of KEY_PLAN, CHECKLIST, CLEARANCE, DRAWING, OTHER"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        files = request.FILES.getlist("files")
        if not files:
            return Response({"detail": "At least one file (files) is required."}, status=status.HTTP_400_BAD_REQUEST)

        base_name = (request.data.get("name") or "").strip()
        base_desc = (request.data.get("description") or "").strip()

        objs = []
        for f in files:
            objs.append(
                WIRAttachment.objects.create(
                    wir=wir,
                    category=category,
                    file=f,
                    name=base_name or getattr(f, "name", "") or "",
                    description=base_desc,
                )
            )

        return Response(
            WIRAttachmentSerializer(objs, many=True, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"], url_path="full-create")
    def full_create(self, request):
        Single-shot create:
        multipart/form-data:
          - data: JSON string (all WIR fields + forward_to_user_id optional)

          - client_logo / pmc_logo / contractor_logo (optional)

          - contractor_signature (optional)
          - inspector_signature (optional)

          - key_plan_files / checklist_files / clearance_files / drawing_files / other_files (optional multi)
        raw_data = request.data.get("data")
        if not raw_data:
            return Response({"detail": "`data` JSON is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(raw_data)
        except json.JSONDecodeError:
            return Response({"detail": "`data` must be valid JSON."}, status=status.HTTP_400_BAD_REQUEST)

        forward_to_user_id = payload.pop("forward_to_user_id", None)
        forward_comment = (payload.pop("forward_comment", "") or "").strip()

        contractor_sign_date_str = payload.pop("contractor_rep_sign_date", None)
        inspector_sign_date_str = payload.pop("inspector_sign_date", None)

        # ✅ new: logos
        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        # signatures
        contractor_signature = request.FILES.get("contractor_signature")
        inspector_signature = request.FILES.get("inspector_signature")

        # attachments
        key_plan_files = request.FILES.getlist("key_plan_files")
        checklist_files = request.FILES.getlist("checklist_files")
        clearance_files = request.FILES.getlist("clearance_files")
        drawing_files = request.FILES.getlist("drawing_files")
        other_files = request.FILES.getlist("other_files")

        with transaction.atomic():
            ser = self.get_serializer(data=payload)
            ser.is_valid(raise_exception=True)
            wir = ser.save(created_by=request.user)

            # ✅ logos (optional)
            if client_logo:
                wir.client_logo = client_logo
            if pmc_logo:
                wir.pmc_logo = pmc_logo
            if contractor_logo:
                wir.contractor_logo = contractor_logo

            # signatures (optional)
            if contractor_signature:
                wir.contractor_rep_sign = contractor_signature
                wir.contractor_rep_sign_date = self._parse_dt(contractor_sign_date_str) or timezone.now()
            if inspector_signature:
                wir.inspector_sign = inspector_signature
                wir.inspector_sign_date = self._parse_dt(inspector_sign_date_str) or timezone.now()

            wir.save()

            # attachments (optional, per category)
            def add_files(files, category):
                for f in files or []:
                    WIRAttachment.objects.create(
                        wir=wir,
                        category=category,
                        file=f,
                        name=getattr(f, "name", "") or "",
                    )

            add_files(key_plan_files, WIRAttachmentCategory.KEY_PLAN)
            add_files(checklist_files, WIRAttachmentCategory.CHECKLIST)
            add_files(clearance_files, WIRAttachmentCategory.CLEARANCE)
            add_files(drawing_files, WIRAttachmentCategory.DRAWING)
            add_files(other_files, WIRAttachmentCategory.OTHER)

            # optional forward
            if forward_to_user_id:
                try:
                    to_user = User.objects.get(id=forward_to_user_id)
                except User.DoesNotExist:
                    return Response({"detail": "forward_to_user_id not found."}, status=status.HTTP_400_BAD_REQUEST)

                prev_status = wir.status
                prev_decision = wir.decision

                wir.status = WIRStatus.PENDING if wir.status == WIRStatus.DRAFT else WIRStatus.UNDER_REVIEW
                wir.current_assignee = to_user
                wir.save()

                self._create_action(
                    wir=wir,
                    action=WIRWorkflowAction.ActionType.FORWARDED,
                    from_user=request.user,
                    to_user=to_user,
                    previous_status=prev_status,
                    new_status=wir.status,
                    previous_decision=prev_decision,
                    new_decision=wir.decision,
                    comment=forward_comment,
                )

            return Response(self.get_serializer(wir).data, status=status.HTTP_201_CREATED)
"""

class WorkInspectionRequestViewSet(viewsets.ModelViewSet):
    queryset = (
        WorkInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "attachments")
    )
    serializer_class = WorkInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        only_assigned = self.request.query_params.get("only_assigned")
        if only_assigned == "1":
            qs = qs.filter(
                Q(created_by=user)
                | Q(current_assignee=user)
                | Q(actions__from_user=user)
                | Q(actions__to_user=user)
            ).distinct()

        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def _create_action(
        self,
        wir,
        action,
        from_user,
        to_user=None,
        previous_status="",
        new_status="",
        previous_decision="",
        new_decision="",
        comment="",
    ):
        return WIRWorkflowAction.objects.create(
            wir=wir,
            action=action,
            from_user=from_user,
            to_user=to_user,
            previous_status=previous_status or "",
            new_status=new_status or "",
            previous_decision=previous_decision or "",
            new_decision=new_decision or "",
            comment=comment or "",
        )

    def _get_last_forward_from(self, wir, current_user):
        return (
            wir.actions.filter(
                action=WIRWorkflowAction.ActionType.FORWARDED,
                to_user=current_user,
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def _parse_dt(value):
        """
        Accepts 'YYYY-MM-DD' or ISO datetime.
        """
        if not value:
            return None
        try:
            dt = timezone.datetime.fromisoformat(str(value))
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            return dt
        except Exception:
            # fallback: if it was date-only
            try:
                d = timezone.datetime.strptime(str(value), "%Y-%m-%d")
                d = timezone.make_aware(d, timezone.get_current_timezone())
                return d
            except Exception:
                return None

    # ✅ NEW: Export merged PDF (Option B)
    @action(detail=True, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request, pk=None):
        """
        GET /wir/{id}/export-pdf/?include_attachments=1
        Returns: application/pdf (WIR + merged attachments)
        """
        if HTML is None or PdfReader is None or PdfWriter is None:
            return Response(
                {"detail": "PDF export deps missing. Install: weasyprint + pypdf (+ pillow optional)."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        wir = self.get_object()
        include_attachments = request.query_params.get("include_attachments", "1") == "1"

        try:
            writer = PdfWriter()

            # 1) Main WIR page
            main_pdf = _render_wir_html_to_pdf_bytes(wir, request)
            _pdf_bytes_to_writer(main_pdf, writer)

            # 2) Merge attachments as extra pages
            if include_attachments:
                atts = wir.attachments.all().order_by("category", "created_at", "id")
                for att in atts:
                    try:
                        # prefer local file path
                        try:
                            path = att.file.path
                        except Exception:
                            path = None

                        if not path or not os.path.exists(path):
                            cover = _cover_page_pdf_bytes(
                                title=f"Attachment: {att.name or 'File'}",
                                subtitle=f"File not on local disk. URL: {getattr(att.file, 'url', '')}",
                            )
                            _pdf_bytes_to_writer(cover, writer)
                            continue

                        kind = _guess_kind(path)

                        if kind == "pdf":
                            with open(path, "rb") as f:
                                r = PdfReader(f)
                                for page in r.pages:
                                    writer.add_page(page)

                        elif kind == "image":
                            img_pdf = _image_to_pdf_bytes(path)
                            _pdf_bytes_to_writer(img_pdf, writer)

                        elif kind == "office":
                            with tempfile.TemporaryDirectory() as tmp:
                                out_pdf_path = _office_to_pdf_path(path, tmp)
                                with open(out_pdf_path, "rb") as f:
                                    r = PdfReader(f)
                                    for page in r.pages:
                                        writer.add_page(page)

                        else:
                            cover = _cover_page_pdf_bytes(
                                title=f"Attachment: {att.name or os.path.basename(path)}",
                                subtitle="Unsupported format. Stored as file only.",
                            )
                            _pdf_bytes_to_writer(cover, writer)

                    except Exception as e:
                        cover = _cover_page_pdf_bytes(
                            title=f"Attachment: {att.name or 'File'}",
                            subtitle=f"Could not render attachment. Reason: {str(e)}",
                        )
                        _pdf_bytes_to_writer(cover, writer)

            # 3) output
            out = io.BytesIO()
            writer.write(out)
            out.seek(0)

            display_no = getattr(wir, "inspection_request_no", None) or str(wir.id)
            filename = f"{_safe_filename('WIR_' + str(display_no))}.pdf"

            resp = FileResponse(out, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{filename}"'
            return resp

        except Exception as e:
            return Response(
                {"detail": f"PDF export failed: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    # ✅ NEW: upload/update header logos (works with your WIRDetailPage uploadWIRLogos)
    @action(detail=True, methods=["post"], url_path="logos")
    def upload_logos(self, request, pk=None):
        """
        POST /wir/{id}/logos/
        multipart/form-data:
          - client_logo (optional)
          - pmc_logo (optional)
          - contractor_logo (optional)
        """
        wir = self.get_object()

        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        if not any([client_logo, pmc_logo, contractor_logo]):
            return Response(
                {"detail": "Send at least one of: client_logo, pmc_logo, contractor_logo"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if client_logo:
            wir.client_logo = client_logo
        if pmc_logo:
            wir.pmc_logo = pmc_logo
        if contractor_logo:
            wir.contractor_logo = contractor_logo

        wir.save()
        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def forward(self, request, pk=None):
        """
        Body:
        {
          "to_user_id": 123,
          "comment": "please inspect"
        }
        """
        wir = self.get_object()
        to_user_id = request.data.get("to_user_id")
        if not to_user_id:
            return Response({"detail": "to_user_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            to_user = User.objects.get(id=to_user_id)
        except User.DoesNotExist:
            return Response({"detail": "Target user not found"}, status=status.HTTP_404_NOT_FOUND)

        prev_status = wir.status
        prev_decision = wir.decision

        if wir.status in [WIRStatus.DRAFT, WIRStatus.COMPLETED, WIRStatus.CLOSED]:
            wir.status = WIRStatus.PENDING
        else:
            wir.status = WIRStatus.UNDER_REVIEW

        wir.current_assignee = to_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.FORWARDED,
            from_user=request.user,
            to_user=to_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", ""),
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        """
        Inspector/assignee submits decision + comments.
        Body:
        {
          "decision": "A|B|C|D",
          "consultant_comments": "....",
          "comment": "workflow note (optional)"
        }
        """
        wir = self.get_object()

        if wir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this WIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        decision = (request.data.get("decision") or "").strip().upper()
        if decision not in dict(WIRDecision.choices):
            return Response(
                {"detail": "decision must be one of: A, B, C, D"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prev_status = wir.status
        prev_decision = wir.decision

        wir.decision = decision
        wir.consultant_comments = request.data.get("consultant_comments", "") or wir.consultant_comments
        wir.status = WIRStatus.COMPLETED

        last_forward = self._get_last_forward_from(wir, request.user)
        back_user = last_forward.from_user if last_forward and last_forward.from_user else wir.created_by
        wir.current_assignee = back_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.DECIDED,
            from_user=request.user,
            to_user=back_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", "") or "",
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    # ✅ NEW: REVERT (Option B) - atomic patch + send back to previous sender
    @action(detail=True, methods=["post"], url_path="revert")
    def revert(self, request, pk=None):
        """
        POST /wir/{id}/revert/
        Body:
        {
          "comment": "reason (optional)",
          "patch": { ...partial fields to update... }   # dict OR JSON string
        }
        """
        wir = self.get_object()

        # only current assignee can revert
        if wir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this WIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        patch = request.data.get("patch", {}) or {}
        if isinstance(patch, str):
            try:
                patch = json.loads(patch)
            except Exception:
                return Response({"detail": "patch must be a valid JSON object."}, status=status.HTTP_400_BAD_REQUEST)

        if patch and not isinstance(patch, dict):
            return Response({"detail": "patch must be an object/dict."}, status=status.HTTP_400_BAD_REQUEST)

        # block workflow/system keys from being changed via patch
        blocked = {
            "id",
            "created_by",
            "created_at",
            "updated_at",
            "current_assignee",
            "status",
            "decision",
        }
        for k in list(patch.keys()):
            if k in blocked:
                patch.pop(k, None)

        comment = (request.data.get("comment") or "").strip()

        with transaction.atomic():
            prev_status = wir.status
            prev_decision = wir.decision

            # 1) apply patch (optional)
            if patch:
                ser = self.get_serializer(wir, data=patch, partial=True)
                ser.is_valid(raise_exception=True)
                wir = ser.save()

            # 2) go back to the user who forwarded to current assignee
            last_forward = self._get_last_forward_from(wir, request.user)
            back_user = last_forward.from_user if last_forward and last_forward.from_user else wir.created_by

            if not back_user:
                return Response(
                    {"detail": "No previous user found to revert to."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if back_user == request.user:
                return Response(
                    {"detail": "Cannot revert to yourself."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 3) assign back + set status
            wir.current_assignee = back_user

            # if you added WIRStatus.REVERTED in model, use it; else fallback to PENDING
            if hasattr(WIRStatus, "REVERTED"):
                wir.status = WIRStatus.REVERTED
            else:
                wir.status = WIRStatus.PENDING

            wir.save()

            # 4) log action (you said you added REVERTED in ActionType)
            self._create_action(
                wir=wir,
                action=WIRWorkflowAction.ActionType.REVERTED,
                from_user=request.user,
                to_user=back_user,
                previous_status=prev_status,
                new_status=wir.status,
                previous_decision=prev_decision,
                new_decision=wir.decision,
                comment=comment,
            )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-contractor")
    def sign_contractor(self, request, pk=None):
        """
        POST /wir/{id}/sign-contractor/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        """
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.contractor_rep_name = name
        wir.contractor_rep_sign = sig_file
        wir.contractor_rep_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-inspector")
    def sign_inspector(self, request, pk=None):
        """
        POST /wir/{id}/sign-inspector/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        """
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.inspector_name = name
        wir.inspector_sign = sig_file
        wir.inspector_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="attachments")
    def upload_attachments(self, request, pk=None):
        """
        POST /wir/{id}/attachments/
        multipart/form-data:
          - category: KEY_PLAN|CHECKLIST|CLEARANCE|DRAWING|OTHER
          - files: multiple files
          - name, description optional (applies to all)
        """
        wir = self.get_object()

        category = (request.data.get("category") or "").strip().upper()
        if category not in dict(WIRAttachmentCategory.choices):
            return Response(
                {"detail": "category must be one of KEY_PLAN, CHECKLIST, CLEARANCE, DRAWING, OTHER"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        files = request.FILES.getlist("files")
        if not files:
            return Response({"detail": "At least one file (files) is required."}, status=status.HTTP_400_BAD_REQUEST)

        base_name = (request.data.get("name") or "").strip()
        base_desc = (request.data.get("description") or "").strip()

        objs = []
        for f in files:
            objs.append(
                WIRAttachment.objects.create(
                    wir=wir,
                    category=category,
                    file=f,
                    name=base_name or getattr(f, "name", "") or "",
                    description=base_desc,
                )
            )

        return Response(
            WIRAttachmentSerializer(objs, many=True, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"], url_path="full-create")
    def full_create(self, request):
        """
        Single-shot create:
        multipart/form-data:
          - data: JSON string (all WIR fields + forward_to_user_id optional)

          - client_logo / pmc_logo / contractor_logo (optional)

          - contractor_signature (optional)
          - inspector_signature (optional)

          - key_plan_files / checklist_files / clearance_files / drawing_files / other_files (optional multi)
        """
        raw_data = request.data.get("data")
        if not raw_data:
            return Response({"detail": "`data` JSON is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(raw_data)
        except json.JSONDecodeError:
            return Response({"detail": "`data` must be valid JSON."}, status=status.HTTP_400_BAD_REQUEST)

        forward_to_user_id = payload.pop("forward_to_user_id", None)
        forward_comment = (payload.pop("forward_comment", "") or "").strip()

        contractor_sign_date_str = payload.pop("contractor_rep_sign_date", None)
        inspector_sign_date_str = payload.pop("inspector_sign_date", None)

        # ✅ new: logos
        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        # signatures
        contractor_signature = request.FILES.get("contractor_signature")
        inspector_signature = request.FILES.get("inspector_signature")

        # attachments
        key_plan_files = request.FILES.getlist("key_plan_files")
        checklist_files = request.FILES.getlist("checklist_files")
        clearance_files = request.FILES.getlist("clearance_files")
        drawing_files = request.FILES.getlist("drawing_files")
        other_files = request.FILES.getlist("other_files")

        with transaction.atomic():
            ser = self.get_serializer(data=payload)
            ser.is_valid(raise_exception=True)
            wir = ser.save(created_by=request.user)

            # ✅ logos (optional)
            if client_logo:
                wir.client_logo = client_logo
            if pmc_logo:
                wir.pmc_logo = pmc_logo
            if contractor_logo:
                wir.contractor_logo = contractor_logo

            # signatures (optional)
            if contractor_signature:
                wir.contractor_rep_sign = contractor_signature
                wir.contractor_rep_sign_date = self._parse_dt(contractor_sign_date_str) or timezone.now()
            if inspector_signature:
                wir.inspector_sign = inspector_signature
                wir.inspector_sign_date = self._parse_dt(inspector_sign_date_str) or timezone.now()

            wir.save()

            # attachments (optional, per category)
            def add_files(files, category):
                for f in files or []:
                    WIRAttachment.objects.create(
                        wir=wir,
                        category=category,
                        file=f,
                        name=getattr(f, "name", "") or "",
                    )

            add_files(key_plan_files, WIRAttachmentCategory.KEY_PLAN)
            add_files(checklist_files, WIRAttachmentCategory.CHECKLIST)
            add_files(clearance_files, WIRAttachmentCategory.CLEARANCE)
            add_files(drawing_files, WIRAttachmentCategory.DRAWING)
            add_files(other_files, WIRAttachmentCategory.OTHER)

            # optional forward
            if forward_to_user_id:
                try:
                    to_user = User.objects.get(id=forward_to_user_id)
                except User.DoesNotExist:
                    return Response({"detail": "forward_to_user_id not found."}, status=status.HTTP_400_BAD_REQUEST)

                prev_status = wir.status
                prev_decision = wir.decision

                wir.status = WIRStatus.PENDING if wir.status == WIRStatus.DRAFT else WIRStatus.UNDER_REVIEW
                wir.current_assignee = to_user
                wir.save()

                self._create_action(
                    wir=wir,
                    action=WIRWorkflowAction.ActionType.FORWARDED,
                    from_user=request.user,
                    to_user=to_user,
                    previous_status=prev_status,
                    new_status=wir.status,
                    previous_decision=prev_decision,
                    new_decision=wir.decision,
                    comment=forward_comment,
                )

            return Response(self.get_serializer(wir).data, status=status.HTTP_201_CREATED)




class WIRWorkflowActionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = WIRWorkflowAction.objects.all().select_related("from_user", "to_user", "wir")
    serializer_class = WIRWorkflowActionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        wir_id = self.request.query_params.get("wir_id")
        if wir_id:
            qs = qs.filter(wir_id=wir_id)
        return qs.order_by("-created_at")
