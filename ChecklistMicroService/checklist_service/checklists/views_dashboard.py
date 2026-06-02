from __future__ import annotations
from collections import defaultdict
import json
import logging
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import OuterRef, Subquery, Count
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from openpyxl import Workbook
from checklists.models import ChecklistItem, ChecklistItemSubmission
logger = logging.getLogger(__name__)
from django.db.models import OuterRef, Subquery, Exists
from django.db.models import OuterRef, Subquery, Count, Min, Max
from django.db.models import (
    Avg, Max, Count, Case, When, F, Q, Value,
    ExpressionWrapper, DurationField, DateTimeField, Window,
)
import requests
from datetime import timedelta
from datetime import datetime, date
from typing import Dict, Any, List, Tuple, Optional

import requests
from django.db.models import (
    Q,
    Count,
    Min,
    Max,
    Sum,
    Case,
    When,
    IntegerField,
    Value,
)
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from .models import ChecklistItem  # ✅ must exist in your app

# ✅ optional imports (safe)
try:
    from .models import Checklist  # if you have Checklist model in same app
except Exception:
    Checklist = None

try:
    from .models import StageHistory  # if exists in same app
except Exception:
    StageHistory = None

try:
    from django.core.exceptions import FieldDoesNotExist
except Exception:
    FieldDoesNotExist = Exception

try:
    from django.contrib.postgres.aggregates import ArrayAgg
except Exception:
    ArrayAgg = None


from django.conf import settings
from django.db.models import (
    Avg, Max, Count, Case, When, F, Q, Value,
    ExpressionWrapper, DurationField, DateTimeField, Window,
)
from django.db.models.functions import (
    Coalesce, Lower, Replace, Now, RowNumber,
)
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ChecklistItemSubmission


import requests
from datetime import timedelta



from collections import defaultdict
import logging
import requests

from django.db.models import Count, Min, Max, Q, OuterRef, Subquery
from django.http import HttpResponse
from django.utils import timezone

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from openpyxl import Workbook

from .models import ChecklistItem, ChecklistItemSubmission

logger = logging.getLogger(__name__)


class UnitChecklistReportAPIView(APIView):
    """
    V2 Report (NEW):
    - Column order as requested
    - 0 => "-" (IDs excluded)
    - Percent denom 0 => "-" (NOT 100)
    - Percent values include "%" symbol in API + Excel
    - If End Date not present => No Of Days = (today - Start Date)
    - Role-wise filters (row-level)
    - GROUP BY: tower + unit + stage
    - Snag logic via submissions rejected_by_checker (distinct checklist_item_id)
    """

    permission_classes = [permissions.IsAuthenticated]

    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    SUB_REJECTED_BY_CHECKER = "rejected_by_checker"

    PROJECTS_BASE_URL = "https://konstruct.world"
    STAGE_DETAILS_URL = "/projects/get-stage-details-by-project-id/{pid}/"

    COLUMNS = [
        "Tower", "Unit Id", "Unit No", "Checklist", "Stage",
        "Total Checkpoint(excluding user genrated chechklist)",
        "No Snag Found",
        "Total Snag point",
        "User Genrated Checkpoint",
        "Snag Flat Rediness",
        "Snag Completed",
        "Snag Pending",
        "De snag by checker",
        "De Snag Complete percent",
        "De Snag Pending Percent",
        "Overall flat rediness",
        "Status",
        "Pending With The Maker",
        "Pending With The Checker",
        "Start Date",
        "End Date",
        "No Of Days",
    ]

    # ---------------- utils ----------------
    def _truthy(self, v):
        return str(v).strip().lower() in ("1", "true", "yes", "y", "on", "xlsx")

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined", "all"):
                continue
            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _pct_or_dash(self, num, den):
        # denom 0 => "-"
        try:
            den = float(den or 0)
            if den <= 0:
                return "-"
            val = round((float(num or 0) / den) * 100.0, 2)
            # 0% also show "-"
            if val == 0.0:
                return "-"
            return val
        except Exception:
            return "-"

    def _fmt_pct(self, v):
        # Convert 46.21 -> "46.21%" ; "-" stays "-"
        if v in ("-", None, ""):
            return "-"
        try:
            return f"{float(v)}%"
        except Exception:
            return "-"

    def _dash_if_zero(self, v):
        if v is None:
            return "-"
        try:
            if isinstance(v, (int, float)) and float(v) == 0.0:
                return "-"
        except Exception:
            pass
        return v

    # ---------------- role-wise filters (row-level) ----------------
    def _norm_role(self, s: str):
        s = (s or "").strip().upper()
        if not s:
            return None
        if s in ("INITIALIZER", "INITIALISER", "INIT", "INITIAL"):
            return "INITIALISER"
        if s in ("MAKER", "MK"):
            return "MAKER"
        if s in ("CHECKER", "INSPECTOR", "CK"):
            return "CHECKER"
        if s in ("COMPLETED", "DONE"):
            return "COMPLETED"
        if s in ("ALL",):
            return None
        return s

    def _get_role_filters(self, request):
        params = request.query_params
        tokens = []
        for k in ("pending_from", "pending_from_role", "pending_from_roles", "role", "roles"):
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))

        out = []
        seen = set()
        for t in tokens:
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            r = self._norm_role(s)
            if not r:
                continue
            if r in seen:
                continue
            seen.add(r)
            out.append(r)
        return out or None

    # ---------------- project service helpers ----------------
    def _forward_auth_headers(self, request):
        h = {}
        auth = request.META.get("HTTP_AUTHORIZATION")
        if auth:
            h["Authorization"] = auth
        return h

    def _safe_json_get(self, url, headers=None, timeout=10, debug_on=False):
        try:
            r = requests.get(url, headers=headers or {}, timeout=timeout)
            if r.status_code >= 400:
                if debug_on:
                    logger.info("PROJECT_API_FAIL %s %s %s", url, r.status_code, (r.text or "")[:200])
                return None
            return r.json()
        except Exception as e:
            if debug_on:
                logger.info("PROJECT_API_EXC %s %s", url, repr(e))
            return None

    def _extract_list(self, payload):
        if payload is None:
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for k in ("results", "data", "items", "stages"):
                v = payload.get(k)
                if isinstance(v, list):
                    return v
        return []

    def _resolve_tower_and_unit_labels(self, request, *, project_ids, tower_ids_needed, debug_on=False):
        headers = self._forward_auth_headers(request)
        tower_name_map = {}
        flat_number_map = {}

        for pid in (project_ids or []):
            url = f"{self.PROJECTS_BASE_URL}/projects/buildings/by_project/{pid}/"
            payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
            buildings = self._extract_list(payload)
            for b in buildings:
                bid = b.get("id") or b.get("building_id") or b.get("pk")
                name = b.get("name") or b.get("building_name") or b.get("tower_name")
                if bid is None:
                    continue
                if name:
                    tower_name_map[int(bid)] = str(name)

        for tid in sorted({int(x) for x in (tower_ids_needed or []) if x is not None}):
            url = f"{self.PROJECTS_BASE_URL}/projects/levels-with-flats/{tid}/"
            payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
            floors = self._extract_list(payload)
            for fl in floors:
                flats = fl.get("flats") or []
                if not isinstance(flats, list):
                    continue
                for f in flats:
                    fid = f.get("id") or f.get("flat_id") or f.get("pk")
                    num = f.get("number") or f.get("unit_no") or f.get("unit_number")
                    if fid is None:
                        continue
                    if num is not None:
                        flat_number_map[int(fid)] = str(num)

        return tower_name_map, flat_number_map

    def _resolve_stage_labels(self, request, *, project_ids, debug_on=False):
        headers = self._forward_auth_headers(request)
        stage_name_map = {}

        for pid in (project_ids or []):
            url = f"{self.PROJECTS_BASE_URL}{self.STAGE_DETAILS_URL.format(pid=pid)}"
            payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
            stages = self._extract_list(payload)
            for st in stages:
                sid = st.get("id") or st.get("stage_id") or st.get("pk")
                name = st.get("name") or st.get("stage_name") or st.get("title")
                if sid is None:
                    continue
                if name:
                    stage_name_map[int(sid)] = str(name)

        return stage_name_map

    def _scope_filters(self, request):
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")
        checklist_ids = self._get_ids(request, "checklist_id", "checklist_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids
        if checklist_ids:
            filters["checklist_id__in"] = checklist_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
            "checklist_ids": checklist_ids or [],
        }
        return filters, meta, None

    # ---------------- excel ----------------
    def _excel(self, *, meta, columns, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "UnitChecklistReportV2"
        ws.append(columns)

        for r in rows:
            ws.append([r.get(c, "") for c in columns])

        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_checklist_report_v2_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------------- main ----------------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))
        today = timezone.localdate()

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        role_filter = self._get_role_filters(request)

        base_items = (
            ChecklistItem.objects
            .filter(**filters)
            .select_related("checklist")
            .only(
                "id", "status", "checklist_id",
                "checklist__id",
                "checklist__name",
                "checklist__stage_id",
                "checklist__building_id",
                "checklist__flat_id",
                "checklist__user_generated_id",
            )
        )

        latest_sub_qs = (
            ChecklistItemSubmission.objects
            .filter(checklist_item=OuterRef("pk"))
            .order_by("-attempts", "-created_at", "-id")
        )

        items = base_items.annotate(
            latest_sub_attempt=Subquery(latest_sub_qs.values("attempts")[:1]),
        )

        ns = self.STATUS_NOT_STARTED.lower()
        comp = self.STATUS_COMPLETED.lower()
        pm = self.STATUS_PENDING_FOR_MAKER.lower()
        tm = self.STATUS_TEMP_MAKER.lower()
        pi = self.STATUS_PENDING_FOR_INSPECTOR.lower()
        ti = self.STATUS_TEMP_INSPECTOR.lower()
        ps = self.STATUS_PENDING_FOR_SUPERVISOR.lower()

        agg = defaultdict(lambda: {
            "building_id": None,
            "flat_id": None,
            "stage_id": None,
            "checklist_names": set(),

            "total_all": 0,
            "total_sys": 0,
            "total_ug": 0,

            "not_started_all": 0,

            "checker_check_completed": 0,
            "checker_check_pending": 0,

            "maker_work_completed": 0,
            "maker_work_pending": 0,
        })

        for it in items.iterator(chunk_size=2000):
            b_id = getattr(it.checklist, "building_id", None)
            f_id = getattr(it.checklist, "flat_id", None)
            s_id = getattr(it.checklist, "stage_id", None)
            cname = (getattr(it.checklist, "name", "") or "").strip()
            key = (b_id, f_id, s_id)

            row = agg[key]
            row["building_id"] = b_id
            row["flat_id"] = f_id
            row["stage_id"] = s_id
            if cname:
                row["checklist_names"].add(cname)

            row["total_all"] += 1

            is_ug = bool(getattr(it.checklist, "user_generated_id", None))
            if is_ug:
                row["total_ug"] += 1
            else:
                row["total_sys"] += 1

            st_l = ((it.status or "").strip().lower())
            latest_attempt = int(getattr(it, "latest_sub_attempt", None) or 0)

            if st_l == ns:
                row["not_started_all"] += 1

            if st_l == comp:
                row["checker_check_completed"] += 1

            if st_l in (pi, ti, ps):
                row["checker_check_pending"] += 1

            if st_l in (pm, tm):
                row["maker_work_pending"] += 1

            if st_l in (pi, ti, ps) and latest_attempt > 0:
                row["maker_work_completed"] += 1

        tower_ids_needed = {r["building_id"] for r in agg.values() if r.get("building_id") is not None}
        tower_name_map, flat_number_map = self._resolve_tower_and_unit_labels(
            request,
            project_ids=meta["project_ids"],
            tower_ids_needed=tower_ids_needed,
            debug_on=debug_on,
        )
        stage_name_map = self._resolve_stage_labels(
            request,
            project_ids=meta["project_ids"],
            debug_on=debug_on,
        )

        sub_filters = {"checklist_item__checklist__project_id__in": meta["project_ids"]}
        if meta["stage_ids"]:
            sub_filters["checklist_item__checklist__stage_id__in"] = meta["stage_ids"]
        if meta["building_ids"]:
            sub_filters["checklist_item__checklist__building_id__in"] = meta["building_ids"]
        if meta["unit_ids"]:
            sub_filters["checklist_item__checklist__flat_id__in"] = meta["unit_ids"]
        if meta["checklist_ids"]:
            sub_filters["checklist_item__checklist_id__in"] = meta["checklist_ids"]

        vals = [
            "checklist_item__checklist__building_id",
            "checklist_item__checklist__flat_id",
            "checklist_item__checklist__stage_id",
        ]

        snag_qs = ChecklistItemSubmission.objects.filter(
            **sub_filters,
            status__iexact=self.SUB_REJECTED_BY_CHECKER,
        ).filter(
            checklist_item__checklist__user_generated_id__isnull=True
        )

        snag_grouped = snag_qs.values(*vals).annotate(
            snag_points=Count("checklist_item_id", distinct=True),
        )
        snag_points_map = {}
        for g in snag_grouped:
            k = (
                g.get("checklist_item__checklist__building_id"),
                g.get("checklist_item__checklist__flat_id"),
                g.get("checklist_item__checklist__stage_id"),
            )
            snag_points_map[k] = int(g.get("snag_points") or 0)

        closed_snag_qs = snag_qs.filter(checklist_item__status__iexact=self.STATUS_COMPLETED)
        closed_grouped = closed_snag_qs.values(*vals).annotate(
            closed_points=Count("checklist_item_id", distinct=True),
        )
        closed_snag_points_map = {}
        for g in closed_grouped:
            k = (
                g.get("checklist_item__checklist__building_id"),
                g.get("checklist_item__checklist__flat_id"),
                g.get("checklist_item__checklist__stage_id"),
            )
            closed_snag_points_map[k] = int(g.get("closed_points") or 0)

        date_grouped = (
            ChecklistItemSubmission.objects
            .filter(**sub_filters)
            .values(*vals)
            .annotate(
                start_dt=Min("created_at"),
                end_dt=Max("created_at"),
            )
        )
        start_end_map = {}
        for g in date_grouped:
            k = (
                g.get("checklist_item__checklist__building_id"),
                g.get("checklist_item__checklist__flat_id"),
                g.get("checklist_item__checklist__stage_id"),
            )
            start_end_map[k] = {"start": g.get("start_dt"), "end": g.get("end_dt")}

        rows = []

        for key, a in agg.items():
            b_id, f_id, s_id = key

            tower_label = tower_name_map.get(int(b_id)) if b_id is not None else ""
            if not tower_label:
                tower_label = f"Tower {b_id}" if b_id is not None else ""

            unit_no = flat_number_map.get(int(f_id)) if f_id is not None else ""
            if unit_no is None:
                unit_no = ""

            stage_label = stage_name_map.get(int(s_id)) if s_id is not None else ""
            if stage_label is None:
                stage_label = ""

            total_all = int(a["total_all"] or 0)
            total_sys = int(a["total_sys"] or 0)
            total_ug = int(a["total_ug"] or 0)

            not_started_all = int(a["not_started_all"] or 0)
            checker_completed = int(a["checker_check_completed"] or 0)
            checker_pending = int(a["checker_check_pending"] or 0)
            maker_pending = int(a["maker_work_pending"] or 0)
            maker_completed_to_checker = int(a["maker_work_completed"] or 0)

            snag_completed = checker_completed + maker_completed_to_checker
            snag_pending = maker_pending

            if total_all > 0 and not_started_all == total_all:
                status_disp = "Not Started"
            elif total_all > 0 and checker_completed == total_all:
                status_disp = "Completed"
            else:
                status_disp = "Pending"

            total_snag = int(snag_points_map.get(key, 0) or 0)
            de_snag = int(closed_snag_points_map.get(key, 0) or 0)

            no_snag_found = max(0, total_sys - total_snag)

            de_snag_complete_pct = self._fmt_pct(self._pct_or_dash(de_snag, total_snag))
            de_snag_pending_pct = self._fmt_pct(self._pct_or_dash(max(0, total_snag - de_snag), total_snag))

            denom_all = (total_sys + total_ug)

            # Snag Flat Readiness = No Snag Found / (Total Sys + UG)
            snag_flat_readiness = self._fmt_pct(self._pct_or_dash(no_snag_found, denom_all))

            # Overall = (No Snag Found + De-snag) / (Total Sys + UG)
            overall_readiness = self._fmt_pct(self._pct_or_dash((no_snag_found + de_snag), denom_all))

            se = start_end_map.get(key) or {}
            sdt = se.get("start")
            edt = se.get("end")

            start_date = sdt.date().isoformat() if sdt else ""

            if status_disp == "Completed":
                end_date = edt.date().isoformat() if edt else ""
            elif status_disp == "Not Started":
                end_date = ""
            else:
                end_date = "Not Ended" if start_date else ""

            # ✅ NEW: No Of Days
            # - If start exists:
            #   - if completed and end exists => end-start
            #   - else => today-start
            no_days = ""
            if sdt:
                start_d = sdt.date()
                if status_disp == "Completed" and edt:
                    no_days = (edt.date() - start_d).days
                else:
                    no_days = (today - start_d).days

            row = {
                "Tower": tower_label,
                "Unit Id": f_id if f_id is not None else "",
                "Unit No": unit_no,
                "Checklist": "Multiple" if len(a["checklist_names"]) != 1 else list(a["checklist_names"])[0],
                "Stage": stage_label,

                "Total Checkpoint(excluding user genrated chechklist)": self._dash_if_zero(total_sys),
                "No Snag Found": self._dash_if_zero(no_snag_found),
                "Total Snag point": self._dash_if_zero(total_snag),
                "User Genrated Checkpoint": self._dash_if_zero(total_ug),

                "Snag Flat Rediness": snag_flat_readiness,
                "Snag Completed": self._dash_if_zero(snag_completed),
                "Snag Pending": self._dash_if_zero(snag_pending),

                "De snag by checker": self._dash_if_zero(de_snag),
                "De Snag Complete percent": de_snag_complete_pct,
                "De Snag Pending Percent": de_snag_pending_pct,

                "Overall flat rediness": overall_readiness,

                "Status": status_disp,
                "Pending With The Maker": self._dash_if_zero(maker_pending),
                "Pending With The Checker": self._dash_if_zero(checker_pending),

                "Start Date": start_date,
                "End Date": end_date,
                "No Of Days": self._dash_if_zero(no_days) if isinstance(no_days, int) else (no_days or ""),
            }

            rows.append(row)

        role_filter_applied = role_filter or []
        if role_filter_applied:
            rf = set(role_filter_applied)

            def keep(r):
                if "INITIALISER" in rf and (r.get("Status") == "Not Started"):
                    return True
                if "COMPLETED" in rf and (str(r.get("Status") or "").lower() == "completed"):
                    return True
                if "MAKER" in rf and r.get("Pending With The Maker") not in ("-", "", None) and int(r.get("Pending With The Maker")) > 0:
                    return True
                if "CHECKER" in rf and r.get("Pending With The Checker") not in ("-", "", None) and int(r.get("Pending With The Checker")) > 0:
                    return True
                return False

            rows = [r for r in rows if keep(r)]

        def _unit_sort_key(u):
            s = str(u or "").strip()
            if s.isdigit():
                return (0, int(s))
            return (1, s)

        rows.sort(key=lambda r: (str(r.get("Tower") or ""), _unit_sort_key(r.get("Unit No")), str(r.get("Stage") or "")))

        meta_out = {
            **meta,
            "total_rows": len(rows),
            "role_filter_applied": role_filter_applied,
            "export_hint": "Add ?export=true to download Excel (filters apply).",
        }

        out = {"meta": meta_out, "columns": self.COLUMNS, "rows": rows}

        if export:
            return self._excel(meta=meta_out, columns=self.COLUMNS, rows=rows)

        return Response(out)






















from collections import defaultdict
import logging
import requests
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import Count
from openpyxl import Workbook
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from .models import ChecklistItemSubmission

logger = logging.getLogger(__name__)


class TowerSnagSummaryAPIView(APIView):
    """
    Tower/building level summary:
    - total flats (from Projects service)
    - flats initialized (>=1 submission exists)
    - snags raised (distinct checklist_item rejected at least once)
    - snags de-snaged (rejected at least once AND now ChecklistItem.status == completed)
    - pending snags (raised - de-snaged)
    """

    permission_classes = [permissions.IsAuthenticated]

    STATUS_COMPLETED = "completed"
    SUB_REJECTED_BY_CHECKER = "rejected_by_checker"

    PROJECTS_BASE_URL = "https://konstruct.world"

    # ---------------- utils ----------------
    def _truthy(self, v):
        return str(v).strip().lower() in ("1", "true", "yes", "y", "on", "xlsx")

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out, seen = [], set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined", "all"):
                continue
            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _forward_auth_headers(self, request):
        h = {}
        auth = request.META.get("HTTP_AUTHORIZATION")
        if auth:
            h["Authorization"] = auth
        return h

    def _safe_json_get(self, url, headers=None, timeout=10):
        try:
            r = requests.get(url, headers=headers or {}, timeout=timeout)
            if r.status_code >= 400:
                logger.info("PROJECT_API_FAIL %s %s %s", url, r.status_code, (r.text or "")[:200])
                return None
            return r.json()
        except Exception as e:
            logger.info("PROJECT_API_EXC %s %r", url, e)
            return None

    def _extract_list(self, payload):
        if payload is None:
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for k in ("results", "data", "items", "stages"):
                v = payload.get(k)
                if isinstance(v, list):
                    return v
        return []

    def _resolve_tower_names(self, request, project_ids, tower_ids):
        """
        Get building/tower names via:
        /projects/buildings/by_project/{pid}/
        """
        headers = self._forward_auth_headers(request)
        tower_name_map = {}

        for pid in (project_ids or []):
            url = f"{self.PROJECTS_BASE_URL}/projects/buildings/by_project/{pid}/"
            payload = self._safe_json_get(url, headers=headers)
            buildings = self._extract_list(payload)
            for b in buildings:
                bid = b.get("id") or b.get("building_id") or b.get("pk")
                name = b.get("name") or b.get("building_name") or b.get("tower_name")
                if bid is None:
                    continue
                if name:
                    tower_name_map[int(bid)] = str(name)

        # ensure requested ids have fallback labels
        for tid in tower_ids or []:
            try:
                tid_int = int(tid)
            except Exception:
                continue
            tower_name_map.setdefault(tid_int, f"Tower {tid_int}")

        return tower_name_map

    def _get_total_flats_per_tower(self, request, tower_ids):
        """
        Get total flats count from:
        /projects/levels-with-flats/{tower_id}/
        """
        headers = self._forward_auth_headers(request)
        out = {}

        for tid in (tower_ids or []):
            try:
                tid_int = int(tid)
            except Exception:
                continue

            url = f"{self.PROJECTS_BASE_URL}/projects/levels-with-flats/{tid_int}/"
            payload = self._safe_json_get(url, headers=headers)
            floors = self._extract_list(payload)

            flat_ids = set()
            for fl in floors:
                flats = fl.get("flats") or []
                if not isinstance(flats, list):
                    continue
                for f in flats:
                    fid = f.get("id") or f.get("flat_id") or f.get("pk")
                    if fid is not None:
                        flat_ids.add(int(fid))

            out[tid_int] = len(flat_ids)

        return out

    # ---------------- excel ----------------
    def _excel(self, *, meta, columns, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "TowerSnagSummary"
        ws.append(columns)

        for r in rows:
            ws.append([r.get(c, "") for c in columns])

        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"tower_snag_summary_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------------- main ----------------
    def get(self, request):
        export = self._truthy(request.query_params.get("export"))

        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return Response({"detail": "project_id is required."}, status=400)

        # accept both tower_id and building_id
        tower_ids = self._get_ids(
            request,
            "building_id", "building_ids",
            "tower_id", "tower_ids",
        )
        if not tower_ids:
            return Response({"detail": "building_id/tower_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "tower_ids": tower_ids,
            "stage_ids": stage_ids or [],
            "export_hint": "Add ?export=true to download Excel (filters apply).",
            "definitions": {
                "total_flats": "Count from Projects service /projects/levels-with-flats/{tower_id}/",
                "total_flats_initialized": "Distinct flats that have >=1 ChecklistItemSubmission in this tower scope",
                "total_snags_raised": "DISTINCT checklist_item with submission.status == rejected_by_checker",
                "total_snags_desnaged": "DISTINCT rejected checklist_item AND current ChecklistItem.status == completed",
                "pending_for_snag": "total_snags_raised - total_snags_desnaged",
            },
        }

        # ---- total flats from Projects service
        tower_name_map = self._resolve_tower_names(request, project_ids, tower_ids)
        total_flats_map = self._get_total_flats_per_tower(request, tower_ids)

        # ---- base submission filters
        sub_filters = {
            "checklist_item__checklist__project_id__in": project_ids,
            "checklist_item__checklist__building_id__in": tower_ids,
        }
        if stage_ids:
            sub_filters["checklist_item__checklist__stage_id__in"] = stage_ids

        # 1) flats initialized (>=1 submission)
        init_grouped = (
            ChecklistItemSubmission.objects
            .filter(**sub_filters)
            .values("checklist_item__checklist__building_id")
            .annotate(total_flats_initialized=Count("checklist_item__checklist__flat_id", distinct=True))
        )
        flats_initialized_map = {
            int(g["checklist_item__checklist__building_id"]): int(g["total_flats_initialized"] or 0)
            for g in init_grouped
        }

        # 2) snags raised (distinct checklist_item)
        snag_qs = ChecklistItemSubmission.objects.filter(
            **sub_filters,
            status__iexact=self.SUB_REJECTED_BY_CHECKER,
        )

        snag_grouped = (
            snag_qs.values("checklist_item__checklist__building_id")
            .annotate(total_snags_raised=Count("checklist_item_id", distinct=True))
        )
        snags_raised_map = {
            int(g["checklist_item__checklist__building_id"]): int(g["total_snags_raised"] or 0)
            for g in snag_grouped
        }

        # 3) snags de-snaged (rejected at least once AND now completed)
        desnag_grouped = (
            snag_qs.filter(checklist_item__status__iexact=self.STATUS_COMPLETED)
            .values("checklist_item__checklist__building_id")
            .annotate(total_snags_desnaged=Count("checklist_item_id", distinct=True))
        )
        snags_desnaged_map = {
            int(g["checklist_item__checklist__building_id"]): int(g["total_snags_desnaged"] or 0)
            for g in desnag_grouped
        }

        rows = []
        for tid in tower_ids:
            tid_int = int(tid)
            total_flats = int(total_flats_map.get(tid_int, 0) or 0)
            total_flats_initialized = int(flats_initialized_map.get(tid_int, 0) or 0)

            total_snags_raised = int(snags_raised_map.get(tid_int, 0) or 0)
            total_snags_desnaged = int(snags_desnaged_map.get(tid_int, 0) or 0)
            pending_for_snag = max(total_snags_raised - total_snags_desnaged, 0)

            rows.append({
                "tower_id": tid_int,
                "tower": tower_name_map.get(tid_int) or f"Tower {tid_int}",
                "total_flats": total_flats,
                "total_flats_initialized": total_flats_initialized,
                "total_snags_raised": total_snags_raised,
                "total_snags_desnaged": total_snags_desnaged,
                "pending_for_snag": pending_for_snag,
            })

        rows.sort(key=lambda r: (r.get("tower") or "", r.get("tower_id") or 0))

        columns = [
            "tower_id", "tower",
            "total_flats",
            "total_flats_initialized",
            "total_snags_raised",
            "total_snags_desnaged",
            "pending_for_snag",
        ]

        payload = {"meta": meta, "columns": columns, "rows": rows}

        if export:
            return self._excel(meta=meta, columns=columns, rows=rows)

        return Response(payload, status=200)





# views_dashboard.py (add this new API)
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import Q, Count, Case, When, IntegerField, Sum
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from openpyxl import Workbook

from checklists.models import ChecklistItem


class UnitStageRoleSummaryAPIView(APIView):
    """
    Summary API (like your screenshot):

    total_units
    pending_yet_to_start     -> unit where ALL items are not_started
    initialised_unit_count   -> total_units - pending_yet_to_start
    work_in_progress_unit    -> started but NOT (complete or only-checker-left)
    yet_to_verify            -> checker pending exists AND no maker/supervisor pending AND no not_started
    complete                 -> unit where ALL items are completed

    Filters supported:
    - project_id (mandatory, supports multi)
    - stage_id/stage_ids (optional)
    - building_id/building_ids (optional) alias: tower_id/tower_ids
    - unit_id/unit_ids (optional) alias: flat_id/flat_ids
    - pending_from / role (optional): MAKER,CHECKER,INITIALISER (filters units by pending label)

    Flags:
    - export=true  -> downloads Excel
    - debug=true   -> prints debug logs + returns debug block in JSON
    """

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[UNIT_SUMMARY_API]", *args)

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        """
        Supports:
        - ?pending_from=MAKER
        - ?pending_from=MAKER,CHECKER
        - ?role=INITIALISER
        - ?role=MAKER&role=CHECKER
        """
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        """
        Applies on ChecklistItem via checklist__*
        Mandatory:
        - project_id / project_ids (supports multi)
        Optional:
        - stage_id / stage_ids
        - building_id / building_ids (alias tower_id/tower_ids)
        - unit_id / unit_ids (alias flat_id/flat_ids)
        """
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _excel(self, *, meta, counts, unit_rows):
        wb = Workbook()

        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in counts.items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        ws2 = wb.create_sheet("Units")
        ws2.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws2.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_stage_summary_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------- MAIN ----------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER
        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)

        # Group by UNIT (tower + flat). Stage is only a FILTER (so unit counts don't get duplicated).
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        unit_rows_for_excel = []
        debug_preview = []

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            # Unit pending_from label
            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter (if user selected MAKER/CHECKER/INITIALISER)
            if role_filter:
                # keep unit if ANY selected role appears in pending_from
                if not any(r in labels for r in role_filter):
                    continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            # Bucket logic (mutually exclusive)
            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                # Yet to verify = only checker left (no maker + no initializer)
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            unit_rows_for_excel.append({
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            })

            if debug_on and len(debug_preview) < 15:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        counts = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "counts": counts,
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "note": "If any count looks wrong, share one preview_units row.",
            }

        if export:
            # Excel will contain Summary + Units breakdown
            return self._excel(meta=payload["meta"], counts=counts, unit_rows=unit_rows_for_excel)

        return Response(payload, status=200)




# views_dashboard.py (FULL REPLACEMENT)
# ------------------------------------------------------------
# WorkInProgressUnitBreakdownAPIView
#
# ✅ What it does:
# - Counts ONLY "Work In Progress" units (WIP) for given filters
# - WIP definition (as you confirmed):
#   1) Unit is NOT fully completed
#   2) Unit has ZERO not_started items (ns == 0)  -> so INITIALISER never comes in WIP
#   3) Unit has maker/supervisor pending (maker_pending + supervisor_pending > 0)
#   4) If only checker pending (and maker/sup pending == 0) => NOT WIP (that's Yet-To-Verify bucket)
#
# ✅ Supports filters:
# - project_id (mandatory, supports multi)
# - stage_id(s)
# - building_id(s) / tower_id(s)
# - unit_id(s) / flat_id(s)
# - checklist_id(s)  (optional)
# - pending_from filter: pending_from=MAKER or pending_from=CHECKER
#
# ✅ Extra:
# - debug=true -> prints logs + includes debug preview
# - export=true -> downloads excel of WIP units (filters apply)
# - include_rows=true&limit=200 -> returns sample WIP unit rows in response
# ------------------------------------------------------------


class WorkInProgressUnitBreakdownAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # --- status constants (keep exactly as your DB values) ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"
    # optional (safe)
    STATUS_TEMP_SUPERVISOR = "tetmpory_supervisor"

    # ---------------- helpers ----------------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on", "t")

    def _dbg(self, on, *args):
        if on:
            print("[WIP_DEBUG]", *args)

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            k = str(val)
            if k in seen:
                continue
            seen.add(k)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _scope_filters(self, request):
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")
        checklist_ids = self._get_ids(request, "checklist_id", "checklist_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids
        if checklist_ids:
            filters["checklist_id__in"] = checklist_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
            "checklist_ids": checklist_ids or [],
        }
        return filters, meta, None

    def _excel(self, *, meta, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "WIP Units"

        ws.append(
            [
                "tower_id",
                "tower_label",
                "unit_id",
                "unit_no_label",
                "stage_id",
                "stage_label",
                "total_items",
                "not_started",
                "completed",
                "maker_pending",
                "supervisor_pending",
                "checker_pending",
                "pending_from",
            ]
        )

        for r in rows:
            ws.append(
                [
                    r.get("tower_id"),
                    r.get("tower"),
                    r.get("unit_id"),
                    r.get("unit_no"),
                    r.get("stage_id"),
                    r.get("stage"),
                    r.get("total_items"),
                    r.get("not_started"),
                    r.get("completed"),
                    r.get("maker_pending"),
                    r.get("supervisor_pending"),
                    r.get("checker_pending"),
                    r.get("pending_from"),
                ]
            )

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"wip_units_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------------- main ----------------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))
        include_rows = self._truthy(request.query_params.get("include_rows"))
        limit = int(request.query_params.get("limit") or 200)

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        # optional role filter: pending_from=MAKER,CHECKER
        role_filter = self._get_ids(request, "pending_from", "pending_froms", "role", "roles")
        role_filter = {str(x).strip().upper() for x in (role_filter or [])}

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter or "none")

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .select_related("checklist")
            .only(
                "id", "status",
                "checklist__building_id",
                "checklist__flat_id",
                "checklist__stage_id",
            )
        )

        ns = self.STATUS_NOT_STARTED.lower()
        comp = self.STATUS_COMPLETED.lower()

        pm = self.STATUS_PENDING_FOR_MAKER.lower()
        tm = self.STATUS_TEMP_MAKER.lower()

        pi = self.STATUS_PENDING_FOR_INSPECTOR.lower()
        ti = self.STATUS_TEMP_INSPECTOR.lower()

        ps = self.STATUS_PENDING_FOR_SUPERVISOR.lower()
        ts = self.STATUS_TEMP_SUPERVISOR.lower()

        # group per (tower, unit, stage)
        per_unit = defaultdict(lambda: {
            "tower_id": None,
            "unit_id": None,
            "stage_id": None,

            "total_items": 0,
            "not_started": 0,
            "completed": 0,

            "maker_pending": 0,
            "supervisor_pending": 0,
            "checker_pending": 0,
        })

        items_seen = 0
        for it in qs.iterator(chunk_size=3000):
            items_seen += 1

            tower_id = getattr(it.checklist, "building_id", None)
            unit_id = getattr(it.checklist, "flat_id", None)
            stage_id = getattr(it.checklist, "stage_id", None)

            key = (tower_id, unit_id, stage_id)
            row = per_unit[key]
            row["tower_id"] = tower_id
            row["unit_id"] = unit_id
            row["stage_id"] = stage_id

            row["total_items"] += 1
            st = (it.status or "").strip().lower()

            if st == ns:
                row["not_started"] += 1
            if st == comp:
                row["completed"] += 1

            if st in (pm, tm):
                row["maker_pending"] += 1
            if st in (ps, ts):
                row["supervisor_pending"] += 1
            if st in (pi, ti):
                row["checker_pending"] += 1

        self._dbg(debug_on, "ITEMS_SEEN:", items_seen)
        self._dbg(debug_on, "UNITS_KEYS:", len(per_unit))

        # ---- Compute WIP units ----
        wip_total_units = 0
        by_pending_from = {}
        maker_supervisor_split = {
            "units_with_maker_pending": 0,
            "units_with_supervisor_pending": 0,
            "units_with_both_maker_and_supervisor_pending": 0,
            "units_with_maker_only_pending": 0,
            "units_with_supervisor_only_pending": 0,
        }

        wip_rows = []
        debug_preview = []

        for (tower_id, unit_id, stage_id), r in per_unit.items():
            total = r["total_items"]
            if total <= 0:
                continue

            ns_cnt = r["not_started"]
            comp_cnt = r["completed"]
            maker_p = r["maker_pending"]
            sup_p = r["supervisor_pending"]
            checker_p = r["checker_pending"]

            # exclude completed units
            if comp_cnt == total:
                continue

            # ✅ FIX: exclude ONLY "Yet to Start" units (all not_started)
            # Earlier code was excluding ns_cnt > 0 which was too strict.
            if ns_cnt == total:
                continue

            # WIP must have maker/supervisor phase
            if (maker_p + sup_p) == 0:
                continue

            labels = []
            if (maker_p + sup_p) > 0:
                labels.append("MAKER")
            if checker_p > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter
            if role_filter and not any(x in labels for x in role_filter):
                continue

            wip_total_units += 1
            by_pending_from[pending_from] = by_pending_from.get(pending_from, 0) + 1

            has_maker = maker_p > 0
            has_sup = sup_p > 0
            if has_maker:
                maker_supervisor_split["units_with_maker_pending"] += 1
            if has_sup:
                maker_supervisor_split["units_with_supervisor_pending"] += 1
            if has_maker and has_sup:
                maker_supervisor_split["units_with_both_maker_and_supervisor_pending"] += 1
            if has_maker and not has_sup:
                maker_supervisor_split["units_with_maker_only_pending"] += 1
            if has_sup and not has_maker:
                maker_supervisor_split["units_with_supervisor_only_pending"] += 1

            row_out = {
                "tower_id": tower_id,
                "unit_id": unit_id,
                "stage_id": stage_id,

                "tower": f"Tower#{tower_id}" if tower_id is not None else "",
                "unit_no": str(unit_id) if unit_id is not None else "",
                "stage": f"Stage#{stage_id}" if stage_id is not None else "",

                "total_items": total,
                "not_started": ns_cnt,
                "completed": comp_cnt,

                "maker_pending": maker_p,
                "supervisor_pending": sup_p,
                "checker_pending": checker_p,

                "pending_from": pending_from,
            }

            if include_rows and len(wip_rows) < limit:
                wip_rows.append(row_out)

            if debug_on and len(debug_preview) < 10:
                debug_preview.append(row_out)

        payload = {
            "meta": {
                **meta,
                "total_unit_keys_seen": len(per_unit),
                "items_seen": items_seen,
                "role_filter_applied": sorted(list(role_filter)) if role_filter else [],
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "rows_hint": "Add ?include_rows=true&limit=200 to return sample unit rows.",
                "debug_hint": "Add ?debug=true for print logs + debug preview.",
            },
            "work_in_progress_units": {"count": wip_total_units},
            "breakdown": {
                "by_pending_from": by_pending_from,
                "maker_supervisor_split": maker_supervisor_split,
            },
        }

        if include_rows:
            payload["rows"] = wip_rows

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "preview": debug_preview,
                "note": "Share debug.preview if any mismatch.",
            }

        if export:
            return self._excel(meta=payload["meta"], rows=wip_rows if include_rows else [])

        return Response(payload, status=200)









from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework import permissions
from openpyxl import Workbook

from checklists.models import Checklist, ChecklistItem, ChecklistItemSubmission, StageHistory




from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework import permissions
from openpyxl import Workbook

from checklists.models import Checklist, ChecklistItem, ChecklistItemSubmission, StageHistory




# views_dashboard.py (or wherever your UnitLogs views live)

from collections import defaultdict
from django.http import HttpResponse
from django.utils import timezone
from django.contrib.auth import get_user_model

from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import permissions

from openpyxl import Workbook

# ✅ these must already exist in your project (you are already using them above)
from checklists.models import (
    Checklist,
    StageHistory,
    ChecklistItem,
    ChecklistItemSubmission,
)

# ----------------------------
# Unit Checklist Logs API
# ----------------------------
class UnitChecklistLogsAPIView(UnitChecklistReportAPIView):
    """
    Unit/Flat logs timeline (stage-wise) + widgets (snag + pending + stage performance)

    Mandatory:
    - project_id (multi supported)
    - flat_id / unit_id (multi supported)

    Optional filters (multi supported):
    - stage_id/stage_ids
    - building_id/building_ids/tower_id/tower_ids
    - checklist_id/checklist_ids
    - order=asc|desc (default desc)
    - resolve_labels=true/false (default false)
    - include_system=true/false (default false) ✅ default exclude SYSTEM events
    - items=important|all|none (default important) -> items_summary control
    - export=true -> Excel download (events sheet only)
    - debug=true -> debug block

    NOTE:
    - Top-level "events" NOT returned; only "tree" has events stage-wise.
    """

    permission_classes = [permissions.IsAuthenticated]

    # ----------------------------
    # Helpers: users + labels
    # ----------------------------
    def _user_label(self, u):
        if not u:
            return ""
        # Full name preferred
        if hasattr(u, "get_full_name"):
            full = (u.get_full_name() or "").strip()
            if full:
                return full
        fn = (getattr(u, "first_name", "") or "").strip()
        ln = (getattr(u, "last_name", "") or "").strip()
        if fn or ln:
            return f"{fn} {ln}".strip()

        # fallbacks
        for k in ("username", "email"):
            v = (getattr(u, k, "") or "").strip()
            if v:
                return v
        return f"User#{u.id}"

    def _resolve_user_map(self, user_ids):
        user_ids = {int(x) for x in (user_ids or set()) if x}
        if not user_ids:
            return {}
        User = get_user_model()
        qs = User.objects.filter(id__in=list(user_ids)).only(
            "id", "username", "first_name", "last_name", "email"
        )
        return {u.id: self._user_label(u) for u in qs}

    def _enrich_payload_with_user_names(self, payload):
        """
        Adds:
        - events[].user_name
        - checklists[].created_by_name, initializer_user_name, assigned_checker_user_name
        - items_summary[].last_checker_name, last_maker_name
        - stage_history[].completed_by_user_name (fallback if name empty)
        """
        if not isinstance(payload, dict):
            return payload

        tree = payload.get("tree") or []
        user_ids = set()

        # collect ids
        for node in tree:
            for ev in (node.get("events") or []):
                uid = ev.get("user_id")
                if uid:
                    user_ids.add(int(uid))

            for ck in (node.get("checklists") or []):
                for k in ("created_by_id", "initializer_user_id", "assigned_checker_id"):
                    uid = ck.get(k)
                    if uid:
                        user_ids.add(int(uid))

            for it in (node.get("items_summary") or []):
                for k in ("last_checker_id", "last_maker_id"):
                    uid = it.get(k)
                    if uid:
                        user_ids.add(int(uid))

            for h in (node.get("stage_history") or []):
                uid = h.get("completed_by")
                if uid:
                    user_ids.add(int(uid))

        user_map = self._resolve_user_map(user_ids)

        # enrich
        for node in tree:
            for ev in (node.get("events") or []):
                uid = ev.get("user_id")
                ev["user_name"] = user_map.get(int(uid), f"User#{uid}") if uid else ""

            for ck in (node.get("checklists") or []):
                cid = ck.get("created_by_id")
                ck["created_by_name"] = user_map.get(int(cid), f"User#{cid}") if cid else ""

                iid = ck.get("initializer_user_id")
                ck["initializer_user_name"] = user_map.get(int(iid), f"User#{iid}") if iid else ""

                ach = ck.get("assigned_checker_id")
                ck["assigned_checker_user_name"] = user_map.get(int(ach), f"User#{ach}") if ach else ""

                # keep your existing assigned_checker_name too
                ck["assigned_checker_name"] = ck.get("assigned_checker_name") or ""

            for it in (node.get("items_summary") or []):
                lcid = it.get("last_checker_id")
                it["last_checker_name"] = user_map.get(int(lcid), f"User#{lcid}") if lcid else ""

                lmid = it.get("last_maker_id")
                it["last_maker_name"] = user_map.get(int(lmid), f"User#{lmid}") if lmid else ""

            for h in (node.get("stage_history") or []):
                cb = h.get("completed_by")
                # stage_history already has completed_by_name; add fallback user name
                if not (h.get("completed_by_name") or "").strip():
                    h["completed_by_user_name"] = user_map.get(int(cb), f"User#{cb}") if cb else ""
                else:
                    h["completed_by_user_name"] = h.get("completed_by_name") or ""

        # also enrich widgets.stage_performance if needed (stage labels already in your code)
        return payload

    # ----------------------------
    # Existing helpers
    # ----------------------------
    def _action_from_submission(self, sub_status: str, role: str):
        s = (sub_status or "").strip()
        if role == "CHECKER":
            if s == "rejected_by_checker":
                return "CHECKER_REJECTED"
            if s == "completed":
                return "CHECKER_COMPLETED"
            return "CHECKER_UPDATED"
        if role == "SUPERVISOR":
            if s == "rejected_by_supervisor":
                return "SUPERVISOR_REJECTED"
            return "SUPERVISOR_UPDATED"
        if role == "MAKER":
            return "MAKER_UPDATED"
        return "UPDATED"

    def _excel_events(self, meta, events):
        """
        Old behavior: export ONLY events + meta (used by ?export=true on this same API).
        ✅ Updated: includes user_name column too (if available).
        """
        wb = Workbook()
        ws = wb.active
        ws.title = "Events"

        headers = [
            "at",
            "role",
            "action",
            "project_id",
            "tower_id",
            "tower",
            "unit_id",
            "unit_no",
            "stage_id",
            "checklist_id",
            "checklist_name",
            "item_id",
            "item_title",
            "submission_id",
            "attempts",
            "submission_status",
            "user_id",
            "user_name",
            "remarks",
        ]
        ws.append(headers)

        for e in events:
            ws.append(
                [
                    e.get("at", ""),
                    e.get("role", ""),
                    e.get("action", ""),
                    e.get("project_id", ""),
                    e.get("tower_id", ""),
                    e.get("tower", ""),
                    e.get("unit_id", ""),
                    e.get("unit_no", ""),
                    e.get("stage_id", ""),
                    e.get("checklist_id", ""),
                    e.get("checklist_name", ""),
                    e.get("item_id", ""),
                    e.get("item_title", ""),
                    e.get("submission_id", ""),
                    e.get("attempts", ""),
                    e.get("submission_status", ""),
                    e.get("user_id", ""),
                    e.get("user_name", ""),
                    e.get("remarks", ""),
                ]
            )

        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_events_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def _dbg(self, on, *args):
        if on:
            print("[WIP_DEBUG]", *args)

    # ----------------------------
    # Payload builder
    # ----------------------------
    def _build_payload(
        self,
        request,
        *,
        force_resolve_labels=None,   # ✅ for Export view
        force_include_system=None,   # optional
    ):
        """
        Builds the SAME payload as GET returns.
        Reused by: UnitChecklistLogsAPIView + UnitChecklistLogsExportExcelAPIView.

        Returns: (payload, events_after_filter, err_response_or_None)
        """
        debug_on = self._truthy(request.query_params.get("debug"))

        resolve_labels = self._truthy(request.query_params.get("resolve_labels"))
        if force_resolve_labels is not None:
            resolve_labels = bool(force_resolve_labels)

        include_system = self._truthy(request.query_params.get("include_system"))
        if force_include_system is not None:
            include_system = bool(force_include_system)

        order = (request.query_params.get("order") or "desc").strip().lower()
        if order not in ("asc", "desc"):
            order = "desc"

        items_mode = (request.query_params.get("items") or "important").strip().lower()
        if items_mode not in ("important", "all", "none"):
            items_mode = "important"

        # ✅ reuse your existing multi-filter parser (same behavior)
        filters, meta, err = self._scope_filters(request)
        if err:
            return None, None, err

        # ✅ for logs, unit_ids must be present
        if not meta.get("unit_ids"):
            return (
                None,
                None,
                Response(
                    {"detail": "flat_id/unit_id is required for logs. Example: ?project_id=118&flat_id=6389"},
                    status=400,
                ),
            )

        project_ids = meta["project_ids"]
        stage_ids = meta.get("stage_ids") or []
        building_ids = meta.get("building_ids") or []
        unit_ids = meta.get("unit_ids") or []
        checklist_ids_filter = meta.get("checklist_ids") or []

        self._dbg(debug_on, "LOGS PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "LOGS META:", meta)

        # -----------------------------------
        # 1) Checklist scope
        # -----------------------------------
        cfilters = {"project_id__in": project_ids, "flat_id__in": unit_ids}
        if building_ids:
            cfilters["building_id__in"] = building_ids
        if stage_ids:
            cfilters["stage_id__in"] = stage_ids
        if checklist_ids_filter:
            cfilters["id__in"] = checklist_ids_filter

        checklists = list(
            Checklist.objects.filter(**cfilters).only(
                "id",
                "name",
                "project_id",
                "building_id",
                "flat_id",
                "stage_id",
                "status",
                "initialized_at",
                "created_at",
                "created_by_id",
                "user_generated_id",
                "assigned_checker_id",
                "assigned_checker_name",
            )
        )
        cl_ids = [c.id for c in checklists]
        if not cl_ids:
            payload = {
                "meta": {
                    **meta,
                    "order": order,
                    "resolve_labels": resolve_labels,
                    "include_system": include_system,
                    "items": items_mode,
                    "total_checklists": 0,
                    "total_events": 0,
                    "export_hint": "Add ?export=true to download Excel (events sheet).",
                    "debug_hint": "Add ?debug=true to include debug block.",
                },
                "widgets": {},
                "tree": [],
            }
            return payload, [], None

        checklist_map = {c.id: c for c in checklists}

        # -----------------------------------
        # 2) Resolve Tower/Unit labels (optional)
        # -----------------------------------
        tower_name_map, flat_number_map = ({}, {})
        if resolve_labels:
            tower_ids_needed = {c.building_id for c in checklists if c.building_id is not None}
            tower_name_map, flat_number_map = self._resolve_tower_and_unit_labels(
                request,
                project_ids=project_ids,
                tower_ids_needed=tower_ids_needed,
                debug_on=debug_on,
            )

        def _tower_label(tower_id):
            if tower_id is None:
                return ""
            if resolve_labels:
                return tower_name_map.get(int(tower_id)) or f"Tower#{tower_id}"
            return f"Tower#{tower_id}"

        def _unit_label(unit_id):
            if unit_id is None:
                return ""
            if resolve_labels:
                return flat_number_map.get(int(unit_id)) or str(unit_id)
            return str(unit_id)

        # -----------------------------------
        # 3) StageHistory
        # -----------------------------------
        sh_qs = StageHistory.objects.filter(
            project__in=project_ids,
            flat__in=unit_ids,
            checklist_id__in=cl_ids,
        )
        if stage_ids:
            sh_qs = sh_qs.filter(stage__in=stage_ids)

        stage_hist = list(
            sh_qs.only(
                "id",
                "project",
                "flat",
                "stage",
                "status",
                "started_at",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_completed_by",
                "crm_completed_by_name",
                "is_current",
                "checklist_id",
            ).order_by("started_at", "id")
        )

        stage_history_map = defaultdict(list)
        for sh in stage_hist:
            stage_history_map[sh.stage].append(
                {
                    "stage_id": sh.stage,
                    "status": sh.status,
                    "started_at": sh.started_at.isoformat() if sh.started_at else "",
                    "completed_at": sh.completed_at.isoformat() if sh.completed_at else "",
                    "completed_by": sh.completed_by or sh.crm_completed_by,
                    "completed_by_name": sh.completed_by_name or sh.crm_completed_by_name or "",
                    "is_current": bool(sh.is_current),
                    "checklist_id": sh.checklist_id,
                }
            )

        # -----------------------------------
        # 4) Items + Submissions
        # -----------------------------------
        items = list(
            ChecklistItem.objects.filter(checklist_id__in=cl_ids).only("id", "checklist_id", "title", "status")
        )
        item_map = {i.id: i for i in items}
        item_ids = [i.id for i in items]

        subs = list(
            ChecklistItemSubmission.objects.filter(checklist_item_id__in=item_ids)
            .only(
                "id",
                "checklist_item_id",
                "attempts",
                "status",
                "created_at",
                "maker_id",
                "maker_at",
                "maker_remarks",
                "supervisor_id",
                "supervised_at",
                "supervisor_remarks",
                "checker_id",
                "checked_at",
                "checker_remarks",
            )
            .order_by("created_at", "id")
        )

        # -----------------------------------
        # 5) Build Events (internal)
        # -----------------------------------
        events = []

        # Checklist-level events (SYSTEM + INITIALISER)
        for c in checklists:
            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            if c.created_at:
                events.append(
                    {
                        "at": c.created_at.isoformat(),
                        "role": "SYSTEM",
                        "action": "CHECKLIST_CREATED",
                        "project_id": c.project_id,
                        "tower_id": t_id,
                        "tower": _tower_label(t_id),
                        "unit_id": u_id,
                        "unit_no": _unit_label(u_id),
                        "stage_id": s_id,
                        "checklist_id": c.id,
                        "checklist_name": c.name,
                        "item_id": None,
                        "item_title": "",
                        "submission_id": None,
                        "attempts": None,
                        "submission_status": "",
                        "user_id": c.created_by_id,
                        "remarks": "",
                    }
                )

            if c.initialized_at:
                events.append(
                    {
                        "at": c.initialized_at.isoformat(),
                        "role": "INITIALISER",
                        "action": "CHECKLIST_INITIALIZED",
                        "project_id": c.project_id,
                        "tower_id": t_id,
                        "tower": _tower_label(t_id),
                        "unit_id": u_id,
                        "unit_no": _unit_label(u_id),
                        "stage_id": s_id,
                        "checklist_id": c.id,
                        "checklist_name": c.name,
                        "item_id": None,
                        "item_title": "",
                        "submission_id": None,
                        "attempts": None,
                        "submission_status": "",
                        "user_id": c.user_generated_id or c.created_by_id,
                        "remarks": "",
                    }
                )

        # StageHistory events (SYSTEM)
        for sh in stage_hist:
            c = checklist_map.get(sh.checklist_id)
            if not c:
                continue
            t_id = c.building_id
            u_id = c.flat_id

            if sh.started_at:
                events.append(
                    {
                        "at": sh.started_at.isoformat(),
                        "role": "SYSTEM",
                        "action": "STAGE_STARTED",
                        "project_id": sh.project,
                        "tower_id": t_id,
                        "tower": _tower_label(t_id),
                        "unit_id": sh.flat,
                        "unit_no": _unit_label(u_id),
                        "stage_id": sh.stage,
                        "checklist_id": sh.checklist_id,
                        "checklist_name": c.name,
                        "item_id": None,
                        "item_title": "",
                        "submission_id": None,
                        "attempts": None,
                        "submission_status": "",
                        "user_id": None,
                        "remarks": f"stage_history_status={sh.status}, is_current={sh.is_current}",
                    }
                )

            if sh.completed_at:
                events.append(
                    {
                        "at": sh.completed_at.isoformat(),
                        "role": "SYSTEM",
                        "action": "STAGE_COMPLETED",
                        "project_id": sh.project,
                        "tower_id": t_id,
                        "tower": _tower_label(t_id),
                        "unit_id": sh.flat,
                        "unit_no": _unit_label(u_id),
                        "stage_id": sh.stage,
                        "checklist_id": sh.checklist_id,
                        "checklist_name": c.name,
                        "item_id": None,
                        "item_title": "",
                        "submission_id": None,
                        "attempts": None,
                        "submission_status": "",
                        "user_id": sh.completed_by or sh.crm_completed_by,
                        "remarks": sh.completed_by_name or sh.crm_completed_by_name or "",
                    }
                )

        # Submission events (SYSTEM + MAKER + SUPERVISOR + CHECKER)
        for sub in subs:
            it = item_map.get(sub.checklist_item_id)
            if not it:
                continue
            c = checklist_map.get(it.checklist_id)
            if not c:
                continue

            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            base = {
                "project_id": c.project_id,
                "tower_id": t_id,
                "tower": _tower_label(t_id),
                "unit_id": u_id,
                "unit_no": _unit_label(u_id),
                "stage_id": s_id,
                "checklist_id": c.id,
                "checklist_name": c.name,
                "item_id": it.id,
                "item_title": it.title,
                "submission_id": sub.id,
                "attempts": sub.attempts,
                "submission_status": sub.status,
            }

            if sub.created_at:
                events.append(
                    {
                        **base,
                        "at": sub.created_at.isoformat(),
                        "role": "SYSTEM",
                        "action": "SUBMISSION_CREATED",
                        "user_id": None,
                        "remarks": "",
                    }
                )

            if sub.maker_at:
                events.append(
                    {
                        **base,
                        "at": sub.maker_at.isoformat(),
                        "role": "MAKER",
                        "action": self._action_from_submission(sub.status, "MAKER"),
                        "user_id": sub.maker_id,
                        "remarks": sub.maker_remarks or "",
                    }
                )

            if sub.supervised_at:
                events.append(
                    {
                        **base,
                        "at": sub.supervised_at.isoformat(),
                        "role": "SUPERVISOR",
                        "action": self._action_from_submission(sub.status, "SUPERVISOR"),
                        "user_id": sub.supervisor_id,
                        "remarks": sub.supervisor_remarks or "",
                    }
                )

            if sub.checked_at:
                events.append(
                    {
                        **base,
                        "at": sub.checked_at.isoformat(),
                        "role": "CHECKER",
                        "action": self._action_from_submission(sub.status, "CHECKER"),
                        "user_id": sub.checker_id,
                        "remarks": sub.checker_remarks or "",
                    }
                )

        # sort events
        events.sort(key=lambda e: (e.get("at") or ""), reverse=(order == "desc"))

        # ✅ default: SYSTEM events hide unless include_system=true
        if not include_system:
            events = [e for e in events if (e.get("role") != "SYSTEM")]

        # -----------------------------------
        # 6) Widgets + Latest map + item stats
        # -----------------------------------
        latest_map = {}
        latest_key = {}  # item_id -> (attempts, created_at, id)

        had_rej_history = set()               # unit-level UNIQUE rejected item_ids
        stage_rej_sets = defaultdict(set)     # stage_id -> set(item_id) UNIQUE
        rejected_items_attempt_total = 0      # unit-level MULTIPLE rejected submissions
        stage_rej_attempts = defaultdict(int) # stage_id -> total rejected submissions

        per_item = defaultdict(
            lambda: {
                "first_rejected_at": None,
                "last_rejected_at": None,
                "last_maker_at": None,
                "last_maker_id": None,
                "last_checker_at": None,
                "last_checker_id": None,
                "last_checker_status": None,
                "max_attempt": 0,
            }
        )

        for sub in subs:
            iid = sub.checklist_item_id
            attempts = int(sub.attempts or 0)
            per_item[iid]["max_attempt"] = max(per_item[iid]["max_attempt"], attempts)

            k = (attempts, sub.created_at, sub.id)
            prev = latest_key.get(iid)
            if prev is None or k > prev:
                latest_key[iid] = k
                latest_map[iid] = sub

            # ✅ rejection history
            if (sub.status or "") == "rejected_by_checker":
                rejected_items_attempt_total += 1
                had_rej_history.add(iid)
                t = sub.checked_at or sub.created_at
                if per_item[iid]["first_rejected_at"] is None:
                    per_item[iid]["first_rejected_at"] = t
                per_item[iid]["last_rejected_at"] = t

                it = item_map.get(iid)
                if it:
                    c = checklist_map.get(it.checklist_id)
                    if c and c.stage_id is not None:
                        stage_rej_sets[c.stage_id].add(it.id)
                        stage_rej_attempts[c.stage_id] += 1

            # maker timeline
            if sub.maker_at:
                if (per_item[iid]["last_maker_at"] is None) or (sub.maker_at > per_item[iid]["last_maker_at"]):
                    per_item[iid]["last_maker_at"] = sub.maker_at
                    per_item[iid]["last_maker_id"] = sub.maker_id

            # checker timeline
            if sub.checked_at:
                if (per_item[iid]["last_checker_at"] is None) or (sub.checked_at > per_item[iid]["last_checker_at"]):
                    per_item[iid]["last_checker_at"] = sub.checked_at
                    per_item[iid]["last_checker_id"] = sub.checker_id
                    per_item[iid]["last_checker_status"] = sub.status

        snag_raised_total = len(had_rej_history)

        initializer_pending_items = 0
        maker_pending_items = 0
        checker_pending_items = 0
        open_snag_items = 0
        desnag_resolved_items = 0

        stage_agg = defaultdict(
            lambda: {
                "stage_id": None,
                "total_checkpoints": 0,
                "not_started": 0,
                "checker_check_completed": 0,
                "checker_check_pending": 0,
                "maker_work_pending": 0,
                "maker_work_completed": 0,
                "desnag_rejected_by_checker": 0,  # latest rejected items (open)
                "max_attempt": 0,
            }
        )

        for it in items:
            c = checklist_map.get(it.checklist_id)
            if not c or c.stage_id is None:
                continue
            sid = c.stage_id
            row = stage_agg[sid]
            row["stage_id"] = sid
            row["total_checkpoints"] += 1

            st = (it.status or "").strip()
            if st == "not_started":
                initializer_pending_items += 1
                row["not_started"] += 1

            if st in ("pending_for_maker", "tetmpory_Maker"):
                maker_pending_items += 1
                row["maker_work_pending"] += 1

            if st in ("pending_for_inspector", "tetmpory_inspctor"):
                checker_pending_items += 1
                row["checker_check_pending"] += 1

            if st == "completed":
                row["checker_check_completed"] += 1

            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            latest_attempt = int(latest.attempts or 0) if latest else 0
            row["max_attempt"] = max(row["max_attempt"], latest_attempt)

            if st in ("pending_for_inspector", "tetmpory_inspctor", "pending_for_supervisor") and latest_attempt > 0:
                row["maker_work_completed"] += 1

            if latest_status == "rejected_by_checker":
                open_snag_items += 1
                row["desnag_rejected_by_checker"] += 1

        for it in items:
            if it.id not in had_rej_history:
                continue
            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            if latest_status == "rejected_by_checker":
                continue
            if latest_status == "completed" or (it.status or "") == "completed":
                desnag_resolved_items += 1

        roles = []
        if initializer_pending_items > 0:
            roles.append("INITIALISER")
        if maker_pending_items > 0:
            roles.append("MAKER")
        if checker_pending_items > 0:
            roles.append("CHECKER")
        pending_from_label = " / ".join(roles)

        def pct(num, den):
            try:
                den = float(den or 0)
                if den <= 0:
                    return 0.0
                return round((float(num or 0) / den) * 100.0, 2)
            except Exception:
                return 0.0

        stage_rows = []
        best_stage = None

        for sid, r in stage_agg.items():
            total = r["total_checkpoints"]
            not_started = r["not_started"]
            maker_pending = r["maker_work_pending"]
            checker_pending = r["checker_check_pending"]
            latest_rej = r["desnag_rejected_by_checker"]

            flat_readiness = pct(r["checker_check_completed"], total)
            overall_percent = pct(total - (not_started + maker_pending + checker_pending + latest_rej), total)

            stage_row = {
                "stage_id": sid,
                "stage": f"Stage#{sid}",
                "total_checkpoints": total,
                "snag_raised_total": len(stage_rej_sets.get(sid, set())),          # UNIQUE
                "rejected_items_attempt_total": int(stage_rej_attempts.get(sid, 0)), # MULTIPLE
                "open_snag_items": r["desnag_rejected_by_checker"],
                "not_started": not_started,
                "maker_pending": maker_pending,
                "checker_pending": checker_pending,
                "completed": r["checker_check_completed"],
                "flat_readiness": flat_readiness,
                "overall_percent": overall_percent,
                "max_attempt": r["max_attempt"],
            }
            stage_rows.append(stage_row)

            if best_stage is None:
                best_stage = stage_row
            else:
                if (stage_row["overall_percent"], stage_row["flat_readiness"], stage_row["completed"]) > (
                    best_stage["overall_percent"],
                    best_stage["flat_readiness"],
                    best_stage["completed"],
                ):
                    best_stage = stage_row

        stage_rows.sort(key=lambda x: (x["overall_percent"], x["flat_readiness"], x["completed"]), reverse=True)

        widgets = {
            "snag": {
                "snag_raised_total": snag_raised_total,
                "rejected_items_attempt_total": rejected_items_attempt_total,
                "open_snag_items": open_snag_items,
                "desnag_resolved_items": desnag_resolved_items,
            },
            "pending": {
                "pending_from": pending_from_label,
                "initializer_pending_items": initializer_pending_items,
                "maker_pending_items": maker_pending_items,
                "checker_pending_items": checker_pending_items,
            },
            "stage_performance": {
                "best_stage": best_stage or {},
                "rows": stage_rows,
            },
        }

        # -----------------------------------
        # 7) Tree build (stage-wise) + add checklists + items_summary
        # -----------------------------------
        stage_checklists = defaultdict(list)
        for c in checklists:
            stage_checklists[c.stage_id].append(
                {
                    "checklist_id": c.id,
                    "checklist_name": c.name,
                    "status": c.status,
                    "created_at": c.created_at.isoformat() if c.created_at else "",
                    "initialized_at": c.initialized_at.isoformat() if c.initialized_at else "",
                    "created_by_id": c.created_by_id,
                    "initializer_user_id": c.user_generated_id,
                    "assigned_checker_id": c.assigned_checker_id,
                    "assigned_checker_name": c.assigned_checker_name or "",
                }
            )

        stage_summary_map = {r["stage_id"]: r for r in stage_rows}

        stage_items_summary = defaultdict(list)
        if items_mode != "none":
            for it in items:
                c = checklist_map.get(it.checklist_id)
                if not c or c.stage_id is None:
                    continue

                latest = latest_map.get(it.id)
                latest_status = (latest.status if latest else "") or ""
                latest_attempt = int(latest.attempts or 0) if latest else 0

                checker_passed = bool(latest_status == "completed" and getattr(latest, "checker_id", None) is not None)
                checker_failed = bool(latest_status == "rejected_by_checker")

                include = True
                if items_mode == "important":
                    include = ((it.status or "") != "completed") or (it.id in had_rej_history) or checker_failed
                if not include:
                    continue

                st = per_item[it.id]
                stage_items_summary[c.stage_id].append(
                    {
                        "item_id": it.id,
                        "item_title": it.title,
                        "item_status": it.status,
                        "latest_submission_status": latest_status,
                        "latest_attempt": latest_attempt,
                        "latest_submission_id": latest.id if latest else None,
                        "checker_passed": checker_passed,
                        "checker_failed": checker_failed,
                        "last_checker_at": st["last_checker_at"].isoformat() if st["last_checker_at"] else "",
                        "last_checker_id": st["last_checker_id"],
                        "last_checker_status": st["last_checker_status"] or "",
                        "last_maker_at": st["last_maker_at"].isoformat() if st["last_maker_at"] else "",
                        "last_maker_id": st["last_maker_id"],
                        "first_rejected_at": st["first_rejected_at"].isoformat() if st["first_rejected_at"] else "",
                        "last_rejected_at": st["last_rejected_at"].isoformat() if st["last_rejected_at"] else "",
                        "max_attempt": st["max_attempt"] or 0,
                    }
                )

            def _item_sort(x):
                if x.get("checker_failed"):
                    pr = 0
                elif (x.get("item_status") or "") != "completed":
                    pr = 1
                else:
                    pr = 2
                t = x.get("last_checker_at") or x.get("last_maker_at") or x.get("last_rejected_at") or ""
                return (pr, t)

            for sid in list(stage_items_summary.keys()):
                stage_items_summary[sid].sort(key=_item_sort)

        # ✅ build tree from events BUT keep stages even if no events after SYSTEM filtering
        all_stage_ids = set()
        for c in checklists:
            if c.stage_id is not None:
                all_stage_ids.add(c.stage_id)
        all_stage_ids.update(stage_history_map.keys())
        all_stage_ids.update(stage_summary_map.keys())
        if items_mode != "none":
            all_stage_ids.update(stage_items_summary.keys())

        tree = defaultdict(lambda: {"stage_id": None, "stage": "", "events": []})

        for sid in all_stage_ids:
            tree[sid]["stage_id"] = sid
            tree[sid]["stage"] = f"Stage#{sid}"

        for e in events:
            sid = e.get("stage_id")
            if sid is None:
                continue
            tree[sid]["events"].append(e)

        tree_out = []
        for sid in sorted(all_stage_ids):
            stage_obj = {
                **tree[sid],
                "stage_summary": stage_summary_map.get(sid, {}),
                "stage_history": stage_history_map.get(sid, []),
                "checklists": stage_checklists.get(sid, []),
            }
            if items_mode != "none":
                stage_obj["items_summary"] = stage_items_summary.get(sid, [])
            tree_out.append(stage_obj)

        payload = {
            "meta": {
                **meta,
                "order": order,
                "resolve_labels": resolve_labels,
                "include_system": include_system,
                "items": items_mode,
                "total_checklists": len(checklists),
                "total_events": len(events),
                "export_hint": "Add ?export=true to download Excel (events sheet).",
                "debug_hint": "Add ?debug=true to include debug block.",
            },
            "widgets": widgets,
            "tree": tree_out,
        }

        # ✅ IMPORTANT: add user_name, created_by_name etc when resolve_labels=true
        if resolve_labels:
            payload = self._enrich_payload_with_user_names(payload)

        # ✅ also enrich events list (used by old ?export=true)
        if resolve_labels:
            # after payload enrichment, sync user_name into flat events too
            # (payload tree has user_name now)
            # easiest: rebuild a map from tree events
            try:
                tmp = {}
                for node in payload.get("tree") or []:
                    for ev in (node.get("events") or []):
                        # key = (at, action, item_id, submission_id, user_id) to avoid collisions
                        k = (
                            ev.get("at"),
                            ev.get("action"),
                            ev.get("item_id"),
                            ev.get("submission_id"),
                            ev.get("user_id"),
                        )
                        tmp[k] = ev.get("user_name", "")
                for ev in events:
                    k = (
                        ev.get("at"),
                        ev.get("action"),
                        ev.get("item_id"),
                        ev.get("submission_id"),
                        ev.get("user_id"),
                    )
                    ev["user_name"] = tmp.get(k, ev.get("user_name", ""))
            except Exception:
                pass

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "checklists_count": len(checklists),
                "stage_history_count": len(stage_hist),
                "items_count": len(items),
                "submissions_count": len(subs),
                "include_system": include_system,
                "resolve_labels": resolve_labels,
                "note": "Top-level events removed; see tree[].events stage-wise.",
            }

        return payload, events, None

    def get(self, request):
        export = self._truthy(request.query_params.get("export"))
        payload, events, err = self._build_payload(request)
        if err:
            return err

        # ?export=true -> exports ONLY Events sheet + Meta sheet (old behavior)
        if export:
            return self._excel_events(payload.get("meta") or {}, events or [])

        return Response(payload, status=200)


# ----------------------------
# NEW: Full Excel export API
# ----------------------------


class UnitChecklistLogsExportExcelAPIView(UnitChecklistLogsAPIView):
    """
    NEW API: exports the FULL view (meta + widgets + tree) into Excel (multiple sheets).
    Uses the SAME query params as UnitChecklistLogsAPIView (but no need for ?export=true).

    ✅ Also:
    - Includes name fields (user_name, created_by_name, etc.)
    - Reorders sheets so Excel OPENS on "Events" tab by default
    """
    permission_classes = [permissions.IsAuthenticated]

    def _sheet(self, wb, title, headers, rows):
        ws = wb.create_sheet(title[:31])  # Excel sheet name limit
        ws.append(headers)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        try:
            ws.auto_filter.ref = ws.dimensions
        except Exception:
            pass
        return ws

    def _reorder_sheets_open_on(self, wb, open_title="Events"):
        """
        Reorder sheets to a nice order and make Excel open on open_title.
        """
        desired_order = [
            "Events",
            "Items Summary",
            "Checklists",
            "Stage Performance",
            "Widgets",
            "Stage History",
            "Meta",
        ]

        # Move sheets in desired order to the front (stable ordering)
        # NOTE: we iterate reversed so final order matches desired_order
        for title in reversed(desired_order):
            if title in wb.sheetnames:
                ws = wb[title]
                idx = wb.sheetnames.index(title)
                wb.move_sheet(ws, offset=-idx)

        # Make workbook open on "Events" (or fallback first sheet)
        if open_title in wb.sheetnames:
            wb.active = wb.sheetnames.index(open_title)
        else:
            wb.active = 0

    def _excel_full_view(self, payload):
        wb = Workbook()

        # Keep default sheet and rename to Meta (more compatible)
        ws_meta = wb.active
        ws_meta.title = "Meta"

        meta = payload.get("meta") or {}
        widgets = payload.get("widgets") or {}
        tree = payload.get("tree") or []

        # -------------------------
        # 1) Meta
        # -------------------------
        ws_meta.append(["key", "value"])
        for k, v in meta.items():
            ws_meta.append([k, str(v)])
        ws_meta.freeze_panes = "A2"
        try:
            ws_meta.auto_filter.ref = ws_meta.dimensions
        except Exception:
            pass

        # -------------------------
        # 2) Widgets
        # -------------------------
        ws_w = wb.create_sheet("Widgets")
        ws_w.append(["group", "key", "value"])

        for group in ["snag", "pending"]:
            data = widgets.get(group) or {}
            for k, v in data.items():
                ws_w.append([group, k, str(v)])

        best = ((widgets.get("stage_performance") or {}).get("best_stage")) or {}
        for k, v in best.items():
            ws_w.append(["stage_performance.best_stage", k, str(v)])

        ws_w.freeze_panes = "A2"
        try:
            ws_w.auto_filter.ref = ws_w.dimensions
        except Exception:
            pass

        # -------------------------
        # 3) Stage Performance rows
        # -------------------------
        perf_rows = ((widgets.get("stage_performance") or {}).get("rows")) or []
        self._sheet(
            wb,
            "Stage Performance",
            [
                "stage_id", "stage", "total_checkpoints",
                "snag_raised_total", "rejected_items_attempt_total",
                "open_snag_items", "not_started",
                "maker_pending", "checker_pending",
                "completed", "flat_readiness", "overall_percent",
                "max_attempt",
            ],
            [
                [
                    r.get("stage_id"), r.get("stage"), r.get("total_checkpoints"),
                    r.get("snag_raised_total"), r.get("rejected_items_attempt_total"),
                    r.get("open_snag_items"), r.get("not_started"),
                    r.get("maker_pending"), r.get("checker_pending"),
                    r.get("completed"), r.get("flat_readiness"), r.get("overall_percent"),
                    r.get("max_attempt"),
                ]
                for r in perf_rows
            ],
        )

        # -------------------------
        # 4) Events (from tree) ✅ include user_name
        # -------------------------
        event_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for e in (st.get("events") or []):
                event_rows.append([
                    sid, sname,
                    e.get("at", ""),
                    e.get("role", ""),
                    e.get("action", ""),
                    e.get("project_id", ""),
                    e.get("tower_id", ""),
                    e.get("tower", ""),
                    e.get("unit_id", ""),
                    e.get("unit_no", ""),
                    e.get("checklist_id", ""),
                    e.get("checklist_name", ""),
                    e.get("item_id", ""),
                    e.get("item_title", ""),
                    e.get("submission_id", ""),
                    e.get("attempts", ""),
                    e.get("submission_status", ""),
                    e.get("user_id", ""),
                    e.get("user_name", ""),   # ✅ NEW
                    e.get("remarks", ""),
                ])

        self._sheet(
            wb,
            "Events",
            [
                "stage_id", "stage",
                "at", "role", "action",
                "project_id", "tower_id", "tower",
                "unit_id", "unit_no",
                "checklist_id", "checklist_name",
                "item_id", "item_title",
                "submission_id", "attempts", "submission_status",
                "user_id", "user_name", "remarks",   # ✅ NEW
            ],
            event_rows,
        )

        # -------------------------
        # 5) Checklists (from tree) ✅ include name fields
        # -------------------------
        cl_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for c in (st.get("checklists") or []):
                cl_rows.append([
                    sid, sname,
                    c.get("checklist_id"),
                    c.get("checklist_name"),
                    c.get("status"),
                    c.get("created_at"),
                    c.get("initialized_at"),
                    c.get("created_by_id"),
                    c.get("created_by_name", ""),                 # ✅ NEW
                    c.get("initializer_user_id"),
                    c.get("initializer_user_name", ""),            # ✅ NEW
                    c.get("assigned_checker_id"),
                    c.get("assigned_checker_user_name", ""),       # ✅ NEW
                    c.get("assigned_checker_name", ""),
                ])

        self._sheet(
            wb,
            "Checklists",
            [
                "stage_id", "stage",
                "checklist_id", "checklist_name", "status",
                "created_at", "initialized_at",
                "created_by_id", "created_by_name",               # ✅ NEW
                "initializer_user_id", "initializer_user_name",   # ✅ NEW
                "assigned_checker_id", "assigned_checker_user_name",  # ✅ NEW
                "assigned_checker_name",
            ],
            cl_rows,
        )

        # -------------------------
        # 6) Items Summary (from tree) ✅ include last_checker_name/last_maker_name
        # -------------------------
        item_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for it in (st.get("items_summary") or []):
                item_rows.append([
                    sid, sname,
                    it.get("item_id"),
                    it.get("item_title"),
                    it.get("item_status"),
                    it.get("latest_submission_status"),
                    it.get("latest_attempt"),
                    it.get("latest_submission_id"),
                    it.get("checker_passed"),
                    it.get("checker_failed"),
                    it.get("last_checker_at"),
                    it.get("last_checker_id"),
                    it.get("last_checker_name", ""),   # ✅ NEW
                    it.get("last_checker_status"),
                    it.get("last_maker_at"),
                    it.get("last_maker_id"),
                    it.get("last_maker_name", ""),     # ✅ NEW
                    it.get("first_rejected_at"),
                    it.get("last_rejected_at"),
                    it.get("max_attempt"),
                ])

        self._sheet(
            wb,
            "Items Summary",
            [
                "stage_id", "stage",
                "item_id", "item_title", "item_status",
                "latest_submission_status", "latest_attempt", "latest_submission_id",
                "checker_passed", "checker_failed",
                "last_checker_at", "last_checker_id", "last_checker_name",  # ✅ NEW
                "last_checker_status",
                "last_maker_at", "last_maker_id", "last_maker_name",        # ✅ NEW
                "first_rejected_at", "last_rejected_at", "max_attempt",
            ],
            item_rows,
        )

        # -------------------------
        # 7) Stage History
        # -------------------------
        sh_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for h in (st.get("stage_history") or []):
                sh_rows.append([
                    sid, sname,
                    h.get("status"),
                    h.get("started_at"),
                    h.get("completed_at"),
                    h.get("completed_by"),
                    h.get("completed_by_name"),
                    h.get("is_current"),
                    h.get("checklist_id"),
                ])

        self._sheet(
            wb,
            "Stage History",
            [
                "stage_id", "stage",
                "status", "started_at", "completed_at",
                "completed_by", "completed_by_name",
                "is_current", "checklist_id",
            ],
            sh_rows,
        )

        # ✅ Make Excel open on Events by default + nice sheet order
        self._reorder_sheets_open_on(wb, open_title="Events")

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_view_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def get(self, request):
        payload, events, err = self._build_payload(request)
        if err:
            return err
        return self._excel_full_view(payload)


"""

class UnitChecklistLogsExportExcelAPIView(UnitChecklistLogsAPIView):
    NEW API: exports the FULL view (meta + widgets + tree) into Excel (multiple sheets).
    Uses the SAME query params as UnitChecklistLogsAPIView (but no need for ?export=true).

    ✅ This export FORCES resolve_labels=true so Excel will have names like UI.

    permission_classes = [permissions.IsAuthenticated]

    def _sheet(self, wb, title, headers, rows):
        ws = wb.create_sheet(title)
        ws.append(headers)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        return ws

    def _excel_full_view(self, payload):
        wb = Workbook()
        wb.remove(wb.active)

        meta = payload.get("meta") or {}
        widgets = payload.get("widgets") or {}
        tree = payload.get("tree") or []

        # 1) Meta
        ws_meta = wb.create_sheet("Meta")
        ws_meta.append(["key", "value"])
        for k, v in meta.items():
            ws_meta.append([k, str(v)])
        ws_meta.freeze_panes = "A2"

        # 2) Widgets
        ws_w = wb.create_sheet("Widgets")
        ws_w.append(["group", "key", "value"])
        for group in ["snag", "pending"]:
            data = widgets.get(group) or {}
            for k, v in data.items():
                ws_w.append([group, k, str(v)])

        best = ((widgets.get("stage_performance") or {}).get("best_stage")) or {}
        for k, v in best.items():
            ws_w.append(["stage_performance.best_stage", k, str(v)])
        ws_w.freeze_panes = "A2"

        # 3) Stage Performance rows
        perf_rows = ((widgets.get("stage_performance") or {}).get("rows")) or []
        self._sheet(
            wb,
            "Stage Performance",
            [
                "stage_id",
                "stage",
                "total_checkpoints",
                "snag_raised_total",
                "rejected_items_attempt_total",
                "open_snag_items",
                "not_started",
                "maker_pending",
                "checker_pending",
                "completed",
                "flat_readiness",
                "overall_percent",
                "max_attempt",
            ],
            [
                [
                    r.get("stage_id"),
                    r.get("stage"),
                    r.get("total_checkpoints"),
                    r.get("snag_raised_total"),
                    r.get("rejected_items_attempt_total"),
                    r.get("open_snag_items"),
                    r.get("not_started"),
                    r.get("maker_pending"),
                    r.get("checker_pending"),
                    r.get("completed"),
                    r.get("flat_readiness"),
                    r.get("overall_percent"),
                    r.get("max_attempt"),
                ]
                for r in perf_rows
            ],
        )

        # 4) Events (from tree) ✅ includes user_name now
        event_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for e in (st.get("events") or []):
                event_rows.append(
                    [
                        sid,
                        sname,
                        e.get("at", ""),
                        e.get("role", ""),
                        e.get("action", ""),
                        e.get("project_id", ""),
                        e.get("tower_id", ""),
                        e.get("tower", ""),
                        e.get("unit_id", ""),
                        e.get("unit_no", ""),
                        e.get("checklist_id", ""),
                        e.get("checklist_name", ""),
                        e.get("item_id", ""),
                        e.get("item_title", ""),
                        e.get("submission_id", ""),
                        e.get("attempts", ""),
                        e.get("submission_status", ""),
                        e.get("user_id", ""),
                        e.get("user_name", ""),
                        e.get("remarks", ""),
                    ]
                )

        self._sheet(
            wb,
            "Events",
            [
                "stage_id",
                "stage",
                "at",
                "role",
                "action",
                "project_id",
                "tower_id",
                "tower",
                "unit_id",
                "unit_no",
                "checklist_id",
                "checklist_name",
                "item_id",
                "item_title",
                "submission_id",
                "attempts",
                "submission_status",
                "user_id",
                "user_name",
                "remarks",
            ],
            event_rows,
        )

        # 5) Checklists ✅ include created_by_name etc
        cl_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for c in (st.get("checklists") or []):
                cl_rows.append(
                    [
                        sid,
                        sname,
                        c.get("checklist_id"),
                        c.get("checklist_name"),
                        c.get("status"),
                        c.get("created_at"),
                        c.get("initialized_at"),
                        c.get("created_by_id"),
                        c.get("created_by_name", ""),
                        c.get("initializer_user_id"),
                        c.get("initializer_user_name", ""),
                        c.get("assigned_checker_id"),
                        c.get("assigned_checker_name", ""),
                        c.get("assigned_checker_user_name", ""),
                    ]
                )

        self._sheet(
            wb,
            "Checklists",
            [
                "stage_id",
                "stage",
                "checklist_id",
                "checklist_name",
                "status",
                "created_at",
                "initialized_at",
                "created_by_id",
                "created_by_name",
                "initializer_user_id",
                "initializer_user_name",
                "assigned_checker_id",
                "assigned_checker_name",
                "assigned_checker_user_name",
            ],
            cl_rows,
        )

        # 6) Items Summary ✅ include last_checker_name / last_maker_name
        item_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for it in (st.get("items_summary") or []):
                item_rows.append(
                    [
                        sid,
                        sname,
                        it.get("item_id"),
                        it.get("item_title"),
                        it.get("item_status"),
                        it.get("latest_submission_status"),
                        it.get("latest_attempt"),
                        it.get("latest_submission_id"),
                        it.get("checker_passed"),
                        it.get("checker_failed"),
                        it.get("last_checker_at"),
                        it.get("last_checker_id"),
                        it.get("last_checker_name", ""),
                        it.get("last_checker_status"),
                        it.get("last_maker_at"),
                        it.get("last_maker_id"),
                        it.get("last_maker_name", ""),
                        it.get("first_rejected_at"),
                        it.get("last_rejected_at"),
                        it.get("max_attempt"),
                    ]
                )

        self._sheet(
            wb,
            "Items Summary",
            [
                "stage_id",
                "stage",
                "item_id",
                "item_title",
                "item_status",
                "latest_submission_status",
                "latest_attempt",
                "latest_submission_id",
                "checker_passed",
                "checker_failed",
                "last_checker_at",
                "last_checker_id",
                "last_checker_name",
                "last_checker_status",
                "last_maker_at",
                "last_maker_id",
                "last_maker_name",
                "first_rejected_at",
                "last_rejected_at",
                "max_attempt",
            ],
            item_rows,
        )

        # 7) Stage History ✅ include completed_by_user_name
        sh_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for h in (st.get("stage_history") or []):
                sh_rows.append(
                    [
                        sid,
                        sname,
                        h.get("status"),
                        h.get("started_at"),
                        h.get("completed_at"),
                        h.get("completed_by"),
                        h.get("completed_by_name"),
                        h.get("completed_by_user_name", ""),
                        h.get("is_current"),
                        h.get("checklist_id"),
                    ]
                )

        self._sheet(
            wb,
            "Stage History",
            [
                "stage_id",
                "stage",
                "status",
                "started_at",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "completed_by_user_name",
                "is_current",
                "checklist_id",
            ],
            sh_rows,
        )

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_view_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def get(self, request):
        # ✅ FORCE labels so Excel always has names like UI
        payload, events, err = self._build_payload(request, force_resolve_labels=True)
        if err:
            return err
        return self._excel_full_view(payload)


"""


"""

class UnitChecklistLogsAPIView(UnitChecklistReportAPIView):
    Unit/Flat logs timeline (stage-wise) + widgets (snag + pending + stage performance)

    Mandatory:
      - project_id (multi supported)
      - flat_id / unit_id (multi supported)

    Optional filters (multi supported):
      - stage_id/stage_ids
      - building_id/building_ids/tower_id/tower_ids
      - checklist_id/checklist_ids
      - order=asc|desc (default desc)
      - resolve_labels=true/false (default false)
      - include_system=true/false (default false)  ✅ default exclude SYSTEM events
      - items=important|all|none (default important)  -> items_summary control
      - export=true -> Excel download (events sheet only)
      - debug=true -> debug block

    NOTE:
      - Top-level "events" NOT returned; only "tree" has events stage-wise.

    permission_classes = [permissions.IsAuthenticated]

    def _action_from_submission(self, sub_status: str, role: str):
        s = (sub_status or "").strip()
        if role == "CHECKER":
            if s == "rejected_by_checker":
                return "CHECKER_REJECTED"
            if s == "completed":
                return "CHECKER_COMPLETED"
            return "CHECKER_UPDATED"
        if role == "SUPERVISOR":
            if s == "rejected_by_supervisor":
                return "SUPERVISOR_REJECTED"
            return "SUPERVISOR_UPDATED"
        if role == "MAKER":
            return "MAKER_UPDATED"
        return "UPDATED"

    def _excel_events(self, meta, events):
        wb = Workbook()
        ws = wb.active
        ws.title = "Events"

        headers = [
            "at", "role", "action",
            "project_id", "tower_id", "unit_id", "stage_id",
            "checklist_id", "checklist_name",
            "item_id", "item_title",
            "submission_id", "attempts", "submission_status",
            "user_id", "remarks",
        ]
        ws.append(headers)

        for e in events:
            ws.append([
                e.get("at", ""),
                e.get("role", ""),
                e.get("action", ""),
                e.get("project_id", ""),
                e.get("tower_id", ""),
                e.get("unit_id", ""),
                e.get("stage_id", ""),
                e.get("checklist_id", ""),
                e.get("checklist_name", ""),
                e.get("item_id", ""),
                e.get("item_title", ""),
                e.get("submission_id", ""),
                e.get("attempts", ""),
                e.get("submission_status", ""),
                e.get("user_id", ""),
                e.get("remarks", ""),
            ])

        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_events_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def _dbg(self, on, *args):
        if on:
            print("[WIP_DEBUG]", *args)

    def _build_payload(self, request):
        Builds the SAME payload as GET returns.
        Reused by: UnitChecklistLogsAPIView + UnitChecklistLogsExportExcelAPIView.
        Returns: (payload, events_after_filter, err_response_or_None)
        debug_on = self._truthy(request.query_params.get("debug"))
        resolve_labels = self._truthy(request.query_params.get("resolve_labels"))

        # ✅ default: SYSTEM events hidden unless include_system=true
        include_system = self._truthy(request.query_params.get("include_system"))

        order = (request.query_params.get("order") or "desc").strip().lower()
        if order not in ("asc", "desc"):
            order = "desc"

        items_mode = (request.query_params.get("items") or "important").strip().lower()
        if items_mode not in ("important", "all", "none"):
            items_mode = "important"

        # ✅ reuse your existing multi-filter parser (same behavior)
        filters, meta, err = self._scope_filters(request)
        if err:
            return None, None, err

        # ✅ for logs, unit_ids must be present
        if not meta.get("unit_ids"):
            return None, None, Response(
                {"detail": "flat_id/unit_id is required for logs. Example: ?project_id=118&flat_id=6389"},
                status=400,
            )

        project_ids = meta["project_ids"]
        stage_ids = meta.get("stage_ids") or []
        building_ids = meta.get("building_ids") or []
        unit_ids = meta.get("unit_ids") or []
        checklist_ids_filter = meta.get("checklist_ids") or []

        self._dbg(debug_on, "LOGS PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "LOGS META:", meta)

        # -----------------------------------
        # 1) Checklist scope
        # -----------------------------------
        cfilters = {"project_id__in": project_ids, "flat_id__in": unit_ids}
        if building_ids:
            cfilters["building_id__in"] = building_ids
        if stage_ids:
            cfilters["stage_id__in"] = stage_ids
        if checklist_ids_filter:
            cfilters["id__in"] = checklist_ids_filter

        checklists = list(
            Checklist.objects.filter(**cfilters).only(
                "id", "name", "project_id", "building_id", "flat_id", "stage_id",
                "status", "initialized_at", "created_at",
                "created_by_id", "user_generated_id",
                "assigned_checker_id", "assigned_checker_name",
            )
        )

        cl_ids = [c.id for c in checklists]
        if not cl_ids:
            payload = {
                "meta": {
                    **meta,
                    "order": order,
                    "resolve_labels": resolve_labels,
                    "include_system": include_system,
                    "items": items_mode,
                    "total_checklists": 0,
                    "total_events": 0,
                    "export_hint": "Add ?export=true to download Excel (events sheet).",
                    "debug_hint": "Add ?debug=true to include debug block.",
                },
                "widgets": {},
                "tree": [],
            }
            return payload, [], None

        checklist_map = {c.id: c for c in checklists}

        # -----------------------------------
        # 2) Resolve labels (optional)
        # -----------------------------------
        tower_name_map, flat_number_map = ({}, {})
        if resolve_labels:
            tower_ids_needed = {c.building_id for c in checklists if c.building_id is not None}
            tower_name_map, flat_number_map = self._resolve_tower_and_unit_labels(
                request,
                project_ids=project_ids,
                tower_ids_needed=tower_ids_needed,
                debug_on=debug_on,
            )

        def _tower_label(tower_id):
            if tower_id is None:
                return ""
            if resolve_labels:
                return tower_name_map.get(int(tower_id)) or f"Tower#{tower_id}"
            return f"Tower#{tower_id}"

        def _unit_label(unit_id):
            if unit_id is None:
                return ""
            if resolve_labels:
                return flat_number_map.get(int(unit_id)) or str(unit_id)
            return str(unit_id)

        # -----------------------------------
        # 3) StageHistory
        # -----------------------------------
        sh_qs = StageHistory.objects.filter(
            project__in=project_ids,
            flat__in=unit_ids,
            checklist_id__in=cl_ids,
        )
        if stage_ids:
            sh_qs = sh_qs.filter(stage__in=stage_ids)

        stage_hist = list(
            sh_qs.only(
                "id", "project", "flat", "stage", "status",
                "started_at", "completed_at",
                "completed_by", "completed_by_name",
                "crm_completed_by", "crm_completed_by_name",
                "is_current",
                "checklist_id",
            ).order_by("started_at", "id")
        )

        stage_history_map = defaultdict(list)
        for sh in stage_hist:
            stage_history_map[sh.stage].append({
                "stage_id": sh.stage,
                "status": sh.status,
                "started_at": sh.started_at.isoformat() if sh.started_at else "",
                "completed_at": sh.completed_at.isoformat() if sh.completed_at else "",
                "completed_by": sh.completed_by or sh.crm_completed_by,
                "completed_by_name": sh.completed_by_name or sh.crm_completed_by_name or "",
                "is_current": bool(sh.is_current),
                "checklist_id": sh.checklist_id,
            })

        # -----------------------------------
        # 4) Items + Submissions
        # -----------------------------------
        items = list(
            ChecklistItem.objects.filter(checklist_id__in=cl_ids)
            .only("id", "checklist_id", "title", "status")
        )
        item_map = {i.id: i for i in items}
        item_ids = [i.id for i in items]

        subs = list(
            ChecklistItemSubmission.objects.filter(checklist_item_id__in=item_ids)
            .only(
                "id", "checklist_item_id", "attempts", "status",
                "created_at",
                "maker_id", "maker_at", "maker_remarks",
                "supervisor_id", "supervised_at", "supervisor_remarks",
                "checker_id", "checked_at", "checker_remarks",
            )
            .order_by("created_at", "id")
        )

        # -----------------------------------
        # 5) Build Events (internal)
        # -----------------------------------
        events = []

        # Checklist-level events (SYSTEM + INITIALISER)
        for c in checklists:
            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            if c.created_at:
                events.append({
                    "at": c.created_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "CHECKLIST_CREATED",
                    "project_id": c.project_id,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": u_id,
                    "unit_no": _unit_label(u_id),
                    "stage_id": s_id,
                    "checklist_id": c.id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": c.created_by_id,
                    "remarks": "",
                })

            if c.initialized_at:
                events.append({
                    "at": c.initialized_at.isoformat(),
                    "role": "INITIALISER",
                    "action": "CHECKLIST_INITIALIZED",
                    "project_id": c.project_id,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": u_id,
                    "unit_no": _unit_label(u_id),
                    "stage_id": s_id,
                    "checklist_id": c.id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": c.user_generated_id or c.created_by_id,
                    "remarks": "",
                })

        # StageHistory events (SYSTEM)
        for sh in stage_hist:
            c = checklist_map.get(sh.checklist_id)
            if not c:
                continue
            t_id = c.building_id
            u_id = c.flat_id

            if sh.started_at:
                events.append({
                    "at": sh.started_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "STAGE_STARTED",
                    "project_id": sh.project,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": sh.flat,
                    "unit_no": _unit_label(u_id),
                    "stage_id": sh.stage,
                    "checklist_id": sh.checklist_id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": None,
                    "remarks": f"stage_history_status={sh.status}, is_current={sh.is_current}",
                })

            if sh.completed_at:
                events.append({
                    "at": sh.completed_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "STAGE_COMPLETED",
                    "project_id": sh.project,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": sh.flat,
                    "unit_no": _unit_label(u_id),
                    "stage_id": sh.stage,
                    "checklist_id": sh.checklist_id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": sh.completed_by or sh.crm_completed_by,
                    "remarks": sh.completed_by_name or sh.crm_completed_by_name or "",
                })

        # Submission events (SYSTEM + MAKER + SUPERVISOR + CHECKER)
        for sub in subs:
            it = item_map.get(sub.checklist_item_id)
            if not it:
                continue
            c = checklist_map.get(it.checklist_id)
            if not c:
                continue

            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            base = {
                "project_id": c.project_id,
                "tower_id": t_id,
                "tower": _tower_label(t_id),
                "unit_id": u_id,
                "unit_no": _unit_label(u_id),
                "stage_id": s_id,
                "checklist_id": c.id,
                "checklist_name": c.name,
                "item_id": it.id,
                "item_title": it.title,
                "submission_id": sub.id,
                "attempts": sub.attempts,
                "submission_status": sub.status,
            }

            if sub.created_at:
                events.append({
                    **base,
                    "at": sub.created_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "SUBMISSION_CREATED",
                    "user_id": None,
                    "remarks": "",
                })

            if sub.maker_at:
                events.append({
                    **base,
                    "at": sub.maker_at.isoformat(),
                    "role": "MAKER",
                    "action": self._action_from_submission(sub.status, "MAKER"),
                    "user_id": sub.maker_id,
                    "remarks": sub.maker_remarks or "",
                })

            if sub.supervised_at:
                events.append({
                    **base,
                    "at": sub.supervised_at.isoformat(),
                    "role": "SUPERVISOR",
                    "action": self._action_from_submission(sub.status, "SUPERVISOR"),
                    "user_id": sub.supervisor_id,
                    "remarks": sub.supervisor_remarks or "",
                })

            if sub.checked_at:
                events.append({
                    **base,
                    "at": sub.checked_at.isoformat(),
                    "role": "CHECKER",
                    "action": self._action_from_submission(sub.status, "CHECKER"),
                    "user_id": sub.checker_id,
                    "remarks": sub.checker_remarks or "",
                })

        # sort events
        events.sort(key=lambda e: (e.get("at") or ""), reverse=(order == "desc"))

        # ✅ default: SYSTEM events hide unless include_system=true
        if not include_system:
            events = [e for e in events if (e.get("role") != "SYSTEM")]

        # -----------------------------------
        # 6) Widgets + Latest map + item stats (used by items_summary)
        #    ✅ (FIXED: removed your duplicate block, kept only the final correct one)
        # -----------------------------------
        latest_map = {}
        latest_key = {}  # item_id -> (attempts, created_at, id)

        # ✅ sets for UNIQUE rejected items
        had_rej_history = set()                 # unit-level unique rejected item_ids
        stage_rej_sets = defaultdict(set)       # stage_id -> set(item_id)

        # ✅ counters for TOTAL reject attempts (MULTIPLE COUNT allowed)
        rejected_items_attempt_total = 0        # unit-level total rejected submissions
        stage_rej_attempts = defaultdict(int)   # stage_id -> total rejected submissions

        # per-item timeline stats
        per_item = defaultdict(lambda: {
            "first_rejected_at": None,
            "last_rejected_at": None,
            "last_maker_at": None,
            "last_maker_id": None,
            "last_checker_at": None,
            "last_checker_id": None,
            "last_checker_status": None,
            "max_attempt": 0,
        })

        for sub in subs:
            iid = sub.checklist_item_id
            attempts = int(sub.attempts or 0)
            per_item[iid]["max_attempt"] = max(per_item[iid]["max_attempt"], attempts)

            # latest selection by (attempts, created_at, id)
            k = (attempts, sub.created_at, sub.id)
            prev = latest_key.get(iid)
            if prev is None or k > prev:
                latest_key[iid] = k
                latest_map[iid] = sub

            # ✅ rejection history
            if (sub.status or "") == "rejected_by_checker":
                rejected_items_attempt_total += 1  # ✅ MULTIPLE count

                had_rej_history.add(iid)          # ✅ UNIQUE item
                t = sub.checked_at or sub.created_at
                if per_item[iid]["first_rejected_at"] is None:
                    per_item[iid]["first_rejected_at"] = t
                per_item[iid]["last_rejected_at"] = t

                # stage-wise (unique + multiple)
                it = item_map.get(iid)
                if it:
                    c = checklist_map.get(it.checklist_id)
                    if c and c.stage_id is not None:
                        stage_rej_sets[c.stage_id].add(it.id)      # ✅ unique per stage
                        stage_rej_attempts[c.stage_id] += 1        # ✅ attempts per stage

            # maker timeline
            if sub.maker_at:
                if (per_item[iid]["last_maker_at"] is None) or (sub.maker_at > per_item[iid]["last_maker_at"]):
                    per_item[iid]["last_maker_at"] = sub.maker_at
                    per_item[iid]["last_maker_id"] = sub.maker_id

            # checker timeline
            if sub.checked_at:
                if (per_item[iid]["last_checker_at"] is None) or (sub.checked_at > per_item[iid]["last_checker_at"]):
                    per_item[iid]["last_checker_at"] = sub.checked_at
                    per_item[iid]["last_checker_id"] = sub.checker_id
                    per_item[iid]["last_checker_status"] = sub.status

        # ✅ UNIQUE rejected items count
        snag_raised_total = len(had_rej_history)

        # Unit-level pending widgets (based on ChecklistItem.status)
        initializer_pending_items = 0
        maker_pending_items = 0
        checker_pending_items = 0

        open_snag_items = 0
        desnag_resolved_items = 0

        stage_agg = defaultdict(lambda: {
            "stage_id": None,
            "total_checkpoints": 0,
            "not_started": 0,
            "checker_check_completed": 0,
            "checker_check_pending": 0,
            "maker_work_pending": 0,
            "maker_work_completed": 0,
            "desnag_rejected_by_checker": 0,   # latest rejected items (open)
            "max_attempt": 0,
        })

        # walk items
        for it in items:
            c = checklist_map.get(it.checklist_id)
            if not c or c.stage_id is None:
                continue
            sid = c.stage_id
            row = stage_agg[sid]
            row["stage_id"] = sid
            row["total_checkpoints"] += 1

            st = (it.status or "").strip()

            if st == "not_started":
                initializer_pending_items += 1
                row["not_started"] += 1

            if st in ("pending_for_maker", "tetmpory_Maker"):
                maker_pending_items += 1
                row["maker_work_pending"] += 1

            if st in ("pending_for_inspector", "tetmpory_inspctor"):
                checker_pending_items += 1
                row["checker_check_pending"] += 1

            if st == "completed":
                row["checker_check_completed"] += 1

            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            latest_attempt = int(latest.attempts or 0) if latest else 0
            row["max_attempt"] = max(row["max_attempt"], latest_attempt)

            # maker completed rule: ahead + attempts>0
            if st in ("pending_for_inspector", "tetmpory_inspctor", "pending_for_supervisor") and latest_attempt > 0:
                row["maker_work_completed"] += 1

            # open snag: latest rejected
            if latest_status == "rejected_by_checker":
                open_snag_items += 1
                row["desnag_rejected_by_checker"] += 1

        # desnag resolved (had rejection before, now not rejected and completed)
        for it in items:
            if it.id not in had_rej_history:
                continue
            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            if latest_status == "rejected_by_checker":
                continue
            if latest_status == "completed" or (it.status or "") == "completed":
                desnag_resolved_items += 1

        roles = []
        if initializer_pending_items > 0:
            roles.append("INITIALISER")
        if maker_pending_items > 0:
            roles.append("MAKER")
        if checker_pending_items > 0:
            roles.append("CHECKER")
        pending_from_label = " / ".join(roles)

        def pct(num, den):
            try:
                den = float(den or 0)
                if den <= 0:
                    return 0.0
                return round((float(num or 0) / den) * 100.0, 2)
            except Exception:
                return 0.0

        stage_rows = []
        best_stage = None

        for sid, r in stage_agg.items():
            total = r["total_checkpoints"]
            not_started = r["not_started"]
            maker_pending = r["maker_work_pending"]
            checker_pending = r["checker_check_pending"]
            latest_rej = r["desnag_rejected_by_checker"]

            flat_readiness = pct(r["checker_check_completed"], total)
            overall_percent = pct(total - (not_started + maker_pending + checker_pending + latest_rej), total)

            stage_row = {
                "stage_id": sid,
                "stage": f"Stage#{sid}",
                "total_checkpoints": total,

                # ✅ both counts
                "snag_raised_total": len(stage_rej_sets.get(sid, set())),               # UNIQUE rejected items
                "rejected_items_attempt_total": int(stage_rej_attempts.get(sid, 0)),   # MULTIPLE attempts

                "open_snag_items": r["desnag_rejected_by_checker"],
                "not_started": not_started,
                "maker_pending": maker_pending,
                "checker_pending": checker_pending,
                "completed": r["checker_check_completed"],
                "flat_readiness": flat_readiness,
                "overall_percent": overall_percent,
                "max_attempt": r["max_attempt"],
            }
            stage_rows.append(stage_row)

            if best_stage is None:
                best_stage = stage_row
            else:
                if (stage_row["overall_percent"], stage_row["flat_readiness"], stage_row["completed"]) > (
                    best_stage["overall_percent"], best_stage["flat_readiness"], best_stage["completed"]
                ):
                    best_stage = stage_row

        stage_rows.sort(key=lambda x: (x["overall_percent"], x["flat_readiness"], x["completed"]), reverse=True)

        widgets = {
            "snag": {
                "snag_raised_total": snag_raised_total,                         # ✅ UNIQUE rejected items
                "rejected_items_attempt_total": rejected_items_attempt_total,   # ✅ MULTIPLE attempts
                "open_snag_items": open_snag_items,
                "desnag_resolved_items": desnag_resolved_items,
            },
            "pending": {
                "pending_from": pending_from_label,
                "initializer_pending_items": initializer_pending_items,
                "maker_pending_items": maker_pending_items,
                "checker_pending_items": checker_pending_items,
            },
            "stage_performance": {
                "best_stage": best_stage or {},
                "rows": stage_rows,
            },
        }

        # -----------------------------------
        # 7) Tree build (stage-wise) + add checklists + items_summary
        # -----------------------------------
        stage_checklists = defaultdict(list)
        for c in checklists:
            stage_checklists[c.stage_id].append({
                "checklist_id": c.id,
                "checklist_name": c.name,
                "status": c.status,
                "created_at": c.created_at.isoformat() if c.created_at else "",
                "initialized_at": c.initialized_at.isoformat() if c.initialized_at else "",
                "created_by_id": c.created_by_id,
                "initializer_user_id": c.user_generated_id,
                "assigned_checker_id": c.assigned_checker_id,
                "assigned_checker_name": c.assigned_checker_name or "",
            })

        stage_summary_map = {r["stage_id"]: r for r in stage_rows}

        stage_items_summary = defaultdict(list)
        if items_mode != "none":
            for it in items:
                c = checklist_map.get(it.checklist_id)
                if not c or c.stage_id is None:
                    continue

                latest = latest_map.get(it.id)
                latest_status = (latest.status if latest else "") or ""
                latest_attempt = int(latest.attempts or 0) if latest else 0

                checker_passed = bool(
                    latest_status == "completed" and getattr(latest, "checker_id", None) is not None
                )
                checker_failed = bool(latest_status == "rejected_by_checker")

                include = True
                if items_mode == "important":
                    include = (
                        (it.status or "") != "completed"
                        or it.id in had_rej_history
                        or checker_failed
                    )

                if not include:
                    continue

                st = per_item[it.id]
                stage_items_summary[c.stage_id].append({
                    "item_id": it.id,
                    "item_title": it.title,
                    "item_status": it.status,

                    "latest_submission_status": latest_status,
                    "latest_attempt": latest_attempt,
                    "latest_submission_id": latest.id if latest else None,

                    "checker_passed": checker_passed,
                    "checker_failed": checker_failed,

                    "last_checker_at": st["last_checker_at"].isoformat() if st["last_checker_at"] else "",
                    "last_checker_id": st["last_checker_id"],
                    "last_checker_status": st["last_checker_status"] or "",

                    "last_maker_at": st["last_maker_at"].isoformat() if st["last_maker_at"] else "",
                    "last_maker_id": st["last_maker_id"],

                    "first_rejected_at": st["first_rejected_at"].isoformat() if st["first_rejected_at"] else "",
                    "last_rejected_at": st["last_rejected_at"].isoformat() if st["last_rejected_at"] else "",

                    "max_attempt": st["max_attempt"] or 0,
                })

            def _item_sort(x):
                pr = 0
                if x.get("checker_failed"):
                    pr = 0
                elif (x.get("item_status") or "") != "completed":
                    pr = 1
                else:
                    pr = 2
                t = x.get("last_checker_at") or x.get("last_maker_at") or x.get("last_rejected_at") or ""
                return (pr, t)

            for sid in list(stage_items_summary.keys()):
                stage_items_summary[sid].sort(key=_item_sort)

        # ✅ build tree from events BUT keep stages even if no events after SYSTEM filtering
        all_stage_ids = set()

        for c in checklists:
            if c.stage_id is not None:
                all_stage_ids.add(c.stage_id)

        all_stage_ids.update(stage_history_map.keys())
        all_stage_ids.update(stage_summary_map.keys())

        if items_mode != "none":
            all_stage_ids.update(stage_items_summary.keys())

        tree = defaultdict(lambda: {"stage_id": None, "stage": "", "events": []})

        # pre-create empty stage buckets
        for sid in all_stage_ids:
            tree[sid]["stage_id"] = sid
            tree[sid]["stage"] = f"Stage#{sid}"

        # append events into stage bucket
        for e in events:
            sid = e.get("stage_id")
            if sid is None:
                continue
            tree[sid]["events"].append(e)

        tree_out = []
        for sid in sorted(all_stage_ids):
            stage_obj = {
                **tree[sid],
                "stage_summary": stage_summary_map.get(sid, {}),
                "stage_history": stage_history_map.get(sid, []),
                "checklists": stage_checklists.get(sid, []),
            }
            if items_mode != "none":
                stage_obj["items_summary"] = stage_items_summary.get(sid, [])
            tree_out.append(stage_obj)

        payload = {
            "meta": {
                **meta,
                "order": order,
                "resolve_labels": resolve_labels,
                "include_system": include_system,
                "items": items_mode,
                "total_checklists": len(checklists),
                "total_events": len(events),
                "export_hint": "Add ?export=true to download Excel (events sheet).",
                "debug_hint": "Add ?debug=true to include debug block.",
            },
            "widgets": widgets,
            "tree": tree_out,
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "checklists_count": len(checklists),
                "stage_history_count": len(stage_hist),
                "items_count": len(items),
                "submissions_count": len(subs),
                "include_system": include_system,
                "note": "Top-level events removed; see tree[].events stage-wise.",
            }

        return payload, events, None

    def get(self, request):
        export = self._truthy(request.query_params.get("export"))

        payload, events, err = self._build_payload(request)
        if err:
            return err

        # Old behavior still supported:
        # ?export=true -> exports ONLY Events sheet + Meta sheet
        if export:
            return self._excel_events(payload.get("meta") or {}, events or [])

        return Response(payload, status=200)


class UnitChecklistLogsExportExcelAPIView(UnitChecklistLogsAPIView):
    NEW API: exports the FULL view (meta + widgets + tree) into Excel (multiple sheets).
    Uses the SAME query params as UnitChecklistLogsAPIView (but no need for ?export=true).

    permission_classes = [permissions.IsAuthenticated]

    def _sheet(self, wb, title, headers, rows):
        ws = wb.create_sheet(title)
        ws.append(headers)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        return ws

    def _excel_full_view(self, payload):
        wb = Workbook()
        # remove default sheet
        wb.remove(wb.active)

        meta = payload.get("meta") or {}
        widgets = payload.get("widgets") or {}
        tree = payload.get("tree") or []

        # -------------------------
        # 1) Meta sheet
        # -------------------------
        ws_meta = wb.create_sheet("Meta")
        ws_meta.append(["key", "value"])
        for k, v in meta.items():
            ws_meta.append([k, str(v)])
        ws_meta.freeze_panes = "A2"

        # -------------------------
        # 2) Widgets sheet
        # -------------------------
        ws_w = wb.create_sheet("Widgets")
        ws_w.append(["group", "key", "value"])

        for group in ["snag", "pending"]:
            data = widgets.get(group) or {}
            for k, v in data.items():
                ws_w.append([group, k, str(v)])

        best = ((widgets.get("stage_performance") or {}).get("best_stage")) or {}
        for k, v in best.items():
            ws_w.append(["stage_performance.best_stage", k, str(v)])

        ws_w.freeze_panes = "A2"

        # -------------------------
        # 3) Stage Performance rows
        # -------------------------
        perf_rows = ((widgets.get("stage_performance") or {}).get("rows")) or []
        self._sheet(
            wb,
            "Stage Performance",
            [
                "stage_id", "stage",
                "total_checkpoints",
                "snag_raised_total",
                "rejected_items_attempt_total",
                "open_snag_items",
                "not_started", "maker_pending", "checker_pending", "completed",
                "flat_readiness", "overall_percent",
                "max_attempt",
            ],
            [
                [
                    r.get("stage_id"),
                    r.get("stage"),
                    r.get("total_checkpoints"),
                    r.get("snag_raised_total"),
                    r.get("rejected_items_attempt_total"),
                    r.get("open_snag_items"),
                    r.get("not_started"),
                    r.get("maker_pending"),
                    r.get("checker_pending"),
                    r.get("completed"),
                    r.get("flat_readiness"),
                    r.get("overall_percent"),
                    r.get("max_attempt"),
                ]
                for r in perf_rows
            ],
        )

        # -------------------------
        # 4) Events (from tree)
        # -------------------------
        event_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for e in (st.get("events") or []):
                event_rows.append([
                    sid,
                    sname,
                    e.get("at", ""),
                    e.get("role", ""),
                    e.get("action", ""),
                    e.get("project_id", ""),
                    e.get("tower_id", ""),
                    e.get("tower", ""),
                    e.get("unit_id", ""),
                    e.get("unit_no", ""),
                    e.get("checklist_id", ""),
                    e.get("checklist_name", ""),
                    e.get("item_id", ""),
                    e.get("item_title", ""),
                    e.get("submission_id", ""),
                    e.get("attempts", ""),
                    e.get("submission_status", ""),
                    e.get("user_id", ""),
                    e.get("remarks", ""),
                ])

        self._sheet(
            wb,
            "Events",
            [
                "stage_id", "stage",
                "at", "role", "action",
                "project_id",
                "tower_id", "tower",
                "unit_id", "unit_no",
                "checklist_id", "checklist_name",
                "item_id", "item_title",
                "submission_id", "attempts", "submission_status",
                "user_id", "remarks",
            ],
            event_rows,
        )

        # -------------------------
        # 5) Checklists (from tree)
        # -------------------------
        cl_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for c in (st.get("checklists") or []):
                cl_rows.append([
                    sid, sname,
                    c.get("checklist_id"),
                    c.get("checklist_name"),
                    c.get("status"),
                    c.get("created_at"),
                    c.get("initialized_at"),
                    c.get("created_by_id"),
                    c.get("initializer_user_id"),
                    c.get("assigned_checker_id"),
                    c.get("assigned_checker_name"),
                ])

        self._sheet(
            wb,
            "Checklists",
            [
                "stage_id", "stage",
                "checklist_id", "checklist_name", "status",
                "created_at", "initialized_at",
                "created_by_id", "initializer_user_id",
                "assigned_checker_id", "assigned_checker_name",
            ],
            cl_rows,
        )

        # -------------------------
        # 6) Items Summary (from tree)
        # -------------------------
        item_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for it in (st.get("items_summary") or []):
                item_rows.append([
                    sid, sname,
                    it.get("item_id"),
                    it.get("item_title"),
                    it.get("item_status"),
                    it.get("latest_submission_status"),
                    it.get("latest_attempt"),
                    it.get("latest_submission_id"),
                    it.get("checker_passed"),
                    it.get("checker_failed"),
                    it.get("last_checker_at"),
                    it.get("last_checker_id"),
                    it.get("last_checker_status"),
                    it.get("last_maker_at"),
                    it.get("last_maker_id"),
                    it.get("first_rejected_at"),
                    it.get("last_rejected_at"),
                    it.get("max_attempt"),
                ])

        self._sheet(
            wb,
            "Items Summary",
            [
                "stage_id", "stage",
                "item_id", "item_title", "item_status",
                "latest_submission_status", "latest_attempt", "latest_submission_id",
                "checker_passed", "checker_failed",
                "last_checker_at", "last_checker_id", "last_checker_status",
                "last_maker_at", "last_maker_id",
                "first_rejected_at", "last_rejected_at",
                "max_attempt",
            ],
            item_rows,
        )

        # -------------------------
        # 7) Stage History (from tree)
        # -------------------------
        sh_rows = []
        for st in tree:
            sid = st.get("stage_id")
            sname = st.get("stage")
            for h in (st.get("stage_history") or []):
                sh_rows.append([
                    sid, sname,
                    h.get("status"),
                    h.get("started_at"),
                    h.get("completed_at"),
                    h.get("completed_by"),
                    h.get("completed_by_name"),
                    h.get("is_current"),
                    h.get("checklist_id"),
                ])

        self._sheet(
            wb,
            "Stage History",
            [
                "stage_id", "stage",
                "status",
                "started_at", "completed_at",
                "completed_by", "completed_by_name",
                "is_current",
                "checklist_id",
            ],
            sh_rows,
        )

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_view_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def get(self, request):
        payload, events, err = self._build_payload(request)
        if err:
            return err
        return self._excel_full_view(payload)

"""



"""

class UnitChecklistLogsAPIView(UnitChecklistReportAPIView):
    Unit/Flat logs timeline (stage-wise) + widgets (snag + pending + stage performance)

    Mandatory:
      - project_id (multi supported)
      - flat_id / unit_id (multi supported)

    Optional filters (multi supported):
      - stage_id/stage_ids
      - building_id/building_ids/tower_id/tower_ids
      - checklist_id/checklist_ids
      - order=asc|desc (default desc)
      - resolve_labels=true/false (default false)
      - include_system=true/false (default false)  ✅ default exclude SYSTEM events
      - items=important|all|none (default important)  -> items_summary control
      - export=true -> Excel download (events sheet)
      - debug=true -> debug block

    NOTE:
      - Top-level "events" NOT returned; only "tree" has events stage-wise.

    permission_classes = [permissions.IsAuthenticated]

    def _action_from_submission(self, sub_status: str, role: str):
        s = (sub_status or "").strip()
        if role == "CHECKER":
            if s == "rejected_by_checker":
                return "CHECKER_REJECTED"
            if s == "completed":
                return "CHECKER_COMPLETED"
            return "CHECKER_UPDATED"
        if role == "SUPERVISOR":
            if s == "rejected_by_supervisor":
                return "SUPERVISOR_REJECTED"
            return "SUPERVISOR_UPDATED"
        if role == "MAKER":
            return "MAKER_UPDATED"
        return "UPDATED"

    def _excel_events(self, meta, events):
        wb = Workbook()
        ws = wb.active
        ws.title = "Events"

        headers = [
            "at", "role", "action",
            "project_id", "tower_id", "unit_id", "stage_id",
            "checklist_id", "checklist_name",
            "item_id", "item_title",
            "submission_id", "attempts", "submission_status",
            "user_id", "remarks",
        ]
        ws.append(headers)

        for e in events:
            ws.append([
                e.get("at", ""),
                e.get("role", ""),
                e.get("action", ""),
                e.get("project_id", ""),
                e.get("tower_id", ""),
                e.get("unit_id", ""),
                e.get("stage_id", ""),
                e.get("checklist_id", ""),
                e.get("checklist_name", ""),
                e.get("item_id", ""),
                e.get("item_title", ""),
                e.get("submission_id", ""),
                e.get("attempts", ""),
                e.get("submission_status", ""),
                e.get("user_id", ""),
                e.get("remarks", ""),
            ])

        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_logs_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp


    def _dbg(self, on, *args):
        if on:
            print("[WIP_DEBUG]", *args)
            
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))
        resolve_labels = self._truthy(request.query_params.get("resolve_labels"))

        # ✅ default: SYSTEM events hidden unless include_system=true
        include_system = self._truthy(request.query_params.get("include_system"))

        order = (request.query_params.get("order") or "desc").strip().lower()
        if order not in ("asc", "desc"):
            order = "desc"

        items_mode = (request.query_params.get("items") or "important").strip().lower()
        if items_mode not in ("important", "all", "none"):
            items_mode = "important"

        # ✅ reuse your existing multi-filter parser (same behavior)
        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        # ✅ for logs, unit_ids must be present
        if not meta.get("unit_ids"):
            return Response(
                {"detail": "flat_id/unit_id is required for logs. Example: ?project_id=118&flat_id=6389"},
                status=400,
            )

        project_ids = meta["project_ids"]
        stage_ids = meta.get("stage_ids") or []
        building_ids = meta.get("building_ids") or []
        unit_ids = meta.get("unit_ids") or []
        checklist_ids_filter = meta.get("checklist_ids") or []

        self._dbg(debug_on, "LOGS PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "LOGS META:", meta)

        # -----------------------------------
        # 1) Checklist scope
        # -----------------------------------
        cfilters = {"project_id__in": project_ids, "flat_id__in": unit_ids}
        if building_ids:
            cfilters["building_id__in"] = building_ids
        if stage_ids:
            cfilters["stage_id__in"] = stage_ids
        if checklist_ids_filter:
            cfilters["id__in"] = checklist_ids_filter

        checklists = list(
            Checklist.objects.filter(**cfilters).only(
                "id", "name", "project_id", "building_id", "flat_id", "stage_id",
                "status", "initialized_at", "created_at",
                "created_by_id", "user_generated_id",
                "assigned_checker_id", "assigned_checker_name",
            )
        )

        cl_ids = [c.id for c in checklists]
        if not cl_ids:
            payload = {
                "meta": {
                    **meta,
                    "order": order,
                    "resolve_labels": resolve_labels,
                    "include_system": include_system,
                    "items": items_mode,
                    "total_checklists": 0,
                    "total_events": 0,
                },
                "widgets": {},
                "tree": [],
            }
            return self._excel_events(payload["meta"], []) if export else Response(payload, status=200)

        checklist_map = {c.id: c for c in checklists}

        # -----------------------------------
        # 2) Resolve labels (optional)
        # -----------------------------------
        tower_name_map, flat_number_map = ({}, {})
        if resolve_labels:
            tower_ids_needed = {c.building_id for c in checklists if c.building_id is not None}
            tower_name_map, flat_number_map = self._resolve_tower_and_unit_labels(
                request,
                project_ids=project_ids,
                tower_ids_needed=tower_ids_needed,
                debug_on=debug_on,
            )

        def _tower_label(tower_id):
            if tower_id is None:
                return ""
            if resolve_labels:
                return tower_name_map.get(int(tower_id)) or f"Tower#{tower_id}"
            return f"Tower#{tower_id}"

        def _unit_label(unit_id):
            if unit_id is None:
                return ""
            if resolve_labels:
                return flat_number_map.get(int(unit_id)) or str(unit_id)
            return str(unit_id)

        # -----------------------------------
        # 3) StageHistory
        # -----------------------------------
        sh_qs = StageHistory.objects.filter(
            project__in=project_ids,
            flat__in=unit_ids,
            checklist_id__in=cl_ids,
        )
        if stage_ids:
            sh_qs = sh_qs.filter(stage__in=stage_ids)

        stage_hist = list(
            sh_qs.only(
                "id", "project", "flat", "stage", "status",
                "started_at", "completed_at",
                "completed_by", "completed_by_name",
                "crm_completed_by", "crm_completed_by_name",
                "is_current",
                "checklist_id",
            ).order_by("started_at", "id")
        )

        # stage_history map by stage
        stage_history_map = defaultdict(list)
        for sh in stage_hist:
            stage_history_map[sh.stage].append({
                "stage_id": sh.stage,
                "status": sh.status,
                "started_at": sh.started_at.isoformat() if sh.started_at else "",
                "completed_at": sh.completed_at.isoformat() if sh.completed_at else "",
                "completed_by": sh.completed_by or sh.crm_completed_by,
                "completed_by_name": sh.completed_by_name or sh.crm_completed_by_name or "",
                "is_current": bool(sh.is_current),
                "checklist_id": sh.checklist_id,
            })

        # -----------------------------------
        # 4) Items + Submissions
        # -----------------------------------
        items = list(
            ChecklistItem.objects.filter(checklist_id__in=cl_ids)
            .only("id", "checklist_id", "title", "status")
        )
        item_map = {i.id: i for i in items}
        item_ids = [i.id for i in items]

        subs = list(
            ChecklistItemSubmission.objects.filter(checklist_item_id__in=item_ids)
            .only(
                "id", "checklist_item_id", "attempts", "status",
                "created_at",
                "maker_id", "maker_at", "maker_remarks",
                "supervisor_id", "supervised_at", "supervisor_remarks",
                "checker_id", "checked_at", "checker_remarks",
            )
            .order_by("created_at", "id")
        )

        # -----------------------------------
        # 5) Build Events (internal) then Tree
        # -----------------------------------
        events = []

        # Checklist-level events (SYSTEM + INITIALISER)
        for c in checklists:
            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            if c.created_at:
                events.append({
                    "at": c.created_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "CHECKLIST_CREATED",
                    "project_id": c.project_id,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": u_id,
                    "unit_no": _unit_label(u_id),
                    "stage_id": s_id,
                    "checklist_id": c.id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": c.created_by_id,
                    "remarks": "",
                })

            if c.initialized_at:
                events.append({
                    "at": c.initialized_at.isoformat(),
                    "role": "INITIALISER",
                    "action": "CHECKLIST_INITIALIZED",
                    "project_id": c.project_id,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": u_id,
                    "unit_no": _unit_label(u_id),
                    "stage_id": s_id,
                    "checklist_id": c.id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": c.user_generated_id or c.created_by_id,
                    "remarks": "",
                })

        # StageHistory events (SYSTEM)
        for sh in stage_hist:
            c = checklist_map.get(sh.checklist_id)
            if not c:
                continue
            t_id = c.building_id
            u_id = c.flat_id

            if sh.started_at:
                events.append({
                    "at": sh.started_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "STAGE_STARTED",
                    "project_id": sh.project,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": sh.flat,
                    "unit_no": _unit_label(u_id),
                    "stage_id": sh.stage,
                    "checklist_id": sh.checklist_id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": None,
                    "remarks": f"stage_history_status={sh.status}, is_current={sh.is_current}",
                })

            if sh.completed_at:
                events.append({
                    "at": sh.completed_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "STAGE_COMPLETED",
                    "project_id": sh.project,
                    "tower_id": t_id,
                    "tower": _tower_label(t_id),
                    "unit_id": sh.flat,
                    "unit_no": _unit_label(u_id),
                    "stage_id": sh.stage,
                    "checklist_id": sh.checklist_id,
                    "checklist_name": c.name,
                    "item_id": None,
                    "item_title": "",
                    "submission_id": None,
                    "attempts": None,
                    "submission_status": "",
                    "user_id": sh.completed_by or sh.crm_completed_by,
                    "remarks": sh.completed_by_name or sh.crm_completed_by_name or "",
                })

        # Submission events (SYSTEM + MAKER + SUPERVISOR + CHECKER)
        for sub in subs:
            it = item_map.get(sub.checklist_item_id)
            if not it:
                continue
            c = checklist_map.get(it.checklist_id)
            if not c:
                continue

            t_id = c.building_id
            u_id = c.flat_id
            s_id = c.stage_id

            base = {
                "project_id": c.project_id,
                "tower_id": t_id,
                "tower": _tower_label(t_id),
                "unit_id": u_id,
                "unit_no": _unit_label(u_id),
                "stage_id": s_id,
                "checklist_id": c.id,
                "checklist_name": c.name,
                "item_id": it.id,
                "item_title": it.title,
                "submission_id": sub.id,
                "attempts": sub.attempts,
                "submission_status": sub.status,
            }

            if sub.created_at:
                events.append({
                    **base,
                    "at": sub.created_at.isoformat(),
                    "role": "SYSTEM",
                    "action": "SUBMISSION_CREATED",
                    "user_id": None,
                    "remarks": "",
                })

            if sub.maker_at:
                events.append({
                    **base,
                    "at": sub.maker_at.isoformat(),
                    "role": "MAKER",
                    "action": self._action_from_submission(sub.status, "MAKER"),
                    "user_id": sub.maker_id,
                    "remarks": sub.maker_remarks or "",
                })

            if sub.supervised_at:
                events.append({
                    **base,
                    "at": sub.supervised_at.isoformat(),
                    "role": "SUPERVISOR",
                    "action": self._action_from_submission(sub.status, "SUPERVISOR"),
                    "user_id": sub.supervisor_id,
                    "remarks": sub.supervisor_remarks or "",
                })

            if sub.checked_at:
                events.append({
                    **base,
                    "at": sub.checked_at.isoformat(),
                    "role": "CHECKER",
                    "action": self._action_from_submission(sub.status, "CHECKER"),
                    "user_id": sub.checker_id,
                    "remarks": sub.checker_remarks or "",
                })

        # sort events
        events.sort(key=lambda e: (e.get("at") or ""), reverse=(order == "desc"))

        # ✅ default: SYSTEM events hide unless include_system=true
        if not include_system:
            events = [e for e in events if (e.get("role") != "SYSTEM")]

        # -----------------------------------
        # 6) Widgets + Latest map + item stats (used by items_summary)
        # -----------------------------------
        latest_map = {}
        latest_key = {}  # item_id -> (attempts, created_at, id)
        had_rej_history = set()

        # per-item timeline stats
        per_item = defaultdict(lambda: {
            "first_rejected_at": None,
            "last_rejected_at": None,
            "last_maker_at": None,
            "last_maker_id": None,
            "last_checker_at": None,
            "last_checker_id": None,
            "last_checker_status": None,
            "max_attempt": 0,
        })

        for sub in subs:
            iid = sub.checklist_item_id
            attempts = int(sub.attempts or 0)
            per_item[iid]["max_attempt"] = max(per_item[iid]["max_attempt"], attempts)

            # latest selection by (-attempts, -created_at, -id)
            k = (attempts, sub.created_at, sub.id)
            prev = latest_key.get(iid)
            if prev is None or k > prev:
                latest_key[iid] = k
                latest_map[iid] = sub

            # rejection history
            if (sub.status or "") == "rejected_by_checker":
                had_rej_history.add(iid)
                t = sub.checked_at or sub.created_at
                if per_item[iid]["first_rejected_at"] is None:
                    per_item[iid]["first_rejected_at"] = t
                per_item[iid]["last_rejected_at"] = t

            # maker timeline
            if sub.maker_at:
                if (per_item[iid]["last_maker_at"] is None) or (sub.maker_at > per_item[iid]["last_maker_at"]):
                    per_item[iid]["last_maker_at"] = sub.maker_at
                    per_item[iid]["last_maker_id"] = sub.maker_id

            # checker timeline
            if sub.checked_at:
                if (per_item[iid]["last_checker_at"] is None) or (sub.checked_at > per_item[iid]["last_checker_at"]):
                    per_item[iid]["last_checker_at"] = sub.checked_at
                    per_item[iid]["last_checker_id"] = sub.checker_id
                    per_item[iid]["last_checker_status"] = sub.status

        # Unit-level pending widgets (based on ChecklistItem.status)
        # -----------------------------------
        # 6) Widgets + Latest map + item stats (used by items_summary)
        # -----------------------------------
        latest_map = {}
        latest_key = {}  # item_id -> (attempts, created_at, id)

        # ✅ sets for UNIQUE rejected items
        had_rej_history = set()                 # unit-level unique rejected item_ids
        stage_rej_sets = defaultdict(set)       # stage_id -> set(item_id)

        # ✅ counters for TOTAL reject attempts (MULTIPLE COUNT allowed)
        rejected_items_attempt_total = 0        # unit-level total rejected submissions
        stage_rej_attempts = defaultdict(int)   # stage_id -> total rejected submissions

        # per-item timeline stats
        per_item = defaultdict(lambda: {
            "first_rejected_at": None,
            "last_rejected_at": None,
            "last_maker_at": None,
            "last_maker_id": None,
            "last_checker_at": None,
            "last_checker_id": None,
            "last_checker_status": None,
            "max_attempt": 0,
        })

        for sub in subs:
            iid = sub.checklist_item_id
            attempts = int(sub.attempts or 0)
            per_item[iid]["max_attempt"] = max(per_item[iid]["max_attempt"], attempts)

            # latest selection by (attempts, created_at, id)
            k = (attempts, sub.created_at, sub.id)
            prev = latest_key.get(iid)
            if prev is None or k > prev:
                latest_key[iid] = k
                latest_map[iid] = sub

            # ✅ rejection history
            if (sub.status or "") == "rejected_by_checker":
                rejected_items_attempt_total += 1  # ✅ MULTIPLE count

                had_rej_history.add(iid)          # ✅ UNIQUE item
                t = sub.checked_at or sub.created_at
                if per_item[iid]["first_rejected_at"] is None:
                    per_item[iid]["first_rejected_at"] = t
                per_item[iid]["last_rejected_at"] = t

                # stage-wise (unique + multiple)
                it = item_map.get(iid)
                if it:
                    c = checklist_map.get(it.checklist_id)
                    if c and c.stage_id is not None:
                        stage_rej_sets[c.stage_id].add(it.id)      # ✅ unique per stage
                        stage_rej_attempts[c.stage_id] += 1        # ✅ attempts per stage

            # maker timeline
            if sub.maker_at:
                if (per_item[iid]["last_maker_at"] is None) or (sub.maker_at > per_item[iid]["last_maker_at"]):
                    per_item[iid]["last_maker_at"] = sub.maker_at
                    per_item[iid]["last_maker_id"] = sub.maker_id

            # checker timeline
            if sub.checked_at:
                if (per_item[iid]["last_checker_at"] is None) or (sub.checked_at > per_item[iid]["last_checker_at"]):
                    per_item[iid]["last_checker_at"] = sub.checked_at
                    per_item[iid]["last_checker_id"] = sub.checker_id
                    per_item[iid]["last_checker_status"] = sub.status

        # ✅ UNIQUE rejected items count
        snag_raised_total = len(had_rej_history)

        # Unit-level pending widgets (based on ChecklistItem.status)
        initializer_pending_items = 0
        maker_pending_items = 0
        checker_pending_items = 0

        open_snag_items = 0
        desnag_resolved_items = 0

        stage_agg = defaultdict(lambda: {
            "stage_id": None,
            "total_checkpoints": 0,
            "not_started": 0,
            "checker_check_completed": 0,
            "checker_check_pending": 0,
            "maker_work_pending": 0,
            "maker_work_completed": 0,
            "desnag_rejected_by_checker": 0,   # latest rejected items (open)
            "max_attempt": 0,
        })

        # walk items
        for it in items:
            c = checklist_map.get(it.checklist_id)
            if not c or c.stage_id is None:
                continue
            sid = c.stage_id
            row = stage_agg[sid]
            row["stage_id"] = sid
            row["total_checkpoints"] += 1

            st = (it.status or "").strip()

            if st == "not_started":
                initializer_pending_items += 1
                row["not_started"] += 1

            if st in ("pending_for_maker", "tetmpory_Maker"):
                maker_pending_items += 1
                row["maker_work_pending"] += 1

            if st in ("pending_for_inspector", "tetmpory_inspctor"):
                checker_pending_items += 1
                row["checker_check_pending"] += 1

            if st == "completed":
                row["checker_check_completed"] += 1

            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            latest_attempt = int(latest.attempts or 0) if latest else 0
            row["max_attempt"] = max(row["max_attempt"], latest_attempt)

            # maker completed rule: ahead + attempts>0
            if st in ("pending_for_inspector", "tetmpory_inspctor", "pending_for_supervisor") and latest_attempt > 0:
                row["maker_work_completed"] += 1

            # open snag: latest rejected
            if latest_status == "rejected_by_checker":
                open_snag_items += 1
                row["desnag_rejected_by_checker"] += 1

        # desnag resolved (had rejection before, now not rejected and completed)
        for it in items:
            if it.id not in had_rej_history:
                continue
            latest = latest_map.get(it.id)
            latest_status = (latest.status if latest else "") or ""
            if latest_status == "rejected_by_checker":
                continue
            if latest_status == "completed" or (it.status or "") == "completed":
                desnag_resolved_items += 1

        roles = []
        if initializer_pending_items > 0:
            roles.append("INITIALISER")
        if maker_pending_items > 0:
            roles.append("MAKER")
        if checker_pending_items > 0:
            roles.append("CHECKER")
        pending_from_label = " / ".join(roles)

        def pct(num, den):
            try:
                den = float(den or 0)
                if den <= 0:
                    return 0.0
                return round((float(num or 0) / den) * 100.0, 2)
            except Exception:
                return 0.0

        stage_rows = []
        best_stage = None

        for sid, r in stage_agg.items():
            total = r["total_checkpoints"]
            not_started = r["not_started"]
            maker_pending = r["maker_work_pending"]
            checker_pending = r["checker_check_pending"]
            latest_rej = r["desnag_rejected_by_checker"]

            flat_readiness = pct(r["checker_check_completed"], total)
            overall_percent = pct(total - (not_started + maker_pending + checker_pending + latest_rej), total)

            stage_row = {
                "stage_id": sid,
                "stage": f"Stage#{sid}",
                "total_checkpoints": total,

                # ✅ both counts
                "snag_raised_total": len(stage_rej_sets.get(sid, set())),          # UNIQUE rejected items
                "rejected_items_attempt_total": int(stage_rej_attempts.get(sid, 0)),  # MULTIPLE attempts

                "open_snag_items": r["desnag_rejected_by_checker"],
                "not_started": not_started,
                "maker_pending": maker_pending,
                "checker_pending": checker_pending,
                "completed": r["checker_check_completed"],
                "flat_readiness": flat_readiness,
                "overall_percent": overall_percent,
                "max_attempt": r["max_attempt"],
            }
            stage_rows.append(stage_row)

            if best_stage is None:
                best_stage = stage_row
            else:
                if (stage_row["overall_percent"], stage_row["flat_readiness"], stage_row["completed"]) > (
                    best_stage["overall_percent"], best_stage["flat_readiness"], best_stage["completed"]
                ):
                    best_stage = stage_row

        stage_rows.sort(key=lambda x: (x["overall_percent"], x["flat_readiness"], x["completed"]), reverse=True)

        widgets = {
            "snag": {
                "snag_raised_total": snag_raised_total,                    # ✅ UNIQUE rejected items
                "rejected_items_attempt_total": rejected_items_attempt_total,  # ✅ MULTIPLE attempts
                "open_snag_items": open_snag_items,
                "desnag_resolved_items": desnag_resolved_items,
            },
            "pending": {
                "pending_from": pending_from_label,
                "initializer_pending_items": initializer_pending_items,
                "maker_pending_items": maker_pending_items,
                "checker_pending_items": checker_pending_items,
            },
            "stage_performance": {
                "best_stage": best_stage or {},
                "rows": stage_rows,
            }
        }


        # -----------------------------------
        # 7) Tree build (stage-wise) + add checklists + items_summary
        # -----------------------------------
        # map checklists by stage
        stage_checklists = defaultdict(list)
        for c in checklists:
            stage_checklists[c.stage_id].append({
                "checklist_id": c.id,
                "checklist_name": c.name,
                "status": c.status,
                "created_at": c.created_at.isoformat() if c.created_at else "",
                "initialized_at": c.initialized_at.isoformat() if c.initialized_at else "",
                "created_by_id": c.created_by_id,
                "initializer_user_id": c.user_generated_id,
                "assigned_checker_id": c.assigned_checker_id,
                "assigned_checker_name": c.assigned_checker_name or "",
            })

        # map stage summary row
        stage_summary_map = {r["stage_id"]: r for r in stage_rows}

        # map item summaries by stage
        stage_items_summary = defaultdict(list)
        if items_mode != "none":
            for it in items:
                c = checklist_map.get(it.checklist_id)
                if not c or c.stage_id is None:
                    continue

                latest = latest_map.get(it.id)
                latest_status = (latest.status if latest else "") or ""
                latest_attempt = int(latest.attempts or 0) if latest else 0

                checker_passed = bool(latest_status == "completed" and getattr(latest, "checker_id", None) is not None)
                checker_failed = bool(latest_status == "rejected_by_checker")

                include = True
                if items_mode == "important":
                    include = (
                        (it.status or "") != "completed"
                        or it.id in had_rej_history
                        or checker_failed
                    )

                if not include:
                    continue

                st = per_item[it.id]
                stage_items_summary[c.stage_id].append({
                    "item_id": it.id,
                    "item_title": it.title,
                    "item_status": it.status,

                    "latest_submission_status": latest_status,
                    "latest_attempt": latest_attempt,
                    "latest_submission_id": latest.id if latest else None,

                    "checker_passed": checker_passed,
                    "checker_failed": checker_failed,

                    "last_checker_at": st["last_checker_at"].isoformat() if st["last_checker_at"] else "",
                    "last_checker_id": st["last_checker_id"],
                    "last_checker_status": st["last_checker_status"] or "",

                    "last_maker_at": st["last_maker_at"].isoformat() if st["last_maker_at"] else "",
                    "last_maker_id": st["last_maker_id"],

                    "first_rejected_at": st["first_rejected_at"].isoformat() if st["first_rejected_at"] else "",
                    "last_rejected_at": st["last_rejected_at"].isoformat() if st["last_rejected_at"] else "",

                    "max_attempt": st["max_attempt"] or 0,
                })

            def _item_sort(x):
                pr = 0
                if x.get("checker_failed"):
                    pr = 0
                elif (x.get("item_status") or "") != "completed":
                    pr = 1
                else:
                    pr = 2
                t = x.get("last_checker_at") or x.get("last_maker_at") or x.get("last_rejected_at") or ""
                return (pr, t)

            for sid in list(stage_items_summary.keys()):
                stage_items_summary[sid].sort(key=_item_sort)

        # ✅ build tree from events BUT keep stages even if no events after SYSTEM filtering
        all_stage_ids = set()

        for c in checklists:
            if c.stage_id is not None:
                all_stage_ids.add(c.stage_id)

        all_stage_ids.update(stage_history_map.keys())
        all_stage_ids.update(stage_summary_map.keys())

        if items_mode != "none":
            all_stage_ids.update(stage_items_summary.keys())

        tree = defaultdict(lambda: {"stage_id": None, "stage": "", "events": []})

        # pre-create empty stage buckets
        for sid in all_stage_ids:
            tree[sid]["stage_id"] = sid
            tree[sid]["stage"] = f"Stage#{sid}"

        # append events into stage bucket
        for e in events:
            sid = e.get("stage_id")
            if sid is None:
                continue
            tree[sid]["events"].append(e)

        # finalize tree_out (stable by stage_id)
        tree_out = []
        for sid in sorted(all_stage_ids):
            stage_obj = {
                **tree[sid],
                "stage_summary": stage_summary_map.get(sid, {}),
                "stage_history": stage_history_map.get(sid, []),
                "checklists": stage_checklists.get(sid, []),
            }
            if items_mode != "none":
                stage_obj["items_summary"] = stage_items_summary.get(sid, [])
            tree_out.append(stage_obj)

        payload = {
            "meta": {
                **meta,
                "order": order,
                "resolve_labels": resolve_labels,
                "include_system": include_system,
                "items": items_mode,
                "total_checklists": len(checklists),
                "total_events": len(events),  # count of internal events stored in tree (after SYSTEM filter if applied)
                "export_hint": "Add ?export=true to download Excel (events sheet).",
                "debug_hint": "Add ?debug=true to include debug block.",
            },
            "widgets": widgets,
            "tree": tree_out,  # ✅ only tree returned
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "checklists_count": len(checklists),
                "stage_history_count": len(stage_hist),
                "items_count": len(items),
                "submissions_count": len(subs),
                "include_system": include_system,
                "note": "Top-level events removed; see tree[].events stage-wise.",
            }

        if export:
            return self._excel_events(payload["meta"], events)

        return Response(payload, status=200)


"""










import logging
import requests
from collections import defaultdict

from django.utils import timezone
from django.db.models import OuterRef, Subquery, Q

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from checklists.models import ChecklistItem, ChecklistItemSubmission

logger = logging.getLogger(__name__)

# StageHistory optional
try:
    from checklists.models import StageHistory  # noqa
    HAS_STAGE_HISTORY = True
except Exception:
    StageHistory = None  # type: ignore
    HAS_STAGE_HISTORY = False


class RoleUnitsDashboardAPIView(APIView):
    """
    Role-wise Units Dashboard

    URL:
      /checklists/dashboard/role-units/?project_id=118&role=CHECKER&detail=true

    Params:
      Mandatory:
        - project_id / project_ids (multi)

      Optional:
        - stage_id / stage_ids    (if NOT passed => uses StageHistory current stage PER FLAT)
        - building_id / building_ids / tower_id / tower_ids
        - unit_id / unit_ids / flat_id / flat_ids
        - role = INITIALISER | MAKER | CHECKER | SUPERVISOR
        - detail=true/false (default true)
    """

    permission_classes = [permissions.IsAuthenticated]

    # ---- status constants (DB values) ----
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    # ---- project service ----
    PROJECTS_BASE_URL = "https://konstruct.world"

    # ---------------- utils ----------------
    def _truthy(self, v):
        return str(v).strip().lower() in ("1", "true", "yes", "y", "on")

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined", "all"):
                continue
            try:
                val = int(s)
            except Exception:
                continue
            if val in seen:
                continue
            seen.add(val)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _dbg(self, debug_on, *args):
        if not debug_on:
            return
        try:
            msg = " ".join(str(a) for a in args)
            print("[RoleUnitsDashboardAPIView]", msg)
            logger.info("[RoleUnitsDashboardAPIView] %s", msg)
        except Exception:
            pass

    def _forward_auth_headers(self, request):
        h = {}
        auth = request.META.get("HTTP_AUTHORIZATION")
        if auth:
            h["Authorization"] = auth
        return h

    def _safe_json_get(self, url, headers=None, timeout=8, debug_on=False):
        try:
            r = requests.get(url, headers=headers or {}, timeout=timeout)
            if r.status_code >= 400:
                self._dbg(debug_on, "PROJECT_API_FAIL", url, r.status_code, (r.text or "")[:200])
                return None
            return r.json()
        except Exception as e:
            self._dbg(debug_on, "PROJECT_API_EXC", url, repr(e))
            return None

    def _extract_list(self, payload):
        if payload is None:
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for k in ("results", "data", "items"):
                v = payload.get(k)
                if isinstance(v, list):
                    return v
        return []

    # ------------- role normalize -------------
    def _norm_role(self, s: str):
        s = (s or "").strip().upper()
        if not s:
            return None
        if s in ("INITIALIZER", "INITIALISER", "INIT", "INITIAL"):
            return "INITIALISER"
        if s in ("INSPECTOR", "CHECKER", "CK"):
            return "CHECKER"
        if s in ("MAKER", "MK"):
            return "MAKER"
        if s in ("SUPERVISOR", "SUP", "SV"):
            return "SUPERVISOR"
        return s

    # ------------- scope filters -------------
    def _scope_meta(self, request):
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids") or []
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids") or []
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids") or []

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids,
            "building_ids": building_ids,
            "unit_ids": unit_ids,
        }
        return meta, None

    # ------------- project service: towers + floors/units -------------
    def _fetch_towers(self, request, project_ids, building_ids_filter, debug_on=False):
        headers = self._forward_auth_headers(request)
        towers = []
        seen = set()
        building_filter_set = set(int(x) for x in (building_ids_filter or []))

        for pid in project_ids:
            url = f"{self.PROJECTS_BASE_URL}/projects/buildings/by_project/{pid}/"
            payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
            buildings = self._extract_list(payload)
            for b in buildings:
                bid = b.get("id") or b.get("building_id") or b.get("pk")
                if bid is None:
                    continue
                try:
                    bid_int = int(bid)
                except Exception:
                    continue

                if building_filter_set and bid_int not in building_filter_set:
                    continue
                if bid_int in seen:
                    continue
                seen.add(bid_int)
                name = b.get("name") or b.get("building_name") or b.get("tower_name") or f"Tower {bid_int}"
                towers.append({"tower_id": bid_int, "tower_name": str(name)})

        towers.sort(key=lambda x: (x["tower_name"], x["tower_id"]))
        return towers

    def _fetch_levels_with_flats(self, request, tower_id: int, debug_on=False):
        headers = self._forward_auth_headers(request)
        url = f"{self.PROJECTS_BASE_URL}/projects/levels-with-flats/{tower_id}/"
        payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
        floors = self._extract_list(payload)

        out = []
        for fl in floors:
            floor_id = fl.get("id") or fl.get("floor_id") or fl.get("pk")
            floor_name = fl.get("name") or fl.get("floor_name") or fl.get("level_name") or (f"Floor {floor_id}" if floor_id else "Floor")
            flats = fl.get("flats") or fl.get("units") or []
            if not isinstance(flats, list):
                flats = []
            out.append({
                "floor_id": floor_id,
                "floor_name": str(floor_name),
                "flats": flats,
            })
        return out

    # ------------- Stage mapping (id -> name) -------------
    def _fetch_stage_name_map(self, request, project_ids, debug_on=False):
        headers = self._forward_auth_headers(request)
        stage_map = {}
        for pid in project_ids:
            url = f"{self.PROJECTS_BASE_URL}/projects/get-stage-details-by-project-id/{int(pid)}/"
            payload = self._safe_json_get(url, headers=headers, debug_on=debug_on)
            for s in self._extract_list(payload):
                sid = s.get("id")
                if sid is None:
                    continue
                try:
                    sid = int(sid)
                except Exception:
                    continue
                stage_map[sid] = str(s.get("name") or f"Stage {sid}")
        return stage_map

    # ------------- StageHistory current stage per flat -------------
    def _fetch_current_stage_by_flat(self, project_ids, flat_ids, debug_on=False):
        """
        Returns dict: {flat_id:int -> stage_id:int}
        """
        if not HAS_STAGE_HISTORY:
            self._dbg(debug_on, "StageHistory missing => cannot per-flat stage filter")
            return {}

        if not flat_ids:
            return {}

        pid_set = set(int(x) for x in project_ids)
        fid_set = set(int(x) for x in flat_ids)

        qs = StageHistory.objects.filter(
            project__in=pid_set,
            is_current=True,
            flat__in=fid_set
        ).only("flat", "stage")

        out = {}
        for sh in qs:
            try:
                fid = int(getattr(sh, "flat"))
                sid = int(getattr(sh, "stage"))
                out[fid] = sid
            except Exception:
                continue
        self._dbg(debug_on, "current_stage_by_flat_size", len(out))
        return out

    # ------------- unit bucket computation -------------
    def _compute_unit_bucket_map(
        self,
        meta,
        role,
        current_stage_by_flat=None,
        debug_on=False
    ):
        """
        Returns:
          unit_bucket_map: {flat_id: "P"/"WIP"/"WD"/"NA"}
        """

        current_stage_by_flat = current_stage_by_flat or {}
        use_stagehistory = (not meta["stage_ids"])  # stage_ids not passed => use StageHistory

        # base filters on ChecklistItem via checklist__*
        filters = {"checklist__project_id__in": meta["project_ids"]}
        if meta["building_ids"]:
            filters["checklist__building_id__in"] = meta["building_ids"]
        if meta["unit_ids"]:
            filters["checklist__flat_id__in"] = meta["unit_ids"]

        # If stage_ids explicitly passed, apply in DB filter
        if meta["stage_ids"]:
            filters["checklist__stage_id__in"] = meta["stage_ids"]
        else:
            # If using stagehistory, we can still narrow by possible stage_ids (small optimization)
            stage_vals = set(current_stage_by_flat.values())
            if stage_vals:
                filters["checklist__stage_id__in"] = list(stage_vals)

        base_items = (
            ChecklistItem.objects
            .filter(**filters)
            .select_related("checklist")
            .only(
                "id", "status",
                "checklist_id",
                "checklist__flat_id",
                "checklist__building_id",
                "checklist__stage_id",
                "checklist__project_id",
            )
        )

        latest_sub_qs = (
            ChecklistItemSubmission.objects
            .filter(checklist_item=OuterRef("pk"))
            .order_by("-attempts", "-created_at", "-id")
        )

        items = base_items.annotate(
            latest_sub_status=Subquery(latest_sub_qs.values("status")[:1]),
            latest_sub_attempt=Subquery(latest_sub_qs.values("attempts")[:1]),
            latest_sub_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
        )

        pm = self.STATUS_PENDING_FOR_MAKER.lower()
        tm = self.STATUS_TEMP_MAKER.lower()
        pi = self.STATUS_PENDING_FOR_INSPECTOR.lower()
        ti = self.STATUS_TEMP_INSPECTOR.lower()
        ps = self.STATUS_PENDING_FOR_SUPERVISOR.lower()
        ns = self.STATUS_NOT_STARTED.lower()
        comp = self.STATUS_COMPLETED.lower()

        unit_stats = defaultdict(lambda: {
            "total": 0,
            "not_started": 0,
            "role_pending": 0,
            "role_done": 0,
        })

        for it in items.iterator(chunk_size=2000):
            flat_id = getattr(it.checklist, "flat_id", None)
            if flat_id is None:
                continue
            try:
                flat_id = int(flat_id)
            except Exception:
                continue

            # ✅ CRITICAL FIX:
            # If stage_id not passed, only count items that belong to the flat's CURRENT StageHistory stage.
            if use_stagehistory:
                cur_stage = current_stage_by_flat.get(flat_id)
                if not cur_stage:
                    # no current stage => treat as no checklist for evaluation
                    continue
                try:
                    item_stage = int(getattr(it.checklist, "stage_id", None) or 0)
                except Exception:
                    item_stage = 0
                if item_stage != int(cur_stage):
                    continue

            st_l = (it.status or "").strip().lower()
            latest_status = (getattr(it, "latest_sub_status", None) or "").strip().lower()
            latest_attempt = int(getattr(it, "latest_sub_attempt", None) or 0)
            latest_checker_id = getattr(it, "latest_sub_checker_id", None)

            u = unit_stats[flat_id]
            u["total"] += 1
            if st_l == ns:
                u["not_started"] += 1

            # ---------- role pending ----------
            if role == "INITIALISER":
                if st_l == ns:
                    u["role_pending"] += 1

            elif role == "MAKER":
                if st_l in (pm, tm):
                    u["role_pending"] += 1

            elif role == "CHECKER":
                if st_l in (pi, ti):
                    u["role_pending"] += 1

            elif role == "SUPERVISOR":
                if st_l == ps:
                    u["role_pending"] += 1

            # ---------- role done ----------
            if role == "INITIALISER":
                if st_l != ns:
                    u["role_done"] += 1

            elif role == "MAKER":
                if st_l in (pi, ti, ps, comp) and latest_attempt > 0:
                    u["role_done"] += 1

            elif role == "SUPERVISOR":
                if st_l in (pi, ti, comp) and latest_attempt > 0:
                    u["role_done"] += 1

            elif role == "CHECKER":
                if st_l == comp and latest_status == comp and latest_checker_id is not None:
                    u["role_done"] += 1

        # bucket map
        unit_bucket = {}
        for fid, u in unit_stats.items():
            total = int(u["total"] or 0)
            if total <= 0:
                unit_bucket[fid] = "NA"
                continue

            # ✅ requirement: all not_started => NA
            if int(u["not_started"] or 0) == total:
                unit_bucket[fid] = "NA"
                continue

            rp = int(u["role_pending"] or 0)
            rd = int(u["role_done"] or 0)

            if rp > 0 and rd == 0:
                unit_bucket[fid] = "P"
            elif rp > 0 and rd > 0:
                unit_bucket[fid] = "WIP"
            elif rp == 0 and rd > 0:
                unit_bucket[fid] = "WD"
            else:
                unit_bucket[fid] = "NA"

        return unit_bucket

    # ---------------- main ----------------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))

        # accept both detail and details
        detail_raw = request.query_params.get("detail")
        if detail_raw is None:
            detail_raw = request.query_params.get("details")
        detail = True if detail_raw is None else self._truthy(detail_raw)

        role = self._norm_role(request.query_params.get("role") or "")
        if not role:
            return Response({"detail": "role is required. Example: ?project_id=118&role=MAKER"}, status=400)

        meta, err = self._scope_meta(request)
        if err:
            return err

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "META:", meta)
        self._dbg(debug_on, "ROLE:", role, "DETAIL:", detail)

        # 1) Build ALL units tree first (from project service) + collect flat_ids
        towers = self._fetch_towers(request, meta["project_ids"], meta["building_ids"], debug_on=debug_on)
        unit_ids_filter = set(int(x) for x in (meta.get("unit_ids") or []) if x is not None)

        # cache floors for later tree build
        towers_floors = []
        all_flat_ids = []

        for t in towers:
            tid = int(t["tower_id"])
            floors = self._fetch_levels_with_flats(request, tid, debug_on=debug_on)
            towers_floors.append((t, floors))

            for fl in floors:
                for u in (fl.get("flats") or []):
                    fid = u.get("id") or u.get("flat_id") or u.get("pk")
                    if fid is None:
                        continue
                    try:
                        fid = int(fid)
                    except Exception:
                        continue
                    if unit_ids_filter and fid not in unit_ids_filter:
                        continue
                    all_flat_ids.append(fid)

        # 2) Stage name map (id -> "stage 1")
        stage_name_map = self._fetch_stage_name_map(request, meta["project_ids"], debug_on=debug_on)

        # 3) current stage per flat (only when stage_id not passed)
        current_stage_by_flat = {}
        if not meta["stage_ids"]:
            current_stage_by_flat = self._fetch_current_stage_by_flat(meta["project_ids"], all_flat_ids, debug_on=debug_on)

        # 4) Compute bucket map (now per-flat current stage safe)
        unit_bucket_map = self._compute_unit_bucket_map(
            meta,
            role,
            current_stage_by_flat=current_stage_by_flat,
            debug_on=debug_on,
        )

        # 5) Build response tree with rollups
        tree = []
        summary = {"P": 0, "WIP": 0, "WD": 0, "NA": 0, "TOTAL": 0}

        for t, floors in towers_floors:
            floors_out = []
            tower_roll = {"P": 0, "WIP": 0, "WD": 0, "NA": 0, "TOTAL": 0}

            for fl in floors:
                floor_units = []

                for u in (fl.get("flats") or []):
                    fid = u.get("id") or u.get("flat_id") or u.get("pk")
                    if fid is None:
                        continue
                    try:
                        fid = int(fid)
                    except Exception:
                        continue

                    if unit_ids_filter and fid not in unit_ids_filter:
                        continue

                    unit_no = u.get("number") or u.get("unit_no") or u.get("unit_number") or str(fid)

                    bucket = unit_bucket_map.get(fid, "NA")

                    # stage info per unit (real name)
                    stage_id = None
                    if meta["stage_ids"]:
                        stage_id = meta["stage_ids"][0] if len(meta["stage_ids"]) == 1 else None
                    else:
                        stage_id = current_stage_by_flat.get(fid)

                    stage_name = stage_name_map.get(stage_id) if stage_id else None

                    tower_roll["TOTAL"] += 1
                    tower_roll[bucket] += 1

                    summary["TOTAL"] += 1
                    summary[bucket] += 1

                    unit_payload = {
                        "unit_id": fid,
                        "unit_no": str(unit_no),
                        "status": bucket,  # P/WIP/WD/NA
                    }
                    if stage_id:
                        unit_payload["stage_id"] = int(stage_id)
                        unit_payload["stage_name"] = stage_name or f"Stage {int(stage_id)}"

                    floor_units.append(unit_payload)

                if floor_units:
                    floors_out.append({
                        "floor_id": fl.get("floor_id"),
                        "floor_name": fl.get("floor_name"),
                        "counts": {
                            "total": len(floor_units),
                            "pending": sum(1 for x in floor_units if x["status"] == "P"),
                            "wip": sum(1 for x in floor_units if x["status"] == "WIP"),
                            "done": sum(1 for x in floor_units if x["status"] == "WD"),
                            "na": sum(1 for x in floor_units if x["status"] == "NA"),
                        },
                        "units": floor_units,
                    })

            if floors_out:
                tree.append({
                    "tower_id": int(t["tower_id"]),
                    "tower": t["tower_name"],
                    "counts": {
                        "total": tower_roll["TOTAL"],
                        "pending": tower_roll["P"],
                        "wip": tower_roll["WIP"],
                        "done": tower_roll["WD"],
                        "na": tower_roll["NA"],
                    },
                    "floors": floors_out,
                })

        payload = {
            "meta": {
                **meta,
                "role": role,
                "detail": bool(detail),
                "legend": {"P": "Pending", "WIP": "Work In Progress", "WD": "Work Done", "NA": "Not Started / Missing"},
                "note": "If stage_id is not passed, units are evaluated ONLY against StageHistory current stage per flat (prevents false Pending/WD).",
            },
            "summary": {
                "total_units": summary["TOTAL"],
                "pending_units": summary["P"],
                "wip_units": summary["WIP"],
                "done_units": summary["WD"],
                "na_units": summary["NA"],
            },
        }

        if detail:
            payload["tree"] = tree

        if debug_on:
            payload["debug"] = {
                "unit_bucket_map_size": len(unit_bucket_map),
                "has_stagehistory": bool(HAS_STAGE_HISTORY),
                "current_stage_by_flat_size": len(current_stage_by_flat) if current_stage_by_flat else 0,
            }

        return Response(payload, status=200)





from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from openpyxl import Workbook
from django.db.models import Case, Count, IntegerField, Q, Sum, When

from .models import ChecklistItem





from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from openpyxl import Workbook

from django.db.models import (
    Case,
    Count,
    IntegerField,
    Q,
    Sum,
    When,
    OuterRef,
    Subquery,
)
from django.db.models.functions import Coalesce, Lower

from .models import ChecklistItem, ChecklistItemSubmission

from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment

from django.db.models import (
    Case,
    Count,
    IntegerField,
    Q,
    Sum,
    When,
    OuterRef,
    Subquery,
)
from django.db.models.functions import Coalesce, Lower
from collections import defaultdict

from django.db.models import (
    Count, Sum, Case, When, IntegerField, Q, CharField,
    Subquery, OuterRef, F
)
from django.db.models.functions import Lower, Coalesce

from django.http import HttpResponse
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from .models import ChecklistItem, ChecklistItemSubmission
from .views_stats import (
    _apply_item_filters,
    _annotate_snag_flags_on_items,
    _is_completed_q_on_items,
    get_room_labels,
    get_category_labels,
)




class TowerUnitStageRoleSummaryChartAPIView(APIView):
    """
    SAME OLD BUCKET LOGIC (no change).
    Adds: details for requested buckets:
      - pending_yet_to_start_detail
      - work_in_progress_detail
      - yet_to_verify_detail
      - complete_detail

    ✅ NEW (optional drill support):
      - include_room_stats=true    -> adds rooms[] (room->category breakdown) per unit in detail buckets
      - include_questions=true     -> adds questions[] under each category in rooms[] (heavy)

    Query params:
      - detail_buckets=work_in_progress (default)
      - detail_buckets=all
      - detail_buckets=complete,yet_to_verify
      - detail_limit=5000 (optional safety cap on items query)
    """

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    ALL_BUCKETS = {"pending_yet_to_start", "work_in_progress", "yet_to_verify", "complete"}

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[TOWER_UNIT_SUMMARY_CHART_API]", *args)

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        """
        Supports:
          ?pending_from=MAKER
          ?pending_from=MAKER,CHECKER
          ?role=INITIALISER
          ?role=MAKER&role=CHECKER
        """
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        """
        Applies on ChecklistItem via checklist__*
        Mandatory:
          - project_id / project_ids
        Optional:
          - stage_id / stage_ids
          - building_id / building_ids (alias tower_id/tower_ids)
          - unit_id / unit_ids (alias flat_id/flat_ids)
        """
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _parse_detail_buckets(self, request):
        """
        detail_buckets:
          - default: work_in_progress
          - all
          - csv list
        """
        raw = (request.query_params.get("detail_buckets") or "work_in_progress").strip().lower()
        tokens = [x.strip() for x in raw.split(",") if x.strip()]

        alias_map = {
            "wip": "work_in_progress",
            "workinprogress": "work_in_progress",
            "pending": "pending_yet_to_start",
            "yettoverify": "yet_to_verify",
        }

        if "all" in tokens or raw in ("1", "true", "yes"):
            return set(self.ALL_BUCKETS), raw

        out = set()
        for t in tokens:
            out.add(alias_map.get(t, t))

        out = {b for b in out if b in self.ALL_BUCKETS}
        return out, raw

    def _flatten_item_for_excel(self, bucket, item_payload):
        loc = item_payload.get("location") or {}
        chk = item_payload.get("checklist") or {}
        sub = item_payload.get("latest_submission") or {}
        return {
            "bucket": bucket,
            "tower_id": loc.get("building_id"),
            "flat_id": loc.get("flat_id"),
            "checklist_id": chk.get("id"),
            "checklist_name": chk.get("name"),
            "item_id": item_payload.get("item_id"),
            "item_title": item_payload.get("item_title"),
            "item_status": item_payload.get("item_status"),
            "effective_status": item_payload.get("effective_status"),
            "zone_id": loc.get("zone_id"),
            "room_id": loc.get("room_id"),
            "subzone_id": loc.get("subzone_id"),
            "level_id": loc.get("level_id"),
            "purpose_id": chk.get("purpose_id"),
            "phase_id": chk.get("phase_id"),
            "stage_id": chk.get("stage_id"),
            "category": chk.get("category"),
            "category_level1": chk.get("category_level1"),
            "category_level2": chk.get("category_level2"),
            "category_level3": chk.get("category_level3"),
            "category_level4": chk.get("category_level4"),
            "category_level5": chk.get("category_level5"),
            "category_level6": chk.get("category_level6"),
            "initializer_id": chk.get("initializer_id"),
            "latest_submission_id": sub.get("id"),
            "latest_status": sub.get("status"),
            "latest_attempts": sub.get("attempts"),
            "latest_maker_id": sub.get("maker_id"),
            "latest_maker_at": sub.get("maker_at"),
            "latest_supervisor_id": sub.get("supervisor_id"),
            "latest_supervised_at": sub.get("supervised_at"),
            "latest_checker_id": sub.get("checker_id"),
            "latest_checked_at": sub.get("checked_at"),
        }

    def _build_excel(
        self,
        *,
        meta,
        counts,
        tower_rows,
        unit_rows,
        item_rows_by_bucket=None,
        filename_prefix="tower_unit_stage_summary"
    ):
        wb = Workbook()

        # Summary
        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in (counts or {}).items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        fills = {
            "total_units": PatternFill("solid", fgColor="EF4444"),
            "initialised_unit_count": PatternFill("solid", fgColor="F97316"),
            "work_in_progress_unit": PatternFill("solid", fgColor="FACC15"),
            "complete": PatternFill("solid", fgColor="22C55E"),
            "pending_yet_to_start": PatternFill("solid", fgColor="FCA5A5"),
            "yet_to_verify": PatternFill("solid", fgColor="60A5FA"),
        }
        bold = Font(bold=True, color="FFFFFF")
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=2):
            key_cell, val_cell = row[0], row[1]
            key = str(key_cell.value or "")
            if key in fills:
                key_cell.fill = fills[key]
                val_cell.fill = fills[key]
                key_cell.font = bold
                val_cell.font = bold
                key_cell.alignment = Alignment(horizontal="left")
                val_cell.alignment = Alignment(horizontal="left")

        # Towers
        ws_t = wb.create_sheet("Towers")
        ws_t.append([
            "tower_id", "tower_label",
            "total_units",
            "pending_yet_to_start",
            "initialised_unit_count",
            "work_in_progress_unit",
            "yet_to_verify",
            "complete",
        ])
        for r in tower_rows:
            c = r["counts"]
            ws_t.append([
                r["tower_id"],
                r["tower_label"],
                c["total_units"],
                c["pending_yet_to_start"],
                c["initialised_unit_count"],
                c["work_in_progress_unit"],
                c["yet_to_verify"],
                c["complete"],
            ])

        # Units
        ws_u = wb.create_sheet("Units")
        ws_u.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws_u.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        # Items per bucket (optional)
        if item_rows_by_bucket:
            headers = [
                "bucket", "tower_id", "flat_id",
                "checklist_id", "checklist_name",
                "item_id", "item_title", "item_status", "effective_status",
                "zone_id", "room_id", "subzone_id", "level_id",
                "purpose_id", "phase_id", "stage_id",
                "category",
                "category_level1", "category_level2", "category_level3",
                "category_level4", "category_level5", "category_level6",
                "initializer_id",
                "latest_submission_id", "latest_status", "latest_attempts",
                "latest_maker_id", "latest_maker_at",
                "latest_supervisor_id", "latest_supervised_at",
                "latest_checker_id", "latest_checked_at",
            ]

            sheet_name_map = {
                "pending_yet_to_start": "Pending_Items",
                "work_in_progress": "WIP_Items",
                "yet_to_verify": "YetToVerify_Items",
                "complete": "Complete_Items",
            }

            for bucket, rows in item_rows_by_bucket.items():
                if not rows:
                    continue
                ws_i = wb.create_sheet(sheet_name_map.get(bucket, f"{bucket}_Items")[:31])
                ws_i.append(headers)
                for rr in rows:
                    ws_i.append([rr.get(h) for h in headers])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"{filename_prefix}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def _generate(self, request, *, debug_on=False):
        chart_mode = (request.query_params.get("chart_mode") or "counts").strip().lower()
        if chart_mode not in ("counts", "percent"):
            chart_mode = "counts"

        filters, meta, err = self._scope_filters(request)
        if err:
            return None, None, err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER
        requested_buckets, requested_raw = self._parse_detail_buckets(request)

        # ✅ NEW flags (drill)
        include_room_stats = self._truthy(request.query_params.get("include_room_stats"))
        include_questions = self._truthy(request.query_params.get("include_questions"))
        if include_questions and not include_room_stats:
            include_room_stats = True  # auto-enable room stats

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)
        self._dbg(debug_on, "CHART_MODE:", chart_mode)
        self._dbg(debug_on, "DETAIL_BUCKETS:", requested_buckets, "RAW:", requested_raw)
        self._dbg(debug_on, "ROOM_STATS:", include_room_stats, "QUESTIONS:", include_questions)

        # Group by UNIT (tower + flat). Stage is only a FILTER.
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        # overall counts
        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        tower_counts = defaultdict(lambda: {
            "total_units": 0,
            "pending_yet_to_start": 0,
            "initialised_unit_count": 0,
            "work_in_progress_unit": 0,
            "yet_to_verify": 0,
            "complete": 0,
        })

        unit_rows_for_excel = []
        debug_preview = []

        bucket_unit_keys = defaultdict(set)  # bucket -> set((tower_id, unit_id))
        bucket_unit_ids = defaultdict(set)   # bucket -> set(unit_id)
        unit_summary_map = {}  # (tower_id, unit_id) -> unit summary row

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            if role_filter and not any(r in labels for r in role_filter):
                continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            bucket_unit_keys[bucket].add((tower_id, unit_id))
            if unit_id is not None:
                bucket_unit_ids[bucket].add(unit_id)

            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            tower_key = tower_id if tower_id is not None else "NA"
            tc = tower_counts[tower_key]
            tc["total_units"] += 1
            if bucket == "pending_yet_to_start":
                tc["pending_yet_to_start"] += 1
            elif bucket == "complete":
                tc["complete"] += 1
            elif bucket == "yet_to_verify":
                tc["yet_to_verify"] += 1
            else:
                tc["work_in_progress_unit"] += 1

            unit_row = {
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            }
            unit_rows_for_excel.append(unit_row)
            unit_summary_map[(tower_id, unit_id)] = unit_row

            if debug_on and len(debug_preview) < 20:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        counts = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        # build tower rows
        tower_rows = []
        for tid in sorted(tower_counts.keys(), key=lambda x: (str(x) == "NA", str(x))):
            c = tower_counts[tid]
            c["initialised_unit_count"] = int(c["total_units"] - c["pending_yet_to_start"])

            tower_rows.append({
                "tower_id": None if tid == "NA" else tid,
                "tower_label": f"Tower#{tid}",
                "counts": c,
                "percents": {
                    "pending_yet_to_start": self._pct(c["pending_yet_to_start"], c["total_units"]),
                    "work_in_progress_unit": self._pct(c["work_in_progress_unit"], c["total_units"]),
                    "yet_to_verify": self._pct(c["yet_to_verify"], c["total_units"]),
                    "complete": self._pct(c["complete"], c["total_units"]),
                },
            })

        labels = [r["tower_label"] for r in tower_rows]

        if chart_mode == "percent":
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["percents"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["percents"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["percents"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["percents"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["percents"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["percents"]["work_in_progress_unit"],
                    "yet_to_verify": r["percents"]["yet_to_verify"],
                    "complete": r["percents"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]
        else:
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["counts"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["counts"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["counts"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["counts"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["counts"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["counts"]["work_in_progress_unit"],
                    "yet_to_verify": r["counts"]["yet_to_verify"],
                    "complete": r["counts"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]

        # ---------------- DETAIL ITEMS (for requested buckets) ----------------
        requested_unit_ids = set()
        for b in requested_buckets:
            requested_unit_ids |= set(bucket_unit_ids.get(b) or set())

        items_by_unit = defaultdict(list)  # (tower_id, flat_id) -> items[]
        item_rows_by_bucket = defaultdict(list)  # bucket -> flat rows for excel

        # ✅ NEW: unit_id -> rooms[] (FlatRoomStats-like)
        rooms_by_unit = {}

        if requested_unit_ids:
            latest_sub_qs = (
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .order_by("-attempts", "-created_at", "-id")
            )

            # items for existing detail payload
            items_qs = (
                ChecklistItem.objects
                .filter(**filters)
                .filter(checklist__flat_id__in=list(requested_unit_ids))
                .select_related("checklist")
                .annotate(
                    latest_submission_id=Subquery(latest_sub_qs.values("id")[:1], output_field=IntegerField()),
                    latest_status=Subquery(latest_sub_qs.values("status")[:1], output_field=CharField()),
                    latest_attempts=Subquery(latest_sub_qs.values("attempts")[:1], output_field=IntegerField()),
                    latest_maker_id=Subquery(latest_sub_qs.values("maker_id")[:1]),
                    latest_supervisor_id=Subquery(latest_sub_qs.values("supervisor_id")[:1]),
                    latest_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
                    latest_maker_at=Subquery(latest_sub_qs.values("maker_at")[:1]),
                    latest_supervised_at=Subquery(latest_sub_qs.values("supervised_at")[:1]),
                    latest_checked_at=Subquery(latest_sub_qs.values("checked_at")[:1]),
                    effective_status_l=Lower(Coalesce(F("latest_status"), F("status"))),
                )
            )

            detail_limit = request.query_params.get("detail_limit")
            if detail_limit and str(detail_limit).isdigit():
                items_qs = items_qs[: int(detail_limit)]

            rows = list(
                items_qs.values(
                    "id",
                    "title",
                    "status",
                    "checklist_id",
                    "checklist__name",
                    "checklist__status",
                    "checklist__project_id",
                    "checklist__building_id",
                    "checklist__zone_id",
                    "checklist__room_id",
                    "checklist__flat_id",
                    "checklist__subzone_id",
                    "checklist__level_id",
                    "checklist__purpose_id",
                    "checklist__phase_id",
                    "checklist__stage_id",
                    "checklist__category",
                    "checklist__category_level1",
                    "checklist__category_level2",
                    "checklist__category_level3",
                    "checklist__category_level4",
                    "checklist__category_level5",
                    "checklist__category_level6",
                    "checklist__user_generated_id",
                    "latest_submission_id",
                    "latest_status",
                    "latest_attempts",
                    "latest_maker_id",
                    "latest_supervisor_id",
                    "latest_checker_id",
                    "latest_maker_at",
                    "latest_supervised_at",
                    "latest_checked_at",
                    "effective_status_l",
                )
            )

            for r in rows:
                tower_id = r.get("checklist__building_id")
                flat_id = r.get("checklist__flat_id")

                item_payload = {
                    "item_id": r["id"],
                    "item_title": r.get("title") or "",
                    "item_status": r.get("status") or "",
                    "effective_status": r.get("effective_status_l"),
                    "project_id": r.get("checklist__project_id"),
                    "location": {
                        "building_id": tower_id,
                        "level_id": r.get("checklist__level_id"),
                        "flat_id": flat_id,
                        "room_id": r.get("checklist__room_id"),
                        "zone_id": r.get("checklist__zone_id"),
                        "subzone_id": r.get("checklist__subzone_id"),
                    },
                    "checklist": {
                        "id": r.get("checklist_id"),
                        "name": r.get("checklist__name"),
                        "status": r.get("checklist__status"),
                        "purpose_id": r.get("checklist__purpose_id"),
                        "phase_id": r.get("checklist__phase_id"),
                        "stage_id": r.get("checklist__stage_id"),
                        "category": r.get("checklist__category"),
                        "category_level1": r.get("checklist__category_level1"),
                        "category_level2": r.get("checklist__category_level2"),
                        "category_level3": r.get("checklist__category_level3"),
                        "category_level4": r.get("checklist__category_level4"),
                        "category_level5": r.get("checklist__category_level5"),
                        "category_level6": r.get("checklist__category_level6"),
                        "initializer_id": r.get("checklist__user_generated_id"),
                    },
                    "latest_submission": {
                        "id": r.get("latest_submission_id"),
                        "status": r.get("latest_status"),
                        "attempts": r.get("latest_attempts"),
                        "maker_id": r.get("latest_maker_id"),
                        "maker_at": r.get("latest_maker_at"),
                        "supervisor_id": r.get("latest_supervisor_id"),
                        "supervised_at": r.get("latest_supervised_at"),
                        "checker_id": r.get("latest_checker_id"),
                        "checked_at": r.get("latest_checked_at"),
                    },
                }

                items_by_unit[(tower_id, flat_id)].append(item_payload)

            # ---------------- NEW: build FlatRoomStats-like rooms_by_unit ----------------
            if include_room_stats:
                params = request.query_params

                room_qs = ChecklistItem.objects.filter(**filters).filter(
                    checklist__flat_id__in=list(requested_unit_ids)
                )

                if not params.get("include_ignored"):
                    room_qs = room_qs.filter(ignore_now=False)

                room_qs = _apply_item_filters(room_qs, params)

                cat = params.get("category")
                if cat not in (None, "", "null", "None"):
                    room_qs = room_qs.filter(checklist__category=cat)

                for lvl in range(1, 7):
                    key = f"category_level{lvl}"
                    val = params.get(key)
                    if val not in (None, "", "null", "None"):
                        room_qs = room_qs.filter(**{f"checklist__{key}": val})

                # ✅ snag-only canonical
                room_qs = _annotate_snag_flags_on_items(room_qs).filter(ever_rejected=True)
                is_completed = _is_completed_q_on_items()

                room_qs = room_qs.annotate(
                    room_id=F("checklist__room_id"),
                    flat_id=F("checklist__flat_id"),
                    project_id=F("checklist__project_id"),
                ).exclude(room_id__isnull=True)

                # (A) room totals
                room_totals = room_qs.values("flat_id", "project_id", "room_id").annotate(
                    total=Count("id"),
                    closed=Sum(
                        Case(
                            When(is_completed, then=1),
                            default=0,
                            output_field=IntegerField(),
                        )
                    ),
                )

                unit_room_map = defaultdict(dict)  # uid -> rid -> payload
                unit_project_map = {}  # uid -> pid

                for r in room_totals:
                    uid = int(r["flat_id"])
                    pid = int(r["project_id"])
                    rid = int(r["room_id"])
                    total = int(r["total"] or 0)
                    closed = int(r["closed"] or 0)

                    unit_project_map[uid] = pid
                    unit_room_map[uid][rid] = {
                        "room_id": rid,
                        "total": total,
                        "closed": closed,
                        "open": max(total - closed, 0),
                        "by_category": {},  # cid -> entry
                    }

                # (B) category counts
                cat_rows = room_qs.values("flat_id", "room_id", "checklist__category").annotate(
                    count=Count("id")
                )
                for r in cat_rows:
                    uid = int(r["flat_id"])
                    rid = int(r["room_id"])
                    cid = r.get("checklist__category")
                    if cid is None:
                        continue
                    cid = int(cid)

                    unit_room_map[uid].setdefault(rid, {
                        "room_id": rid, "total": 0, "closed": 0, "open": 0, "by_category": {}
                    })

                    unit_room_map[uid][rid]["by_category"][cid] = {
                        "category_id": cid,
                        "count": int(r["count"] or 0),
                    }

                # (C) optional questions list
                if include_questions:
                    latest_sub = (
                        ChecklistItemSubmission.objects
                        .filter(checklist_item_id=OuterRef("pk"))
                        .order_by("-attempts", "-created_at", "-id")
                    )

                    items_rows = (
                        room_qs.annotate(
                            latest_submission_id=Subquery(latest_sub.values("id")[:1], output_field=IntegerField()),
                            latest_submission_status=Subquery(latest_sub.values("status")[:1], output_field=CharField()),
                            latest_attempt=Subquery(latest_sub.values("attempts")[:1], output_field=IntegerField()),
                        )
                        .values(
                            "id", "title", "status", "checklist_id",
                            "flat_id", "room_id", "checklist__category",
                            "latest_submission_id", "latest_submission_status", "latest_attempt",
                        )
                        .order_by("flat_id", "room_id", "checklist__category", "id")
                    )

                    qmap = defaultdict(list)
                    for row in items_rows:
                        uid = int(row["flat_id"])
                        rid = int(row["room_id"])
                        cid = row.get("checklist__category")
                        if cid is None:
                            continue
                        cid = int(cid)

                        qmap[(uid, rid, cid)].append({
                            "item_id": int(row["id"]),
                            "item_title": row.get("title") or "",
                            "item_status": row.get("status") or "",
                            "checklist_id": row.get("checklist_id"),
                            "latest_submission_id": row.get("latest_submission_id"),
                            "latest_submission_status": row.get("latest_submission_status") or "",
                            "latest_attempt": int(row.get("latest_attempt") or 0),
                        })

                    for (uid, rid, cid), questions in qmap.items():
                        unit_room_map[uid].setdefault(rid, {
                            "room_id": rid, "total": 0, "closed": 0, "open": 0, "by_category": {}
                        })
                        unit_room_map[uid][rid]["by_category"].setdefault(cid, {
                            "category_id": cid,
                            "count": 0,
                        })
                        unit_room_map[uid][rid]["by_category"][cid]["questions"] = questions

                # labels (multi-project safe)
                room_ids_by_project = defaultdict(set)
                cat_ids_by_project = defaultdict(set)

                for uid, rooms in unit_room_map.items():
                    pid = unit_project_map.get(uid)
                    if not pid:
                        continue
                    for rid, rpayload in rooms.items():
                        room_ids_by_project[pid].add(rid)
                        for cid in (rpayload.get("by_category") or {}).keys():
                            cat_ids_by_project[pid].add(cid)

                room_labels = {}
                cat_labels = {}

                for pid, rids in room_ids_by_project.items():
                    room_labels.update(get_room_labels(pid, list(rids)))

                for pid, cids in cat_ids_by_project.items():
                    cat_labels.update(get_category_labels(pid, list(cids)))

                # finalize rooms_by_unit
                for uid, rooms in unit_room_map.items():
                    rooms_out = []
                    for rid in sorted(rooms.keys()):
                        rpayload = rooms[rid]
                        rpayload["room_label"] = room_labels.get(rid)

                        by_cat_list = []
                        by_cat = rpayload.get("by_category") or {}
                        for cid in sorted(by_cat.keys()):
                            centry = by_cat[cid]
                            centry["category_label"] = cat_labels.get(cid)
                            if not include_questions:
                                centry.pop("questions", None)
                            by_cat_list.append(centry)

                        rpayload["by_category"] = by_cat_list
                        rooms_out.append(rpayload)

                    rooms_by_unit[int(uid)] = rooms_out

        def _build_bucket_detail(bucket_name: str):
            unit_keys = sorted(
                list(bucket_unit_keys.get(bucket_name) or []),
                key=lambda x: ((x[0] or 0), (x[1] or 0))
            )

            units = []
            items_flat = []

            for (tower_id, flat_id) in unit_keys:
                its = items_by_unit.get((tower_id, flat_id), [])
                items_flat.extend(its)

                unit_payload = {
                    "tower_id": tower_id,
                    "unit_id": flat_id,
                    "bucket": bucket_name,
                    "unit_summary": unit_summary_map.get((tower_id, flat_id)) or {},
                    "items_count": len(its),
                    "items": its,
                }

                if include_room_stats and flat_id is not None:
                    unit_payload["rooms"] = rooms_by_unit.get(int(flat_id), [])

                units.append(unit_payload)

            flat_excel_rows = [self._flatten_item_for_excel(bucket_name, it) for it in items_flat]
            item_rows_by_bucket[bucket_name] = flat_excel_rows

            return {
                "unit_ids": sorted(list(bucket_unit_ids.get(bucket_name) or [])),
                "total_units": len(bucket_unit_ids.get(bucket_name) or []),
                "total_items": len(items_flat),
                "units": units,
                "items": items_flat,
            }

        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "chart_mode": chart_mode,
                "detail_buckets": sorted(list(requested_buckets)),
                "include_room_stats": include_room_stats,
                "include_questions": include_questions,
                "status_colors": {
                    "total_units": "#EF4444",
                    "initialised_unit_count": "#F97316",
                    "work_in_progress_unit": "#FACC15",
                    "complete": "#22C55E",
                    "pending_yet_to_start": "#FCA5A5",
                    "yet_to_verify": "#60A5FA",
                },
                "export_excel_hint": "Use /export-excel/ endpoint with same filters.",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "counts": counts,
            "towers": tower_rows,
            "chart": {
                "labels": labels,
                "series": series,
                "data": chart_data,
            },
        }

        if "pending_yet_to_start" in requested_buckets:
            payload["pending_yet_to_start_detail"] = _build_bucket_detail("pending_yet_to_start")
        if "work_in_progress" in requested_buckets:
            payload["work_in_progress_detail"] = _build_bucket_detail("work_in_progress")
        if "yet_to_verify" in requested_buckets:
            payload["yet_to_verify_detail"] = _build_bucket_detail("yet_to_verify")
        if "complete" in requested_buckets:
            payload["complete_detail"] = _build_bucket_detail("complete")

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "detail_buckets": sorted(list(requested_buckets)),
                "detail_units_count": sum(len(bucket_unit_ids.get(b) or []) for b in requested_buckets),
                "note": "Bucket logic unchanged. rooms[] derived using FlatRoomStats snag-only logic when include_room_stats=true.",
            }

        excel_ctx = {
            "meta": payload["meta"],
            "counts": counts,
            "tower_rows": tower_rows,
            "unit_rows": unit_rows_for_excel,
            "item_rows_by_bucket": dict(item_rows_by_bucket),
        }
        return payload, excel_ctx, None

    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        payload, _excel_ctx, err = self._generate(request, debug_on=debug_on)
        if err:
            return err
        return Response(payload, status=200)


class TowerUnitStageRoleSummaryChartExcelAPIView(TowerUnitStageRoleSummaryChartAPIView):
    """
    Excel download endpoint (same filters as JSON).
    Example:
      /by-tower/export-excel/?project_id=118&stage_id=234&building_id=171&detail_buckets=all
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        payload, excel_ctx, err = self._generate(request, debug_on=debug_on)
        if err:
            return err

        return self._build_excel(
            meta=excel_ctx["meta"],
            counts=excel_ctx["counts"],
            tower_rows=excel_ctx["tower_rows"],
            unit_rows=excel_ctx["unit_rows"],
            item_rows_by_bucket=excel_ctx.get("item_rows_by_bucket") or None,
            filename_prefix="tower_unit_stage_summary",
        )




"""

class TowerUnitStageRoleSummaryChartAPIView(APIView):
    SAME OLD BUCKET LOGIC (no change).
    Adds: details for requested buckets:
      - pending_yet_to_start_detail
      - work_in_progress_detail
      - yet_to_verify_detail
      - complete_detail

    Query params:
      - detail_buckets=work_in_progress (default)
      - detail_buckets=all
      - detail_buckets=complete,yet_to_verify
      - detail_limit=5000 (optional safety cap on items query)

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    ALL_BUCKETS = {"pending_yet_to_start", "work_in_progress", "yet_to_verify", "complete"}

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[TOWER_UNIT_SUMMARY_CHART_API]", *args)

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        Supports:
          ?pending_from=MAKER
          ?pending_from=MAKER,CHECKER
          ?role=INITIALISER
          ?role=MAKER&role=CHECKER
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        Applies on ChecklistItem via checklist__*
        Mandatory:
          - project_id / project_ids
        Optional:
          - stage_id / stage_ids
          - building_id / building_ids (alias tower_id/tower_ids)
          - unit_id / unit_ids (alias flat_id/flat_ids)
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _parse_detail_buckets(self, request):
        detail_buckets:
          - default: work_in_progress
          - all
          - csv list
        raw = (request.query_params.get("detail_buckets") or "work_in_progress").strip().lower()
        tokens = [x.strip() for x in raw.split(",") if x.strip()]

        alias_map = {
            "wip": "work_in_progress",
            "workinprogress": "work_in_progress",
            "pending": "pending_yet_to_start",
            "yettoverify": "yet_to_verify",
        }

        if "all" in tokens or raw in ("1", "true", "yes"):
            return set(self.ALL_BUCKETS), raw

        out = set()
        for t in tokens:
            out.add(alias_map.get(t, t))

        out = {b for b in out if b in self.ALL_BUCKETS}
        return out, raw

    def _flatten_item_for_excel(self, bucket, item_payload):
        loc = item_payload.get("location") or {}
        chk = item_payload.get("checklist") or {}
        sub = item_payload.get("latest_submission") or {}
        return {
            "bucket": bucket,
            "tower_id": loc.get("building_id"),
            "flat_id": loc.get("flat_id"),
            "checklist_id": chk.get("id"),
            "checklist_name": chk.get("name"),
            "item_id": item_payload.get("item_id"),
            "item_title": item_payload.get("item_title"),
            "item_status": item_payload.get("item_status"),
            "effective_status": item_payload.get("effective_status"),
            "zone_id": loc.get("zone_id"),
            "room_id": loc.get("room_id"),
            "subzone_id": loc.get("subzone_id"),
            "level_id": loc.get("level_id"),
            "purpose_id": chk.get("purpose_id"),
            "phase_id": chk.get("phase_id"),
            "stage_id": chk.get("stage_id"),
            "category": chk.get("category"),
            "category_level1": chk.get("category_level1"),
            "category_level2": chk.get("category_level2"),
            "category_level3": chk.get("category_level3"),
            "category_level4": chk.get("category_level4"),
            "category_level5": chk.get("category_level5"),
            "category_level6": chk.get("category_level6"),
            "initializer_id": chk.get("initializer_id"),
            "latest_submission_id": sub.get("id"),
            "latest_status": sub.get("status"),
            "latest_attempts": sub.get("attempts"),
            "latest_maker_id": sub.get("maker_id"),
            "latest_maker_at": sub.get("maker_at"),
            "latest_supervisor_id": sub.get("supervisor_id"),
            "latest_supervised_at": sub.get("supervised_at"),
            "latest_checker_id": sub.get("checker_id"),
            "latest_checked_at": sub.get("checked_at"),
        }

    def _build_excel(
        self,
        *,
        meta,
        counts,
        tower_rows,
        unit_rows,
        item_rows_by_bucket=None,
        filename_prefix="tower_unit_stage_summary"
    ):
        wb = Workbook()

        # Summary
        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in (counts or {}).items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        # Style Summary (matches your UI color need)
        # total_units red, initialised orange, wip yellow, complete green, pending light-red
        fills = {
            "total_units": PatternFill("solid", fgColor="EF4444"),            # red
            "initialised_unit_count": PatternFill("solid", fgColor="F97316"), # orange
            "work_in_progress_unit": PatternFill("solid", fgColor="FACC15"),  # yellow
            "complete": PatternFill("solid", fgColor="22C55E"),               # green
            "pending_yet_to_start": PatternFill("solid", fgColor="FCA5A5"),   # light red
            "yet_to_verify": PatternFill("solid", fgColor="60A5FA"),          # blue (optional)
        }
        bold = Font(bold=True, color="FFFFFF")
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=2):
            key_cell = row[0]
            val_cell = row[1]
            key = str(key_cell.value or "")
            if key in fills:
                key_cell.fill = fills[key]
                val_cell.fill = fills[key]
                key_cell.font = bold
                val_cell.font = bold
                key_cell.alignment = Alignment(horizontal="left")
                val_cell.alignment = Alignment(horizontal="left")

        # Towers
        ws_t = wb.create_sheet("Towers")
        ws_t.append([
            "tower_id", "tower_label",
            "total_units",
            "pending_yet_to_start",
            "initialised_unit_count",
            "work_in_progress_unit",
            "yet_to_verify",
            "complete",
        ])
        for r in tower_rows:
            c = r["counts"]
            ws_t.append([
                r["tower_id"],
                r["tower_label"],
                c["total_units"],
                c["pending_yet_to_start"],
                c["initialised_unit_count"],
                c["work_in_progress_unit"],
                c["yet_to_verify"],
                c["complete"],
            ])

        # Units
        ws_u = wb.create_sheet("Units")
        ws_u.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws_u.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        # Items per bucket (optional)
        if item_rows_by_bucket:
            headers = [
                "bucket", "tower_id", "flat_id",
                "checklist_id", "checklist_name",
                "item_id", "item_title", "item_status", "effective_status",
                "zone_id", "room_id", "subzone_id", "level_id",
                "purpose_id", "phase_id", "stage_id",
                "category",
                "category_level1", "category_level2", "category_level3",
                "category_level4", "category_level5", "category_level6",
                "initializer_id",
                "latest_submission_id", "latest_status", "latest_attempts",
                "latest_maker_id", "latest_maker_at",
                "latest_supervisor_id", "latest_supervised_at",
                "latest_checker_id", "latest_checked_at",
            ]

            sheet_name_map = {
                "pending_yet_to_start": "Pending_Items",
                "work_in_progress": "WIP_Items",
                "yet_to_verify": "YetToVerify_Items",
                "complete": "Complete_Items",
            }

            for bucket, rows in item_rows_by_bucket.items():
                if not rows:
                    continue
                ws_i = wb.create_sheet(sheet_name_map.get(bucket, f"{bucket}_Items")[:31])
                ws_i.append(headers)
                for rr in rows:
                    ws_i.append([rr.get(h) for h in headers])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"{filename_prefix}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def _generate(self, request, *, debug_on=False):
        export_meta_only = False  # kept for future

        chart_mode = (request.query_params.get("chart_mode") or "counts").strip().lower()
        if chart_mode not in ("counts", "percent"):
            chart_mode = "counts"

        filters, meta, err = self._scope_filters(request)
        if err:
            return None, None, err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER
        requested_buckets, requested_raw = self._parse_detail_buckets(request)

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)
        self._dbg(debug_on, "CHART_MODE:", chart_mode)
        self._dbg(debug_on, "DETAIL_BUCKETS:", requested_buckets, "RAW:", requested_raw)

        # Group by UNIT (tower + flat). Stage is only a FILTER.
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        # overall counts
        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        # per tower aggregation
        tower_counts = defaultdict(lambda: {
            "total_units": 0,
            "pending_yet_to_start": 0,
            "initialised_unit_count": 0,
            "work_in_progress_unit": 0,
            "yet_to_verify": 0,
            "complete": 0,
        })

        unit_rows_for_excel = []
        debug_preview = []

        # NEW: track units per bucket
        bucket_unit_keys = defaultdict(set)  # bucket -> set((tower_id, unit_id))
        bucket_unit_ids = defaultdict(set)   # bucket -> set(unit_id)

        unit_summary_map = {}  # (tower_id, unit_id) -> unit summary row

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            # pending_from label (same as old)
            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter (keep unit if ANY selected role appears)
            if role_filter and not any(r in labels for r in role_filter):
                continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            # bucket logic (UNCHANGED)
            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            # Track bucket -> units
            bucket_unit_keys[bucket].add((tower_id, unit_id))
            if unit_id is not None:
                bucket_unit_ids[bucket].add(unit_id)

            # overall totals
            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            # per-tower totals
            tower_key = tower_id if tower_id is not None else "NA"
            tc = tower_counts[tower_key]
            tc["total_units"] += 1
            if bucket == "pending_yet_to_start":
                tc["pending_yet_to_start"] += 1
            elif bucket == "complete":
                tc["complete"] += 1
            elif bucket == "yet_to_verify":
                tc["yet_to_verify"] += 1
            else:
                tc["work_in_progress_unit"] += 1

            unit_row = {
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            }
            unit_rows_for_excel.append(unit_row)
            unit_summary_map[(tower_id, unit_id)] = unit_row

            if debug_on and len(debug_preview) < 20:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        counts = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        # build tower rows (sorted)
        tower_rows = []
        for tid in sorted(tower_counts.keys(), key=lambda x: (str(x) == "NA", str(x))):
            c = tower_counts[tid]
            c["initialised_unit_count"] = int(c["total_units"] - c["pending_yet_to_start"])

            tower_rows.append({
                "tower_id": None if tid == "NA" else tid,
                "tower_label": f"Tower#{tid}",
                "counts": c,
                "percents": {
                    "pending_yet_to_start": self._pct(c["pending_yet_to_start"], c["total_units"]),
                    "work_in_progress_unit": self._pct(c["work_in_progress_unit"], c["total_units"]),
                    "yet_to_verify": self._pct(c["yet_to_verify"], c["total_units"]),
                    "complete": self._pct(c["complete"], c["total_units"]),
                },
            })

        # chart formats
        labels = [r["tower_label"] for r in tower_rows]

        if chart_mode == "percent":
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["percents"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["percents"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["percents"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["percents"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["percents"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["percents"]["work_in_progress_unit"],
                    "yet_to_verify": r["percents"]["yet_to_verify"],
                    "complete": r["percents"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]
        else:
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["counts"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["counts"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["counts"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["counts"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["counts"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["counts"]["work_in_progress_unit"],
                    "yet_to_verify": r["counts"]["yet_to_verify"],
                    "complete": r["counts"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]

        # ---------------- DETAIL ITEMS (for requested buckets) ----------------
        requested_unit_ids = set()
        for b in requested_buckets:
            requested_unit_ids |= set(bucket_unit_ids.get(b) or set())

        items_by_unit = defaultdict(list)  # (tower_id, flat_id) -> items[]
        item_rows_by_bucket = defaultdict(list)  # bucket -> flat rows for excel

        if requested_unit_ids:
            latest_sub_qs = (
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .order_by("-created_at", "-id")
            )

            items_qs = (
                ChecklistItem.objects
                .filter(**filters)
                .filter(checklist__flat_id__in=list(requested_unit_ids))
                .select_related("checklist")
                .annotate(
                    latest_submission_id=Subquery(latest_sub_qs.values("id")[:1]),
                    latest_status=Subquery(latest_sub_qs.values("status")[:1]),
                    latest_attempts=Subquery(latest_sub_qs.values("attempts")[:1]),
                    latest_maker_id=Subquery(latest_sub_qs.values("maker_id")[:1]),
                    latest_supervisor_id=Subquery(latest_sub_qs.values("supervisor_id")[:1]),
                    latest_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
                    latest_maker_at=Subquery(latest_sub_qs.values("maker_at")[:1]),
                    latest_supervised_at=Subquery(latest_sub_qs.values("supervised_at")[:1]),
                    latest_checked_at=Subquery(latest_sub_qs.values("checked_at")[:1]),
                    effective_status_l=Lower(Coalesce("latest_status", "status")),
                )
            )

            detail_limit = request.query_params.get("detail_limit")
            if detail_limit and str(detail_limit).isdigit():
                items_qs = items_qs[: int(detail_limit)]

            rows = list(
                items_qs.values(
                    "id",
                    "title",
                    "status",
                    "checklist_id",
                    "checklist__name",
                    "checklist__status",
                    "checklist__project_id",
                    "checklist__building_id",
                    "checklist__zone_id",
                    "checklist__room_id",
                    "checklist__flat_id",
                    "checklist__subzone_id",
                    "checklist__level_id",
                    "checklist__purpose_id",
                    "checklist__phase_id",
                    "checklist__stage_id",
                    "checklist__category",
                    "checklist__category_level1",
                    "checklist__category_level2",
                    "checklist__category_level3",
                    "checklist__category_level4",
                    "checklist__category_level5",
                    "checklist__category_level6",
                    "checklist__user_generated_id",
                    "latest_submission_id",
                    "latest_status",
                    "latest_attempts",
                    "latest_maker_id",
                    "latest_supervisor_id",
                    "latest_checker_id",
                    "latest_maker_at",
                    "latest_supervised_at",
                    "latest_checked_at",
                    "effective_status_l",
                )
            )

            for r in rows:
                tower_id = r.get("checklist__building_id")
                flat_id = r.get("checklist__flat_id")

                item_payload = {
                    "item_id": r["id"],
                    "item_title": r["title"],
                    "item_status": r["status"],
                    "effective_status": r.get("effective_status_l"),
                    "project_id": r.get("checklist__project_id"),
                    "location": {
                        "building_id": tower_id,
                        "level_id": r.get("checklist__level_id"),
                        "flat_id": flat_id,
                        "room_id": r.get("checklist__room_id"),
                        "zone_id": r.get("checklist__zone_id"),
                        "subzone_id": r.get("checklist__subzone_id"),
                    },
                    "checklist": {
                        "id": r.get("checklist_id"),
                        "name": r.get("checklist__name"),
                        "status": r.get("checklist__status"),
                        "purpose_id": r.get("checklist__purpose_id"),
                        "phase_id": r.get("checklist__phase_id"),
                        "stage_id": r.get("checklist__stage_id"),
                        "category": r.get("checklist__category"),
                        "category_level1": r.get("checklist__category_level1"),
                        "category_level2": r.get("checklist__category_level2"),
                        "category_level3": r.get("checklist__category_level3"),
                        "category_level4": r.get("checklist__category_level4"),
                        "category_level5": r.get("checklist__category_level5"),
                        "category_level6": r.get("checklist__category_level6"),
                        "initializer_id": r.get("checklist__user_generated_id"),
                    },
                    "latest_submission": {
                        "id": r.get("latest_submission_id"),
                        "status": r.get("latest_status"),
                        "attempts": r.get("latest_attempts"),
                        "maker_id": r.get("latest_maker_id"),
                        "maker_at": r.get("latest_maker_at"),
                        "supervisor_id": r.get("latest_supervisor_id"),
                        "supervised_at": r.get("latest_supervised_at"),
                        "checker_id": r.get("latest_checker_id"),
                        "checked_at": r.get("latest_checked_at"),
                    },
                }

                items_by_unit[(tower_id, flat_id)].append(item_payload)

        def _build_bucket_detail(bucket_name: str):
            unit_keys = sorted(
                list(bucket_unit_keys.get(bucket_name) or []),
                key=lambda x: (x[0] or 0, x[1] or 0)
            )
            units = []
            items_flat = []

            for (tower_id, flat_id) in unit_keys:
                its = items_by_unit.get((tower_id, flat_id), [])
                items_flat.extend(its)

                units.append({
                    "tower_id": tower_id,
                    "unit_id": flat_id,
                    "bucket": bucket_name,
                    "unit_summary": unit_summary_map.get((tower_id, flat_id)) or {},
                    "items_count": len(its),
                    "items": its,
                })

            # Build excel flat rows for this bucket
            flat_excel_rows = [self._flatten_item_for_excel(bucket_name, it) for it in items_flat]
            item_rows_by_bucket[bucket_name] = flat_excel_rows

            return {
                "unit_ids": sorted(list(bucket_unit_ids.get(bucket_name) or [])),
                "total_units": len(bucket_unit_ids.get(bucket_name) or []),
                "total_items": len(items_flat),
                "units": units,
                "items": items_flat,
            }

        # -------- payload --------
        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "chart_mode": chart_mode,
                "detail_buckets": sorted(list(requested_buckets)),
                # FE color map (tumhare summary boxes ke liye)
                "status_colors": {
                    "total_units": "#EF4444",
                    "initialised_unit_count": "#F97316",
                    "work_in_progress_unit": "#FACC15",
                    "complete": "#22C55E",
                    "pending_yet_to_start": "#FCA5A5",
                    "yet_to_verify": "#60A5FA",
                },
                "export_excel_hint": "Use /export-excel/ endpoint with same filters.",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "counts": counts,
            "towers": tower_rows,
            "chart": {
                "labels": labels,
                "series": series,
                "data": chart_data,
            },
        }

        # include requested detail blocks
        if "pending_yet_to_start" in requested_buckets:
            payload["pending_yet_to_start_detail"] = _build_bucket_detail("pending_yet_to_start")
        if "work_in_progress" in requested_buckets:
            payload["work_in_progress_detail"] = _build_bucket_detail("work_in_progress")
        if "yet_to_verify" in requested_buckets:
            payload["yet_to_verify_detail"] = _build_bucket_detail("yet_to_verify")
        if "complete" in requested_buckets:
            payload["complete_detail"] = _build_bucket_detail("complete")

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "detail_buckets": sorted(list(requested_buckets)),
                "detail_units_count": sum(len(bucket_unit_ids.get(b) or []) for b in requested_buckets),
                "note": "Bucket logic unchanged. Detail blocks are derived from bucket sets.",
            }

        excel_ctx = {
            "meta": payload["meta"],
            "counts": counts,
            "tower_rows": tower_rows,
            "unit_rows": unit_rows_for_excel,
            "item_rows_by_bucket": dict(item_rows_by_bucket),
        }
        return payload, excel_ctx, None

    # ---------- MAIN ----------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        payload, _excel_ctx, err = self._generate(request, debug_on=debug_on)
        if err:
            return err
        return Response(payload, status=200)


class TowerUnitStageRoleSummaryChartExcelAPIView(TowerUnitStageRoleSummaryChartAPIView):
    NEW endpoint for excel download (same filters as JSON).
    Example:
      /by-tower/export-excel/?project_id=118&stage_id=234&building_id=171&detail_buckets=all

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        payload, excel_ctx, err = self._generate(request, debug_on=debug_on)
        if err:
            return err

        # Excel will include:
        # Summary + Towers + Units + Items sheets (only for requested detail_buckets)
        return self._build_excel(
            meta=excel_ctx["meta"],
            counts=excel_ctx["counts"],
            tower_rows=excel_ctx["tower_rows"],
            unit_rows=excel_ctx["unit_rows"],
            item_rows_by_bucket=excel_ctx.get("item_rows_by_bucket") or None,
            filename_prefix="tower_unit_stage_summary",
        )


"""


"""

class TowerUnitStageRoleSummaryChartAPIView(APIView):
    SAME OLD LOGIC (no bucket logic change).

    Adds: work_in_progress_detail (deep item data like watcher-deep)
    - Only for flats/units whose bucket == work_in_progress (as per existing logic)

    Existing response keys remain:
      meta, counts, towers, chart (+ debug, export)

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[TOWER_UNIT_SUMMARY_CHART_API]", *args)

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        Supports:
          ?pending_from=MAKER
          ?pending_from=MAKER,CHECKER
          ?role=INITIALISER
          ?role=MAKER&role=CHECKER
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        Applies on ChecklistItem via checklist__*
        Mandatory:
          - project_id / project_ids
        Optional:
          - stage_id / stage_ids
          - building_id / building_ids (alias tower_id/tower_ids)
          - unit_id / unit_ids (alias flat_id/flat_ids)
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _excel(self, *, meta, counts, tower_rows, unit_rows, wip_item_rows=None):
        wb = Workbook()

        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in (counts or {}).items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        ws_t = wb.create_sheet("Towers")
        ws_t.append([
            "tower_id", "tower_label",
            "total_units",
            "pending_yet_to_start",
            "initialised_unit_count",
            "work_in_progress_unit",
            "yet_to_verify",
            "complete",
        ])
        for r in tower_rows:
            c = r["counts"]
            ws_t.append([
                r["tower_id"],
                r["tower_label"],
                c["total_units"],
                c["pending_yet_to_start"],
                c["initialised_unit_count"],
                c["work_in_progress_unit"],
                c["yet_to_verify"],
                c["complete"],
            ])

        ws_u = wb.create_sheet("Units")
        ws_u.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws_u.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        # Optional deep sheet only for WIP units
        if wip_item_rows:
            ws_w = wb.create_sheet("WIP_Items")
            ws_w.append([
                "tower_id", "flat_id", "checklist_id", "checklist_name",
                "item_id", "item_title", "item_status",
                "zone_id", "room_id", "subzone_id", "level_id",
                "purpose_id", "phase_id", "stage_id",
                "category", "category_level1", "category_level2", "category_level3",
                "category_level4", "category_level5", "category_level6",
                "initializer_id",
                "latest_submission_id", "latest_status", "latest_attempts",
                "latest_maker_id", "latest_maker_at",
                "latest_supervisor_id", "latest_supervised_at",
                "latest_checker_id", "latest_checked_at",
            ])
            for r in wip_item_rows:
                loc = r.get("location") or {}
                chk = r.get("checklist") or {}
                sub = r.get("latest_submission") or {}
                ws_w.append([
                    loc.get("building_id"),
                    loc.get("flat_id"),
                    chk.get("id"),
                    chk.get("name"),
                    r.get("item_id"),
                    r.get("item_title"),
                    r.get("item_status"),
                    loc.get("zone_id"),
                    loc.get("room_id"),
                    loc.get("subzone_id"),
                    loc.get("level_id"),
                    chk.get("purpose_id"),
                    chk.get("phase_id"),
                    chk.get("stage_id"),
                    chk.get("category"),
                    chk.get("category_level1"),
                    chk.get("category_level2"),
                    chk.get("category_level3"),
                    chk.get("category_level4"),
                    chk.get("category_level5"),
                    chk.get("category_level6"),
                    chk.get("initializer_id"),
                    sub.get("id"),
                    sub.get("status"),
                    sub.get("attempts"),
                    sub.get("maker_id"),
                    sub.get("maker_at"),
                    sub.get("supervisor_id"),
                    sub.get("supervised_at"),
                    sub.get("checker_id"),
                    sub.get("checked_at"),
                ])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"tower_unit_stage_summary_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------- MAIN ----------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))

        chart_mode = (request.query_params.get("chart_mode") or "counts").strip().lower()
        if chart_mode not in ("counts", "percent"):
            chart_mode = "counts"

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)
        self._dbg(debug_on, "CHART_MODE:", chart_mode)

        # Group by UNIT (tower + flat). Stage is only a FILTER.
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        # overall counts
        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        # per tower aggregation
        tower_counts = defaultdict(lambda: {
            "total_units": 0,
            "pending_yet_to_start": 0,
            "initialised_unit_count": 0,  # filled later
            "work_in_progress_unit": 0,
            "yet_to_verify": 0,
            "complete": 0,
        })

        unit_rows_for_excel = []
        debug_preview = []

        # NEW: track WIP units (based on SAME old bucket logic)
        wip_unit_keys = set()  # (tower_id, unit_id)
        wip_unit_ids = set()   # flat_ids only
        unit_summary_map = {}  # (tower_id, unit_id) -> unit summary row

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            # pending_from label (same as old)
            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter (keep unit if ANY selected role appears)
            if role_filter and not any(r in labels for r in role_filter):
                continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            # bucket logic (UNCHANGED)
            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            # overall totals
            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            # per-tower totals
            tower_key = tower_id if tower_id is not None else "NA"
            tc = tower_counts[tower_key]
            tc["total_units"] += 1
            if bucket == "pending_yet_to_start":
                tc["pending_yet_to_start"] += 1
            elif bucket == "complete":
                tc["complete"] += 1
            elif bucket == "yet_to_verify":
                tc["yet_to_verify"] += 1
            else:
                tc["work_in_progress_unit"] += 1

            unit_row = {
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            }
            unit_rows_for_excel.append(unit_row)
            unit_summary_map[(tower_id, unit_id)] = unit_row

            if bucket == "work_in_progress" and unit_id is not None:
                wip_unit_keys.add((tower_id, unit_id))
                wip_unit_ids.add(unit_id)

            if debug_on and len(debug_preview) < 20:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        counts = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        # build tower rows (sorted)
        tower_rows = []
        for tid in sorted(tower_counts.keys(), key=lambda x: (str(x) == "NA", str(x))):
            c = tower_counts[tid]
            c["initialised_unit_count"] = int(c["total_units"] - c["pending_yet_to_start"])

            tower_rows.append({
                "tower_id": None if tid == "NA" else tid,
                "tower_label": f"Tower#{tid}",
                "counts": c,
                "percents": {
                    "pending_yet_to_start": self._pct(c["pending_yet_to_start"], c["total_units"]),
                    "work_in_progress_unit": self._pct(c["work_in_progress_unit"], c["total_units"]),
                    "yet_to_verify": self._pct(c["yet_to_verify"], c["total_units"]),
                    "complete": self._pct(c["complete"], c["total_units"]),
                },
            })

        # chart: give BOTH formats (series-arrays + recharts-friendly data objects)
        labels = [r["tower_label"] for r in tower_rows]

        if chart_mode == "percent":
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["percents"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["percents"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["percents"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["percents"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["percents"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["percents"]["work_in_progress_unit"],
                    "yet_to_verify": r["percents"]["yet_to_verify"],
                    "complete": r["percents"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]
        else:
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["counts"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["counts"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["counts"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["counts"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["counts"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["counts"]["work_in_progress_unit"],
                    "yet_to_verify": r["counts"]["yet_to_verify"],
                    "complete": r["counts"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]

        # ---------------- NEW: deep data for only WIP units ----------------
        wip_item_payloads = []
        wip_units_grouped = []

        if wip_unit_ids:
            # latest submission subquery (like watcher-deep)
            latest_sub_qs = (
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .order_by("-created_at", "-id")
            )

            items_qs = (
                ChecklistItem.objects
                .filter(**filters)
                .filter(checklist__flat_id__in=list(wip_unit_ids))
                .select_related("checklist")
                .annotate(
                    latest_submission_id=Subquery(latest_sub_qs.values("id")[:1]),
                    latest_status=Subquery(latest_sub_qs.values("status")[:1]),
                    latest_attempts=Subquery(latest_sub_qs.values("attempts")[:1]),
                    latest_maker_id=Subquery(latest_sub_qs.values("maker_id")[:1]),
                    latest_supervisor_id=Subquery(latest_sub_qs.values("supervisor_id")[:1]),
                    latest_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
                    latest_maker_at=Subquery(latest_sub_qs.values("maker_at")[:1]),
                    latest_supervised_at=Subquery(latest_sub_qs.values("supervised_at")[:1]),
                    latest_checked_at=Subquery(latest_sub_qs.values("checked_at")[:1]),
                    effective_status_l=Lower(Coalesce("latest_status", "status")),
                )
            )

            # optional cap to protect (if you ever need)
            wip_limit = request.query_params.get("wip_limit")
            if wip_limit and str(wip_limit).isdigit():
                items_qs = items_qs[: int(wip_limit)]

            rows = list(
                items_qs.values(
                    "id",
                    "title",
                    "status",
                    "checklist_id",
                    "checklist__name",
                    "checklist__status",
                    "checklist__project_id",
                    "checklist__building_id",
                    "checklist__zone_id",
                    "checklist__room_id",
                    "checklist__flat_id",
                    "checklist__subzone_id",
                    "checklist__level_id",
                    "checklist__purpose_id",
                    "checklist__phase_id",
                    "checklist__stage_id",
                    "checklist__category",
                    "checklist__category_level1",
                    "checklist__category_level2",
                    "checklist__category_level3",
                    "checklist__category_level4",
                    "checklist__category_level5",
                    "checklist__category_level6",
                    "checklist__user_generated_id",
                    "latest_submission_id",
                    "latest_status",
                    "latest_attempts",
                    "latest_maker_id",
                    "latest_supervisor_id",
                    "latest_checker_id",
                    "latest_maker_at",
                    "latest_supervised_at",
                    "latest_checked_at",
                    "effective_status_l",
                )
            )

            # group items by unit
            items_by_unit = defaultdict(list)

            for r in rows:
                tower_id = r.get("checklist__building_id")
                flat_id = r.get("checklist__flat_id")

                item_payload = {
                    "item_id": r["id"],
                    "item_title": r["title"],
                    "item_status": r["status"],  # ChecklistItem.status (same source as bucket logic)
                    "effective_status": r.get("effective_status_l"),
                    "project_id": r.get("checklist__project_id"),
                    "location": {
                        "building_id": tower_id,
                        "level_id": r.get("checklist__level_id"),
                        "flat_id": flat_id,
                        "room_id": r.get("checklist__room_id"),
                        "zone_id": r.get("checklist__zone_id"),
                        "subzone_id": r.get("checklist__subzone_id"),
                    },
                    "checklist": {
                        "id": r.get("checklist_id"),
                        "name": r.get("checklist__name"),
                        "status": r.get("checklist__status"),
                        "purpose_id": r.get("checklist__purpose_id"),
                        "phase_id": r.get("checklist__phase_id"),
                        "stage_id": r.get("checklist__stage_id"),
                        "category": r.get("checklist__category"),
                        "category_level1": r.get("checklist__category_level1"),
                        "category_level2": r.get("checklist__category_level2"),
                        "category_level3": r.get("checklist__category_level3"),
                        "category_level4": r.get("checklist__category_level4"),
                        "category_level5": r.get("checklist__category_level5"),
                        "category_level6": r.get("checklist__category_level6"),
                        "initializer_id": r.get("checklist__user_generated_id"),
                    },
                    "latest_submission": {
                        "id": r.get("latest_submission_id"),
                        "status": r.get("latest_status"),
                        "attempts": r.get("latest_attempts"),
                        "maker_id": r.get("latest_maker_id"),
                        "maker_at": r.get("latest_maker_at"),
                        "supervisor_id": r.get("latest_supervisor_id"),
                        "supervised_at": r.get("latest_supervised_at"),
                        "checker_id": r.get("latest_checker_id"),
                        "checked_at": r.get("latest_checked_at"),
                    },
                }

                wip_item_payloads.append(item_payload)
                items_by_unit[(tower_id, flat_id)].append(item_payload)

            # build unit-wise structure (includes old unit summary)
            for (tower_id, flat_id), items in items_by_unit.items():
                unit_summary = unit_summary_map.get((tower_id, flat_id)) or {}
                wip_units_grouped.append({
                    "tower_id": tower_id,
                    "unit_id": flat_id,
                    "bucket": "work_in_progress",
                    "unit_summary": unit_summary,  # old counts per unit (same as before)
                    "items_count": len(items),
                    "items": items,
                })

            wip_units_grouped.sort(key=lambda x: (x["tower_id"] or 0, x["unit_id"] or 0))

        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "chart_mode": chart_mode,
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "counts": counts,
            "towers": tower_rows,
            "chart": {
                "labels": labels,
                "series": series,
                "data": chart_data,
            },
            # NEW BLOCK (only WIP deep data)
            "work_in_progress_detail": {
                "wip_unit_ids": sorted(list(wip_unit_ids)),
                "total_wip_units": len(wip_unit_ids),
                "total_wip_items": len(wip_item_payloads),
                "units": wip_units_grouped,     # grouped by flat
                "items": wip_item_payloads,     # flat list for easy pareto
            },
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "wip_units_detected": len(wip_unit_ids),
                "wip_items_returned": len(wip_item_payloads),
                "note": "Bucket logic unchanged. WIP detail is derived from bucket == work_in_progress.",
            }

        if export:
            return self._excel(
                meta=payload["meta"],
                counts=counts,
                tower_rows=tower_rows,
                unit_rows=unit_rows_for_excel,
                wip_item_rows=wip_item_payloads,
            )

        return Response(payload, status=200)

"""


"""

class TowerUnitStageRoleSummaryChartAPIView(APIView):
    Same BUCKET logic as UnitStageRoleSummaryAPIView, but aggregates per tower (building_id)
    and returns chart-friendly data for UI.

    Buckets (mutually exclusive):
      - pending_yet_to_start: unit where ALL items are not_started
      - complete:            unit where ALL items are completed
      - yet_to_verify:       checker pending exists AND no maker/supervisor pending AND no not_started
      - work_in_progress:    everything else (started but not complete or only-checker-left)

    Filters supported (same as UnitStageRoleSummaryAPIView):
      - project_id / project_ids (mandatory, supports multi)
      - stage_id / stage_ids (optional)
      - building_id / building_ids (alias: tower_id / tower_ids) (optional)
      - unit_id / unit_ids (alias: flat_id / flat_ids) (optional)
      - pending_from / role / roles: MAKER,CHECKER,INITIALISER (optional)

    Extra:
      - chart_mode=counts|percent (default counts)
      - export=true  -> Excel (Summary + Towers + Units)
      - debug=true   -> print logs + include debug preview

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[TOWER_UNIT_SUMMARY_CHART_API]", *args)

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        Supports:
          ?pending_from=MAKER
          ?pending_from=MAKER,CHECKER
          ?role=INITIALISER
          ?role=MAKER&role=CHECKER
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        Applies on ChecklistItem via checklist__*
        Mandatory:
          - project_id / project_ids
        Optional:
          - stage_id / stage_ids
          - building_id / building_ids (alias tower_id/tower_ids)
          - unit_id / unit_ids (alias flat_id/flat_ids)
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _excel(self, *, meta, counts, tower_rows, unit_rows):
        wb = Workbook()

        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in (counts or {}).items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        ws_t = wb.create_sheet("Towers")
        ws_t.append([
            "tower_id", "tower_label",
            "total_units",
            "pending_yet_to_start",
            "initialised_unit_count",
            "work_in_progress_unit",
            "yet_to_verify",
            "complete",
        ])
        for r in tower_rows:
            c = r["counts"]
            ws_t.append([
                r["tower_id"],
                r["tower_label"],
                c["total_units"],
                c["pending_yet_to_start"],
                c["initialised_unit_count"],
                c["work_in_progress_unit"],
                c["yet_to_verify"],
                c["complete"],
            ])

        ws_u = wb.create_sheet("Units")
        ws_u.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws_u.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"tower_unit_stage_summary_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------- MAIN ----------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))

        chart_mode = (request.query_params.get("chart_mode") or "counts").strip().lower()
        if chart_mode not in ("counts", "percent"):
            chart_mode = "counts"

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)
        self._dbg(debug_on, "CHART_MODE:", chart_mode)

        # Group by UNIT (tower + flat). Stage is only a FILTER.
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        # overall counts (same keys as UnitStageRoleSummaryAPIView)
        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        # per tower aggregation
        tower_counts = defaultdict(lambda: {
            "total_units": 0,
            "pending_yet_to_start": 0,
            "initialised_unit_count": 0,  # filled later
            "work_in_progress_unit": 0,
            "yet_to_verify": 0,
            "complete": 0,
        })

        unit_rows_for_excel = []
        debug_preview = []

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            # pending_from label (same as UnitStageRoleSummaryAPIView)
            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter (keep unit if ANY selected role appears)
            if role_filter and not any(r in labels for r in role_filter):
                continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            # bucket logic (mutually exclusive)
            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            # overall totals
            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            # per-tower totals
            tower_key = tower_id if tower_id is not None else "NA"
            tc = tower_counts[tower_key]
            tc["total_units"] += 1
            if bucket == "pending_yet_to_start":
                tc["pending_yet_to_start"] += 1
            elif bucket == "complete":
                tc["complete"] += 1
            elif bucket == "yet_to_verify":
                tc["yet_to_verify"] += 1
            else:
                tc["work_in_progress_unit"] += 1

            unit_rows_for_excel.append({
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            })

            if debug_on and len(debug_preview) < 20:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        counts = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        # build tower rows (sorted)
        tower_rows = []
        for tid in sorted(tower_counts.keys(), key=lambda x: (str(x) == "NA", str(x))):
            c = tower_counts[tid]
            c["initialised_unit_count"] = int(c["total_units"] - c["pending_yet_to_start"])

            tower_rows.append({
                "tower_id": None if tid == "NA" else tid,
                "tower_label": f"Tower#{tid}",
                "counts": c,
                "percents": {
                    "pending_yet_to_start": self._pct(c["pending_yet_to_start"], c["total_units"]),
                    "work_in_progress_unit": self._pct(c["work_in_progress_unit"], c["total_units"]),
                    "yet_to_verify": self._pct(c["yet_to_verify"], c["total_units"]),
                    "complete": self._pct(c["complete"], c["total_units"]),
                },
            })

        # chart: give BOTH formats (series-arrays + recharts-friendly data objects)
        labels = [r["tower_label"] for r in tower_rows]

        if chart_mode == "percent":
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["percents"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["percents"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["percents"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["percents"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["percents"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["percents"]["work_in_progress_unit"],
                    "yet_to_verify": r["percents"]["yet_to_verify"],
                    "complete": r["percents"]["complete"],
                    "total_units": r["counts"]["total_units"],  # keep for tooltip if needed
                }
                for r in tower_rows
            ]
        else:
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["counts"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["counts"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["counts"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["counts"]["complete"] for r in tower_rows]},
            ]
            chart_data = [
                {
                    "tower_id": r["tower_id"],
                    "tower_label": r["tower_label"],
                    "pending_yet_to_start": r["counts"]["pending_yet_to_start"],
                    "work_in_progress_unit": r["counts"]["work_in_progress_unit"],
                    "yet_to_verify": r["counts"]["yet_to_verify"],
                    "complete": r["counts"]["complete"],
                    "total_units": r["counts"]["total_units"],
                }
                for r in tower_rows
            ]

        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "chart_mode": chart_mode,
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "counts": counts,     # overall counts (same keys as UnitStageRoleSummaryAPIView)
            "towers": tower_rows, # per tower breakdown
            "chart": {
                "labels": labels,
                "series": series,
                "data": chart_data,  # best for recharts: <Bar dataKey="complete" ... />
            },
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "note": "If any count looks wrong, share one preview_units row.",
            }

        if export:
            return self._excel(meta=payload["meta"], counts=counts, tower_rows=tower_rows, unit_rows=unit_rows_for_excel)

        return Response(payload, status=200)

"""



"""

from collections import defaultdict
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from openpyxl import Workbook
from django.db.models import Case, Count, IntegerField, Q, Sum, When

from .models import ChecklistItem


class TowerUnitStageRoleSummaryChartAPIView(APIView):
    Same logic as UnitStageRoleSummaryAPIView, but GROUP BY tower (building_id)
    and returns chart-friendly series.

    Output:
      - totals (overall)
      - towers[] (per tower breakdown)
      - chart: {labels, series}  (stacked bar compatible)

    Filters supported (same as UnitStageRoleSummaryAPIView):
      project_id (mandatory, supports multi)
      stage_id/stage_ids (optional)
      building_id/building_ids (alias tower_id/tower_ids)
      unit_id/unit_ids (alias flat_id/flat_ids)
      pending_from / role / roles: MAKER,CHECKER,INITIALISER

    Extra:
      chart_mode=counts|percent   (default counts)
      export=true -> Excel (Summary + Towers + Units)
      debug=true  -> debug preview

    permission_classes = [permissions.IsAuthenticated]

    # --- keep exactly as DB values ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    # ---------- small utils ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _dbg(self, debug_on, *args):
        if debug_on:
            print("[TOWER_UNIT_CHART_API]", *args)

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out = []
        seen = set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s:
                continue
            if s.lower() in ("null", "none", "undefined"):
                continue
            if s.lower() == "all":
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _get_roles(self, request):
        Supports:
          ?pending_from=MAKER
          ?pending_from=MAKER,CHECKER
          ?role=INITIALISER
          ?role=MAKER&role=CHECKER
        tokens = self._get_ids(request, "pending_from", "role", "roles")
        if not tokens:
            return None
        out = {str(x).strip().upper() for x in tokens if str(x).strip()}
        allowed = {"MAKER", "CHECKER", "INITIALISER"}
        out = {x for x in out if x in allowed}
        return out or None

    def _scope_filters(self, request):
        Applies on ChecklistItem via checklist__*
        Mandatory:
          project_id / project_ids
        Optional:
          stage_id / stage_ids
          building_id / building_ids (alias tower_id / tower_ids)
          unit_id / unit_ids (alias flat_id / flat_ids)
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
        }
        return filters, meta, None

    def _excel(self, *, meta, totals, tower_rows, unit_rows):
        wb = Workbook()

        ws = wb.active
        ws.title = "Summary"
        ws.append(["Key", "Value"])
        for k, v in (totals or {}).items():
            ws.append([k, int(v or 0)])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        ws_t = wb.create_sheet("Towers")
        ws_t.append([
            "tower_id", "tower_label",
            "total_units",
            "pending_yet_to_start",
            "initialised_unit_count",
            "work_in_progress_unit",
            "yet_to_verify",
            "complete",
        ])
        for r in tower_rows:
            c = r["counts"]
            ws_t.append([
                r["tower_id"],
                r["tower_label"],
                c["total_units"],
                c["pending_yet_to_start"],
                c["initialised_unit_count"],
                c["work_in_progress_unit"],
                c["yet_to_verify"],
                c["complete"],
            ])

        ws_u = wb.create_sheet("Units")
        ws_u.append([
            "tower_id", "unit_id",
            "total_items", "not_started", "completed",
            "maker_side_pending", "checker_pending",
            "pending_from", "bucket"
        ])
        for r in unit_rows:
            ws_u.append([
                r["tower_id"], r["unit_id"],
                r["total_items"], r["not_started"], r["completed"],
                r["maker_side_pending"], r["checker_pending"],
                r["pending_from"], r["bucket"],
            ])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"tower_unit_stage_summary_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------- MAIN ----------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))
        chart_mode = (request.query_params.get("chart_mode") or "counts").strip().lower()
        if chart_mode not in ("counts", "percent"):
            chart_mode = "counts"

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        role_filter = self._get_roles(request)  # MAKER/CHECKER/INITIALISER
        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "ROLE_FILTER:", role_filter)

        # Group by UNIT (tower + flat). Then we aggregate to tower in Python.
        group_fields = ["checklist__building_id", "checklist__flat_id"]

        qs = (
            ChecklistItem.objects
            .filter(**filters)
            .values(*group_fields)
            .annotate(
                total_items=Count("id"),
                not_started=Sum(Case(
                    When(status__iexact=self.STATUS_NOT_STARTED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                completed=Sum(Case(
                    When(status__iexact=self.STATUS_COMPLETED, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
                maker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_MAKER) |
                        Q(status__iexact=self.STATUS_TEMP_MAKER),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                checker_pending=Sum(Case(
                    When(
                        Q(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR) |
                        Q(status__iexact=self.STATUS_TEMP_INSPECTOR),
                        then=1
                    ),
                    default=0,
                    output_field=IntegerField(),
                )),
                supervisor_pending=Sum(Case(
                    When(status__iexact=self.STATUS_PENDING_FOR_SUPERVISOR, then=1),
                    default=0,
                    output_field=IntegerField(),
                )),
            )
        )

        # overall totals (same as UnitStageRoleSummaryAPIView)
        total_units = 0
        pending_yet_to_start = 0
        complete = 0
        yet_to_verify = 0
        work_in_progress = 0

        # tower aggregation
        tower_counts = defaultdict(lambda: {
            "total_units": 0,
            "pending_yet_to_start": 0,
            "initialised_unit_count": 0,  # filled at end
            "work_in_progress_unit": 0,
            "yet_to_verify": 0,
            "complete": 0,
        })

        unit_rows_for_excel = []
        debug_preview = []

        for row in qs.iterator(chunk_size=2000):
            tower_id = row.get("checklist__building_id")
            unit_id = row.get("checklist__flat_id")

            total = int(row.get("total_items") or 0)
            ns = int(row.get("not_started") or 0)
            comp = int(row.get("completed") or 0)

            maker_pending = int(row.get("maker_pending") or 0)
            sup_pending = int(row.get("supervisor_pending") or 0)
            maker_side_pending = maker_pending + sup_pending

            checker_pending = int(row.get("checker_pending") or 0)

            if total <= 0:
                continue

            # Unit pending_from label (same)
            labels = []
            if ns > 0:
                labels.append("INITIALISER")
            if maker_side_pending > 0:
                labels.append("MAKER")
            if checker_pending > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # role filter (keep unit if ANY selected role appears)
            if role_filter:
                if not any(r in labels for r in role_filter):
                    continue

            all_not_started = (ns == total)
            all_completed = (comp == total)

            # Bucket logic (mutually exclusive) (same)
            if all_not_started:
                bucket = "pending_yet_to_start"
            elif all_completed:
                bucket = "complete"
            else:
                if checker_pending > 0 and maker_side_pending == 0 and ns == 0:
                    bucket = "yet_to_verify"
                else:
                    bucket = "work_in_progress"

            # overall totals
            total_units += 1
            if bucket == "pending_yet_to_start":
                pending_yet_to_start += 1
            elif bucket == "complete":
                complete += 1
            elif bucket == "yet_to_verify":
                yet_to_verify += 1
            else:
                work_in_progress += 1

            # per tower totals
            key = tower_id if tower_id is not None else "NA"
            tower_counts[key]["total_units"] += 1
            if bucket == "pending_yet_to_start":
                tower_counts[key]["pending_yet_to_start"] += 1
            elif bucket == "complete":
                tower_counts[key]["complete"] += 1
            elif bucket == "yet_to_verify":
                tower_counts[key]["yet_to_verify"] += 1
            else:
                tower_counts[key]["work_in_progress_unit"] += 1

            unit_rows_for_excel.append({
                "tower_id": tower_id,
                "unit_id": unit_id,
                "total_items": total,
                "not_started": ns,
                "completed": comp,
                "maker_side_pending": maker_side_pending,
                "checker_pending": checker_pending,
                "pending_from": pending_from,
                "bucket": bucket,
            })

            if debug_on and len(debug_preview) < 20:
                debug_preview.append({
                    "tower_id": tower_id,
                    "unit_id": unit_id,
                    "total_items": total,
                    "not_started": ns,
                    "completed": comp,
                    "maker_side_pending": maker_side_pending,
                    "checker_pending": checker_pending,
                    "labels": labels,
                    "bucket": bucket,
                })

        initialised_unit_count = total_units - pending_yet_to_start

        totals = {
            "total_units": total_units,
            "pending_yet_to_start": pending_yet_to_start,
            "initialised_unit_count": initialised_unit_count,
            "work_in_progress_unit": work_in_progress,
            "yet_to_verify": yet_to_verify,
            "complete": complete,
        }

        # build tower rows (sorted)
        tower_rows = []
        for tid in sorted(tower_counts.keys(), key=lambda x: (str(x) == "NA", str(x))):
            c = tower_counts[tid]
            c["initialised_unit_count"] = int(c["total_units"] - c["pending_yet_to_start"])
            tower_rows.append({
                "tower_id": None if tid == "NA" else tid,
                "tower_label": f"Tower#{tid}",
                "counts": c,
                "percents": {
                    "pending_yet_to_start": self._pct(c["pending_yet_to_start"], c["total_units"]),
                    "work_in_progress_unit": self._pct(c["work_in_progress_unit"], c["total_units"]),
                    "yet_to_verify": self._pct(c["yet_to_verify"], c["total_units"]),
                    "complete": self._pct(c["complete"], c["total_units"]),
                }
            })

        # chart payload (stacked bar friendly)
        labels = [r["tower_label"] for r in tower_rows]
        if chart_mode == "percent":
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["percents"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["percents"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["percents"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["percents"]["complete"] for r in tower_rows]},
            ]
        else:
            series = [
                {"key": "pending_yet_to_start", "label": "Pending (Yet to Start)", "values": [r["counts"]["pending_yet_to_start"] for r in tower_rows]},
                {"key": "work_in_progress_unit", "label": "Work In Progress", "values": [r["counts"]["work_in_progress_unit"] for r in tower_rows]},
                {"key": "yet_to_verify", "label": "Yet To Verify", "values": [r["counts"]["yet_to_verify"] for r in tower_rows]},
                {"key": "complete", "label": "Complete", "values": [r["counts"]["complete"] for r in tower_rows]},
            ]

        payload = {
            "meta": {
                **meta,
                "role_filter": sorted(list(role_filter)) if role_filter else [],
                "chart_mode": chart_mode,
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "debug_hint": "Add ?debug=true to print logs + include debug preview.",
            },
            "totals": totals,
            "towers": tower_rows,
            "chart": {
                "labels": labels,
                "series": series,
            }
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "role_filter": sorted(list(role_filter)) if role_filter else None,
                "preview_units": debug_preview,
                "note": "If anything looks wrong, share one preview_units row.",
            }

        if export:
            return self._excel(meta=payload["meta"], totals=totals, tower_rows=tower_rows, unit_rows=unit_rows_for_excel)

        return Response(payload, status=200)


"""












from datetime import timedelta
import requests

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_date

from django.db.models import (
    Count, Avg, Max, F, Q, Value,
    DurationField, ExpressionWrapper,
    Case, When, DateTimeField
)
from django.db.models.functions import (
    Lower, Replace, Coalesce, Now
)

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from .models import ChecklistItemSubmission

class RoleTatAgingDashboardAPIView(APIView):
    """
    Dashboard API: Role-wise + User-wise TAT & Aging (Maker/Supervisor/Checker)

    IMPORTANT (FIXED):
    - Counts are now UNIQUE per checklist_item (latest submission per item)
    - Checker "completed" counts only PASS (status == completed), rejects are separate
    """

    permission_classes = [permissions.IsAuthenticated]

    # ---------------- utils ----------------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on", "xlsx")

    def _split_csv(self, v):
        if v is None:
            return []
        s = str(v).strip()
        if not s:
            return []
        return [x.strip() for x in s.split(",") if x.strip()]

    def _clean_id_tokens(self, tokens):
        out, seen = [], set()
        for t in tokens:
            if t is None:
                continue
            s = str(t).strip()
            if not s or s.lower() in ("null", "none", "undefined", "all"):
                continue
            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        params = request.query_params
        tokens = []
        for k in keys:
            for v in params.getlist(k):
                tokens.extend(self._split_csv(v))
            v = params.get(k)
            if v is not None:
                tokens.extend(self._split_csv(v))
        tokens = self._clean_id_tokens(tokens)
        return tokens or None

    def _parse_date(self, s):
        return parse_date(str(s)) if s else None

    def _td_days(self, td):
        if td is None:
            return None
        try:
            return round(td.total_seconds() / 86400.0, 2)
        except Exception:
            return None

    def _bucket_spec(self):
        return [
            ("0_1d", 0, 1),
            ("1_3d", 1, 3),
            ("3_7d", 3, 7),
            ("7_15d", 7, 15),
            ("15p_d", 15, None),
        ]

    def _scope_filters(self, request):
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")
        checklist_ids = self._get_ids(request, "checklist_id", "checklist_ids")

        sub_filters = {"checklist_item__checklist__project_id__in": project_ids}
        if stage_ids:
            sub_filters["checklist_item__checklist__stage_id__in"] = stage_ids
        if building_ids:
            sub_filters["checklist_item__checklist__building_id__in"] = building_ids
        if unit_ids:
            sub_filters["checklist_item__checklist__flat_id__in"] = unit_ids
        if checklist_ids:
            sub_filters["checklist_item__checklist_id__in"] = checklist_ids

        meta = {
            "as_of": timezone.now().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
            "checklist_ids": checklist_ids or [],
        }
        return sub_filters, meta, None

    # ---------------- Users microservice lookup ----------------
    def _forward_auth_headers(self, request):
        h = {"Accept": "application/json"}
        auth = request.META.get("HTTP_AUTHORIZATION")
        if auth:
            h["Authorization"] = auth
        return h

    def _extract_list(self, payload):
        if payload is None:
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for k in ("results", "data", "items", "users"):
                v = payload.get(k)
                if isinstance(v, list):
                    return v
        return []

    def _safe_request(self, method, url, *, headers=None, json=None, params=None, timeout=10):
        try:
            r = requests.request(method=method, url=url, headers=headers or {}, json=json, params=params, timeout=timeout)
            if r.status_code >= 400:
                return None
            return r.json()
        except Exception:
            return None

    def _name_from_user_obj(self, u):
        if not isinstance(u, dict):
            return ""
        full_name = (u.get("full_name") or u.get("name") or "").strip()
        if full_name:
            return full_name
        first = (u.get("first_name") or "").strip()
        last = (u.get("last_name") or "").strip()
        nm = (first + " " + last).strip()
        if nm:
            return nm
        username = (u.get("username") or u.get("email") or "").strip()
        return username or ""

    def _resolve_user_names(self, request, user_ids):
        ids = sorted({int(x) for x in (user_ids or []) if x is not None})
        if not ids:
            return {}

        base = getattr(settings, "USER_SERVICE_BASE_URL", None) or "https://konstruct.world"
        endpoints = getattr(settings, "USER_BY_IDS_ENDPOINTS", None) or [
            "/users/get-users-by-ids/",
            "/users/users-by-ids/",
            "/accounts/get-users-by-ids/",
        ]

        headers = self._forward_auth_headers(request)

        out = {}
        CHUNK = 200
        for i in range(0, len(ids), CHUNK):
            chunk = ids[i:i + CHUNK]
            ids_csv = ",".join(str(x) for x in chunk)

            for path in endpoints:
                url = f"{base}{path}"

                # GET
                payload = self._safe_request("GET", url, headers=headers, params={"ids": ids_csv, "user_ids": ids_csv})
                users = self._extract_list(payload)
                if users:
                    for u in users:
                        uid = u.get("id") or u.get("user_id") or u.get("pk")
                        if uid is None:
                            continue
                        try:
                            uid = int(uid)
                        except Exception:
                            continue
                        out[uid] = self._name_from_user_obj(u)
                    break

                # POST
                payload = self._safe_request("POST", url, headers=headers, json={"ids": chunk, "user_ids": chunk})
                users = self._extract_list(payload)
                if users:
                    for u in users:
                        uid = u.get("id") or u.get("user_id") or u.get("pk")
                        if uid is None:
                            continue
                        try:
                            uid = int(uid)
                        except Exception:
                            continue
                        out[uid] = self._name_from_user_obj(u)
                    break

        return out

    # ---------------- main ----------------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))

        sub_filters, meta, err = self._scope_filters(request)
        if err:
            return err

        # Optional date filters (submission.created_at)
        from_date = self._parse_date(request.query_params.get("from_date"))
        to_date = self._parse_date(request.query_params.get("to_date"))

        # Normalize status: lower + spaces->underscore
        status_norm_expr = Lower(Replace(F("status"), Value(" "), Value("_")))

        qs = ChecklistItemSubmission.objects.filter(**sub_filters).annotate(status_norm=status_norm_expr)

        if from_date:
            qs = qs.filter(created_at__date__gte=from_date)
        if to_date:
            qs = qs.filter(created_at__date__lte=to_date)

        # ✅ LATEST submission per checklist_item (unique item)
        latest = (
            qs.annotate(
                attempts0=Coalesce(F("attempts"), Value(0)),
                rn=Window(
                    expression=RowNumber(),
                    partition_by=[F("checklist_item_id")],
                    order_by=[F("attempts0").desc(), F("created_at").desc(), F("id").desc()],
                ),
            )
            .filter(rn=1)
        )

        # Pending sets (normalized) - on latest row
        PEND_MAKER = ["created", "pending_for_maker", "rejected_by_supervisor", "rejected_by_checker"]
        PEND_SUPERVISOR = ["pending_supervisor", "pending_for_supervisor"]
        PEND_CHECKER = ["pending_checker", "pending_for_inspector"]

        # ---------- MAKER ----------
        maker_entry_dt = Case(
            When(status_norm="rejected_by_checker", then=Coalesce(F("checked_at"), F("created_at"))),
            When(status_norm="rejected_by_supervisor", then=Coalesce(F("supervised_at"), F("created_at"))),
            default=F("created_at"),
            output_field=DateTimeField(),
        )
        maker_age = ExpressionWrapper(Now() - maker_entry_dt, output_field=DurationField())
        maker_tat = ExpressionWrapper(F("maker_at") - F("created_at"), output_field=DurationField())

        maker_base = latest.filter(Q(status_norm__in=PEND_MAKER) | Q(maker_at__isnull=False))

        maker_q = (
            maker_base.annotate(maker_age=maker_age, maker_tat=maker_tat)
            .values("maker_id")
            .annotate(
                assigned=Count("checklist_item_id"),
                pending=Count("checklist_item_id", filter=Q(status_norm__in=PEND_MAKER)),
                completed=Count("checklist_item_id", filter=Q(maker_at__isnull=False) & ~Q(status_norm__in=PEND_MAKER)),
                avg_tat=Avg("maker_tat", filter=Q(maker_at__isnull=False) & ~Q(status_norm__in=PEND_MAKER)),
                avg_aging=Avg("maker_age", filter=Q(status_norm__in=PEND_MAKER)),
                max_aging=Max("maker_age", filter=Q(status_norm__in=PEND_MAKER)),
            )
        )

        for lbl, mn, mx in self._bucket_spec():
            if mx is None:
                maker_q = maker_q.annotate(**{
                    f"aging_{lbl}": Count("checklist_item_id", filter=Q(status_norm__in=PEND_MAKER, maker_age__gte=timedelta(days=mn)))
                })
            else:
                maker_q = maker_q.annotate(**{
                    f"aging_{lbl}": Count(
                        "checklist_item_id",
                        filter=Q(status_norm__in=PEND_MAKER, maker_age__gte=timedelta(days=mn), maker_age__lt=timedelta(days=mx)),
                    )
                })

        maker_rows = list(maker_q.order_by("-pending", "-assigned"))

        # ---------- SUPERVISOR ----------
        supervisor_start = Coalesce(F("maker_at"), F("created_at"), output_field=DateTimeField())
        supervisor_age = ExpressionWrapper(Now() - supervisor_start, output_field=DurationField())
        supervisor_tat = ExpressionWrapper(F("supervised_at") - supervisor_start, output_field=DurationField())

        supervisor_base = latest.filter(Q(status_norm__in=PEND_SUPERVISOR) | Q(supervised_at__isnull=False))

        supervisor_q = (
            supervisor_base.annotate(supervisor_age=supervisor_age, supervisor_tat=supervisor_tat)
            .values("supervisor_id")
            .annotate(
                assigned=Count("checklist_item_id"),
                pending=Count("checklist_item_id", filter=Q(status_norm__in=PEND_SUPERVISOR)),
                completed=Count("checklist_item_id", filter=Q(supervised_at__isnull=False) & ~Q(status_norm__in=PEND_SUPERVISOR)),
                avg_tat=Avg("supervisor_tat", filter=Q(supervised_at__isnull=False) & ~Q(status_norm__in=PEND_SUPERVISOR)),
                avg_aging=Avg("supervisor_age", filter=Q(status_norm__in=PEND_SUPERVISOR)),
                max_aging=Max("supervisor_age", filter=Q(status_norm__in=PEND_SUPERVISOR)),
            )
        )

        for lbl, mn, mx in self._bucket_spec():
            if mx is None:
                supervisor_q = supervisor_q.annotate(**{
                    f"aging_{lbl}": Count("checklist_item_id", filter=Q(status_norm__in=PEND_SUPERVISOR, supervisor_age__gte=timedelta(days=mn)))
                })
            else:
                supervisor_q = supervisor_q.annotate(**{
                    f"aging_{lbl}": Count(
                        "checklist_item_id",
                        filter=Q(status_norm__in=PEND_SUPERVISOR, supervisor_age__gte=timedelta(days=mn), supervisor_age__lt=timedelta(days=mx)),
                    )
                })

        supervisor_rows = list(supervisor_q.order_by("-pending", "-assigned"))

        # ---------- CHECKER ----------
        checker_start = Coalesce(F("supervised_at"), F("maker_at"), F("created_at"), output_field=DateTimeField())
        checker_age = ExpressionWrapper(Now() - checker_start, output_field=DurationField())
        checker_tat = ExpressionWrapper(F("checked_at") - checker_start, output_field=DurationField())

        # include pending + pass + reject (so user sees correct picture)
        checker_base = latest.filter(Q(status_norm__in=PEND_CHECKER) | Q(status_norm__in=["completed", "rejected_by_checker"]))

        checker_q = (
            checker_base.annotate(checker_age=checker_age, checker_tat=checker_tat)
            .values("checker_id")
            .annotate(
                assigned=Count("checklist_item_id"),
                pending=Count("checklist_item_id", filter=Q(status_norm__in=PEND_CHECKER)),
                completed=Count("checklist_item_id", filter=Q(status_norm="completed")),  # ✅ pass only
                rejected=Count("checklist_item_id", filter=Q(status_norm="rejected_by_checker")),
                avg_tat=Avg("checker_tat", filter=Q(status_norm="completed") & Q(checked_at__isnull=False)),
                avg_aging=Avg("checker_age", filter=Q(status_norm__in=PEND_CHECKER)),
                max_aging=Max("checker_age", filter=Q(status_norm__in=PEND_CHECKER)),
            )
        )

        for lbl, mn, mx in self._bucket_spec():
            if mx is None:
                checker_q = checker_q.annotate(**{
                    f"aging_{lbl}": Count("checklist_item_id", filter=Q(status_norm__in=PEND_CHECKER, checker_age__gte=timedelta(days=mn)))
                })
            else:
                checker_q = checker_q.annotate(**{
                    f"aging_{lbl}": Count(
                        "checklist_item_id",
                        filter=Q(status_norm__in=PEND_CHECKER, checker_age__gte=timedelta(days=mn), checker_age__lt=timedelta(days=mx)),
                    )
                })

        checker_rows = list(checker_q.order_by("-pending", "-assigned"))

        # ---------- user name resolve ----------
        all_user_ids = []
        all_user_ids += [r.get("maker_id") for r in maker_rows]
        all_user_ids += [r.get("supervisor_id") for r in supervisor_rows]
        all_user_ids += [r.get("checker_id") for r in checker_rows]
        user_name_map = self._resolve_user_names(request, all_user_ids)

        def shape(role, rows, id_field, extra_fields=None):
            extra_fields = extra_fields or []
            out = []
            for r in rows:
                uid = r.get(id_field)
                uid_int = None
                if uid is not None:
                    try:
                        uid_int = int(uid)
                    except Exception:
                        uid_int = None

                row = {
                    "role": role.upper(),
                    "user_id": uid_int,
                    "user_name": (
                        "Unassigned" if uid_int is None else (user_name_map.get(uid_int) or f"User#{uid_int}")
                    ),
                    "assigned": int(r.get("assigned") or 0),
                    "pending": int(r.get("pending") or 0),
                    "completed": int(r.get("completed") or 0),
                    "avg_tat_days": self._td_days(r.get("avg_tat")),
                    "avg_aging_days": self._td_days(r.get("avg_aging")),
                    "max_aging_days": self._td_days(r.get("max_aging")),
                    "aging_buckets": {
                        "0_1d": int(r.get("aging_0_1d") or 0),
                        "1_3d": int(r.get("aging_1_3d") or 0),
                        "3_7d": int(r.get("aging_3_7d") or 0),
                        "7_15d": int(r.get("aging_7_15d") or 0),
                        "15p_d": int(r.get("aging_15p_d") or 0),
                    },
                }
                for f in extra_fields:
                    row[f] = int(r.get(f) or 0)
                out.append(row)
            return out

        data = {
            "maker": shape("maker", maker_rows, "maker_id"),
            "supervisor": shape("supervisor", supervisor_rows, "supervisor_id"),
            "checker": shape("checker", checker_rows, "checker_id", extra_fields=["rejected"]),
        }

        payload = {
            "meta": {
                **meta,
                "from_date": from_date.isoformat() if from_date else None,
                "to_date": to_date.isoformat() if to_date else None,
                "definitions": {
                    "maker_pending": PEND_MAKER,
                    "supervisor_pending": PEND_SUPERVISOR,
                    "checker_pending": PEND_CHECKER,
                    "checker_completed_rule": "status == completed (PASS only)",
                    "checker_rejected_rule": "status == rejected_by_checker",
                    "tat_maker": "maker_at - created_at (for items moved past maker)",
                    "tat_supervisor": "supervised_at - coalesce(maker_at, created_at) (for items moved past supervisor)",
                    "tat_checker": "checked_at - coalesce(supervised_at, maker_at, created_at) (PASS only)",
                    "aging_rule": "now - role_entry_time (based on latest submission per item)",
                    "counting_rule": "ONE row per checklist_item (latest submission only).",
                },
            },
            "data": data,
        }

        if debug_on:
            payload["debug"] = {
                "total_submission_rows_in_scope": qs.count(),
                "distinct_items_latest_rows": latest.count(),
                "latest_status_breakup": list(latest.values("status_norm").annotate(cnt=Count("checklist_item_id")).order_by("-cnt")[:20]),
            }

        return Response(payload, status=200)
