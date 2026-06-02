# scheduling/views.py

from collections import defaultdict

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import ScheduleCreateSerializer, ScheduleResponseSerializer
from .models import (
    Schedule,
    ScheduleChecklist,
    ScheduleAssignee,
    ScheduleTarget,
    ScheduleUserRole,
)

# ✅ Try to import Checklist model (fallback safe)
try:
    from checklists.models import Checklist
except Exception:
    Checklist = None

# ✅ Try to import ChecklistItem (if your item model name differs, change here)
try:
    from checklists.models import ChecklistItem
except Exception:
    ChecklistItem = None

# ✅ Try to import Checklist serializer (optional)
try:
    from checklists.serializers import ChecklistSerializer
except Exception:
    ChecklistSerializer = None


# -----------------------------
# Helpers
# -----------------------------
def _field_exists(model, name: str) -> bool:
    try:
        model._meta.get_field(name)
        return True
    except Exception:
        return False


def _parse_int_param(request, key, required=False):
    """
    Reads query param and returns int or None.
    Accepts '', 'null', 'None' -> None
    """
    raw = request.query_params.get(key, None)
    if raw is None:
        if required:
            raise ValueError(f"{key} is required")
        return None

    raw_s = str(raw).strip()
    if raw_s == "" or raw_s.lower() in ("null", "none"):
        if required:
            raise ValueError(f"{key} is required")
        return None

    try:
        return int(raw_s)
    except Exception:
        raise ValueError(f"{key} must be an integer")


def _apply_scope_filters(qs, purpose_id=None, phase_id=None, stage_id=None):
    """
    Scope = purpose + optional phase + optional stage
    """
    if purpose_id is not None:
        qs = qs.filter(purpose_id=purpose_id)
    if phase_id is not None:
        qs = qs.filter(phase_id=phase_id)
    if stage_id is not None:
        qs = qs.filter(stage_id=stage_id)
    return qs


def build_checklists_map(schedule_ids):
    """
    Returns:
      { schedule_id: [ {"id": <checklist_id>, "name": "<checklist_name>"}, ... ] }

    Works with:
      - ScheduleChecklist.checklist FK (=> checklist_id accessor exists)
      - ScheduleChecklist.checklist_id IntegerField
    """
    if not schedule_ids:
        return {}

    # detect checklist id field on ScheduleChecklist
    if _field_exists(ScheduleChecklist, "checklist"):
        checklist_key = "checklist_id"
    elif _field_exists(ScheduleChecklist, "checklist_id"):
        checklist_key = "checklist_id"
    else:
        checklist_key = "checklist_id"

    rows = list(
        ScheduleChecklist.objects.filter(schedule_id__in=schedule_ids)
        .values("schedule_id", checklist_key)
    )

    checklist_ids = {r.get(checklist_key) for r in rows if r.get(checklist_key)}
    name_map = {}

    if Checklist is not None and checklist_ids:
        name_map = dict(
            Checklist.objects.filter(id__in=checklist_ids).values_list("id", "name")
        )

    by_sched = defaultdict(list)
    for r in rows:
        sid = r.get("schedule_id")
        cid = r.get(checklist_key)
        if not sid or not cid:
            continue
        by_sched[sid].append(
            {"id": cid, "name": name_map.get(cid, f"Checklist #{cid}")}  # fallback
        )

    return dict(by_sched)


def initialize_checklists_like_initializer(checklist_ids):
    """
    Same as IntializeChechklistView logic:
      - Checklist.status: not_started -> in_progress
      - Checklist.initialized_at: set now if field exists + null
      - Items: not_started -> pending_for_inspector

    Returns: {"checklists_updated": int, "items_updated": int, "checklist_ids": [...]}
    """
    if not checklist_ids or Checklist is None:
        return {"checklists_updated": 0, "items_updated": 0, "checklist_ids": []}

    now = timezone.now()

    # only those still not_started
    qs = Checklist.objects.filter(id__in=checklist_ids, status="not_started")
    ids_to_update = list(qs.values_list("id", flat=True))
    if not ids_to_update:
        return {"checklists_updated": 0, "items_updated": 0, "checklist_ids": []}

    # initialized_at only if field exists + empty
    if _field_exists(Checklist, "initialized_at"):
        Checklist.objects.filter(
            id__in=ids_to_update, initialized_at__isnull=True
        ).update(initialized_at=now)

    # status -> in_progress
    checklists_updated = Checklist.objects.filter(
        id__in=ids_to_update, status="not_started"
    ).update(status="in_progress")

    # items bulk update
    items_updated = 0
    if ChecklistItem is not None:
        items_updated = ChecklistItem.objects.filter(
            checklist_id__in=ids_to_update,
            status="not_started",
        ).update(status="pending_for_inspector")
    else:
        # fallback using related manager (slower but safe)
        for cid in ids_to_update:
            try:
                c = Checklist.objects.get(id=cid)
                items_updated += c.items.filter(status="not_started").update(
                    status="pending_for_inspector"
                )
            except Exception:
                pass

    return {
        "checklists_updated": checklists_updated,
        "items_updated": items_updated,
        "checklist_ids": ids_to_update,
    }


# -----------------------------
# APIs
# -----------------------------
class ScheduleCreateAPIView(APIView):
    """
    FE sends everything at once:
      - hierarchy ids
      - checklist_ids
      - checker_user_ids
      - targets

    We create schedule + mappings in one transaction.
    AND ✅ initialize scheduled checklists immediately (initializer logic)
    """

    def post(self, request):
        ser = ScheduleCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        with transaction.atomic():
            schedule = ser.save()

            # ✅ pick scheduled checklist ids from mapping table
            scheduled_checklist_ids = list(
                ScheduleChecklist.objects.filter(schedule=schedule)
                .values_list("checklist_id", flat=True)
            )

            # ✅ apply initializer-like logic so checker sees checklist directly
            init_stats = initialize_checklists_like_initializer(scheduled_checklist_ids)

        resp = ScheduleResponseSerializer(schedule).data

        # ✅ include scheduled checklists list (id + name) for UI
        resp["checklists"] = build_checklists_map([schedule.id]).get(schedule.id, [])
        resp["checklist_ids"] = [c["id"] for c in resp["checklists"]]

        resp["counts"] = {
            "checklists": ScheduleChecklist.objects.filter(schedule=schedule).count(),
            "assignees": ScheduleAssignee.objects.filter(schedule=schedule).count(),
            "targets": ScheduleTarget.objects.filter(schedule=schedule).count(),
        }

        # ✅ extra info (optional)
        resp["initializer_like_update"] = init_stats

        return Response(resp, status=status.HTTP_201_CREATED)


class ScheduleListAPIView(APIView):
    """
    GET /api/scheduling/list/?project_id=118
    GET /api/scheduling/?project_id=118

    ✅ Now supports scope filters:
      &purpose_id=1
      &phase_id=2
      &stage_id=3
    """

    def get(self, request):
        try:
            project_id = _parse_int_param(request, "project_id", required=True)
            purpose_id = _parse_int_param(request, "purpose_id", required=False)
            phase_id = _parse_int_param(request, "phase_id", required=False)
            stage_id = _parse_int_param(request, "stage_id", required=False)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        qs = Schedule.objects.filter(project_id=project_id)
        qs = _apply_scope_filters(qs, purpose_id=purpose_id, phase_id=phase_id, stage_id=stage_id)
        qs = qs.order_by("-id")

        schedule_ids = list(qs.values_list("id", flat=True))
        if not schedule_ids:
            return Response({"count": 0, "results": []}, status=200)

        # ✅ counts in bulk (no N+1)
        checklist_counts = dict(
            ScheduleChecklist.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )
        assignee_counts = dict(
            ScheduleAssignee.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )
        target_counts = dict(
            ScheduleTarget.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )

        # ✅ build checklists (id+name) in bulk
        checklists_map = build_checklists_map(schedule_ids)

        results = []
        for s in qs:
            row = ScheduleResponseSerializer(s).data
            sid = s.id

            row["counts"] = {
                "checklists": checklist_counts.get(sid, 0),
                "assignees": assignee_counts.get(sid, 0),
                "targets": target_counts.get(sid, 0),
            }

            row["checklists"] = checklists_map.get(sid, [])
            row["checklist_ids"] = [c["id"] for c in row["checklists"]]
            results.append(row)

        return Response({"count": len(results), "results": results}, status=200)








class MyScheduleListAPIView(APIView):
    """
    GET /api/scheduling/my/?project_id=118

    - includes schedules created by me OR where I'm assigned
    ✅ Now supports scope filters:
      &purpose_id=1
      &phase_id=2
      &stage_id=3

    ✅ Also enforces: assigned side considers only CHECKER role.
    """

    # def get(self, request):
    #     try:
    #         project_id = _parse_int_param(request, "project_id", required=True)
    #         purpose_id = _parse_int_param(request, "purpose_id", required=False)
    #         phase_id = _parse_int_param(request, "phase_id", required=False)
    #         stage_id = _parse_int_param(request, "stage_id", required=False)
    #     except ValueError as e:
    #         return Response({"detail": str(e)}, status=400)

    #     user_id = getattr(request.user, "id", None)
    #     if not user_id:
    #         return Response({"detail": "Authentication required"}, status=401)

    #     created_qs = Schedule.objects.filter(project_id=project_id, created_by_id=user_id)
    #     created_qs = _apply_scope_filters(created_qs, purpose_id=purpose_id, phase_id=phase_id, stage_id=stage_id)
    #     created_ids = set(created_qs.values_list("id", flat=True))

    #     assigned_qs = ScheduleAssignee.objects.filter(
    #         schedule__project_id=project_id,
    #         user_id=user_id,
    #         role=ScheduleUserRole.CHECKER,  # ✅ only checker
    #     )
    #     # apply same scope on related schedule
    #     if purpose_id is not None:
    #         assigned_qs = assigned_qs.filter(schedule__purpose_id=purpose_id)
    #     if phase_id is not None:
    #         assigned_qs = assigned_qs.filter(schedule__phase_id=phase_id)
    #     if stage_id is not None:
    #         assigned_qs = assigned_qs.filter(schedule__stage_id=stage_id)

    #     assigned_ids = set(assigned_qs.values_list("schedule_id", flat=True))

    #     ids = list(created_ids | assigned_ids)
    #     if not ids:
    #         return Response({"count": 0, "results": []}, status=200)

    #     qs = Schedule.objects.filter(id__in=ids).order_by("-id")
    #     schedule_ids = list(qs.values_list("id", flat=True))

    #     checklist_counts = dict(
    #         ScheduleChecklist.objects.filter(schedule_id__in=schedule_ids)
    #         .values("schedule_id")
    #         .annotate(c=Count("id"))
    #         .values_list("schedule_id", "c")
    #     )
    #     assignee_counts = dict(
    #         ScheduleAssignee.objects.filter(schedule_id__in=schedule_ids)
    #         .values("schedule_id")
    #         .annotate(c=Count("id"))
    #         .values_list("schedule_id", "c")
    #     )
    #     target_counts = dict(
    #         ScheduleTarget.objects.filter(schedule_id__in=schedule_ids)
    #         .values("schedule_id")
    #         .annotate(c=Count("id"))
    #         .values_list("schedule_id", "c")
    #     )

    #     checklists_map = build_checklists_map(schedule_ids)

    #     results = []
    #     for s in qs:
    #         row = ScheduleResponseSerializer(s).data
    #         sid = s.id

    #         row["counts"] = {
    #             "checklists": checklist_counts.get(sid, 0),
    #             "assignees": assignee_counts.get(sid, 0),
    #             "targets": target_counts.get(sid, 0),
    #         }

    #         row["checklists"] = checklists_map.get(sid, [])
    #         row["checklist_ids"] = [c["id"] for c in row["checklists"]]
    #         results.append(row)

    #     return Response({"count": len(results), "results": results}, status=200)


    def get(self, request):
        try:
            project_id = _parse_int_param(request, "project_id", required=True)
            purpose_id = _parse_int_param(request, "purpose_id", required=False)
            phase_id = _parse_int_param(request, "phase_id", required=False)
            stage_id = _parse_int_param(request, "stage_id", required=False)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response({"detail": "Authentication required"}, status=401)

        # 1️⃣ schedules created by me
        created_qs = Schedule.objects.filter(
            project_id=project_id,
            created_by_id=user_id,
        )
        created_qs = _apply_scope_filters(
            created_qs,
            purpose_id=purpose_id,
            phase_id=phase_id,
            stage_id=stage_id,
        )
        created_ids = set(created_qs.values_list("id", flat=True))

        # 2️⃣ schedules where I am assigned as CHECKER
        assigned_qs = ScheduleAssignee.objects.filter(
            schedule__project_id=project_id,
            user_id=user_id,
            role=ScheduleUserRole.CHECKER,
        )
        if purpose_id is not None:
            assigned_qs = assigned_qs.filter(schedule__purpose_id=purpose_id)
        if phase_id is not None:
            assigned_qs = assigned_qs.filter(schedule__phase_id=phase_id)
        if stage_id is not None:
            assigned_qs = assigned_qs.filter(schedule__stage_id=stage_id)

        assigned_ids = set(assigned_qs.values_list("schedule_id", flat=True))

        # union
        ids = list(created_ids | assigned_ids)
        if not ids:
            return Response({"count": 0, "results": []}, status=200)

        # 3️⃣ fetch schedules
        qs = Schedule.objects.filter(id__in=ids).order_by("-id")
        schedule_ids = list(qs.values_list("id", flat=True))

        # 4️⃣ counts
        checklist_counts = dict(
            ScheduleChecklist.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )

        assignee_counts = dict(
            ScheduleAssignee.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )

        target_counts = dict(
            ScheduleTarget.objects.filter(schedule_id__in=schedule_ids)
            .values("schedule_id")
            .annotate(c=Count("id"))
            .values_list("schedule_id", "c")
        )

        # 5️⃣ checklists
        checklists_map = build_checklists_map(schedule_ids)

        # 6️⃣ targets (IMPORTANT PART YOU WERE MISSING)
        targets_map = {}
        targets_qs = ScheduleTarget.objects.filter(
            schedule_id__in=schedule_ids,
            is_active=True,
        )

        for t in targets_qs:
            targets_map.setdefault(t.schedule_id, []).append({
                "id": t.id,
                "building_id": t.building_id,
                "level_id": t.level_id,
                "zone_id": t.zone_id,
                "subzone_id": t.subzone_id,
                "flat_id": t.flat_id,
                "room_id": t.room_id,
            })

        # 7️⃣ build response
        results = []
        for s in qs:
            sid = s.id
            row = ScheduleResponseSerializer(s).data

            row["counts"] = {
                "checklists": checklist_counts.get(sid, 0),
                "assignees": assignee_counts.get(sid, 0),
                "targets": target_counts.get(sid, 0),
            }

            row["checklists"] = checklists_map.get(sid, [])
            row["checklist_ids"] = [c["id"] for c in row["checklists"]]

            # ✅ targets now included
            row["targets"] = targets_map.get(sid, [])

            results.append(row)

        return Response(
            {
                "count": len(results),
                "results": results,
            },
            status=200,
        )










class MyScheduledChecklistsAPIView(APIView):
    """
    ✅ Checker/user ko sirf wahi checklists dikhao jo usko schedule hui hai.
    GET /api/scheduling/my-scheduled-checklists/?project_id=118

    ✅ Now supports scope filters:
      &purpose_id=1
      &phase_id=2
      &stage_id=3

    ✅ Also enforces: only schedules where I'm assigned as CHECKER.
    """

    def get(self, request):
        try:
            project_id = _parse_int_param(request, "project_id", required=True)
            purpose_id = _parse_int_param(request, "purpose_id", required=False)
            phase_id = _parse_int_param(request, "phase_id", required=False)
            stage_id = _parse_int_param(request, "stage_id", required=False)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response({"detail": "Authentication required"}, status=401)

        if Checklist is None:
            return Response({"detail": "Checklist model not available"}, status=500)

        # schedules where I'm assigned as CHECKER (and in given scope if provided)
        assignee_qs = ScheduleAssignee.objects.filter(
            schedule__project_id=project_id,
            user_id=user_id,
            role=ScheduleUserRole.CHECKER,  # ✅ only checker
        )
        if purpose_id is not None:
            assignee_qs = assignee_qs.filter(schedule__purpose_id=purpose_id)
        if phase_id is not None:
            assignee_qs = assignee_qs.filter(schedule__phase_id=phase_id)
        if stage_id is not None:
            assignee_qs = assignee_qs.filter(schedule__stage_id=stage_id)

        my_schedule_ids = assignee_qs.values_list("schedule_id", flat=True)

        # checklists mapped to those schedules
        checklist_ids = (
            ScheduleChecklist.objects.filter(schedule_id__in=my_schedule_ids)
            .values_list("checklist_id", flat=True)
            .distinct()
        )

        # Final checklist query (also scope filter on checklist side)
        qs = Checklist.objects.filter(id__in=checklist_ids, project_id=project_id)
        if purpose_id is not None:
            qs = qs.filter(purpose_id=purpose_id)
        if phase_id is not None:
            qs = qs.filter(phase_id=phase_id)
        if stage_id is not None:
            qs = qs.filter(stage_id=stage_id)

        qs = qs.order_by("-id")

        if ChecklistSerializer is not None:
            return Response(
                {"count": qs.count(), "results": ChecklistSerializer(qs, many=True).data},
                status=200,
            )

        # fallback minimal payload
        data = list(qs.values("id", "name", "status"))
        return Response({"count": len(data), "results": data}, status=200)
