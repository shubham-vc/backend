# views_dashboard.py

import logging
from collections import defaultdict
from datetime import datetime
from django.db.models import OuterRef, Subquery, Q, Count
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import OuterRef, Subquery, Q

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from openpyxl import Workbook

from checklists.models import ChecklistItem, ChecklistItemSubmission

logger = logging.getLogger(__name__)


class UnitChecklistReportAPIView(APIView):
    """
    Unit + Stage wise report (default) OR Unit + Checklist wise (group_by=checklist)

    Mandatory:
      - project_id (supports multi)

    Optional filters (supports multi):
      - stage_id/stage_ids
      - building_id/building_ids/tower_id/tower_ids
      - unit_id/unit_ids/flat_id/flat_ids
      - checklist_id/checklist_ids
      - group_by = stage | checklist
      - export = true/1 -> downloads Excel
      - debug = true/1 -> prints logs + returns debug block
    """

    permission_classes = [permissions.IsAuthenticated]

    # --- status constants (keep exactly as your DB values) ---
    STATUS_NOT_STARTED = "not_started"
    STATUS_COMPLETED = "completed"

    STATUS_PENDING_FOR_MAKER = "pending_for_maker"
    STATUS_TEMP_MAKER = "tetmpory_Maker"

    STATUS_PENDING_FOR_INSPECTOR = "pending_for_inspector"
    STATUS_TEMP_INSPECTOR = "tetmpory_inspctor"

    STATUS_PENDING_FOR_SUPERVISOR = "pending_for_supervisor"

    SUB_REJECTED_BY_CHECKER = "rejected_by_checker"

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
        """
        Remove empty/null/all markers, de-dup (preserve order),
        coerce ints when possible.
        """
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
                # treat as no filter
                continue

            val = int(s) if s.isdigit() else s
            key = str(val)
            if key in seen:
                continue
            seen.add(key)
            out.append(val)
        return out

    def _get_ids(self, request, *keys):
        """
        Supports:
        - ?k=1
        - ?k=1,2,3
        - ?k=1&k=2
        """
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
            print("[UnitChecklistReportAPIView]", msg)
            logger.info("[UnitChecklistReportAPIView] %s", msg)
        except Exception:
            pass

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _scope_filters(self, request):
        """
        Applies on ChecklistItem via checklist__*
        """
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
    def _excel(self, *, meta, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "UnitChecklistReport"

        headers = [
            "Tower",
            "Unit No",
            "Stage",
            "Checklist",
            "Total Checkpoints",
            "Checker Check Completed",
            "Checker Check Pending",
            "Total Snag Points",
            "Flat Readiness",
            "Maker Work Completed",
            "Maker Work Pending",
            "Maker % (Open)",
            "Maker Close%",
            "Maker Flat Readiness %",
            "Checker Work Completed",
            "Checker Work Pending",
            "De-Snag Rejected by Checker",
            "Checker % (Open)",
            "Checker % (Close)",
            "De-Snag Rejected by Checker %",
            "No of Attempt",
            "Status",
            "Pending From",
            "Overall %",
            "TAT",
            "Start Date",
            "End Date",
            "No Of Days Count",
        ]
        ws.append(headers)

        for r in rows:
            ws.append([
                r.get("tower", ""),
                r.get("unit_no", ""),
                r.get("stage", ""),
                r.get("checklist", ""),
                r.get("total_checkpoints", 0),
                r.get("checker_check_completed", 0),
                r.get("checker_check_pending", 0),
                r.get("total_snag_points", 0),
                f'{r.get("flat_readiness", 0)}%',
                r.get("maker_work_completed", 0),
                r.get("maker_work_pending", 0),
                f'{r.get("maker_percent_open", 0)}%',
                f'{r.get("maker_percent_close", 0)}%',
                f'{r.get("maker_flat_readiness_percent", 0)}%',
                r.get("checker_work_completed", 0),
                r.get("checker_work_pending", 0),
                r.get("desnag_rejected_by_checker", 0),
                f'{r.get("checker_percent_open", 0)}%',
                f'{r.get("checker_percent_close", 0)}%',
                f'{r.get("desnag_rejected_percent", 0)}%',
                r.get("no_of_attempt", 0),
                r.get("status", ""),
                r.get("pending_from", ""),
                f'{r.get("overall_percent", 0)}%',
                r.get("tat", ""),
                r.get("start_date", ""),
                r.get("end_date", ""),
                r.get("no_of_days_count", ""),
            ])

        # meta sheet
        ws2 = wb.create_sheet("Meta")
        ws2.append(["key", "value"])
        for k, v in (meta or {}).items():
            ws2.append([k, str(v)])

        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"unit_checklist_report_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    # ---------------- main ----------------
    def get(self, request):
        debug_on = self._truthy(request.query_params.get("debug"))
        export = self._truthy(request.query_params.get("export"))

        group_by = (request.query_params.get("group_by") or "stage").strip().lower()
        if group_by not in ("stage", "checklist"):
            group_by = "stage"

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        self._dbg(debug_on, "PARAMS:", dict(request.query_params))
        self._dbg(debug_on, "FILTERS:", filters)
        self._dbg(debug_on, "GROUP_BY:", group_by)

        # Base items
        base_items = (
            ChecklistItem.objects
            .filter(**filters)
            .select_related("checklist")
            .only(
                "id", "status", "checklist_id",
                "checklist__stage_id",
                "checklist__building_id",
                "checklist__flat_id",
            )
        )

        # Latest submission annotations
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

        # Group accumulators
        # key = (building_id, flat_id, stage_id) OR (building_id, flat_id, stage_id, checklist_id)
        agg = defaultdict(lambda: {
            "building_id": None,
            "flat_id": None,
            "stage_id": None,
            "checklist_id": None,

            "total_checkpoints": 0,
            "not_started": 0,

            "checker_check_completed": 0,
            "checker_check_pending": 0,

            "maker_work_completed": 0,
            "maker_work_pending": 0,

            "checker_work_completed": 0,
            "checker_work_pending": 0,

            "desnag_rejected_by_checker": 0,  # latest submission rejected_by_checker
            "max_attempt": 0,
        })

        # For later snag points grouping (submissions)
        # We'll build mapping separately
        # Iterate items once (fast + controllable logic)
        ns = self.STATUS_NOT_STARTED.lower()
        comp = self.STATUS_COMPLETED.lower()
        pm = self.STATUS_PENDING_FOR_MAKER.lower()
        tm = self.STATUS_TEMP_MAKER.lower()
        pi = self.STATUS_PENDING_FOR_INSPECTOR.lower()
        ti = self.STATUS_TEMP_INSPECTOR.lower()
        ps = self.STATUS_PENDING_FOR_SUPERVISOR.lower()

        rej = self.SUB_REJECTED_BY_CHECKER.lower()

        total_items_seen = 0

        for it in items.iterator(chunk_size=2000):
            total_items_seen += 1

            b_id = getattr(it.checklist, "building_id", None)
            f_id = getattr(it.checklist, "flat_id", None)
            s_id = getattr(it.checklist, "stage_id", None)
            c_id = it.checklist_id

            if group_by == "checklist":
                key = (b_id, f_id, s_id, c_id)
            else:
                key = (b_id, f_id, s_id)

            row = agg[key]
            row["building_id"] = b_id
            row["flat_id"] = f_id
            row["stage_id"] = s_id
            row["checklist_id"] = c_id if group_by == "checklist" else None

            row["total_checkpoints"] += 1

            st = (it.status or "").strip()
            st_l = st.lower()

            latest_status = (getattr(it, "latest_sub_status", None) or "").strip().lower()
            latest_attempt = getattr(it, "latest_sub_attempt", None) or 0
            latest_checker_id = getattr(it, "latest_sub_checker_id", None)

            if latest_attempt and latest_attempt > row["max_attempt"]:
                row["max_attempt"] = int(latest_attempt)

            # 1) not_started
            if st_l == ns:
                row["not_started"] += 1

            # 2) checker check completed (simple)
            if st_l == comp:
                row["checker_check_completed"] += 1

            # 3) checker check pending (IMPORTANT: not arithmetic, only these statuses)
            if st_l in (pi, ti):
                row["checker_check_pending"] += 1
                row["checker_work_pending"] += 1

            # 4) maker pending
            if st_l in (pm, tm):
                row["maker_work_pending"] += 1

            # 5) maker work completed (waiting states)
            # maker has finished & now it is ahead (checker/supervisor)
            if st_l in (pi, ti, ps):
                row["maker_work_completed"] += 1

            # 6) checker work completed (strict)
            # Completed + latest submission completed + checker_id present
            if st_l == comp and (latest_status == comp) and (latest_checker_id is not None):
                row["checker_work_completed"] += 1

            # 7) De-snag rejected by checker (latest submission rejected)
            if latest_status == rej:
                row["desnag_rejected_by_checker"] += 1

        self._dbg(debug_on, "ITEMS_SEEN:", total_items_seen)
        self._dbg(debug_on, "GROUPS:", len(agg))

        # Total snag points = count of submissions rejected_by_checker (scoped)
        snag_filters = {
            "checklist_item__checklist__project_id__in": meta["project_ids"],
        }
        if meta["stage_ids"]:
            snag_filters["checklist_item__checklist__stage_id__in"] = meta["stage_ids"]
        if meta["building_ids"]:
            snag_filters["checklist_item__checklist__building_id__in"] = meta["building_ids"]
        if meta["unit_ids"]:
            snag_filters["checklist_item__checklist__flat_id__in"] = meta["unit_ids"]
        if meta["checklist_ids"]:
            snag_filters["checklist_item__checklist_id__in"] = meta["checklist_ids"]

        snag_qs = ChecklistItemSubmission.objects.filter(
            **snag_filters,
            status__iexact=self.SUB_REJECTED_BY_CHECKER,
        )

        snag_map = {}

        vals = [
            "checklist_item__checklist__building_id",
            "checklist_item__checklist__flat_id",
            "checklist_item__checklist__stage_id",
        ]
        if group_by == "checklist":
            vals.append("checklist_item__checklist_id")

        snag_grouped = snag_qs.values(*vals).annotate(cnt=Count("id"))

        for g in snag_grouped:
            b_id = g.get("checklist_item__checklist__building_id")
            f_id = g.get("checklist_item__checklist__flat_id")
            s_id = g.get("checklist_item__checklist__stage_id")
            c_id = g.get("checklist_item__checklist_id") if group_by == "checklist" else None

            key = (b_id, f_id, s_id, c_id) if group_by == "checklist" else (b_id, f_id, s_id)
            snag_map[key] = int(g.get("cnt") or 0)

        for g in snag_grouped:
            b_id = g.get("checklist_item__checklist__building_id")
            f_id = g.get("checklist_item__checklist__flat_id")
            s_id = g.get("checklist_item__checklist__stage_id")
            c_id = g.get("checklist_item__checklist_id") if group_by == "checklist" else None

            if group_by == "checklist":
                key = (b_id, f_id, s_id, c_id)
            else:
                key = (b_id, f_id, s_id)

            snag_map[key] = int(g.get("cnt_count") or 0)

        # Build final rows
        out_rows = []
        debug_rows_preview = []

        for key, r in agg.items():
            total = r["total_checkpoints"]

            total_snag_points = snag_map.get(key, 0)

            # Pending From (combined label)
            labels = []
            if r["not_started"] > 0:
                labels.append("INITIALISER")
            if r["maker_work_pending"] > 0:
                labels.append("MAKER")
            if r["checker_work_pending"] > 0:
                labels.append("CHECKER")
            pending_from = " / ".join(labels)

            # Percent calcs (as per your sheet logic)
            flat_readiness = self._pct(r["checker_check_completed"], total)  # checker completed / total

            maker_total = r["maker_work_completed"] + r["maker_work_pending"]
            maker_open = self._pct(r["maker_work_pending"], maker_total)
            maker_close = self._pct(r["maker_work_completed"], maker_total)

            maker_flat_readiness = self._pct(
                (r["checker_check_completed"] + r["maker_work_completed"]),
                total
            )

            # checker % uses denominator = completed + pending + rejected
            checker_den = r["checker_work_completed"] + r["checker_work_pending"] + r["desnag_rejected_by_checker"]
            checker_open = self._pct(r["checker_work_pending"], checker_den)
            checker_close = self._pct(r["checker_work_completed"], checker_den)
            desnag_rej_pct = self._pct(r["desnag_rejected_by_checker"], checker_den)

            # overall% (matches your example)
            overall_percent = self._pct(
                (total - (r["not_started"] + r["maker_work_pending"] + r["checker_work_pending"] + r["desnag_rejected_by_checker"])),
                total
            )

            # status
            if total <= 0:
                status = "N/A"
            elif r["checker_check_completed"] == total and r["not_started"] == 0 and r["maker_work_pending"] == 0 and r["checker_work_pending"] == 0 and r["desnag_rejected_by_checker"] == 0:
                status = "Completed"
            elif r["not_started"] == total:
                status = "Not Started"
            else:
                status = "Pending"

            # display labels (safe fallback like your current output)
            tower_label = f"Tower#{r['building_id']}" if r["building_id"] is not None else ""
            unit_label = str(r["flat_id"]) if r["flat_id"] is not None else ""
            stage_label = f"Stage#{r['stage_id']}" if r["stage_id"] is not None else ""
            checklist_label = f"Checklist#{r['checklist_id']}" if (group_by == "checklist" and r["checklist_id"] is not None) else ""

            row_out = {
                "tower": tower_label,
                "unit_no": unit_label,
                "stage": stage_label,
                "checklist": checklist_label,  # blank when group_by=stage

                "total_checkpoints": total,
                "checker_check_completed": r["checker_check_completed"],
                "checker_check_pending": r["checker_check_pending"],

                "total_snag_points": total_snag_points,

                "flat_readiness": flat_readiness,

                "maker_work_completed": r["maker_work_completed"],
                "maker_work_pending": r["maker_work_pending"],
                "maker_percent_open": maker_open,
                "maker_percent_close": maker_close,
                "maker_flat_readiness_percent": maker_flat_readiness,

                "checker_work_completed": r["checker_work_completed"],
                "checker_work_pending": r["checker_work_pending"],
                "desnag_rejected_by_checker": r["desnag_rejected_by_checker"],
                "checker_percent_open": checker_open,
                "checker_percent_close": checker_close,
                "desnag_rejected_percent": desnag_rej_pct,

                "no_of_attempt": r["max_attempt"] or 0,
                "status": status,
                "pending_from": pending_from,
                "overall_percent": overall_percent,

                # placeholders (jab TAT logic final hoga tab fill kar dena)
                "tat": "",
                "start_date": "",
                "end_date": "",
                "no_of_days_count": "",
            }

            out_rows.append(row_out)

            if debug_on and len(debug_rows_preview) < 10:
                debug_rows_preview.append({
                    "key": str(key),
                    "raw": r,
                    "computed": {
                        "total_snag_points": total_snag_points,
                        "pending_from": pending_from,
                        "flat_readiness": flat_readiness,
                        "maker_open": maker_open,
                        "maker_close": maker_close,
                        "maker_flat_readiness": maker_flat_readiness,
                        "checker_open": checker_open,
                        "checker_close": checker_close,
                        "desnag_rej_pct": desnag_rej_pct,
                        "overall_percent": overall_percent,
                    }
                })

        # Optional filter by pending_from token (MAKER/CHECKER/INITIALISER)
        pending_filter = self._get_ids(request, "pending_from")  # supports pending_from=MAKER,CHECKER
        if pending_filter:
            want = {str(x).strip().upper() for x in pending_filter}
            out_rows = [
                r for r in out_rows
                if any(tok in (r.get("pending_from") or "") for tok in want)
            ]

        # Sort nicely (tower -> unit -> stage -> checklist)
        def _sort_key(r):
            return (r.get("tower") or "", r.get("unit_no") or "", r.get("stage") or "", r.get("checklist") or "")
        out_rows.sort(key=_sort_key)

        payload = {
            "meta": {
                **meta,
                "group_by": group_by,
                "total_rows": len(out_rows),
                "export_hint": "Add ?export=true to download Excel (filters apply).",
                "debug_hint": "Add ?debug=true to print logs + include debug block.",
            },
            "columns": [
                "tower", "unit_no", "stage", "checklist",
                "total_checkpoints",
                "checker_check_completed", "checker_check_pending",
                "total_snag_points",
                "flat_readiness",
                "maker_work_completed", "maker_work_pending",
                "maker_percent_open", "maker_percent_close",
                "maker_flat_readiness_percent",
                "checker_work_completed", "checker_work_pending",
                "desnag_rejected_by_checker",
                "checker_percent_open", "checker_percent_close",
                "desnag_rejected_percent",
                "no_of_attempt",
                "status",
                "pending_from",
                "overall_percent",
                "tat", "start_date", "end_date", "no_of_days_count",
            ],
            "rows": out_rows,
        }

        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "filters": filters,
                "items_seen": total_items_seen,
                "groups": len(agg),
                "preview_first_groups": debug_rows_preview,
                "note": "If any count looks wrong, share debug.preview_first_groups for that row.",
            }

        if export:
            return self._excel(meta=payload["meta"], rows=out_rows)

        return Response(payload, status=200)
