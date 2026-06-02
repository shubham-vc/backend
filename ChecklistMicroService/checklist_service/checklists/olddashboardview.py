# views_dashboard.py

from django.http import HttpResponse
from django.utils import timezone
from django.db.models import OuterRef, Subquery
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from openpyxl import Workbook

from checklists.models import ChecklistItem, ChecklistItemSubmission


class ChecklistDashboardKPIAPIView(APIView):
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

    def _scope_filters(self, request):
        """
        Filters on building / stage / unit (flat).
        project_id is mandatory.
        """
        params = request.query_params

        project_id = params.get("project_id")
        if not project_id:
            return None, Response({"detail": "project_id is required."}, status=400)

        stage_id = params.get("stage_id")
        building_id = params.get("building_id")

        # user said "unit" -> in your checklist model it's flat_id mostly
        unit_id = params.get("unit_id") or params.get("flat_id")

        filters = {"checklist__project_id": project_id}

        if stage_id not in (None, "", "null"):
            filters["checklist__stage_id"] = stage_id

        if building_id not in (None, "", "null"):
            filters["checklist__building_id"] = building_id

        if unit_id not in (None, "", "null"):
            filters["checklist__flat_id"] = unit_id

        return filters, None

    def _excel(self, *, meta, summary_rows, item_rows):
        wb = Workbook()

        # Sheet 1: Summary
        ws = wb.active
        ws.title = "Summary"

        ws.append(["Key", "Count", "Note"])
        for key, count, note in summary_rows:
            ws.append([key, int(count or 0), note or ""])

        ws.append([])
        ws.append(["Filters"])
        for k, v in (meta or {}).items():
            ws.append([k, str(v)])

        # Sheet 2: Items
        ws2 = wb.create_sheet("Items")
        ws2.append(["item_id", "title", "status", "checklist_id", "stage_id", "building_id", "unit_id", "bucket", "note"])

        for r in item_rows:
            ws2.append([
                r.get("id"),
                r.get("title"),
                r.get("status"),
                r.get("checklist_id"),
                r.get("stage_id"),
                r.get("building_id"),
                r.get("unit_id"),
                r.get("bucket"),
                r.get("note"),
            ])

        # output
        resp = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        fname = f"checklist_dashboard_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        wb.save(resp)
        return resp

    def get(self, request):
        filters, err = self._scope_filters(request)
        if err:
            return err

        export = request.query_params.get("export") in ("1", "true", "yes", "xlsx")

        base_items = ChecklistItem.objects.filter(**filters)

        # latest submission annotation (for checker completed)
        latest_sub_qs = (
            ChecklistItemSubmission.objects
            .filter(checklist_item=OuterRef("pk"))
            .order_by("-attempts", "-created_at", "-id")
        )

        base_items_annot = base_items.annotate(
            latest_sub_status=Subquery(latest_sub_qs.values("status")[:1]),
            latest_sub_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
        )

        # -------- counts (as per your rules) --------
        total_items = base_items.count()

        not_started = base_items.filter(status__iexact=self.STATUS_NOT_STARTED).count()

        # (1) Started = all items except not_started (includes completed also as you said)
        started = base_items.exclude(status__iexact=self.STATUS_NOT_STARTED).count()

        # (2) Completed
        completed = base_items.filter(status__iexact=self.STATUS_COMPLETED).count()

        # (4) Pending by maker
        pending_maker_real = base_items.filter(status__iexact=self.STATUS_PENDING_FOR_MAKER).count()
        pending_maker_temp = base_items.filter(status__iexact=self.STATUS_TEMP_MAKER).count()
        pending_by_maker = pending_maker_real + pending_maker_temp

        # (5) Pending by checker
        pending_checker_real = base_items.filter(status__iexact=self.STATUS_PENDING_FOR_INSPECTOR).count()
        pending_checker_temp = base_items.filter(status__iexact=self.STATUS_TEMP_INSPECTOR).count()
        pending_by_checker = pending_checker_real + pending_checker_temp

        # (10) Total snag points = rejected_by_checker submissions count (same scope)
        snag_points = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__project_id=filters["checklist__project_id"],
            status__iexact=self.SUB_REJECTED_BY_CHECKER,
        )

        # apply same optional filters to submissions
        if "checklist__stage_id" in filters:
            snag_points = snag_points.filter(checklist_item__checklist__stage_id=filters["checklist__stage_id"])
        if "checklist__building_id" in filters:
            snag_points = snag_points.filter(checklist_item__checklist__building_id=filters["checklist__building_id"])
        if "checklist__flat_id" in filters:
            snag_points = snag_points.filter(checklist_item__checklist__flat_id=filters["checklist__flat_id"])

        total_snag_points = snag_points.count()

        # (6) Checker check completed (exclude maker-direct-completed)
        checker_check_completed = base_items_annot.filter(
            status__iexact=self.STATUS_COMPLETED,
            latest_sub_status__iexact=self.STATUS_COMPLETED,
            latest_sub_checker_id__isnull=False,
        ).count()

        # (7) Maker work completed (waiting states)
        maker_work_completed = base_items.filter(
            status__in=[
                self.STATUS_PENDING_FOR_INSPECTOR,
                self.STATUS_TEMP_INSPECTOR,
                self.STATUS_PENDING_FOR_SUPERVISOR,
            ]
        ).count()

        # (8) Pending maker work (same as pending_by_maker but separate key)
        pending_maker_work = pending_by_maker

        meta = {
            "as_of": timezone.now().date().isoformat(),
            "project_id": request.query_params.get("project_id"),
            "stage_id": request.query_params.get("stage_id"),
            "building_id": request.query_params.get("building_id"),
            "unit_id": request.query_params.get("unit_id") or request.query_params.get("flat_id"),
            "total_items": total_items,
        }

        payload = {
            "meta": meta,
            "kpis": {
                "started": {"count": started},
                "completed": {"count": completed},
                "not_started": {"count": not_started},

                "pending_by_maker": {
                    "count": pending_by_maker,
                    "breakdown": {
                        "pending_for_maker": pending_maker_real,
                        "tetmpory_Maker": pending_maker_temp,
                    },
                    "notes": {
                        "tetmpory_Maker": "Waiting for checker to complete all then will be visible to Maker"
                    },
                },

                "pending_by_checker": {
                    "count": pending_by_checker,
                    "breakdown": {
                        "pending_for_inspector": pending_checker_real,
                        "tetmpory_inspctor": pending_checker_temp,
                    },
                    "notes": {
                        "tetmpory_inspctor": "Temporary inspector state (visibility depends on group readiness)"
                    },
                },

                "total_snag_points": {"count": total_snag_points},  # rejected_by_checker submissions
                "checker_check_completed": {"count": checker_check_completed},
                "maker_work_completed": {"count": maker_work_completed},
                "pending_maker_work": {
                    "count": pending_maker_work,
                    "notes": {
                        "tetmpory_Maker": "Waiting for checker to complete all then will be visible to Maker"
                    },
                },
            },
        }

        # ---------- Excel export ----------
        if export:
            # Summary rows for excel
            summary_rows = [
                ("started", started, ""),
                ("completed", completed, ""),
                ("not_started", not_started, ""),
                ("pending_by_maker", pending_by_maker, ""),
                ("pending_for_maker", pending_maker_real, ""),
                ("tetmpory_Maker", pending_maker_temp, "Waiting for checker to complete all then will be visible to Maker"),
                ("pending_by_checker", pending_by_checker, ""),
                ("pending_for_inspector", pending_checker_real, ""),
                ("tetmpory_inspctor", pending_checker_temp, "Temporary inspector state (visibility depends on group readiness)"),
                ("total_snag_points", total_snag_points, "ChecklistItemSubmission rejected_by_checker"),
                ("checker_check_completed", checker_check_completed, "Completed + latest submission completed + checker_id present"),
                ("maker_work_completed", maker_work_completed, "Items waiting ahead after maker submission"),
            ]

            # Item rows
            item_rows = []
            rows = base_items.select_related("checklist").only(
                "id", "title", "status", "checklist_id",
                "checklist__stage_id", "checklist__building_id", "checklist__flat_id"
            )

            for it in rows.iterator():
                st = (it.status or "").strip()

                bucket = "started" if st.lower() != self.STATUS_NOT_STARTED else "not_started"
                note = ""

                if st.lower() == self.STATUS_COMPLETED:
                    bucket = "completed"

                elif st == self.STATUS_PENDING_FOR_MAKER:
                    bucket = "pending_by_maker"

                elif st == self.STATUS_TEMP_MAKER:
                    bucket = "pending_by_maker"
                    note = "Waiting for checker to complete all then will be visible to Maker"

                elif st == self.STATUS_PENDING_FOR_INSPECTOR:
                    bucket = "pending_by_checker"

                elif st == self.STATUS_TEMP_INSPECTOR:
                    bucket = "pending_by_checker"
                    note = "Temporary inspector state (visibility depends on group readiness)"

                elif st == self.STATUS_PENDING_FOR_SUPERVISOR:
                    bucket = "maker_work_completed"

                item_rows.append({
                    "id": it.id,
                    "title": getattr(it, "title", ""),
                    "status": st,
                    "checklist_id": it.checklist_id,
                    "stage_id": getattr(it.checklist, "stage_id", None),
                    "building_id": getattr(it.checklist, "building_id", None),
                    "unit_id": getattr(it.checklist, "flat_id", None),
                    "bucket": bucket,
                    "note": note,
                })

            return self._excel(meta=meta, summary_rows=summary_rows, item_rows=item_rows)

        return Response(payload, status=200)
