from __future__ import annotations

# views_stats.py
import json
import re
import time
from collections import OrderedDict, defaultdict
from datetime import timedelta
from urllib.request import Request, urlopen
from django.db.models import Count, Q, Max
from django.contrib.auth import get_user_model
from django.db.models import (
    BooleanField,
    Case,
    CharField,
    Count,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value as V,
    When,
)
from django.db.models.functions import Cast, Coalesce, Concat
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from .models import Checklist, ChecklistItem, ChecklistItemSubmission

# StageHistory is optional (some deployments may not have it)
try:
    from .models import StageHistory  # noqa
    HAS_STAGE_HISTORY = True
except Exception:
    StageHistory = None  # type: ignore
    HAS_STAGE_HISTORY = False

from .serializers_stats import (
    FlatRoomStatsSerializer,
    MiniDashboardSerializer,
    ParetoStatsSerializer,
    ProjectDeepStatsSerializer,
    ProjectStatsSerializer,
    StatsFilterOptionsSerializer,
)

# --------------------- Helpers ---------------------

# Project-independent filters (project ids handled separately via __in)
FILTER_MAP = {
    "building_id": "building_id",
    "zone_id": "zone_id",
    "room_id": "room_id",
    "flat_id": "flat_id",
    "subzone_id": "subzone_id",
    "level_id": "level_id",
    "purpose_id": "purpose_id",
    "phase_id": "phase_id",
    "stage_id": "stage_id",
}

# Rooms master API (open endpoint)
ROOMS_MASTER_URL = "https://konstruct.world/projects/rooms/"
ROOMS_CACHE_TTL_SEC = 300  # 5 min
_ROOM_CACHE = {}  # {project_id: (expires_ts, {room_id: room_name})}


def _fetch_rooms_map_for_project(project_id: int) -> dict:
    """
    Calls rooms master API (open, no auth) and returns {room_id: room_name} for given project_id.
    Response shape: [{"id": 45, "rooms": "Living Room", "Project": 30}, ...]
    """
    req = Request(ROOMS_MASTER_URL, headers={"Accept": "application/json"})
    with urlopen(req, timeout=4) as resp:
        raw = resp.read().decode("utf-8")
        data = json.loads(raw)

    out = {}
    if isinstance(data, list):
        for row in data:
            pid = row.get("Project") or row.get("project") or row.get("project_id")
            rid = row.get("id")
            name = row.get("rooms") or row.get("name") or row.get("room_label")

            try:
                pid = int(pid)
                rid = int(rid)
            except Exception:
                continue

            if pid != int(project_id):
                continue

            if name:
                out[rid] = str(name).strip()

    return out


def get_room_labels(project_id: int, room_ids):
    """
    room_ids -> {id: 'Living Room', ...}
    Falls back to 'Room #id' if not found / API fails.
    """
    ids = {int(r) for r in room_ids if r is not None}
    if not ids:
        return {}

    now = time.time()
    cached = _ROOM_CACHE.get(int(project_id))

    rooms_map = {}
    if cached and cached[0] > now:
        rooms_map = cached[1]
    else:
        try:
            rooms_map = _fetch_rooms_map_for_project(int(project_id))
            _ROOM_CACHE[int(project_id)] = (now + ROOMS_CACHE_TTL_SEC, rooms_map)
        except Exception:
            rooms_map = {}

    return {rid: rooms_map.get(rid, f"Room #{rid}") for rid in ids}


def get_category_labels(project_id: int, category_ids):
    """
    category_ids -> {id: 'Waterproofing – Toilet', ...}
    TODO: yaha tum apne Category master se call laga sakte ho.
    """
    ids = {int(c) for c in category_ids if c is not None}
    return {cid: f"Category #{cid}" for cid in ids}


# Pareto supported dimensions (ChecklistItem base)
PARETO_DIMENSION_FIELDS_ITEMS = {
    "category": "checklist__category",
    "category_level1": "checklist__category_level1",
    "category_level2": "checklist__category_level2",
    "category_level3": "checklist__category_level3",
    "category_level4": "checklist__category_level4",
    "category_level5": "checklist__category_level5",
    "category_level6": "checklist__category_level6",
    "stage": "checklist__stage_id",
    "building": "checklist__building_id",
    "flat": "checklist__flat_id",
    "room": "checklist__room_id",
    "zone": "checklist__zone_id",
    "checklist": "checklist_id",
    "question": "title",
}

# Pareto supported dimensions (ChecklistItemSubmission base)
PARETO_DIMENSION_FIELDS_SUBS = {
    "category": "checklist_item__checklist__category",
    "category_level1": "checklist_item__checklist__category_level1",
    "category_level2": "checklist_item__checklist__category_level2",
    "category_level3": "checklist_item__checklist__category_level3",
    "category_level4": "checklist_item__checklist__category_level4",
    "category_level5": "checklist_item__checklist__category_level5",
    "category_level6": "checklist_item__checklist__category_level6",
    "stage": "checklist_item__checklist__stage_id",
    "building": "checklist_item__checklist__building_id",
    "flat": "checklist_item__checklist__flat_id",
    "room": "checklist_item__checklist__room_id",
    "zone": "checklist_item__checklist__zone_id",
    "checklist": "checklist_item__checklist_id",
    "question": "checklist_item__title",
}


def _apply_submission_filters(qs, params):
    """
    ChecklistItemSubmission queryset ke liye filters:
    - building_id, flat_id, room_id, zone_id, level_id, purpose_id, phase_id, stage_id
    - date_from / date_to on created_at
    """
    for p, field in FILTER_MAP.items():
        v = params.get(p)
        if v not in (None, "", "null", "None"):
            qs = qs.filter(**{f"checklist_item__checklist__{field}": v})

    df = params.get("date_from")
    dt = params.get("date_to")
    if df:
        qs = qs.filter(created_at__date__gte=df)
    if dt:
        qs = qs.filter(created_at__date__lte=dt)
    return qs


def _apply_item_filters(qs, params):
    """Apply non-project filters and optional date window (Checklist.created_at)."""
    for p, field in FILTER_MAP.items():
        v = params.get(p)
        if v not in (None, "", "null", "None"):
            qs = qs.filter(**{f"checklist__{field}": v})

    df = params.get("date_from")
    dt = params.get("date_to")
    if df:
        qs = qs.filter(checklist__created_at__date__gte=df)
    if dt:
        qs = qs.filter(checklist__created_at__date__lte=dt)
    return qs


def _apply_stage_filters(qs, params):
    """
    Filters for StageHistory (optional).
    StageHistory fields assumed: zone, flat, room, phase_id, stage (or stage_id), started_at.
    """
    for key in ("zone", "flat", "room", "phase_id", "stage"):
        vv = params.get(key) or params.get(f"{key}_id")
        if vv not in (None, "", "null", "None"):
            qs = qs.filter(**{key: vv})

    df = params.get("date_from")
    dt = params.get("date_to")
    if df:
        qs = qs.filter(started_at__date__gte=df)
    if dt:
        qs = qs.filter(started_at__date__lte=dt)
    return qs


def _parse_project_ids(request):
    """
    Mandatory project_id. Accepts:
      ?project_id=64
      ?project_id=64,91,105
      ?project_id=64&project_id=91
      ?project_id=64/            # tolerated
      ?project_id=64,91/         # tolerated
      ?project_id[]=64&project_id[]=91  # tolerated
    Returns a sorted list[int].
    """
    qd = request.query_params
    tokens = []

    if hasattr(qd, "getlist"):
        tokens += qd.getlist("project_id")
        tokens += qd.getlist("project_id[]")

    csv = qd.get("project_id")
    if csv:
        tokens += str(csv).split(",")

    ids = []
    for tok in tokens:
        if tok in (None, "", "null", "None"):
            continue
        s = str(tok).strip()
        for m in re.findall(r"\d+", s):  # tolerate '64/' etc.
            try:
                ids.append(int(m))
            except Exception:
                pass

    return sorted(set(ids))


def _ordinal(n: int) -> str:
    if n is None:
        return ""
    n = int(n)
    if 10 <= (n % 100) <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


# --------------------- Canonical Snag Logic (shared across ALL chart APIs) ---------------------

REJECTED_STATUSES = ("rejected_by_checker", "rejected_by_supervisor", "rejected")


def _q_status_any(field_path: str, values):
    q = Q()
    for v in values:
        q |= Q(**{f"{field_path}__iexact": v})
    return q


def _rejected_q(field_path: str = "status"):
    return _q_status_any(field_path, REJECTED_STATUSES)


def _annotate_snag_flags_on_items(items_qs):
    """
    Adds:
      - ever_rejected: item ever had rejected submission
      - has_closed_sub: item has ANY submission with checked_at or completed status
      - latest_status/latest_checked_at/latest_maker_at/latest_attempts
    """
    latest_sub = (
        ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
        .order_by("-created_at", "-id")
    )

    ever_rejected = Exists(
        ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
            _rejected_q("status")
        )
    )

    has_closed_sub = Exists(
        ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
            Q(checked_at__isnull=False) | Q(status__iexact="completed")
        )
    )

    return items_qs.annotate(
        ever_rejected=ever_rejected,
        has_closed_sub=has_closed_sub,
        latest_status=Subquery(latest_sub.values("status")[:1]),
        latest_checked_at=Subquery(latest_sub.values("checked_at")[:1]),
        latest_maker_at=Subquery(latest_sub.values("maker_at")[:1]),
        latest_attempts=Subquery(latest_sub.values("attempts")[:1]),
    )


def _is_completed_q_on_items():
    """
    Requires items_qs already annotated by _annotate_snag_flags_on_items.
    """
    return (
        Q(latest_checked_at__isnull=False)
        | Q(has_closed_sub=True)
        | Q(latest_status__iexact="completed")
        | Q(status__iexact="completed")
    )


def _snag_items_only(items_qs):
    """
    Filter items to only Snag Points (ever rejected).
    """
    items_qs = _annotate_snag_flags_on_items(items_qs)
    return items_qs.filter(ever_rejected=True)


def _annotate_snag_flags_on_submissions(sub_qs):
    """
    Adds:
      - is_snag_item: the related item ever had a rejected submission
      - item_is_completed: the related item is completed (checked_at/completed/item-status)
    Works even when sub_qs is ChecklistItemSubmission queryset.
    """
    is_snag_item = Exists(
        ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("checklist_item_id")).filter(
            _rejected_q("status")
        )
    )

    item_has_closed_sub = Exists(
        ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("checklist_item_id")).filter(
            Q(checked_at__isnull=False) | Q(status__iexact="completed")
        )
    )

    return sub_qs.annotate(
        is_snag_item=is_snag_item,
        item_has_closed_sub=item_has_closed_sub,
        item_is_completed=Case(
            When(
                Q(checklist_item__status__iexact="completed") | Q(item_has_closed_sub=True),
                then=V(True),
            ),
            default=V(False),
            output_field=BooleanField(),
        ),
    )


# --------------------- Mini Dashboard ---------------------


def _parse_project_ids(request):
    """
    Supports:
      ?project_id=118
      ?project_ids=118,119
      ?project_ids=118&project_ids=119
    Returns list[int]
    """
    qp = request.query_params

    # preferred single param
    raw_single = qp.get("project_id")
    if raw_single not in (None, "", "null", "None"):
        try:
            return [int(str(raw_single).strip())]
        except Exception:
            return []

    raw = qp.get("project_ids")
    if raw not in (None, "", "null", "None"):
        parts = [x.strip() for x in str(raw).split(",") if x.strip()]
        out = []
        for p in parts:
            try:
                out.append(int(p))
            except Exception:
                pass
        return out

    # repeated params
    raw_list = qp.getlist("project_ids")
    out = []
    for x in raw_list:
        if x in (None, "", "null", "None"):
            continue
        try:
            out.append(int(str(x).strip()))
        except Exception:
            pass
    return out


def _ordinal(n):
    """
    Floor label helper (best effort).
    """
    if n is None:
        return None
    try:
        n = int(n)
    except Exception:
        return str(n)
    if 10 <= (n % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _safe_param(params, key):
    v = params.get(key)
    if v in (None, "", "null", "None"):
        return None
    return v


def _stage_unlock_payload(project_id, params):
    """
    ✅ Forms unlock ke liye:
    - global: project-level (ignores flat-wise flow)
    - scoped: current filters ke scope me
    """

    # ----------------------------
    # Base QS (global) - project + optional phase only
    # ----------------------------
    stage_qs_global = (
        StageHistory.objects
        .filter(project=project_id)
        .exclude(stage__isnull=True)
        .exclude(flat__isnull=True)
    )

    phase_id = _safe_param(params, "phase_id")
    if phase_id is not None:
        stage_qs_global = stage_qs_global.filter(phase_id=phase_id)

    # ----------------------------
    # Scoped QS (applied filters)
    # ----------------------------
    stage_qs_scoped = stage_qs_global

    # StageHistory fields mapping
    # query param -> StageHistory field
    stage_filter_map = {
        "building_id": "building",
        "zone_id": "zone",
        "flat_id": "flat",
        "room_id": "room",
    }

    scoped_filters_echo = {"project_id": project_id}
    if phase_id is not None:
        scoped_filters_echo["phase_id"] = phase_id

    for qp_key, sh_field in stage_filter_map.items():
        v = _safe_param(params, qp_key)
        if v is not None:
            stage_qs_scoped = stage_qs_scoped.filter(**{sh_field: v})
            scoped_filters_echo[qp_key] = v

    def summarize(qs):
        # reached = koi bhi row (history me stage touch hua)
        reached_rows = list(
            qs.values("stage").annotate(
                units=Count("flat", distinct=True),
                last_started_at=Max("started_at"),
                last_completed_at=Max("completed_at"),
            )
        )

        # current = is_current=True
        current_rows = list(
            qs.filter(is_current=True).values("stage").annotate(
                units=Count("flat", distinct=True),
                last_started_at=Max("started_at"),
            )
        )

        reached_stage_ids = [int(r["stage"]) for r in reached_rows if r.get("stage") is not None]
        current_stage_ids = [int(r["stage"]) for r in current_rows if r.get("stage") is not None]

        # latest stage (by started_at) helper
        latest_current_stage_id = (
            qs.filter(is_current=True)
            .order_by("-started_at")
            .values_list("stage", flat=True)
            .first()
        )
        latest_reached_stage_id = (
            qs.order_by("-started_at")
            .values_list("stage", flat=True)
            .first()
        )

        # stage-wise buckets (useful for UI/debug)
        reached_by_stage = []
        for r in sorted(reached_rows, key=lambda x: (x.get("stage") is None, x.get("stage") or 0)):
            reached_by_stage.append(
                {
                    "stage_id": r.get("stage"),
                    "units": int(r.get("units") or 0),
                    "last_started_at": r.get("last_started_at"),
                    "last_completed_at": r.get("last_completed_at"),
                }
            )

        current_by_stage = []
        for r in sorted(current_rows, key=lambda x: (x.get("stage") is None, x.get("stage") or 0)):
            current_by_stage.append(
                {
                    "stage_id": r.get("stage"),
                    "units": int(r.get("units") or 0),
                    "last_started_at": r.get("last_started_at"),
                }
            )

        return {
            "reached_stage_ids": reached_stage_ids,
            "current_stage_ids": current_stage_ids,
            "reached_by_stage": reached_by_stage,
            "current_units_by_stage": current_by_stage,
            "latest_current_stage_id": latest_current_stage_id,
            "latest_reached_stage_id": latest_reached_stage_id,
        }

    return {
        "global": {
            "scope": {
                "project_id": project_id,
                **({"phase_id": phase_id} if phase_id is not None else {}),
            },
            **summarize(stage_qs_global),
        },
        "scoped": {
            "scope": scoped_filters_echo,
            **summarize(stage_qs_scoped),
        },
        "note": (
            "FORMS: use stage_unlock.global.* (global is project-level). "
            "Map stage_id -> stage_sequence via project-stage info API, "
            "then unlock forms for all sequences <= max reached."
        ),
    }


class MiniDashboardAPIView(APIView):
    """
    Mini dashboard API + ✅ stage_unlock (forms workflow ke liye)

    GET /checklists/stats/mini-dashboard/?project_id=108&building_id=1&stage_id=12&unit_status=pending

    Output:
      - summary: total_units + pending/in_progress/work_done/completed
      - floors: floor-wise units list with status + has_alert(red dot)
      - stage_unlock: global + scoped stage reach/current (forms unlock)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params

        # ---- project_id required (single only) ----
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response({"detail": "project_id is required."}, status=400)
        if len(project_ids) != 1:
            return Response({"detail": "mini-dashboard supports single project_id only."}, status=400)

        project_id = project_ids[0]

        # ---- base queryset: Checklist (unit = flat_id) ----
        qs = Checklist.objects.filter(project_id=project_id).exclude(flat_id__isnull=True)

        # optional filters (same keys as your system)
        for key in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
        ):
            v = _safe_param(params, key)
            if v is not None:
                qs = qs.filter(**{key: v})

        df = _safe_param(params, "date_from")
        dt = _safe_param(params, "date_to")
        if df:
            qs = qs.filter(created_at__date__gte=df)
        if dt:
            qs = qs.filter(created_at__date__lte=dt)

        # ---- per unit aggregation (rollup multiple checklists under same unit) ----
        unit_rows = list(
            qs.values("flat_id", "level_id").annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status__iexact="completed")),
                wip=Count("id", filter=Q(status__iexact="work_in_progress")),
                inprog=Count("id", filter=Q(status__iexact="in_progress")),
            )
        )

        # ---- red-dot / alert unit ids (from submissions) ----
        sub_qs = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__project_id=project_id
        ).exclude(checklist_item__checklist__flat_id__isnull=True)

        # apply same filters on submission side
        for key in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
        ):
            v = _safe_param(params, key)
            if v is not None:
                sub_qs = sub_qs.filter(**{f"checklist_item__checklist__{key}": v})

        if df:
            sub_qs = sub_qs.filter(created_at__date__gte=df)
        if dt:
            sub_qs = sub_qs.filter(created_at__date__lte=dt)

        alert_flat_ids = set(
            sub_qs.filter(
                Q(status__iexact="rejected_by_supervisor")
                | Q(status__iexact="rejected_by_checker")
                | Q(attempts__gt=1)
            )
            .values_list("checklist_item__checklist__flat_id", flat=True)
            .distinct()
        )

        # ---- classify unit status ----
        def unit_status(r):
            total = int(r["total"] or 0)
            completed = int(r["completed"] or 0)
            wip = int(r["wip"] or 0)
            inprog = int(r["inprog"] or 0)

            if total > 0 and completed == total:
                return "completed"
            if wip > 0:
                return "work_done"
            if inprog > 0:
                return "in_progress"
            return "pending"

        # ---- build summary + floor buckets ----
        summary = {"total_units": 0, "pending": 0, "in_progress": 0, "work_done": 0, "completed": 0}
        units_by_floor = defaultdict(list)

        for r in unit_rows:
            flat_id = int(r["flat_id"])
            lvl = r["level_id"]
            st = unit_status(r)

            summary["total_units"] += 1
            summary[st] += 1

            units_by_floor[lvl].append(
                {
                    "unit_id": flat_id,
                    "unit_label": str(flat_id),  # later: project-service se actual unit_no label
                    "status": st,
                    "has_alert": flat_id in alert_flat_ids,
                }
            )

        # optional filter for grid (Status dropdown)
        grid_status = (params.get("unit_status") or "").strip().lower()
        if grid_status in ("pending", "in_progress", "work_done", "completed"):
            for lvl in list(units_by_floor.keys()):
                units_by_floor[lvl] = [u for u in units_by_floor[lvl] if u["status"] == grid_status]

        # ---- floors output (sorted top floor first) ----
        floors_out = []
        for lvl in sorted(units_by_floor.keys(), key=lambda x: (x is None, -(x or 0))):
            units = units_by_floor[lvl]
            units.sort(key=lambda u: u["unit_id"])
            floors_out.append(
                {
                    "floor_id": lvl,
                    "floor_label": _ordinal(lvl) if lvl is not None else None,
                    "units": units,
                }
            )

        # echo filters
        filters_echo = {"project_id": project_id}
        for k in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
            "date_from",
            "date_to",
            "unit_status",
        ):
            v = _safe_param(params, k)
            if v is not None:
                filters_echo[k] = v

        # ✅ NEW: stage_unlock (forms)
        stage_unlock = _stage_unlock_payload(project_id, params)

        payload = {
            "project_id": project_id,
            "filters": filters_echo,
            "summary": summary,
            "floors": floors_out,
            "stage_unlock": stage_unlock,  # ✅ add this
        }

        return Response(MiniDashboardSerializer(payload).data)



"""

class MiniDashboardAPIView(APIView):
    Mini dashboard API (exact screenshot data)

    GET /checklists/stats/mini-dashboard/?project_id=108&building_id=1&stage_id=12&unit_status=pending

    Output:
      - summary: total_units + pending/in_progress/work_done/completed
      - floors: floor-wise units list with status + has_alert(red dot)
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params

        # ---- project_id required (single only) ----
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response({"detail": "project_id is required."}, status=400)
        if len(project_ids) != 1:
            return Response({"detail": "mini-dashboard supports single project_id only."}, status=400)

        project_id = project_ids[0]

        # ---- base queryset: Checklist (unit = flat_id) ----
        qs = Checklist.objects.filter(project_id=project_id).exclude(flat_id__isnull=True)

        # optional filters (same keys as your system)
        for key in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
        ):
            v = params.get(key)
            if v not in (None, "", "null", "None"):
                qs = qs.filter(**{key: v})

        df = params.get("date_from")
        dt = params.get("date_to")
        if df:
            qs = qs.filter(created_at__date__gte=df)
        if dt:
            qs = qs.filter(created_at__date__lte=dt)

        # ---- per unit aggregation (rollup multiple checklists under same unit) ----
        unit_rows = list(
            qs.values("flat_id", "level_id").annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status__iexact="completed")),
                wip=Count("id", filter=Q(status__iexact="work_in_progress")),
                inprog=Count("id", filter=Q(status__iexact="in_progress")),
            )
        )

        # ---- red-dot / alert unit ids (from submissions) ----
        sub_qs = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__project_id=project_id
        ).exclude(checklist_item__checklist__flat_id__isnull=True)

        # apply same filters on submission side
        for key in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
        ):
            v = params.get(key)
            if v not in (None, "", "null", "None"):
                sub_qs = sub_qs.filter(**{f"checklist_item__checklist__{key}": v})

        if df:
            sub_qs = sub_qs.filter(created_at__date__gte=df)
        if dt:
            sub_qs = sub_qs.filter(created_at__date__lte=dt)

        alert_flat_ids = set(
            sub_qs.filter(
                Q(status__iexact="rejected_by_supervisor")
                | Q(status__iexact="rejected_by_checker")
                | Q(attempts__gt=1)
            )
            .values_list("checklist_item__checklist__flat_id", flat=True)
            .distinct()
        )

        # ---- classify unit status ----
        def unit_status(r):
            total = int(r["total"] or 0)
            completed = int(r["completed"] or 0)
            wip = int(r["wip"] or 0)
            inprog = int(r["inprog"] or 0)

            if total > 0 and completed == total:
                return "completed"
            if wip > 0:
                return "work_done"
            if inprog > 0:
                return "in_progress"
            return "pending"

        # ---- build summary + floor buckets ----
        summary = {"total_units": 0, "pending": 0, "in_progress": 0, "work_done": 0, "completed": 0}
        units_by_floor = defaultdict(list)

        for r in unit_rows:
            flat_id = int(r["flat_id"])
            lvl = r["level_id"]
            st = unit_status(r)

            summary["total_units"] += 1
            summary[st] += 1

            units_by_floor[lvl].append(
                {
                    "unit_id": flat_id,
                    "unit_label": str(flat_id),  # later: project-service se actual unit_no label
                    "status": st,
                    "has_alert": flat_id in alert_flat_ids,
                }
            )

        # optional filter for grid (Status dropdown)
        grid_status = (params.get("unit_status") or "").strip().lower()
        if grid_status in ("pending", "in_progress", "work_done", "completed"):
            for lvl in list(units_by_floor.keys()):
                units_by_floor[lvl] = [u for u in units_by_floor[lvl] if u["status"] == grid_status]

        # ---- floors output (sorted top floor first) ----
        floors_out = []
        for lvl in sorted(units_by_floor.keys(), key=lambda x: (x is None, -(x or 0))):
            units = units_by_floor[lvl]
            units.sort(key=lambda u: u["unit_id"])
            floors_out.append(
                {
                    "floor_id": lvl,
                    "floor_label": _ordinal(lvl) if lvl is not None else None,
                    "units": units,
                }
            )

        # echo filters
        filters_echo = {"project_id": project_id}
        for k in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
            "date_from",
            "date_to",
            "unit_status",
        ):
            v = params.get(k)
            if v not in (None, "", "null", "None"):
                filters_echo[k] = v

        payload = {
            "project_id": project_id,
            "filters": filters_echo,
            "summary": summary,
            "floors": floors_out,
        }

        return Response(MiniDashboardSerializer(payload).data)

"""

# --------------------- Main Stats ViewSet ---------------------

class StatsViewSet(ViewSet):
    """
    Project-wise analytics (strictly limited to given project_id(s)).
    Mandatory param: project_id (single or multi).
    """
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET"])
    def snags(self, request):
        params = request.query_params
        mode = (params.get("mode") or "strict").lower()

        # ---- PROJECT IDS (MANDATORY) ----
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400,
            )

        # Optional area for "snag_per_sqft"
        area_total_sqft = None
        try:
            if params.get("area_total_sqft") not in (None, "", "null", "None"):
                area_total_sqft = float(params.get("area_total_sqft"))
                if area_total_sqft <= 0:
                    area_total_sqft = None
        except Exception:
            area_total_sqft = None

        # ---- Base items strictly for given projects ----
        base_items_qs = ChecklistItem.objects.all()
        if not params.get("include_ignored"):
            base_items_qs = base_items_qs.filter(ignore_now=False)

        base_items_qs = _apply_item_filters(base_items_qs, params)
        base_items_qs = base_items_qs.filter(checklist__project_id__in=project_ids)
        base_items_qs = base_items_qs.annotate(project=F("checklist__project_id"))

        # ✅ canonical logic: only snag points (ever rejected)
        items_qs = _snag_items_only(base_items_qs)

        # ---- Snags inspected / not inspected ----
        if mode == "status":
            not_inspected_q = (
                Q(status__iexact="not_started")
                | Q(status__iexact="pending_for_inspector")
                | Q(status__iexact="tetmpory_inspctor")
            )
            agg = (
                items_qs.values("project")
                .annotate(
                    total=Count("id"),
                    not_inspected=Count("id", filter=not_inspected_q),
                )
                .annotate(inspected=F("total") - F("not_inspected"))
                .order_by("project")
            )
        else:
            inspected_exists = Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    Q(inspector_photo__isnull=False) | Q(extra_images__who_did="inspector")
                )
            )
            items_qs2 = items_qs.annotate(inspected_flag=inspected_exists)
            agg = (
                items_qs2.values("project")
                .annotate(
                    total=Count("id"),
                    inspected=Sum(
                        Case(
                            When(inspected_flag=True, then=1),
                            default=0,
                            output_field=IntegerField(),
                        )
                    ),
                )
                .annotate(not_inspected=F("total") - F("inspected"))
                .order_by("project")
            )

        # ---- Submissions queryset (project-limited) ----
        sub_qs = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__project_id__in=project_ids
        )
        sub_qs = _apply_submission_filters(sub_qs, params)

        # ✅ canonical logic: keep submissions only for snag points
        sub_qs = _annotate_snag_flags_on_submissions(sub_qs).filter(is_snag_item=True)

        # ---- KPI totals (project-level) ----
        desgrag_by_repairer = (
            sub_qs.filter(maker_at__isnull=False)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project")
            .annotate(c=Count("id"))
        )
        desgrag_by_repairer_map = {r["project"]: r["c"] for r in desgrag_by_repairer}

        checked_by_reviewer = (
            sub_qs.filter(supervised_at__isnull=False)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project")
            .annotate(c=Count("id"))
        )
        checked_by_reviewer_map = {r["project"]: r["c"] for r in checked_by_reviewer}

        inspector_involved = sub_qs.filter(
            Q(inspector_photo__isnull=False) | Q(extra_images__who_did="inspector")
        )
        resnag_times = (
            inspector_involved.annotate(project=F("checklist_item__checklist__project_id"))
            .annotate(
                extra_attempts=Case(
                    When(attempts__gt=1, then=F("attempts") - V(1)),
                    default=V(0),
                    output_field=IntegerField(),
                )
            )
            .values("project")
            .annotate(times=Sum("extra_attempts"))
        )
        resnag_times_map = {r["project"]: int(r["times"] or 0) for r in resnag_times}

        rejected_filter = _rejected_q("status")
        reviewer_rejected_times = (
            sub_qs.filter(rejected_filter)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project")
            .annotate(c=Count("id"))
        )
        reviewer_rejected_times_map = {r["project"]: r["c"] for r in reviewer_rejected_times}

        # keep your old offered logic as-is (this is not necessarily snag-only)
        offered_items = (
            base_items_qs.filter(status__iexact="pending_for_inspector")
            .values("project")
            .annotate(c=Count("id"))
        )
        offered_items_map = {r["project"]: r["c"] for r in offered_items}

        offered_but_rejected_map = reviewer_rejected_times_map.copy()

        # ---- Category & subcategory breakdowns (snag-only items) ----
        cat_totals_qs = items_qs.values("project", "checklist__category").annotate(c=Count("id"))
        cat_totals_map = {}
        for r in cat_totals_qs:
            pid, cat = r["project"], r["checklist__category"]
            if cat is None:
                continue
            cat_totals_map.setdefault(pid, {})
            cat_totals_map[pid][cat] = r["c"]

        by_cat_levels = {}
        for lvl in range(1, 7):
            lvl_field = f"checklist__category_level{lvl}"
            lvl_qs = (
                items_qs.exclude(**{f"{lvl_field}__isnull": True})
                .values("project", "checklist__category", lvl_field)
                .annotate(c=Count("id"))
            )
            for r in lvl_qs:
                pid, cat, sub = r["project"], r["checklist__category"], r[lvl_field]
                if cat is None or sub is None:
                    continue
                by_cat_levels.setdefault(pid, {})
                by_cat_levels[pid].setdefault(cat, {})
                level_key = f"level{lvl}"
                by_cat_levels[pid][cat].setdefault(level_key, {})
                by_cat_levels[pid][cat][level_key][sub] = r["c"]

        # ---- Lifecycle buckets (mutually exclusive) ----
        items_flagged = items_qs.annotate(
            sub_closed=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    Q(checked_at__isnull=False) | Q(status__iexact="completed")
                )
            ),
            sub_supervised=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    supervised_at__isnull=False
                )
            ),
            sub_maker_started=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    maker_at__isnull=False
                )
            ),
            sub_pending_maker=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    status__iexact="Pending for Maker"
                )
            ),
        )

        closed_cond = Q(sub_closed=True) | Q(status__iexact="completed")
        reviewed_cond = Q(sub_supervised=True) & ~closed_cond
        repaired_cond = Q(sub_maker_started=True) & ~Q(sub_supervised=True) & ~closed_cond
        rip_cond = (
            (
                Q(sub_pending_maker=True)
                | Q(status__iexact="pending_for_maker")
                | Q(status__iexact="tetmpory_Maker")
            )
            & ~Q(sub_maker_started=True)
            & ~Q(sub_supervised=True)
            & ~closed_cond
        )

        status_agg = (
            items_flagged.values("project")
            .annotate(
                total=Count("id"),
                repair_in_progress=Sum(
                    Case(When(rip_cond, then=1), default=0, output_field=IntegerField())
                ),
                repaired=Sum(
                    Case(When(repaired_cond, then=1), default=0, output_field=IntegerField())
                ),
                reviewed=Sum(
                    Case(When(reviewed_cond, then=1), default=0, output_field=IntegerField())
                ),
                closed=Sum(
                    Case(When(closed_cond, then=1), default=0, output_field=IntegerField())
                ),
            )
        )
        status_map = {
            r["project"]: {
                "repair_in_progress": r["repair_in_progress"],
                "repaired": r["repaired"],
                "reviewed": r["reviewed"],
                "closed": r["closed"],
            }
            for r in status_agg
        }

        # ---- Category totals where submissions > 1 + Top-5 by subcategory ----
        sub_count_sq = (
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id")
            .annotate(ct=Count("id"))
            .values("ct")[:1]
        )
        items_subcounted = items_qs.annotate(submissions_count=Coalesce(Subquery(sub_count_sq), V(0)))
        multi_items = items_subcounted.filter(submissions_count__gt=1)

        cat_multi_totals_qs = multi_items.values("project", "checklist__category").annotate(c=Count("id"))
        cat_multi_totals_map = {}
        for r in cat_multi_totals_qs:
            pid, cat, cnt = r["project"], r["checklist__category"], r["c"]
            if cat is None:
                continue
            cat_multi_totals_map.setdefault(pid, {})
            cat_multi_totals_map[pid][cat] = cnt

        try:
            top_level = int(params.get("top_level") or 1)
        except Exception:
            top_level = 1
        if top_level < 1 or top_level > 6:
            top_level = 1

        lvl_field = f"checklist__category_level{top_level}"
        cat_multi_top_qs = (
            multi_items.exclude(**{f"{lvl_field}__isnull": True})
            .values("project", "checklist__category", lvl_field)
            .annotate(c=Count("id"))
        )
        cat_multi_top5_map = {}
        for r in cat_multi_top_qs:
            pid, cat, sub, cnt = r["project"], r["checklist__category"], r[lvl_field], r["c"]
            if cat is None or sub is None:
                continue
            cat_multi_top5_map.setdefault(pid, {})
            cat_multi_top5_map[pid].setdefault(cat, [])
            cat_multi_top5_map[pid][cat].append((sub, int(cnt)))

        for pid, per_cat in cat_multi_top5_map.items():
            for cat, pairs in per_cat.items():
                per_cat[cat] = sorted(pairs, key=lambda t: (-t[1], t[0]))[:5]

        # ---- Stage-wise unit status (Inspector / Maker / Supervisor) ----
        sub_count_sq_stage = (
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id")
            .annotate(ct=Count("id"))
            .values("ct")[:1]
        )

        items_stage_flagged = items_qs.annotate(
            stage_id=F("checklist__stage_id"),
            unit_key=Concat(
                Cast(Coalesce(F("checklist__flat_id"), V(0)), output_field=CharField()),
                V(":", output_field=CharField()),
                Cast(Coalesce(F("checklist__room_id"), V(0)), output_field=CharField()),
                V(":", output_field=CharField()),
                Cast(Coalesce(F("checklist__zone_id"), V(0)), output_field=CharField()),
                output_field=CharField(),
            ),
            submissions_count=Coalesce(Subquery(sub_count_sq_stage), V(0)),
            has_closed_sub=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    Q(checked_at__isnull=False) | Q(status__iexact="completed")
                )
            ),
            item_closed_flag=Case(
                When(status__iexact="completed", then=1),
                default=0,
                output_field=IntegerField(),
            ),
            has_maker_progress=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    maker_at__isnull=False
                )
            ),
            maker_wait_item=Case(
                When(status__iexact="pending_for_maker", then=1),
                When(status__iexact="tetmpory_Maker", then=1),
                default=0,
                output_field=IntegerField(),
            ),
            maker_wait_sub=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    status__iexact="Pending for Maker"
                )
            ),
            has_supervised_progress=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    supervised_at__isnull=False
                )
            ),
            supervisor_wait_item=Case(
                When(status__iexact="pending_for_supervisor", then=1),
                default=0,
                output_field=IntegerField(),
            ),
            supervisor_wait_sub=Exists(
                ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk")).filter(
                    status__iexact="pending_supervisor"
                )
            ),
            inspector_wait_item=Case(
                When(status__iexact="not_started", then=1),
                When(status__iexact="pending_for_inspector", then=1),
                When(status__iexact="tetmpory_inspctor", then=1),
                default=0,
                output_field=IntegerField(),
            ),
            checklist_wip=Case(
                When(checklist__status__iexact="work_in_progress", then=1),
                default=0,
                output_field=IntegerField(),
            ),
        )

        stage_unit_agg = (
            items_stage_flagged.values("project", "stage_id", "unit_key")
            .annotate(
                any_closed_sub=Sum(
                    Case(When(has_closed_sub=True, then=1), default=0, output_field=IntegerField())
                ),
                any_closed_item=Sum("item_closed_flag"),
                any_maker_progress=Sum(
                    Case(When(has_maker_progress=True, then=1), default=0, output_field=IntegerField())
                ),
                any_maker_wait=Sum("maker_wait_item")
                + Sum(Case(When(maker_wait_sub=True, then=1), default=0, output_field=IntegerField())),
                any_supervised_progress=Sum(
                    Case(
                        When(has_supervised_progress=True, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                any_supervisor_wait=Sum("supervisor_wait_item")
                + Sum(Case(When(supervisor_wait_sub=True, then=1), default=0, output_field=IntegerField())),
                any_inspector_wait=Sum("inspector_wait_item"),
                sum_submissions=Sum("submissions_count"),
                any_checklist_wip=Sum("checklist_wip"),
            )
            .values(
                "project",
                "stage_id",
                "any_closed_sub",
                "any_closed_item",
                "any_maker_progress",
                "any_maker_wait",
                "any_supervised_progress",
                "any_supervisor_wait",
                "any_inspector_wait",
                "sum_submissions",
                "any_checklist_wip",
            )
        )

        inspector_stage_map = {}
        maker_stage_map = {}
        supervisor_stage_map = {}

        def bump(bucket_map, pid, sid, key):
            bucket_map.setdefault(pid, {}).setdefault(
                sid, {"pending": 0, "work_in_progress": 0, "completed": 0}
            )
            bucket_map[pid][sid][key] += 1

        for r in stage_unit_agg:
            pid = r["project"]
            sid = r["stage_id"]
            if sid is None:
                continue

            closed = (r["any_closed_sub"] > 0) or (r["any_closed_item"] > 0)

            # Inspector classification (precedence)
            if closed:
                bump(inspector_stage_map, pid, sid, "completed")
            elif (r["any_checklist_wip"] or 0) > 0 and (r["sum_submissions"] or 0) > 1:
                bump(inspector_stage_map, pid, sid, "pending")
            elif (r["any_maker_progress"] or 0) > 0:
                bump(inspector_stage_map, pid, sid, "work_in_progress")
            elif (r["any_inspector_wait"] or 0) > 0:
                bump(inspector_stage_map, pid, sid, "pending")
            else:
                bump(inspector_stage_map, pid, sid, "pending")

            # Maker classification
            if closed:
                bump(maker_stage_map, pid, sid, "completed")
            elif (r["any_maker_progress"] or 0) > 0:
                bump(maker_stage_map, pid, sid, "work_in_progress")
            elif (r["any_maker_wait"] or 0) > 0:
                bump(maker_stage_map, pid, sid, "pending")
            else:
                bump(maker_stage_map, pid, sid, "pending")

            # Supervisor classification
            if closed:
                bump(supervisor_stage_map, pid, sid, "completed")
            elif (r["any_supervised_progress"] or 0) > 0:
                bump(supervisor_stage_map, pid, sid, "work_in_progress")
            elif (r["any_supervisor_wait"] or 0) > 0:
                bump(supervisor_stage_map, pid, sid, "pending")
            else:
                bump(supervisor_stage_map, pid, sid, "pending")

        # ---- Multi-submission items grouped by user (project-wise) ----
        sub_count_sq_users = (
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id")
            .annotate(ct=Count("id"))
            .values("ct")[:1]
        )
        items_with_multi = (
            items_qs.annotate(submissions_count=Coalesce(Subquery(sub_count_sq_users), V(0)))
            .filter(submissions_count__gt=1)
            .values_list("id", flat=True)
        )

        pairs = set()
        for row in (
            ChecklistItemSubmission.objects.filter(checklist_item_id__in=items_with_multi).values(
                "checklist_item_id",
                "checklist_item__checklist__project_id",
                "maker_id",
                "supervisor_id",
                "checker_id",
            )
        ):
            pid = row["checklist_item__checklist__project_id"]
            iid = row["checklist_item_id"]
            for role_field in ("maker_id", "supervisor_id", "checker_id"):
                uid = row[role_field]
                if uid:
                    pairs.add((pid, uid, iid))

        by_project_user = defaultdict(int)
        for pid, uid, iid in pairs:
            by_project_user[(pid, uid)] += 1

        try:
            top_users = int(params.get("top_users") or 0)
        except Exception:
            top_users = 0

        multi_by_user_map = defaultdict(list)
        for (pid, uid), cnt in by_project_user.items():
            multi_by_user_map[pid].append({"user_id": uid, "items_count": int(cnt)})

        for pid, arr in multi_by_user_map.items():
            arr.sort(key=lambda x: (-x["items_count"], x["user_id"]))
            if top_users and top_users > 0:
                multi_by_user_map[pid] = arr[:top_users]

        # ---- Units progress (via StageHistory if available) ----
        units_progress_map = {
            pid: {"raised_by_inspector": 0, "verification_completed": 0, "handover_given": 0}
            for pid in project_ids
        }

        if HAS_STAGE_HISTORY and StageHistory is not None:
            sh_qs = StageHistory.objects.filter(project__in=project_ids)
            sh_qs = _apply_stage_filters(sh_qs, params)
            sh_qs = sh_qs.annotate(
                unit_key=Concat(
                    Cast(Coalesce(F("flat"), V(0)), output_field=CharField()),
                    V(":", output_field=CharField()),
                    Cast(Coalesce(F("room"), V(0)), output_field=CharField()),
                    V(":", output_field=CharField()),
                    Cast(Coalesce(F("zone"), V(0)), output_field=CharField()),
                    output_field=CharField(),
                )
            )

            raised_qs = sh_qs.filter(status__iexact="started").values("project").annotate(
                c=Count("unit_key", distinct=True)
            )
            for r in raised_qs:
                units_progress_map[r["project"]]["raised_by_inspector"] = r["c"]

            ver_qs = sh_qs.filter(status__iexact="completed").values("project").annotate(
                c=Count("unit_key", distinct=True)
            )
            for r in ver_qs:
                units_progress_map[r["project"]]["verification_completed"] = r["c"]

            ho_qs = sh_qs.filter(Q(crm_hoto=True) | Q(crm_completed_by__isnull=False)).values(
                "project"
            ).annotate(c=Count("unit_key", distinct=True))
            for r in ho_qs:
                units_progress_map[r["project"]]["handover_given"] = r["c"]

        # ---- Build response ----
        def pct(n, d):
            return round((float(n) * 100.0 / float(d)), 2) if d else 0.0

        rows = []
        for row in agg:
            pid = row["project"]
            total = int(row["total"] or 0)
            inspected = int(row["inspected"] or 0)
            not_inspected = int(row["not_inspected"] or 0)

            # category payload
            cat_section = []
            proj_cat_totals = cat_totals_map.get(pid, {})
            proj_cat_levels = by_cat_levels.get(pid, {})
            cats = set(proj_cat_totals.keys()) | set(proj_cat_levels.keys())

            for cat in sorted(cats):
                levels_payload = {}
                for lvl in range(1, 7):
                    level_key = f"level{lvl}"
                    sub_map = proj_cat_levels.get(cat, {}).get(level_key, {})
                    if sub_map:
                        levels_payload[level_key] = [
                            {"id": sid, "count": int(cnt)}
                            for sid, cnt in sorted(sub_map.items(), key=lambda t: t[0])
                        ]
                cat_section.append(
                    {
                        "category_id": cat,
                        "snags": int(proj_cat_totals.get(cat, 0)),
                        "subcategories": levels_payload,
                    }
                )

            s_map = status_map.get(
                pid, {"repair_in_progress": 0, "repaired": 0, "reviewed": 0, "closed": 0}
            )

            proj_multi_totals = cat_multi_totals_map.get(pid, {}) or {}
            proj_multi_top5 = cat_multi_top5_map.get(pid, {}) or {}

            multi_totals_list = [
                {"category_id": cat, "count": int(cnt)}
                for cat, cnt in sorted(proj_multi_totals.items(), key=lambda t: t[0])
            ]

            multi_top5_list = []
            for cat in sorted(proj_multi_top5.keys()):
                top5_pairs = proj_multi_top5[cat]
                multi_top5_list.append(
                    {
                        "category_id": cat,
                        "level_used": top_level,
                        "top5": [{"subcategory_id": sid, "count": c} for sid, c in top5_pairs],
                    }
                )

            inspector_stage_rows = [
                {
                    "stage_id": sid,
                    "pending": int(v.get("pending", 0)),
                    "work_in_progress": int(v.get("work_in_progress", 0)),
                    "completed": int(v.get("completed", 0)),
                }
                for sid, v in (inspector_stage_map.get(pid, {}) or {}).items()
            ]
            inspector_stage_rows.sort(key=lambda x: x["stage_id"])

            maker_stage_rows = [
                {
                    "stage_id": sid,
                    "pending": int(v.get("pending", 0)),
                    "work_in_progress": int(v.get("work_in_progress", 0)),
                    "completed": int(v.get("completed", 0)),
                }
                for sid, v in (maker_stage_map.get(pid, {}) or {}).items()
            ]
            maker_stage_rows.sort(key=lambda x: x["stage_id"])

            supervisor_stage_rows = [
                {
                    "stage_id": sid,
                    "pending": int(v.get("pending", 0)),
                    "work_in_progress": int(v.get("work_in_progress", 0)),
                    "completed": int(v.get("completed", 0)),
                }
                for sid, v in (supervisor_stage_map.get(pid, {}) or {}).items()
            ]
            supervisor_stage_rows.sort(key=lambda x: x["stage_id"])

            rows.append(
                {
                    "project_id": pid,
                    "snags_raised": total,
                    "snags_inspected": {
                        "count": inspected,
                        "percent": pct(inspected, total),
                        "mode": mode,
                    },
                    "snags_not_inspected": {
                        "count": not_inspected,
                        "percent": pct(not_inspected, total),
                    },
                    "snags_status": {
                        "repair_in_progress": {
                            "count": int(s_map["repair_in_progress"]),
                            "percent": pct(s_map["repair_in_progress"], total),
                        },
                        "repaired": {
                            "count": int(s_map["repaired"]),
                            "percent": pct(s_map["repaired"], total),
                        },
                        "reviewed": {
                            "count": int(s_map["reviewed"]),
                            "percent": pct(s_map["reviewed"], total),
                        },
                        "closed": {
                            "count": int(s_map["closed"]),
                            "percent": pct(s_map["closed"], total),
                        },
                    },
                    "category_wise": cat_section,
                    "category_multi_submissions": {
                        "level_used": top_level,
                        "totals": multi_totals_list,
                        "top5_by_category": multi_top5_list,
                    },
                    "inspector_stage_unit_status": inspector_stage_rows,
                    "maker_stage_unit_status": maker_stage_rows,
                    "supervisor_stage_unit_status": supervisor_stage_rows,
                    "kpis": {
                        "desgrag_by_repairer_count": int(desgrag_by_repairer_map.get(pid, 0)),
                        "checked_by_reviewer_count": int(checked_by_reviewer_map.get(pid, 0)),
                        "resnagged_times_by_inspector": int(resnag_times_map.get(pid, 0)),
                        "reviewer_rejected_times": int(reviewer_rejected_times_map.get(pid, 0)),
                        "offered_for_snagging_count": int(offered_items_map.get(pid, 0)),
                        "offered_but_rejected_count": int(offered_but_rejected_map.get(pid, 0)),
                        "snag_per_sqft": round(total / area_total_sqft, 4)
                        if (area_total_sqft and total)
                        else None,
                        "area_total_sqft_used": area_total_sqft if area_total_sqft else None,
                    },
                    "units_progress": units_progress_map.get(
                        pid,
                        {
                            "raised_by_inspector": 0,
                            "verification_completed": 0,
                            "handover_given": 0,
                        },
                    ),
                    "multi_submission_items_by_user": multi_by_user_map.get(pid, []),
                }
            )

        if len(project_ids) == 1:
            single_pid = project_ids[0]
            hit = next((r for r in rows if r["project_id"] == single_pid), None)
            if hit:
                return Response(ProjectStatsSerializer(hit).data)

            empty = {
                "project_id": single_pid,
                "snags_raised": 0,
                "snags_inspected": {"count": 0, "percent": 0.0, "mode": mode},
                "snags_not_inspected": {"count": 0, "percent": 0.0},
                "snags_status": {
                    "repair_in_progress": {"count": 0, "percent": 0.0},
                    "repaired": {"count": 0, "percent": 0.0},
                    "reviewed": {"count": 0, "percent": 0.0},
                    "closed": {"count": 0, "percent": 0.0},
                },
                "category_wise": [],
                "category_multi_submissions": {"level_used": 1, "totals": [], "top5_by_category": []},
                "inspector_stage_unit_status": [],
                "maker_stage_unit_status": [],
                "supervisor_stage_unit_status": [],
                "kpis": {
                    "desgrag_by_repairer_count": 0,
                    "checked_by_reviewer_count": 0,
                    "resnagged_times_by_inspector": 0,
                    "reviewer_rejected_times": 0,
                    "offered_for_snagging_count": 0,
                    "offered_but_rejected_count": 0,
                    "snag_per_sqft": None,
                    "area_total_sqft_used": None,
                },
                "units_progress": {
                    "raised_by_inspector": 0,
                    "verification_completed": 0,
                    "handover_given": 0,
                },
                "multi_submission_items_by_user": [],
            }
            return Response(ProjectStatsSerializer(empty).data)

        return Response({"projects": ProjectStatsSerializer(rows, many=True).data})

    # ✅ NEW ENDPOINT (NO CHANGE TO OLD RESPONSE SHAPE)
    # Counts SNAG POINTS strictly by "ever rejected_by_checker"
    @action(detail=False, methods=["GET"])
    def snagging_export(self, request):
        params = request.query_params

        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400,
            )

        items_qs = ChecklistItem.objects.all()
        if not params.get("include_ignored"):
            items_qs = items_qs.filter(ignore_now=False)

        items_qs = _apply_item_filters(items_qs, params)
        items_qs = items_qs.filter(checklist__project_id__in=project_ids)

        latest_sub = (
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
            .order_by("-created_at", "-id")
        )

        has_any_submission = Exists(
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
        )

        ever_rejected_by_checker = Exists(
            ChecklistItemSubmission.objects.filter(
                checklist_item_id=OuterRef("pk"),
                status__iexact="rejected_by_checker",
            )
        )

        items_qs = items_qs.annotate(
            has_any_submission=has_any_submission,
            ever_rejected_by_checker=ever_rejected_by_checker,
            latest_status=Subquery(latest_sub.values("status")[:1]),
            latest_attempts=Subquery(latest_sub.values("attempts")[:1]),
            latest_maker_at=Subquery(latest_sub.values("maker_at")[:1]),
            latest_checked_at=Subquery(latest_sub.values("checked_at")[:1]),
        )

        maker_queue = (
            Q(latest_status__iexact="Pending for Maker")
            | Q(latest_status__iexact="pending_for_maker")
            | Q(latest_status__iexact="rejected_by_checker")
        )
        checker_queue = Q(latest_status__iexact="pending_checker")

        is_completed = (
            Q(latest_status__iexact="completed")
            | Q(status__iexact="completed")
            | Q(latest_checked_at__isnull=False)
        )

        agg = (
            items_qs.values(
                "checklist_id",
                "checklist__name",
                "checklist__project_id",
                "checklist__building_id",
                "checklist__flat_id",
                "checklist__room_id",
                "checklist__zone_id",
                "checklist__stage_id",
            )
            .annotate(
                total_checkpoints=Count("id"),
                checker_completed=Sum(
                    Case(
                        When(has_any_submission=True, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                rejected_by_checker_total=Sum(
                    Case(
                        When(ever_rejected_by_checker=True, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                snag_open_total=Sum(
                    Case(
                        When(Q(ever_rejected_by_checker=True) & ~is_completed, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                maker_pending=Sum(
                    Case(
                        When(Q(ever_rejected_by_checker=True) & maker_queue & ~is_completed, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                maker_done=Sum(
                    Case(
                        When(
                            Q(ever_rejected_by_checker=True) & Q(latest_maker_at__isnull=False),
                            then=1,
                        ),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                checker_pending_after_maker=Sum(
                    Case(
                        When(Q(ever_rejected_by_checker=True) & checker_queue & ~is_completed, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                checker_done_after_maker=Sum(
                    Case(
                        When(Q(ever_rejected_by_checker=True) & is_completed, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                attempts_sum=Sum(
                    Case(
                        When(Q(ever_rejected_by_checker=True), then=Coalesce(F("latest_attempts"), V(0))),
                        default=V(0),
                        output_field=IntegerField(),
                    )
                ),
            )
            .order_by("checklist__project_id", "checklist_id")
        )

        out = []
        for r in agg:
            total_cp = int(r["total_checkpoints"] or 0)
            checker_done = int(r["checker_completed"] or 0)
            checker_pending = max(total_cp - checker_done, 0)

            out.append(
                {
                    "checklist_id": r["checklist_id"],
                    "checklist_name": r["checklist__name"],
                    "project_id": r["checklist__project_id"],
                    "building_id": r["checklist__building_id"],
                    "flat_id": r["checklist__flat_id"],
                    "room_id": r["checklist__room_id"],
                    "zone_id": r["checklist__zone_id"],
                    "stage_id": r["checklist__stage_id"],
                    "total_checkpoints": total_cp,
                    "checker_completed": checker_done,
                    "checker_pending": checker_pending,
                    "total_snag_points_open": int(r["snag_open_total"] or 0),
                    "rejected_by_checker_total": int(r["rejected_by_checker_total"] or 0),
                    "maker_done": int(r["maker_done"] or 0),
                    "maker_pending": int(r["maker_pending"] or 0),
                    "checker_done_after_maker": int(r["checker_done_after_maker"] or 0),
                    "checker_pending_after_maker": int(r["checker_pending_after_maker"] or 0),
                    "attempts_sum": int(r["attempts_sum"] or 0),
                }
            )

        return Response({"rows": out})


# --------------------- Deep Stats APIs ---------------------

class ProjectDeepStatsAPIView(APIView):
    """
    Deep stats:
      - question repeats (title-wise)
      - stage_location_matrix (StageHistory current stage per flat/room/zone) if StageHistory exists
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get("project_id")
        if not project_id:
            return Response({"detail": "project_id required"}, status=400)

        try:
            project_id = int(project_id)
        except ValueError:
            return Response({"detail": "invalid project_id"}, status=400)

        loc_filters = {}
        for key in ("building_id", "level_id", "flat_id", "room_id", "zone_id"):
            v = request.query_params.get(key)
            if v not in (None, "", "null", "None"):
                try:
                    loc_filters[key] = int(v)
                except ValueError:
                    pass

        question_repeats = self._build_question_repeat_stats(project_id, loc_filters)
        stage_location_matrix = self._build_stage_location_matrix(project_id, loc_filters)

        data = {
            "project_id": project_id,
            "question_repeats": question_repeats,
            "stage_location_matrix": stage_location_matrix,
        }
        ser = ProjectDeepStatsSerializer(data)
        return Response(ser.data)

    def _build_question_repeat_stats(self, project_id, loc_filters):
        # ✅ canonical logic: only snag points
        qs = _snag_items_only(ChecklistItem.objects.filter(checklist__project_id=project_id))

        for key, value in loc_filters.items():
            qs = qs.filter(**{f"checklist__{key}": value})

        rows = (
            qs.values(
                "title",
                "checklist_id",
                "checklist__name",
                "checklist__building_id",
                "checklist__level_id",
                "checklist__flat_id",
                "checklist__room_id",
                "checklist__zone_id",
            )
            .annotate(count=Count("id"))
            .filter(count__gt=1)
            .order_by("title")
        )

        per_question = OrderedDict()
        for r in rows:
            title = (r["title"] or "").strip()
            if not title:
                continue

            bucket = per_question.setdefault(
                title, {"question": title, "total_count": 0, "locations": []}
            )
            bucket["total_count"] += r["count"]
            bucket["locations"].append(
                {
                    "checklist_id": r["checklist_id"],
                    "checklist_name": r["checklist__name"],
                    "building_id": r["checklist__building_id"],
                    "level_id": r["checklist__level_id"],
                    "flat_id": r["checklist__flat_id"],
                    "room_id": r["checklist__room_id"],
                    "zone_id": r["checklist__zone_id"],
                    "count": r["count"],
                }
            )

        return list(per_question.values())

    def _build_stage_location_matrix(self, project_id, loc_filters):
        if not HAS_STAGE_HISTORY or StageHistory is None:
            return []

        qs = StageHistory.objects.filter(project=project_id, is_current=True)

        flat_id = loc_filters.get("flat_id")
        room_id = loc_filters.get("room_id")
        zone_id = loc_filters.get("zone_id")
        level_id = loc_filters.get("level_id")

        if flat_id is not None:
            qs = qs.filter(flat=flat_id)
        if room_id is not None:
            qs = qs.filter(room=room_id)
        if zone_id is not None:
            qs = qs.filter(zone=zone_id)
        if level_id is not None and hasattr(StageHistory, "level_id"):
            qs = qs.filter(level_id=level_id)

        qs = qs.order_by("stage", "flat", "room", "zone")

        out = []
        for sh in qs:
            out.append(
                {
                    "stage_id": getattr(sh, "stage", None),
                    "status": getattr(sh, "status", None),
                    "flat_id": getattr(sh, "flat", None),
                    "room_id": getattr(sh, "room", None),
                    "zone_id": getattr(sh, "zone", None),
                    "level_id": getattr(sh, "level_id", None) if hasattr(sh, "level_id") else None,
                    "started_at": getattr(sh, "started_at", None),
                    "completed_at": getattr(sh, "completed_at", None),
                }
            )
        return out


class QuestionHotspotStatsAPIView(APIView):
    """
    Deep question-wise stats.

    GET /checklists/stats/questions/?project_id=108&time_range=7d&limit=20&flat_id=5847&stage_id=12
    """
    permission_classes = [IsAuthenticated]

    def _get_since(self, time_range: str):
        now = timezone.now()
        if time_range == "1d":
            return now - timedelta(days=1)
        if time_range == "30d":
            return now - timedelta(days=30)
        if time_range == "90d":
            return now - timedelta(days=90)
        return now - timedelta(days=7)

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        time_range = request.query_params.get("time_range", "7d")
        try:
            limit = int(request.query_params.get("limit", 25))
        except Exception:
            limit = 25

        flat_id = request.query_params.get("flat_id")
        stage_id = request.query_params.get("stage_id")

        since = self._get_since(time_range)

        qs = (
            ChecklistItemSubmission.objects.select_related("checklist_item", "checklist_item__checklist")
            .filter(created_at__gte=since)
        )

        if project_id:
            qs = qs.filter(checklist_item__checklist__project_id=project_id)
        if flat_id:
            qs = qs.filter(checklist_item__checklist__flat_id=flat_id)
        if stage_id:
            qs = qs.filter(checklist_item__checklist__stage_id=stage_id)

        # ✅ canonical logic: only snag items
        qs = _annotate_snag_flags_on_submissions(qs).filter(is_snag_item=True)

        agg = (
            qs.values("checklist_item_id")
            .annotate(
                total_submissions=Count("id"),
                attempts_sum=Sum("attempts"),
                maker_count=Count("id", filter=Q(maker_id__isnull=False)),
                checker_count=Count("id", filter=Q(checker_id__isnull=False)),
                supervisor_count=Count("id", filter=Q(supervisor_id__isnull=False)),
                distinct_flats=Count("checklist_item__checklist__flat_id", distinct=True),
                distinct_stages=Count("checklist_item__checklist__stage_id", distinct=True),
            )
            .order_by("-total_submissions")[:limit]
        )

        item_ids = [row["checklist_item_id"] for row in agg]

        items = ChecklistItem.objects.filter(id__in=item_ids).select_related("checklist")

        items_map = {}
        for item in items:
            chk = item.checklist
            items_map[item.id] = {
                "text": item.title,
                "checklist_id": chk.id if chk else None,
                "checklist_name": chk.name if chk else None,
                "project_id": getattr(chk, "project_id", None),
                "flat_id": getattr(chk, "flat_id", None),
                "stage_id": getattr(chk, "stage_id", None),
                "building_id": getattr(chk, "building_id", None),
                "zone_id": getattr(chk, "zone_id", None),
                "room_id": getattr(chk, "room_id", None),
                "level_id": getattr(chk, "level_id", None),
                "purpose_id": getattr(chk, "purpose_id", None),
                "phase_id": getattr(chk, "phase_id", None),
                "category": getattr(chk, "category", None),
            }

        flat_breakdown = (
            qs.filter(checklist_item_id__in=item_ids)
            .values("checklist_item_id", "checklist_item__checklist__flat_id")
            .annotate(count=Count("id"))
        )

        flats_map = {}
        for row in flat_breakdown:
            item_id = row["checklist_item_id"]
            flat_val = row["checklist_item__checklist__flat_id"]
            if flat_val is None:
                continue
            flats_map.setdefault(item_id, []).append({"flat_id": flat_val, "count": row["count"]})

        for item_id, rows in flats_map.items():
            rows.sort(key=lambda x: x["count"], reverse=True)

        stage_breakdown = (
            qs.filter(checklist_item_id__in=item_ids)
            .values("checklist_item_id", "checklist_item__checklist__stage_id")
            .annotate(count=Count("id"))
        )

        stages_map = {}
        for row in stage_breakdown:
            item_id = row["checklist_item_id"]
            stage_val = row["checklist_item__checklist__stage_id"]
            if stage_val is None:
                continue
            stages_map.setdefault(item_id, []).append({"stage_id": stage_val, "count": row["count"]})

        questions = []
        for row in agg:
            item_id = row["checklist_item_id"]
            meta = items_map.get(item_id, {})

            questions.append(
                {
                    "item_id": item_id,
                    "question": meta.get("text", ""),
                    "checklist_id": meta.get("checklist_id"),
                    "checklist_name": meta.get("checklist_name"),
                    "project_id": meta.get("project_id"),
                    "flat_id": meta.get("flat_id"),
                    "stage_id": meta.get("stage_id"),
                    "building_id": meta.get("building_id"),
                    "zone_id": meta.get("zone_id"),
                    "room_id": meta.get("room_id"),
                    "level_id": meta.get("level_id"),
                    "purpose_id": meta.get("purpose_id"),
                    "phase_id": meta.get("phase_id"),
                    "category": meta.get("category"),
                    "total_submissions": row["total_submissions"] or 0,
                    "attempts": row["attempts_sum"] or 0,
                    "maker_count": row["maker_count"] or 0,
                    "checker_count": row["checker_count"] or 0,
                    "supervisor_count": row["supervisor_count"] or 0,
                    "distinct_flats": row["distinct_flats"] or 0,
                    "distinct_stages": row["distinct_stages"] or 0,
                    "top_flats": flats_map.get(item_id, [])[:3],
                    "by_stage": stages_map.get(item_id, []),
                }
            )

        return Response(
            {
                "project_id": project_id,
                "time_range": time_range,
                "limit": limit,
                "question_hotspots": questions,
            }
        )








import logging
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import OuterRef, Subquery, Q
from django.db.models.functions import Coalesce, Lower
from django.core.exceptions import FieldError
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

# ✅ adjust these imports as per your project
from .models import ChecklistItem, ChecklistItemSubmission

logger = logging.getLogger(__name__)


class ProjectWatcherDeepProgressAPIView(APIView):
    """
    ✅ Deep watcher stats (single source of truth filters on BE)

    GET /checklists/stats/watcher-deep/?project_id=111
    Optional:
      &building_id=150
      &unit_id=5919  (flat_id alias)
      &stage_id=209
      &level_id=1284 (floor_id alias)
      &status=started|completed|pending_for_maker|...
      &role=MAKER|CHECKER|SUPERVISOR|INITIALIZER
      &user_id=845
      &time_window=all|7d|30d
      &include_ignored=true
      &debug=true
    """
    permission_classes = [permissions.IsAuthenticated]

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

    def _dbg(self, debug_on, *args):
        if not debug_on:
            return
        try:
            msg = " ".join(str(a) for a in args)
            print("[WatcherDeep]", msg)
            logger.info("[WatcherDeep] %s", msg)
        except Exception:
            pass

    def _norm_role(self, s: str):
        s = (s or "").strip().upper()
        if not s:
            return None
        if s in ("INTIALIZER", "INITIALISER", "INITIALIZER", "INIT", "INITIAL"):
            return "INITIALIZER"
        if s in ("MAKER", "MK"):
            return "MAKER"
        if s in ("SUPERVISOR", "SUP"):
            return "SUPERVISOR"
        if s in ("CHECKER", "INSPECTOR", "CK"):
            return "CHECKER"
        if s in ("ALL",):
            return None
        return s

    def _has_field(self, model, field_name: str) -> bool:
        try:
            model._meta.get_field(field_name)
            return True
        except Exception:
            return False

    # ---------------- scope / filters ----------------
    def _scope_filters(self, request):
        project_ids = self._get_ids(request, "project_id", "project_ids")
        if not project_ids:
            return None, None, Response({"detail": "project_id is required."}, status=400)

        stage_ids = self._get_ids(request, "stage_id", "stage_ids")
        building_ids = self._get_ids(request, "building_id", "building_ids", "tower_id", "tower_ids")
        unit_ids = self._get_ids(request, "unit_id", "unit_ids", "flat_id", "flat_ids")
        checklist_ids = self._get_ids(request, "checklist_id", "checklist_ids")

        # additional optional filters
        zone_ids = self._get_ids(request, "zone_id", "zone_ids")
        room_ids = self._get_ids(request, "room_id", "room_ids")
        subzone_ids = self._get_ids(request, "subzone_id", "subzone_ids")
        level_ids = self._get_ids(request, "level_id", "level_ids", "floor_id", "floor_ids")
        purpose_ids = self._get_ids(request, "purpose_id", "purpose_ids")
        phase_ids = self._get_ids(request, "phase_id", "phase_ids")

        filters = {"checklist__project_id__in": project_ids}
        if stage_ids:
            filters["checklist__stage_id__in"] = stage_ids
        if building_ids:
            filters["checklist__building_id__in"] = building_ids
        if unit_ids:
            filters["checklist__flat_id__in"] = unit_ids
        if checklist_ids:
            filters["checklist_id__in"] = checklist_ids

        if zone_ids:
            filters["checklist__zone_id__in"] = zone_ids
        if room_ids:
            filters["checklist__room_id__in"] = room_ids
        if subzone_ids:
            filters["checklist__subzone_id__in"] = subzone_ids
        if level_ids:
            filters["checklist__level_id__in"] = level_ids
        if purpose_ids:
            filters["checklist__purpose_id__in"] = purpose_ids
        if phase_ids:
            filters["checklist__phase_id__in"] = phase_ids

        meta = {
            "as_of": timezone.now().isoformat(),
            "project_ids": project_ids,
            "stage_ids": stage_ids or [],
            "building_ids": building_ids or [],
            "unit_ids": unit_ids or [],
            "checklist_ids": checklist_ids or [],
            "zone_ids": zone_ids or [],
            "room_ids": room_ids or [],
            "subzone_ids": subzone_ids or [],
            "level_ids": level_ids or [],
            "purpose_ids": purpose_ids or [],
            "phase_ids": phase_ids or [],
            "definitions": {
                "started": "latest_submission exists AND effective_status not in (completed, not_started)",
                "effective_status": "coalesce(latest_submission.status, ChecklistItem.status)",
                "last_activity": "coalesce(checked_at, supervised_at, maker_at) from latest submission",
            },
            "export_hint": "Use BE filters in querystring; FE should not re-filter.",
            "debug_hint": "Add ?debug=true to get debug block.",
        }
        return filters, meta, None

    def _snag_items_only(self, qs):
        """
        ✅ Keep canonical behavior: only snag items, but safely.
        If your model has any of these flags, we filter by it.
        """
        candidates = [
            "is_snag",
            "is_snag_point",
            "is_snagpoint",
            "snag_point",
            "snag",
        ]
        for f in candidates:
            if self._has_field(ChecklistItem, f):
                try:
                    return qs.filter(**{f: True})
                except Exception:
                    pass
        return qs

    def _apply_status_filter(self, qs, status_param: str):
        """
        Matches FE idea:
          started = has submission AND status not in (completed, not_started)
        Also supports exact status filtering (case-insensitive).
        """
        s = (status_param or "").strip().lower()
        if not s:
            return qs

        # we already annotate these before calling this:
        # - latest_submission_id
        # - effective_status_l (lowered)
        if s == "started":
            return qs.filter(latest_submission_id__isnull=False).exclude(
                effective_status_l__in=["completed", "not_started"]
            )

        # convenience mapping
        if s == "pending_checker":
            return qs.filter(effective_status_l__in=["pending_checker", "pending_for_checker"])
        if s == "pending_for_checker":
            return qs.filter(effective_status_l__in=["pending_checker", "pending_for_checker"])

        # exact
        return qs.filter(effective_status_l=s)

    def _apply_time_window(self, qs, time_window: str):
        tw = (time_window or "all").strip().lower()
        if tw == "all":
            return qs
        days = 7 if tw == "7d" else 30 if tw == "30d" else None
        if not days:
            return qs

        cutoff = timezone.now() - timedelta(days=days)
        return qs.filter(last_activity_at__gte=cutoff)

    # ---------------- main ----------------
    def get(self, request, *args, **kwargs):
        debug_on = self._truthy(request.query_params.get("debug"))
        params = request.query_params

        filters, meta, err = self._scope_filters(request)
        if err:
            return err

        # role/user filter inputs
        raw_user_id = params.get("user_id")
        user_id = None
        if raw_user_id not in (None, "", "null", "None"):
            try:
                user_id = int(raw_user_id)
            except ValueError:
                return Response({"detail": "Invalid user_id (must be integer)."}, status=400)

        role_upper = self._norm_role(params.get("role"))

        # status/time window
        status_param = params.get("status")
        time_window = params.get("time_window") or params.get("timeWindow") or "all"
        include_ignored = self._truthy(params.get("include_ignored"))

        # ---------------- queryset ----------------
        items_qs = ChecklistItem.objects.filter(**filters).select_related("checklist")

        # ignore filter (safe)
        if not include_ignored and self._has_field(ChecklistItem, "ignore_now"):
            items_qs = items_qs.filter(ignore_now=False)

        # ✅ canonical: snag only
        items_qs = self._snag_items_only(items_qs)

        # latest submission subquery
        latest_sub_qs = (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id=OuterRef("pk"))
            .order_by("-created_at", "-id")
        )

        # annotate latest submission snapshot
        items_qs = items_qs.annotate(
            latest_submission_id=Subquery(latest_sub_qs.values("id")[:1]),
            latest_status=Subquery(latest_sub_qs.values("status")[:1]),
            latest_attempts=Subquery(latest_sub_qs.values("attempts")[:1]),

            latest_maker_id=Subquery(latest_sub_qs.values("maker_id")[:1]),
            latest_supervisor_id=Subquery(latest_sub_qs.values("supervisor_id")[:1]),
            latest_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),

            latest_maker_at=Subquery(latest_sub_qs.values("maker_at")[:1]),
            latest_supervised_at=Subquery(latest_sub_qs.values("supervised_at")[:1]),
            latest_checked_at=Subquery(latest_sub_qs.values("checked_at")[:1]),
        )

        # effective_status lower + last_activity_at
        items_qs = items_qs.annotate(
            effective_status_l=Lower(Coalesce("latest_status", "status")),
            last_activity_at=Coalesce("latest_checked_at", "latest_supervised_at", "latest_maker_at"),
        )

        # ✅ role + user filters (single source of truth)
        if user_id is not None and role_upper:
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id=user_id)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id=user_id)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id=user_id)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id=user_id)
        elif user_id is not None:
            items_qs = items_qs.filter(
                Q(checklist__user_generated_id=user_id)
                | Q(latest_maker_id=user_id)
                | Q(latest_supervisor_id=user_id)
                | Q(latest_checker_id=user_id)
            )
        elif role_upper:
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id__isnull=False)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id__isnull=False)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id__isnull=False)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id__isnull=False)

        # ✅ status filter
        items_qs = self._apply_status_filter(items_qs, status_param)

        # ✅ time window filter
        items_qs = self._apply_time_window(items_qs, time_window)

        # optional hard cap (debugging)
        limit = params.get("limit")
        if limit and str(limit).isdigit():
            items_qs = items_qs[: int(limit)]

        # ---------------- fetch rows ----------------
        # values() for speed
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
            )
        )

        # ---------------- build response (single project or multi) ----------------
        def _empty_roles_summary():
            return {
                "INITIALIZER": {"items_touched": 0, "user_ids": set()},
                "MAKER": {"items_touched": 0, "user_ids": set()},
                "SUPERVISOR": {"items_touched": 0, "user_ids": set()},
                "CHECKER": {"items_touched": 0, "user_ids": set()},
            }

        projects_summary = {}
        items_by_project = defaultdict(list)

        for r in rows:
            pid = r["checklist__project_id"]
            if pid is None:
                continue

            summary = projects_summary.setdefault(
                pid,
                {
                    "total_items": 0,
                    "total_with_submission": 0,
                    "by_latest_status": defaultdict(int),
                    "roles": _empty_roles_summary(),
                    "by_stage": {},  # stage_id -> counters
                },
            )

            summary["total_items"] += 1

            status_key = (r["latest_status"] or r["status"] or "unknown")
            status_key_norm = str(status_key).strip().lower() or "unknown"
            summary["by_latest_status"][status_key_norm] += 1

            if r["latest_submission_id"]:
                summary["total_with_submission"] += 1

            stage_id = r["checklist__stage_id"]
            if stage_id is not None:
                st = summary["by_stage"].setdefault(
                    stage_id,
                    {"items": 0, "with_submission": 0, "by_latest_status": defaultdict(int)},
                )
                st["items"] += 1
                st["by_latest_status"][status_key_norm] += 1
                if r["latest_submission_id"]:
                    st["with_submission"] += 1

            init_id = r["checklist__user_generated_id"]
            maker_id = r["latest_maker_id"]
            sup_id = r["latest_supervisor_id"]
            chk_id = r["latest_checker_id"]

            roles = summary["roles"]
            if init_id:
                roles["INITIALIZER"]["items_touched"] += 1
                roles["INITIALIZER"]["user_ids"].add(init_id)
            if maker_id:
                roles["MAKER"]["items_touched"] += 1
                roles["MAKER"]["user_ids"].add(maker_id)
            if sup_id:
                roles["SUPERVISOR"]["items_touched"] += 1
                roles["SUPERVISOR"]["user_ids"].add(sup_id)
            if chk_id:
                roles["CHECKER"]["items_touched"] += 1
                roles["CHECKER"]["user_ids"].add(chk_id)

            item_payload = {
                "item_id": r["id"],
                "item_title": r["title"],
                "item_status": r["status"],
                "project_id": pid,
                "location": {
                    "building_id": r["checklist__building_id"],
                    "level_id": r["checklist__level_id"],
                    "flat_id": r["checklist__flat_id"],
                    "room_id": r["checklist__room_id"],
                    "zone_id": r["checklist__zone_id"],
                    "subzone_id": r["checklist__subzone_id"],
                },
                "checklist": {
                    "id": r["checklist_id"],
                    "name": r["checklist__name"],
                    "status": r["checklist__status"],
                    "purpose_id": r["checklist__purpose_id"],
                    "phase_id": r["checklist__phase_id"],
                    "stage_id": r["checklist__stage_id"],
                    "category": r["checklist__category"],
                    "category_level1": r["checklist__category_level1"],
                    "category_level2": r["checklist__category_level2"],
                    "category_level3": r["checklist__category_level3"],
                    "category_level4": r["checklist__category_level4"],
                    "category_level5": r["checklist__category_level5"],
                    "category_level6": r["checklist__category_level6"],
                    "initializer_id": r["checklist__user_generated_id"],
                },
                "latest_submission": {
                    "id": r["latest_submission_id"],
                    "status": r["latest_status"],
                    "attempts": r["latest_attempts"],
                    "maker_id": r["latest_maker_id"],
                    "maker_at": r["latest_maker_at"],
                    "supervisor_id": r["latest_supervisor_id"],
                    "supervised_at": r["latest_supervised_at"],
                    "checker_id": r["latest_checker_id"],
                    "checked_at": r["latest_checked_at"],
                },
                "roles": {
                    "initializer": {"user_id": init_id},
                    "maker": {"user_id": maker_id},
                    "supervisor": {"user_id": sup_id},
                    "checker": {"user_id": chk_id},
                },
            }

            items_by_project[pid].append(item_payload)

        # build applied_filters (for troubleshooting)
        applied_filters = {
            "project_ids": meta["project_ids"],
            "stage_ids": meta["stage_ids"],
            "building_ids": meta["building_ids"],
            "unit_ids": meta["unit_ids"],
            "checklist_ids": meta["checklist_ids"],
            "zone_ids": meta["zone_ids"],
            "room_ids": meta["room_ids"],
            "subzone_ids": meta["subzone_ids"],
            "level_ids": meta["level_ids"],
            "purpose_ids": meta["purpose_ids"],
            "phase_ids": meta["phase_ids"],
            "status": status_param or "",
            "role": role_upper or "",
            "user_id": user_id,
            "time_window": time_window,
            "include_ignored": include_ignored,
        }

        # format output
        projects_out = []
        for pid, summary in projects_summary.items():
            by_latest_status = {k: int(v) for k, v in summary["by_latest_status"].items()}

            by_stage_list = []
            for sid, sdata in summary["by_stage"].items():
                by_stage_list.append(
                    {
                        "stage_id": sid,
                        "items": int(sdata["items"]),
                        "with_submission": int(sdata["with_submission"]),
                        "by_latest_status": {k: int(v) for k, v in sdata["by_latest_status"].items()},
                    }
                )
            by_stage_list.sort(key=lambda x: (x["stage_id"] or 0))

            roles_out = {}
            for role_name, rdata in summary["roles"].items():
                user_ids = sorted(list(rdata["user_ids"]))
                roles_out[role_name] = {
                    "items_touched": int(rdata["items_touched"]),
                    "distinct_users": len(user_ids),
                    "user_ids": user_ids,
                }

            projects_out.append(
                {
                    "project_id": pid,
                    "filters": applied_filters,
                    "summary": {
                        "total_items": int(summary["total_items"]),
                        "total_with_submission": int(summary["total_with_submission"]),
                        "by_latest_status": by_latest_status,
                        "roles": roles_out,
                        "by_stage": by_stage_list,
                    },
                    "items": items_by_project.get(pid, []),
                }
            )

        # single project response (matches your FE usage: statsData.items, statsData.summary)
        if len(meta["project_ids"]) == 1:
            single_pid = meta["project_ids"][0]
            hit = next((p for p in projects_out if p["project_id"] == single_pid), None)
            if not hit:
                hit = {
                    "project_id": single_pid,
                    "filters": applied_filters,
                    "summary": {
                        "total_items": 0,
                        "total_with_submission": 0,
                        "by_latest_status": {},
                        "roles": {
                            "INITIALIZER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                            "MAKER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                            "SUPERVISOR": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                            "CHECKER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                        },
                        "by_stage": [],
                    },
                    "items": [],
                }

            payload = {
                "meta": meta,
                "filters": applied_filters,
                "summary": hit["summary"],
                "items": hit["items"],
                "project_id": single_pid,
            }

            if debug_on:
                payload["debug"] = {
                    "received_params": dict(request.query_params),
                    "django_filters": filters,
                    "rows_returned": len(rows),
                }

            return Response(payload, status=200)

        # multi-project response
        payload = {"meta": meta, "filters": applied_filters, "projects": projects_out}
        if debug_on:
            payload["debug"] = {
                "received_params": dict(request.query_params),
                "django_filters": filters,
                "rows_returned": len(rows),
                "projects": len(projects_out),
            }
        return Response(payload, status=200)



"""

class ProjectWatcherDeepProgressAPIView(APIView):
    Deep watcher stats for PM/Project Head.

    GET /checklists/stats/watcher-deep/?project_id=108,109&role=MAKER&user_id=123
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params

        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400,
            )

        raw_user_id = params.get("user_id")
        user_id = None
        if raw_user_id not in (None, "", "null", "None"):
            try:
                user_id = int(raw_user_id)
            except ValueError:
                return Response({"detail": "Invalid user_id (must be integer)."}, status=400)

        role_param = (params.get("role") or "").strip()
        role_upper = role_param.upper() if role_param else None
        if role_upper == "INTIALIZER":
            role_upper = "INITIALIZER"

        user_role = getattr(request.user, "role", None)
        show_names = user_role in ("PROJECT_MANAGER", "PROJECT_HEAD")

        items_qs = ChecklistItem.objects.all()
        if not params.get("include_ignored"):
            items_qs = items_qs.filter(ignore_now=False)

        items_qs = items_qs.filter(checklist__project_id__in=project_ids)
        items_qs = _apply_item_filters(items_qs, params)
        items_qs = items_qs.select_related("checklist")

        # ✅ canonical logic: only snag points
        items_qs = _snag_items_only(items_qs)

        latest_sub_qs = (
            ChecklistItemSubmission.objects.filter(checklist_item_id=OuterRef("pk"))
            .order_by("-created_at", "-id")
        )

        items_qs = items_qs.annotate(
            latest_submission_id=Subquery(latest_sub_qs.values("id")[:1]),
            latest_status=Subquery(latest_sub_qs.values("status")[:1]),
            latest_maker_id=Subquery(latest_sub_qs.values("maker_id")[:1]),
            latest_supervisor_id=Subquery(latest_sub_qs.values("supervisor_id")[:1]),
            latest_checker_id=Subquery(latest_sub_qs.values("checker_id")[:1]),
            latest_maker_at=Subquery(latest_sub_qs.values("maker_at")[:1]),
            latest_supervised_at=Subquery(latest_sub_qs.values("supervised_at")[:1]),
            latest_checked_at=Subquery(latest_sub_qs.values("checked_at")[:1]),
            latest_attempts=Subquery(latest_sub_qs.values("attempts")[:1]),
        )

        # role + user based filtering
        if user_id is not None and role_upper:
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id=user_id)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id=user_id)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id=user_id)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id=user_id)
        elif user_id is not None:
            items_qs = items_qs.filter(
                Q(checklist__user_generated_id=user_id)
                | Q(latest_maker_id=user_id)
                | Q(latest_supervisor_id=user_id)
                | Q(latest_checker_id=user_id)
            )
        elif role_upper:
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id__isnull=False)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id__isnull=False)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id__isnull=False)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id__isnull=False)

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
                "latest_maker_id",
                "latest_supervisor_id",
                "latest_checker_id",
                "latest_maker_at",
                "latest_supervised_at",
                "latest_checked_at",
                "latest_attempts",
            )
        )

        projects_summary = {}
        items_by_project = defaultdict(list)

        def _empty_roles_summary():
            return {
                "INITIALIZER": {"items_touched": 0, "user_ids": set()},
                "MAKER": {"items_touched": 0, "user_ids": set()},
                "SUPERVISOR": {"items_touched": 0, "user_ids": set()},
                "CHECKER": {"items_touched": 0, "user_ids": set()},
            }

        for r in rows:
            pid = r["checklist__project_id"]
            if pid is None:
                continue

            summary = projects_summary.setdefault(
                pid,
                {
                    "total_items": 0,
                    "total_with_submission": 0,
                    "by_latest_status": defaultdict(int),
                    "roles": _empty_roles_summary(),
                    "by_stage": {},
                },
            )

            summary["total_items"] += 1

            status_key = r["latest_status"] or r["status"] or "unknown"
            summary["by_latest_status"][status_key] += 1

            if r["latest_submission_id"]:
                summary["total_with_submission"] += 1

            stage_id = r["checklist__stage_id"]
            if stage_id is not None:
                st = summary["by_stage"].setdefault(
                    stage_id,
                    {"items": 0, "with_submission": 0, "by_latest_status": defaultdict(int)},
                )
                st["items"] += 1
                st["by_latest_status"][status_key] += 1
                if r["latest_submission_id"]:
                    st["with_submission"] += 1

            init_id = r["checklist__user_generated_id"]
            maker_id = r["latest_maker_id"]
            sup_id = r["latest_supervisor_id"]
            chk_id = r["latest_checker_id"]

            roles = summary["roles"]
            if init_id:
                roles["INITIALIZER"]["items_touched"] += 1
                roles["INITIALIZER"]["user_ids"].add(init_id)
            if maker_id:
                roles["MAKER"]["items_touched"] += 1
                roles["MAKER"]["user_ids"].add(maker_id)
            if sup_id:
                roles["SUPERVISOR"]["items_touched"] += 1
                roles["SUPERVISOR"]["user_ids"].add(sup_id)
            if chk_id:
                roles["CHECKER"]["items_touched"] += 1
                roles["CHECKER"]["user_ids"].add(chk_id)

            item_payload = {
                "item_id": r["id"],
                "item_title": r["title"],
                "item_status": r["status"],
                "project_id": pid,
                "location": {
                    "building_id": r["checklist__building_id"],
                    "level_id": r["checklist__level_id"],
                    "flat_id": r["checklist__flat_id"],
                    "room_id": r["checklist__room_id"],
                    "zone_id": r["checklist__zone_id"],
                    "subzone_id": r["checklist__subzone_id"],
                },
                "checklist": {
                    "id": r["checklist_id"],
                    "name": r["checklist__name"],
                    "status": r["checklist__status"],
                    "purpose_id": r["checklist__purpose_id"],
                    "phase_id": r["checklist__phase_id"],
                    "stage_id": r["checklist__stage_id"],
                    "category": r["checklist__category"],
                    "category_level1": r["checklist__category_level1"],
                    "category_level2": r["checklist__category_level2"],
                    "category_level3": r["checklist__category_level3"],
                    "category_level4": r["checklist__category_level4"],
                    "category_level5": r["checklist__category_level5"],
                    "category_level6": r["checklist__category_level6"],
                    "initializer_id": r["checklist__user_generated_id"],
                },
                "latest_submission": {
                    "id": r["latest_submission_id"],
                    "status": r["latest_status"],
                    "attempts": r["latest_attempts"],
                    "maker_id": r["latest_maker_id"],
                    "maker_at": r["latest_maker_at"],
                    "supervisor_id": r["latest_supervisor_id"],
                    "supervised_at": r["latest_supervised_at"],
                    "checker_id": r["latest_checker_id"],
                    "checked_at": r["latest_checked_at"],
                },
                "roles": {
                    "initializer": {"user_id": init_id},
                    "maker": {"user_id": maker_id},
                    "supervisor": {"user_id": sup_id},
                    "checker": {"user_id": chk_id},
                },
            }
            items_by_project[pid].append(item_payload)

        user_map = {}
        if show_names and projects_summary:
            all_user_ids = set()
            for summary in projects_summary.values():
                for rdata in summary["roles"].values():
                    all_user_ids.update(rdata["user_ids"])

            if all_user_ids:
                User = get_user_model()
                users_qs = User.objects.filter(id__in=all_user_ids)
                user_map = {
                    u.id: {
                        "id": u.id,
                        "name": (
                            getattr(u, "full_name", None)
                            or (u.get_full_name() if hasattr(u, "get_full_name") else None)
                            or getattr(u, "username", str(u.id))
                        ),
                        "email": getattr(u, "email", None),
                        "role": getattr(u, "role", None),
                    }
                    for u in users_qs
                }

        applied_filters = {"project_ids": project_ids, "role": role_upper, "user_id": user_id}
        for k in (
            "building_id",
            "zone_id",
            "room_id",
            "flat_id",
            "subzone_id",
            "level_id",
            "purpose_id",
            "phase_id",
            "stage_id",
        ):
            v = params.get(k)
            if v not in (None, "", "null", "None"):
                applied_filters[k] = v

        projects_out = []
        for pid, summary in projects_summary.items():
            by_latest_status = {k: int(v) for k, v in summary["by_latest_status"].items()}

            by_stage_list = []
            for sid, sdata in summary["by_stage"].items():
                by_stage_list.append(
                    {
                        "stage_id": sid,
                        "items": int(sdata["items"]),
                        "with_submission": int(sdata["with_submission"]),
                        "by_latest_status": {
                            k: int(v) for k, v in sdata["by_latest_status"].items()
                        },
                    }
                )
            by_stage_list.sort(key=lambda x: (x["stage_id"] or 0))

            roles_out = {}
            for role_name, rdata in summary["roles"].items():
                user_ids = sorted(list(rdata["user_ids"]))
                roles_out[role_name] = {
                    "items_touched": int(rdata["items_touched"]),
                    "distinct_users": len(user_ids),
                    "user_ids": user_ids,
                }
                if show_names and user_map:
                    roles_out[role_name]["users"] = [
                        user_map[uid] for uid in user_ids if uid in user_map
                    ]

            projects_out.append(
                {
                    "project_id": pid,
                    "filters": applied_filters,
                    "summary": {
                        "total_items": int(summary["total_items"]),
                        "total_with_submission": int(summary["total_with_submission"]),
                        "by_latest_status": by_latest_status,
                        "roles": roles_out,
                        "by_stage": by_stage_list,
                    },
                    "items": items_by_project.get(pid, []),
                }
            )

        if len(project_ids) == 1:
            single_pid = project_ids[0]
            hit = next((p for p in projects_out if p["project_id"] == single_pid), None)
            if hit:
                return Response(hit)

            empty_payload = {
                "project_id": single_pid,
                "filters": applied_filters,
                "summary": {
                    "total_items": 0,
                    "total_with_submission": 0,
                    "by_latest_status": {},
                    "roles": {
                        "INITIALIZER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                        "MAKER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                        "SUPERVISOR": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                        "CHECKER": {"items_touched": 0, "distinct_users": 0, "user_ids": []},
                    },
                    "by_stage": [],
                },
                "items": [],
            }
            return Response(empty_payload)

        return Response({"projects": projects_out})

"""

# --------------------- Filter Options ---------------------

class StatsFilterOptionsAPIView(APIView):
    """
    GET /checklists/stats/filter-options/?project_id=108&building_id=1&flat_id=5847
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400,
            )

        items_qs = ChecklistItem.objects.filter(checklist__project_id__in=project_ids)
        if not request.query_params.get("include_ignored"):
            items_qs = items_qs.filter(ignore_now=False)

        items_qs = _apply_item_filters(items_qs, request.query_params)

        # ✅ canonical logic: only snag points
        items_qs = _snag_items_only(items_qs)

        def distinct(field):
            vals = (
                items_qs.values_list(field, flat=True)
                .exclude(**{f"{field}__isnull": True})
                .order_by()
                .distinct()
            )
            return [{"id": v, "label": None} for v in vals]

        payload = {
            "project_ids": project_ids,
            "buildings": distinct("checklist__building_id"),
            "levels": distinct("checklist__level_id"),
            "flats": distinct("checklist__flat_id"),
            "rooms": distinct("checklist__room_id"),
            "zones": distinct("checklist__zone_id"),
            "subzones": distinct("checklist__subzone_id"),
            "stages": distinct("checklist__stage_id"),
            "purposes": distinct("checklist__purpose_id"),
            "phases": distinct("checklist__phase_id"),
            "categories": distinct("checklist__category"),
            "category_level1": distinct("checklist__category_level1"),
            "category_level2": distinct("checklist__category_level2"),
            "category_level3": distinct("checklist__category_level3"),
            "category_level4": distinct("checklist__category_level4"),
            "category_level5": distinct("checklist__category_level5"),
            "category_level6": distinct("checklist__category_level6"),
        }

        return Response(StatsFilterOptionsSerializer(payload).data)


# --------------------- Flat -> Room Stats ---------------------


# views_stats.py (or wherever your FlatRoomStatsAPIView lives) ✅ READY TO PASTE

from django.db.models import (
    F, Case, Count, IntegerField, Sum, When,
    OuterRef, Subquery, CharField
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ChecklistItem, ChecklistItemSubmission

# ✅ IMPORTANT: FlatRoomStatsSerializer is in serializers_stats.py (not serializers.py)
from .serializers_stats import FlatRoomStatsSerializer

# ✅ these helpers must already exist in your codebase (as you said)
# _apply_item_filters, _annotate_snag_flags_on_items, _is_completed_q_on_items
# get_room_labels, get_category_labels


class FlatRoomStatsAPIView(APIView):
    """
    Flat-wise → room-wise stats.

    Existing:
      GET /checklists/stats/flat-room/?project_id=108&flat_id=5847&stage_id=12&category=10

    NEW (optional):
      - include_questions=true  -> returns questions[] under each by_category bucket
    """
    permission_classes = [IsAuthenticated]

    def _truthy(self, v):
        return str(v).strip().lower() in ("1", "true", "yes", "y", "on")

    def _to_int(self, v):
        try:
            return int(v)
        except Exception:
            return v

    def get(self, request, *args, **kwargs):
        params = request.query_params
        project_id = params.get("project_id")
        flat_id = params.get("flat_id")

        if not project_id or not flat_id:
            return Response({"detail": "project_id and flat_id are required"}, status=400)

        try:
            project_id = int(project_id)
            flat_id = int(flat_id)
        except ValueError:
            return Response({"detail": "project_id and flat_id must be integers"}, status=400)

        include_questions = self._truthy(params.get("include_questions"))

        # -----------------------------------------
        # Base queryset
        # -----------------------------------------
        qs = ChecklistItem.objects.filter(
            checklist__project_id=project_id,
            checklist__flat_id=flat_id
        )

        if not params.get("include_ignored"):
            qs = qs.filter(ignore_now=False)

        qs = _apply_item_filters(qs, params)

        cat = params.get("category")
        if cat not in (None, "", "null", "None"):
            qs = qs.filter(checklist__category=cat)

        for lvl in range(1, 7):
            key = f"category_level{lvl}"
            val = params.get(key)
            if val not in (None, "", "null", "None"):
                qs = qs.filter(**{f"checklist__{key}": val})

        # ✅ canonical logic: snag-only + completion based on checked_at/completed
        qs = _annotate_snag_flags_on_items(qs).filter(ever_rejected=True)
        is_completed = _is_completed_q_on_items()

        qs = qs.annotate(room_id=F("checklist__room_id")).exclude(room_id__isnull=True)

        # -----------------------------------------
        # 1) room totals (snag-only)
        # -----------------------------------------
        room_status_rows = qs.values("room_id").annotate(
            total=Count("id"),
            closed=Sum(
                Case(
                    When(is_completed, then=1),
                    default=0,
                    output_field=IntegerField()
                )
            ),
        )

        room_map = {}
        for r in room_status_rows:
            rid = self._to_int(r["room_id"])
            total = int(r["total"] or 0)
            closed = int(r["closed"] or 0)
            room_map[rid] = {
                "room_id": rid,
                "total": total,
                "closed": closed,
                "open": max(total - closed, 0),
                "by_category": {},
            }

        # -----------------------------------------
        # 2) per-room category counts
        # -----------------------------------------
        cat_rows = qs.values("room_id", "checklist__category").annotate(c=Count("id"))
        for r in cat_rows:
            rid = self._to_int(r["room_id"])
            cat_id = self._to_int(r["checklist__category"])
            if rid is None or cat_id is None:
                continue

            room_map.setdefault(
                rid,
                {"room_id": rid, "total": 0, "closed": 0, "open": 0, "by_category": {}},
            )
            room_map[rid]["by_category"][cat_id] = int(r["c"] or 0)

        # -----------------------------------------
        # 3) OPTIONAL: include question list per category (heavy)
        # -----------------------------------------
        if include_questions:
            latest_sub = (
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .order_by("-attempts", "-created_at", "-id")
            )

            qs_items = (
                qs.annotate(
                    latest_submission_id=Subquery(
                        latest_sub.values("id")[:1],
                        output_field=IntegerField()
                    ),
                    latest_submission_status=Subquery(
                        latest_sub.values("status")[:1],
                        output_field=CharField()
                    ),
                    latest_attempt=Subquery(
                        latest_sub.values("attempts")[:1],
                        output_field=IntegerField()
                    ),
                )
                .values(
                    "id", "title", "status", "checklist_id",
                    "room_id", "checklist__category",
                    "latest_submission_id", "latest_submission_status", "latest_attempt",
                )
                .order_by("room_id", "checklist__category", "id")
            )

            for row in qs_items:
                rid = self._to_int(row.get("room_id"))
                cid = self._to_int(row.get("checklist__category"))
                if rid is None or cid is None:
                    continue

                room_map.setdefault(
                    rid,
                    {"room_id": rid, "total": 0, "closed": 0, "open": 0, "by_category": {}},
                )

                room_map[rid].setdefault("_questions_by_cat", {})
                room_map[rid]["_questions_by_cat"].setdefault(cid, [])

                room_map[rid]["_questions_by_cat"][cid].append({
                    "item_id": self._to_int(row["id"]),
                    "item_title": row.get("title") or "",
                    "item_status": row.get("status") or "",
                    "checklist_id": self._to_int(row.get("checklist_id")) if row.get("checklist_id") is not None else None,
                    "latest_submission_id": self._to_int(row.get("latest_submission_id")) if row.get("latest_submission_id") is not None else None,
                    "latest_submission_status": row.get("latest_submission_status") or "",
                    "latest_attempt": int(row.get("latest_attempt") or 0),
                })

        # -----------------------------------------
        # 4) build output
        # -----------------------------------------
        rooms_out = []
        for rid in sorted(room_map.keys()):
            data = room_map[rid]

            by_cat_list = []
            for cat_id, cnt in sorted(data["by_category"].items(), key=lambda x: x[0]):
                entry = {
                    "category_id": self._to_int(cat_id),
                    "count": int(cnt or 0),
                }
                if include_questions:
                    qmap = data.get("_questions_by_cat") or {}
                    entry["questions"] = qmap.get(cat_id, [])
                by_cat_list.append(entry)

            data.pop("_questions_by_cat", None)

            rooms_out.append({
                "room_id": rid,
                "total": int(data.get("total") or 0),
                "open": int(data.get("open") or 0),
                "closed": int(data.get("closed") or 0),
                "by_category": by_cat_list,
            })

        # labels
        room_ids = [r["room_id"] for r in rooms_out]
        room_labels = get_room_labels(project_id, room_ids)

        category_ids = {cat["category_id"] for r in rooms_out for cat in r["by_category"]}
        category_labels = get_category_labels(project_id, list(category_ids))

        for r in rooms_out:
            rid = r["room_id"]
            r["room_label"] = room_labels.get(rid)
            for cat in r["by_category"]:
                cid = cat["category_id"]
                cat["category_label"] = category_labels.get(cid)

        # echo filters
        filters_echo = {"project_id": project_id, "flat_id": flat_id}
        for k in (
            "building_id",
            "level_id",
            "room_id",
            "zone_id",
            "stage_id",
            "category",
            "category_level1",
            "category_level2",
            "category_level3",
            "category_level4",
            "category_level5",
            "category_level6",
            "date_from",
            "date_to",
            "include_questions",
        ):
            v = params.get(k)
            if v not in (None, "", "null", "None"):
                filters_echo[k] = v

        payload = {
            "project_id": project_id,
            "flat_id": flat_id,
            "filters": filters_echo,
            "rooms": rooms_out,
        }
        return Response(FlatRoomStatsSerializer(payload).data, status=200)



"""

class FlatRoomStatsAPIView(APIView):
    Flat-wise → room-wise stats.

    GET /checklists/stats/flat-room/?project_id=108&flat_id=5847&stage_id=12&category=10
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params
        project_id = params.get("project_id")
        flat_id = params.get("flat_id")

        if not project_id or not flat_id:
            return Response({"detail": "project_id and flat_id are required"}, status=400)

        try:
            project_id = int(project_id)
            flat_id = int(flat_id)
        except ValueError:
            return Response({"detail": "project_id and flat_id must be integers"}, status=400)

        qs = ChecklistItem.objects.filter(checklist__project_id=project_id, checklist__flat_id=flat_id)
        if not params.get("include_ignored"):
            qs = qs.filter(ignore_now=False)

        qs = _apply_item_filters(qs, params)

        cat = params.get("category")
        if cat not in (None, "", "null", "None"):
            qs = qs.filter(checklist__category=cat)

        for lvl in range(1, 7):
            key = f"category_level{lvl}"
            val = params.get(key)
            if val not in (None, "", "null", "None"):
                qs = qs.filter(**{f"checklist__{key}": val})

        # ✅ canonical logic: snag-only + completion based on checked_at/completed
        qs = _annotate_snag_flags_on_items(qs).filter(ever_rejected=True)
        is_completed = _is_completed_q_on_items()

        qs = qs.annotate(room_id=F("checklist__room_id")).exclude(room_id__isnull=True)

        room_status_rows = qs.values("room_id").annotate(
            total=Count("id"),
            closed=Sum(Case(When(is_completed, then=1), default=0, output_field=IntegerField())),
        )

        room_map = {}
        for r in room_status_rows:
            rid = r["room_id"]
            total = int(r["total"] or 0)
            closed = int(r["closed"] or 0)
            room_map[rid] = {
                "room_id": rid,
                "total": total,
                "closed": closed,
                "open": max(total - closed, 0),
                "by_category": {},
            }

        cat_rows = qs.values("room_id", "checklist__category").annotate(c=Count("id"))
        for r in cat_rows:
            rid = r["room_id"]
            cat_id = r["checklist__category"]
            if rid is None or cat_id is None:
                continue
            room_map.setdefault(
                rid,
                {"room_id": rid, "total": 0, "closed": 0, "open": 0, "by_category": {}},
            )
            room_map[rid]["by_category"][cat_id] = int(r["c"] or 0)

        rooms_out = []
        for rid in sorted(room_map.keys()):
            data = room_map[rid]
            by_cat_list = [
                {"category_id": cat_id, "count": cnt}
                for cat_id, cnt in sorted(data["by_category"].items(), key=lambda x: x[0])
            ]
            rooms_out.append(
                {
                    "room_id": rid,
                    "total": data["total"],
                    "open": data["open"],
                    "closed": data["closed"],
                    "by_category": by_cat_list,
                }
            )

        room_ids = [r["room_id"] for r in rooms_out]
        room_labels = get_room_labels(project_id, room_ids)

        category_ids = {cat["category_id"] for r in rooms_out for cat in r["by_category"]}
        category_labels = get_category_labels(project_id, category_ids)

        for r in rooms_out:
            rid = r["room_id"]
            r["room_label"] = room_labels.get(rid)
            for cat in r["by_category"]:
                cid = cat["category_id"]
                cat["category_label"] = category_labels.get(cid)

        filters_echo = {"project_id": project_id, "flat_id": flat_id}
        for k in (
            "building_id",
            "level_id",
            "room_id",
            "zone_id",
            "stage_id",
            "category",
            "category_level1",
            "category_level2",
            "category_level3",
            "category_level4",
            "category_level5",
            "category_level6",
            "date_from",
            "date_to",
        ):
            v = params.get(k)
            if v not in (None, "", "null", "None"):
                filters_echo[k] = v

        payload = {
            "project_id": project_id,
            "flat_id": flat_id,
            "filters": filters_echo,
            "rooms": rooms_out,
        }
        return Response(FlatRoomStatsSerializer(payload).data)

"""

# --------------------- Generic Pareto ---------------------

class SnagParetoStatsAPIView(APIView):
    """
    Generic Pareto API.

    Example:
    GET /checklists/stats/pareto/?project_id=108&dimension=category&metric=items&status_bucket=open
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400,
            )

        dimension = (params.get("dimension") or "category").lower()
        metric = (params.get("metric") or "items").lower()
        status_bucket = (params.get("status_bucket") or "all").lower()
        try:
            limit = int(params.get("limit") or 25)
        except ValueError:
            limit = 25

        if metric not in ("items", "submissions"):
            return Response({"detail": "metric must be 'items' or 'submissions'"}, status=400)

        if metric == "items":
            field_map = PARETO_DIMENSION_FIELDS_ITEMS
            qs = ChecklistItem.objects.filter(checklist__project_id__in=project_ids)
            if not params.get("include_ignored"):
                qs = qs.filter(ignore_now=False)
            qs = _apply_item_filters(qs, params)

            cat = params.get("category")
            if cat not in (None, "", "null", "None"):
                qs = qs.filter(checklist__category=cat)
            for lvl in range(1, 7):
                key = f"category_level{lvl}"
                val = params.get(key)
                if val not in (None, "", "null", "None"):
                    qs = qs.filter(**{f"checklist__{key}": val})

            # ✅ canonical logic: snag-only + open/closed by canonical completion
            qs = _annotate_snag_flags_on_items(qs).filter(ever_rejected=True)
            is_completed = _is_completed_q_on_items()

            if status_bucket == "open":
                qs = qs.filter(~is_completed)
            elif status_bucket == "closed":
                qs = qs.filter(is_completed)

        else:
            field_map = PARETO_DIMENSION_FIELDS_SUBS
            qs = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist__project_id__in=project_ids
            )
            qs = _apply_submission_filters(qs, params)

            cat = params.get("category")
            if cat not in (None, "", "null", "None"):
                qs = qs.filter(checklist_item__checklist__category=cat)
            for lvl in range(1, 7):
                key = f"category_level{lvl}"
                val = params.get(key)
                if val not in (None, "", "null", "None"):
                    qs = qs.filter(**{f"checklist_item__checklist__{key}": val})

            # ✅ canonical logic: submissions only for snag items + open/closed by item completion
            qs = _annotate_snag_flags_on_submissions(qs).filter(is_snag_item=True)

            if status_bucket == "open":
                qs = qs.filter(item_is_completed=False)
            elif status_bucket == "closed":
                qs = qs.filter(item_is_completed=True)

        if dimension not in field_map:
            return Response(
                {"detail": "Invalid dimension. Allowed: " + ", ".join(sorted(field_map.keys()))},
                status=400,
            )

        field = field_map[dimension]
        agg = qs.values(field).annotate(count=Count("id")).order_by("-count")

        rows = list(agg[:limit])
        total = sum(int(r["count"] or 0) for r in rows)

        room_labels = {}
        category_labels = {}

        def _collect_int_ids(values):
            out = set()
            for v in values:
                if v in (None, ""):
                    continue
                try:
                    out.add(int(v))
                except (TypeError, ValueError):
                    pass
            return out

        base_project_id = project_ids[0] if project_ids else None

        if dimension == "room" and base_project_id is not None:
            ids = _collect_int_ids([r[field] for r in rows])
            room_labels = get_room_labels(base_project_id, ids)

        if dimension.startswith("category") and base_project_id is not None:
            ids = _collect_int_ids([r[field] for r in rows])
            category_labels = get_category_labels(base_project_id, ids)

        out_rows = []
        running = 0.0
        for r in rows:
            val = r.get(field)
            if val in (None, ""):
                continue

            c = int(r["count"] or 0)
            pct = (float(c) * 100.0 / float(total)) if total else 0.0
            running += pct

            label = str(val)

            if dimension == "room":
                try:
                    key = int(val)
                except (TypeError, ValueError):
                    key = None
                if key is not None:
                    label = room_labels.get(key, label)

            elif dimension.startswith("category"):
                try:
                    key = int(val)
                except (TypeError, ValueError):
                    key = None
                if key is not None:
                    label = category_labels.get(key, label)

            out_rows.append(
                {
                    "value": str(val),
                    "label": label,
                    "count": c,
                    "percent": round(pct, 2),
                    "cumulative_percent": round(running, 2),
                }
            )

        payload = {
            "project_ids": project_ids,
            "dimension": dimension,
            "metric": metric,
            "status_bucket": status_bucket,
            "total": total,
            "rows": out_rows,
        }
        return Response(ParetoStatsSerializer(payload).data)








# views_stats.py  (ADD THIS VIEW AT BOTTOM / AFTER HELPERS)
import re
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import (
    Case,
    CharField,
    Count,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value as V,
    When,
)
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Checklist, ChecklistItem, ChecklistItemSubmission


# ---------------------------
# Multi value parsing helpers
# ---------------------------

def _is_blank(v):
    return v in (None, "", "null", "None", "undefined")


def _to_ints(values):
    out = []
    for tok in (values or []):
        if _is_blank(tok):
            continue
        s = str(tok).strip()
        # tolerate: "64/", "64,91", "flat=12"
        for m in re.findall(r"\d+", s):
            try:
                out.append(int(m))
            except Exception:
                pass
    return sorted(set(out))


def _getlist_any(qd_like, key):
    """
    Supports QueryDict + normal dict.
    If dict value is list -> returns it.
    """
    if qd_like is None:
        return []
    if hasattr(qd_like, "getlist"):
        return qd_like.getlist(key) or []
    v = qd_like.get(key)
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return list(v)
    return [v]


def _get_int_list(qd_like, *keys):
    tokens = []
    for k in keys:
        tokens += _getlist_any(qd_like, k)
        tokens += _getlist_any(qd_like, f"{k}[]")

        # also allow csv in .get() style
        if hasattr(qd_like, "get"):
            csv = qd_like.get(k)
            if csv and isinstance(csv, str) and "," in csv:
                tokens += csv.split(",")
    return _to_ints(tokens)


def _get_str(qd_like, key, default=None):
    if hasattr(qd_like, "get"):
        v = qd_like.get(key)
    else:
        v = qd_like.get(key)
    if _is_blank(v):
        return default
    return str(v)


def _get_int(qd_like, key, default=None):
    v = _get_str(qd_like, key, None)
    if _is_blank(v):
        return default
    try:
        return int(v)
    except Exception:
        return default


def _csv_list(s):
    if not s:
        return []
    return [x.strip() for x in str(s).split(",") if x.strip()]


@dataclass
class DashScope:
    # mandatory
    project_ids: list[int]

    # location / structure
    building_ids: list[int]
    level_ids: list[int]
    flat_ids: list[int]
    stage_ids: list[int]
    checklist_ids: list[int]
    room_ids: list[int]
    zone_ids: list[int]

    # time window (snapshot)
    date_from: str | None
    date_to: str | None

    # role filters (optional)
    role: str | None
    user_id: int | None


def _parse_scope(qd_like, base_project_ids=None) -> DashScope:
    """
    base_project_ids: if widget doesn't pass project_id, inherit from global.
    """
    # project (inherit if not provided)
    proj = _get_int_list(qd_like, "project_id", "project_ids")
    if not proj and base_project_ids:
        proj = list(base_project_ids)

    # tower/building
    building_ids = _get_int_list(qd_like, "tower_id", "tower_ids", "building_id", "building_ids")

    # floor/level
    level_ids = _get_int_list(qd_like, "floor_id", "floor_ids", "level_id", "level_ids")

    # unit/flat
    flat_ids = _get_int_list(qd_like, "unit_id", "unit_ids", "flat_id", "flat_ids")

    # stage / checklist / room / zone
    stage_ids = _get_int_list(qd_like, "stage_id", "stage_ids")
    checklist_ids = _get_int_list(qd_like, "checklist_id", "checklist_ids")
    room_ids = _get_int_list(qd_like, "room_id", "room_ids")
    zone_ids = _get_int_list(qd_like, "zone_id", "zone_ids")

    date_from = _get_str(qd_like, "date_from", None)
    date_to = _get_str(qd_like, "date_to", None)

    role = _get_str(qd_like, "role", None)
    if role:
        role = role.strip().upper()
        if role == "INTIALIZER":
            role = "INITIALIZER"

    user_id = _get_int(qd_like, "user_id", None)

    return DashScope(
        project_ids=proj,
        building_ids=building_ids,
        level_ids=level_ids,
        flat_ids=flat_ids,
        stage_ids=stage_ids,
        checklist_ids=checklist_ids,
        room_ids=room_ids,
        zone_ids=zone_ids,
        date_from=date_from,
        date_to=date_to,
        role=role,
        user_id=user_id,
    )


def _merge_scope(global_s: DashScope, widget_s: DashScope) -> DashScope:
    """
    Override rules:
    - If widget provided a non-empty list, it overrides global list
    - If widget provided scalar (date_from/date_to/role/user_id), overrides if not None
    """
    def pick_list(w, g): return w if w else g
    def pick_scalar(w, g): return w if w not in (None, "", "null", "None") else g

    return DashScope(
        project_ids=pick_list(widget_s.project_ids, global_s.project_ids),
        building_ids=pick_list(widget_s.building_ids, global_s.building_ids),
        level_ids=pick_list(widget_s.level_ids, global_s.level_ids),
        flat_ids=pick_list(widget_s.flat_ids, global_s.flat_ids),
        stage_ids=pick_list(widget_s.stage_ids, global_s.stage_ids),
        checklist_ids=pick_list(widget_s.checklist_ids, global_s.checklist_ids),
        room_ids=pick_list(widget_s.room_ids, global_s.room_ids),
        zone_ids=pick_list(widget_s.zone_ids, global_s.zone_ids),
        date_from=pick_scalar(widget_s.date_from, global_s.date_from),
        date_to=pick_scalar(widget_s.date_to, global_s.date_to),
        role=pick_scalar(widget_s.role, global_s.role),
        user_id=pick_scalar(widget_s.user_id, global_s.user_id),
    )


def _apply_items_scope(items_qs, scope: DashScope):
    # project mandatory
    items_qs = items_qs.filter(checklist__project_id__in=scope.project_ids)

    if scope.building_ids:
        items_qs = items_qs.filter(checklist__building_id__in=scope.building_ids)
    if scope.level_ids:
        items_qs = items_qs.filter(checklist__level_id__in=scope.level_ids)
    if scope.flat_ids:
        items_qs = items_qs.filter(checklist__flat_id__in=scope.flat_ids)
    if scope.stage_ids:
        items_qs = items_qs.filter(checklist__stage_id__in=scope.stage_ids)
    if scope.checklist_ids:
        items_qs = items_qs.filter(checklist_id__in=scope.checklist_ids)
    if scope.room_ids:
        items_qs = items_qs.filter(checklist__room_id__in=scope.room_ids)
    if scope.zone_ids:
        items_qs = items_qs.filter(checklist__zone_id__in=scope.zone_ids)

    # snapshot date window (same pattern as your _apply_item_filters: Checklist.created_at)
    if scope.date_from:
        items_qs = items_qs.filter(checklist__created_at__date__gte=scope.date_from)
    if scope.date_to:
        items_qs = items_qs.filter(checklist__created_at__date__lte=scope.date_to)

    return items_qs


def _apply_subs_scope(subs_qs, scope: DashScope, activity_from=None, activity_to=None):
    subs_qs = subs_qs.filter(checklist_item__checklist__project_id__in=scope.project_ids)

    if scope.building_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__building_id__in=scope.building_ids)
    if scope.level_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__level_id__in=scope.level_ids)
    if scope.flat_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__flat_id__in=scope.flat_ids)
    if scope.stage_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__stage_id__in=scope.stage_ids)
    if scope.checklist_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist_id__in=scope.checklist_ids)
    if scope.room_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__room_id__in=scope.room_ids)
    if scope.zone_ids:
        subs_qs = subs_qs.filter(checklist_item__checklist__zone_id__in=scope.zone_ids)

    # activity window (created_at)
    if activity_from:
        subs_qs = subs_qs.filter(created_at__date__gte=activity_from)
    if activity_to:
        subs_qs = subs_qs.filter(created_at__date__lte=activity_to)

    return subs_qs


def _annotate_latest(items_qs):
    latest = (
        ChecklistItemSubmission.objects
        .filter(checklist_item_id=OuterRef("pk"))
        .order_by("-created_at", "-id")
    )
    return items_qs.annotate(
        latest_submission_id=Subquery(latest.values("id")[:1]),
        latest_status=Subquery(latest.values("status")[:1]),
        latest_attempts=Subquery(latest.values("attempts")[:1]),
        latest_created_at=Subquery(latest.values("created_at")[:1]),

        latest_maker_id=Subquery(latest.values("maker_id")[:1]),
        latest_maker_at=Subquery(latest.values("maker_at")[:1]),

        latest_supervisor_id=Subquery(latest.values("supervisor_id")[:1]),
        latest_supervised_at=Subquery(latest.values("supervised_at")[:1]),

        latest_checker_id=Subquery(latest.values("checker_id")[:1]),
        latest_checked_at=Subquery(latest.values("checked_at")[:1]),
    )


def _annotate_bucket(items_qs):
    """
    Bucket precedence (matches your real-life flow):
      1) completed: latest_checked_at OR latest_status=completed OR item.status=completed
      2) not_started: not_started/new
      3) pending_checker: pending_checker / pending_for_checker
      4) pending_for_checker: pending_for_inspector / tetmpory_inspctor / in_progress / work_in_progress
      5) pending_for_maker: pending_for_maker / tetmpory_maker / latest_status='Pending for Maker'
      6) pending_for_supervisor
      7) other
    """
    completed_q = (
        Q(latest_checked_at__isnull=False)
        | Q(latest_status__iexact="completed")
        | Q(status__iexact="completed")
    )

    return items_qs.annotate(
        bucket=Case(
            When(completed_q, then=V("completed")),

            When(Q(status__iexact="not_started") | Q(status__iexact="new"), then=V("not_started")),

            When(Q(status__iexact="pending_checker") | Q(status__iexact="pending_for_checker"), then=V("pending_checker")),

            When(
                Q(status__iexact="pending_for_inspector")
                | Q(status__iexact="tetmpory_inspctor")
                | Q(status__iexact="in_progress")
                | Q(status__iexact="work_in_progress"),
                then=V("pending_for_checker")
            ),

            When(
                Q(status__iexact="pending_for_maker")
                | Q(status__iexact="tetmpory_maker")
                | Q(latest_status__iexact="Pending for Maker"),
                then=V("pending_for_maker")
            ),

            When(Q(status__iexact="pending_for_supervisor"), then=V("pending_for_supervisor")),

            default=V("other"),
            output_field=CharField(),
        )
    )


def _widget_params_dict(qd, widget_name: str):
    """
    Collect keys like: flat_hotspots__limit=10, detailed_items__page=2...
    Returns dict where value is list (to preserve repeats).
    """
    prefix = f"{widget_name}__"
    out = {}
    for k in qd.keys():
        if not k.startswith(prefix):
            continue
        short = k[len(prefix):]
        out[short] = qd.getlist(k)
    return out



from collections import defaultdict
from datetime import datetime, timedelta, date

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from .models import Checklist, ChecklistItem, ChecklistItemSubmission


class DashboardOverviewAPIView(APIView):
    """
    ✅ Single Endpoint Dashboard (UNIT-WISE first)
    URL:
      GET /api/checklists/dashboard/overview/

    Global Params (multi supported: CSV / repeated / brackets):
      project_id (required) / project_ids
      tower_id / building_id
      level_id / floor_id
      flat_id / unit_id
      stage_id / stage_ids   ✅ now supports:
          - If Checklist.stage_id exists -> filters by that
          - Else uses StageHistory (current stage per flat)
          - If stage not passed -> includes ALL stages (no filter)
      checklist_id
      status / statuses      (ChecklistItem.status filter)
      date_from/date_to      (snapshot scope - applied on Checklist.created_at)

      only=flat_progress,status_distribution,...
      skip=detailed_items

    Widget specific override:
      <widget>__<param>=...

    NOTE:
      - "units" = distinct Checklist.flat_id (unit/flat)
      - This endpoint is SNAPSHOT-based (current ChecklistItem.status).
        It is NOT the same as transfer view which is stage/purpose gated.
    """

    permission_classes = [permissions.IsAuthenticated]

    ALL_WIDGETS = [
        "flat_progress",
        "status_distribution",
        "flat_hotspots",
        "question_hotspots",
        "team_performance",
        "user_workload",
        "activity_velocity",
        "bottleneck_stages",
        "pareto_pending",
        "role_coverage",
        "detailed_items",
    ]

    # ---------- helpers ----------
    def _truthy(self, v):
        return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")

    def _pct(self, num, den):
        try:
            den = float(den or 0)
            if den <= 0:
                return 0.0
            return round((float(num or 0) / den) * 100.0, 2)
        except Exception:
            return 0.0

    def _has_field(self, model, field_name: str) -> bool:
        try:
            model._meta.get_field(field_name)
            return True
        except Exception:
            return False

    def _safe_only(self, qs, model, fields):
        """Apply .only() with fields that actually exist on model."""
        safe = []
        for f in fields:
            if self._has_field(model, f):
                safe.append(f)
        return qs.only(*safe) if safe else qs

    def _parse_date(self, s: str | None):
        if not s:
            return None
        s = str(s).strip()
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except Exception:
            return None

    def _parse_int_list(self, params, keys):
        """
        Supports:
          ?k=1,2
          ?k=1&k=2
          ?k[]=1&k[]=2
        """
        out = []
        for k in keys:
            for raw in params.getlist(k):
                if raw is None:
                    continue
                raw = str(raw).strip()
                if not raw:
                    continue
                for p in raw.split(","):
                    p = str(p).strip()
                    if not p:
                        continue
                    try:
                        out.append(int(p))
                    except Exception:
                        pass

            kb = f"{k}[]"
            for raw in params.getlist(kb):
                if raw is None:
                    continue
                raw = str(raw).strip()
                if not raw:
                    continue
                for p in raw.split(","):
                    p = str(p).strip()
                    if not p:
                        continue
                    try:
                        out.append(int(p))
                    except Exception:
                        pass

        # unique keep order
        seen = set()
        final = []
        for x in out:
            if x in seen:
                continue
            seen.add(x)
            final.append(x)
        return final

    def _parse_str_list(self, params, key):
        raw = params.get(key) or ""
        raw = str(raw).strip()
        if not raw:
            return []
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        seen = set()
        out = []
        for p in parts:
            if p in seen:
                continue
            seen.add(p)
            out.append(p)
        return out

    def _widget_overrides(self, params, widget: str) -> dict:
        prefix = f"{widget}__"
        out = {}
        for k in params.keys():
            if not k.startswith(prefix):
                continue
            out[k[len(prefix) :]] = params.get(k)
        return out

    # ---------- stage helpers ----------
    def _stagehistory_current_stage_subquery_for_flat(self, project_ids):
        """
        returns a Subquery that gives current StageHistory.stage (pk) for a flat_id.
        Used when Checklist.stage_id doesn't exist.
        """
        if not HAS_STAGE_HISTORY:
            return None

        # StageHistory fields are expected as: project, stage, flat, is_current
        sh = (
            StageHistory.objects.filter(
                project_id__in=project_ids,
                is_current=True,
                flat_id=OuterRef("flat_id"),
            )
            .order_by("-id")
            .values("stage")[:1]
        )
        return Subquery(sh, output_field=IntegerField())

    def _annotate_effective_stage_on_checklists(self, cqs, project_ids):
        """
        Adds:
          effective_stage_id
        """
        if self._has_field(Checklist, "stage_id"):
            return cqs.annotate(effective_stage_id=F("stage_id"))

        subq = self._stagehistory_current_stage_subquery_for_flat(project_ids)
        if subq is not None and self._has_field(Checklist, "flat_id"):
            return cqs.annotate(effective_stage_id=subq)

        return cqs.annotate(effective_stage_id=V(None, output_field=IntegerField()))

    def _annotate_effective_stage_on_items(self, items_qs, project_ids):
        """
        Adds:
          effective_stage_id on ChecklistItem rows
        """
        if self._has_field(Checklist, "stage_id"):
            return items_qs.annotate(effective_stage_id=F("checklist__stage_id"))

        if HAS_STAGE_HISTORY and self._has_field(Checklist, "flat_id"):
            sh = (
                StageHistory.objects.filter(
                    project_id__in=project_ids,
                    is_current=True,
                    flat_id=OuterRef("checklist__flat_id"),
                )
                .order_by("-id")
                .values("stage")[:1]
            )
            return items_qs.annotate(effective_stage_id=Subquery(sh, output_field=IntegerField()))

        return items_qs.annotate(effective_stage_id=V(None, output_field=IntegerField()))

    def _apply_stage_filter_to_checklists(self, cqs, project_ids, stage_ids):
        """
        If stage_ids passed:
          - if Checklist.stage_id exists -> filter directly
          - else -> filter by flats whose current stage in StageHistory is stage_ids
        """
        if not stage_ids:
            return cqs, {"mode": "all", "applied": False}

        if self._has_field(Checklist, "stage_id"):
            return cqs.filter(stage_id__in=stage_ids), {"mode": "checklist.stage_id", "applied": True}

        # fallback to StageHistory current stage per flat
        if HAS_STAGE_HISTORY and self._has_field(Checklist, "flat_id"):
            flats = (
                StageHistory.objects.filter(
                    project_id__in=project_ids,
                    is_current=True,
                    stage__in=stage_ids,
                )
                .values("flat")
            )
            return cqs.filter(flat_id__in=Subquery(flats)), {"mode": "stagehistory.current_stage", "applied": True}

        # stage filter requested but can't apply
        raise ValueError("stage_id filter requested, but Checklist has no stage_id and StageHistory is unavailable.")

    # ---------- base scope ----------
    def _build_scope(self, request, overrides: dict | None = None):
        """
        Returns:
          meta, checklist_qs, cl_ids, units_total, items_qs (base)
        """
        params = request.query_params
        ov = overrides or {}

        project_ids = self._parse_int_list(params, ["project_id", "project_ids"])
        if not project_ids:
            return (
                None,
                Response(
                    {"detail": "project_id is required. Example: ?project_id=118 or ?project_id=118,120"},
                    status=400,
                ),
                [],
                0,
                None,
            )


        building_ids = self._parse_int_list(params, ["tower_id", "tower_ids", "building_id", "building_ids"])
        level_ids = self._parse_int_list(params, ["level_id", "level_ids", "floor_id", "floor_ids"])
        unit_ids = self._parse_int_list(params, ["flat_id", "flat_ids", "unit_id", "unit_ids"])
        stage_ids = self._parse_int_list(params, ["stage_id", "stage_ids"])
        checklist_ids = self._parse_int_list(params, ["checklist_id", "checklist_ids"])

        date_from = self._parse_date(params.get("date_from"))
        date_to = self._parse_date(params.get("date_to"))

        cqs = Checklist.objects.filter(project_id__in=project_ids)

        if building_ids and self._has_field(Checklist, "building_id"):
            cqs = cqs.filter(building_id__in=building_ids)

        if level_ids:
            if self._has_field(Checklist, "level_id"):
                cqs = cqs.filter(level_id__in=level_ids)
            elif self._has_field(Checklist, "floor_id"):
                cqs = cqs.filter(floor_id__in=level_ids)

        if unit_ids and self._has_field(Checklist, "flat_id"):
            cqs = cqs.filter(flat_id__in=unit_ids)

        if checklist_ids:
            cqs = cqs.filter(id__in=checklist_ids)

        if date_from:
            cqs = cqs.filter(created_at__date__gte=date_from)
        if date_to:
            cqs = cqs.filter(created_at__date__lte=date_to)

        # Apply stage filter (if provided)
        try:
            cqs, stage_meta = self._apply_stage_filter_to_checklists(cqs, project_ids, stage_ids)
        except ValueError as e:
            return None, Response({"detail": str(e)}, status=400), [], 0, None


        # annotate effective stage
        cqs = self._annotate_effective_stage_on_checklists(cqs, project_ids)

        # minimal fields used across widgets (SAFE only)
        cqs = self._safe_only(
            cqs,
            Checklist,
            [
                "id",
                "name",
                "project_id",
                "building_id",
                "flat_id",
                "stage_id",
                "created_at",
                "assigned_checker_id",
                "assigned_checker_name",
            ],
        )

        cl_ids = list(cqs.values_list("id", flat=True))

        if not cl_ids:
            meta = {
                "project_ids": project_ids,
                "filters": {
                    "building_ids": building_ids,
                    "level_ids": level_ids,
                    "unit_ids": unit_ids,
                    "stage_ids": stage_ids,
                    "checklist_ids": checklist_ids,
                    "date_from": str(date_from) if date_from else None,
                    "date_to": str(date_to) if date_to else None,
                },
                "stage_filter": stage_meta,
                "units_total": 0,
                "items_total": 0,
                "generated_at": timezone.now().isoformat(),
            }
            return meta, None, [], 0, None

        units_total = cqs.values("flat_id").distinct().count()

        items_qs = ChecklistItem.objects.filter(checklist_id__in=cl_ids)

        # status filter (ChecklistItem.status)
        statuses = self._parse_str_list(params, "status") or self._parse_str_list(params, "statuses")
        if statuses:
            items_qs = items_qs.filter(status__in=statuses)

        # annotate effective stage for stage-based widgets
        items_qs = self._annotate_effective_stage_on_items(items_qs, project_ids)

        items_total = items_qs.count()

        meta = {
            "project_ids": project_ids,
            "filters": {
                "building_ids": building_ids,
                "level_ids": level_ids,
                "unit_ids": unit_ids,
                "stage_ids": stage_ids,
                "checklist_ids": checklist_ids,
                "statuses": statuses,
                "date_from": str(date_from) if date_from else None,
                "date_to": str(date_to) if date_to else None,
            },
            "stage_filter": stage_meta,
            "units_total": units_total,
            "items_total": items_total,
            "generated_at": timezone.now().isoformat(),
        }

        return meta, cqs, cl_ids, units_total, items_qs

    # ---------- submissions load ----------
    def _load_submissions_for_items(self, item_ids, activity_from=None, activity_to=None):
        if not item_ids:
            return []

        qs = ChecklistItemSubmission.objects.filter(checklist_item_id__in=item_ids).only(
            "id",
            "checklist_item_id",
            "attempts",
            "status",
            "created_at",
            "maker_id",
            "maker_at",
            "supervisor_id",
            "supervised_at",
            "checker_id",
            "checked_at",
        )

        if activity_from or activity_to:
            q = Q()
            if activity_from:
                q &= (
                    Q(created_at__date__gte=activity_from)
                    | Q(maker_at__date__gte=activity_from)
                    | Q(supervised_at__date__gte=activity_from)
                    | Q(checked_at__date__gte=activity_from)
                )
            if activity_to:
                q &= (
                    Q(created_at__date__lte=activity_to)
                    | Q(maker_at__date__lte=activity_to)
                    | Q(supervised_at__date__lte=activity_to)
                    | Q(checked_at__date__lte=activity_to)
                )
            qs = qs.filter(q)

        return list(qs.order_by("created_at", "id"))

    def _latest_submission_map(self, subs):
        latest = {}
        best_key = {}
        for s in subs:
            iid = s.checklist_item_id
            k = (int(s.attempts or 0), s.created_at, s.id)
            prev = best_key.get(iid)
            if prev is None or k > prev:
                best_key[iid] = k
                latest[iid] = s
        return latest

    def _user_name_map(self, user_ids):
        User = get_user_model()
        out = {}
        if not user_ids:
            return out
        qs = User.objects.filter(id__in=list(user_ids)).only("id", "username", "first_name", "last_name")
        for u in qs:
            name = (f"{u.first_name} {u.last_name}").strip() or getattr(u, "username", "") or f"User#{u.id}"
            out[u.id] = name
        return out

    # ---------- widgets ----------
    def _widget_flat_progress(self, meta, items_qs, units_total, items_total, limit=None):
        agg = (
            items_qs.values("checklist__flat_id")
            .annotate(
                total_items=Count("id"),
                completed_items=Count("id", filter=Q(status="completed")),
                not_started_items=Count("id", filter=Q(status="not_started")),
                pending_for_checker_items=Count(
                    "id", filter=Q(status__in=("pending_for_inspector", "tetmpory_inspctor"))
                ),
                pending_for_maker_items=Count(
                    "id", filter=Q(status__in=("pending_for_maker", "tetmpory_Maker"))
                ),
                open_items=Count("id", filter=~Q(status="completed")),
            )
            .order_by("checklist__flat_id")
        )

        rows = []
        for r in agg:
            total_i = r["total_items"] or 0
            completed_i = r["completed_items"] or 0
            rows.append(
                {
                    "flat_id": r["checklist__flat_id"],
                    "flat_label": f"Flat#{r['checklist__flat_id']}",
                    "total_items": total_i,
                    "completed_items": completed_i,
                    "not_started_items": r["not_started_items"] or 0,
                    "pending_for_checker_items": r["pending_for_checker_items"] or 0,
                    "pending_for_maker_items": r["pending_for_maker_items"] or 0,
                    "open_items": r["open_items"] or 0,
                    "completion_percent": self._pct(completed_i, total_i),
                    "pending_for_checker_percent": self._pct(r["pending_for_checker_items"] or 0, total_i),
                    "not_started_percent": self._pct(r["not_started_items"] or 0, total_i),
                }
            )

        if limit:
            rows = rows[: int(limit)]

        return {"totals": {"units_total": units_total, "items_total": items_total}, "rows": rows}

    def _widget_status_distribution(self, meta, items_qs, units_total, items_total):
        """
        UNIT bucket rules (per flat):
          completed: all items completed
          not_started: all items not_started OR no items
          pending_for_checker: any item pending_for_inspector
          pending_for_maker: any item pending_for_maker
          else: in_progress
        """
        per_flat = (
            items_qs.values("checklist__flat_id")
            .annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status="completed")),
                not_started=Count("id", filter=Q(status="not_started")),
                p_checker=Count("id", filter=Q(status__in=("pending_for_inspector", "tetmpory_inspctor"))),
                p_maker=Count("id", filter=Q(status__in=("pending_for_maker", "tetmpory_Maker"))),
            )
        )

        unit_bucket_count = defaultdict(int)
        item_bucket_count = defaultdict(int)

        item_bucket_count["completed"] = items_qs.filter(status="completed").count()
        item_bucket_count["not_started"] = items_qs.filter(status="not_started").count()
        item_bucket_count["pending_for_checker"] = items_qs.filter(
            status__in=("pending_for_inspector", "tetmpory_inspctor")
        ).count()
        item_bucket_count["pending_for_maker"] = items_qs.filter(
            status__in=("pending_for_maker", "tetmpory_Maker")
        ).count()
        item_bucket_count["open"] = items_qs.exclude(status="completed").count()

        for r in per_flat:
            t = int(r["total"] or 0)
            if t <= 0:
                unit_bucket_count["not_started"] += 1
                continue

            if int(r["completed"] or 0) == t:
                unit_bucket_count["completed"] += 1
            elif int(r["not_started"] or 0) == t:
                unit_bucket_count["not_started"] += 1
            elif int(r["p_checker"] or 0) > 0:
                unit_bucket_count["pending_for_checker"] += 1
            elif int(r["p_maker"] or 0) > 0:
                unit_bucket_count["pending_for_maker"] += 1
            else:
                unit_bucket_count["in_progress"] += 1

        def row(key, label):
            u = unit_bucket_count.get(key, 0)
            i = item_bucket_count.get(key, 0) if key in item_bucket_count else 0
            return {
                "key": key,
                "label": label,
                "units": {"count": u, "percent": self._pct(u, units_total)},
                "items": {"count": i, "percent": self._pct(i, items_total)},
            }

        return {
            "totals": {"units_total": units_total, "items_total": items_total},
            "buckets": [
                row("not_started", "Not Started"),
                row("pending_for_maker", "Pending For Maker"),
                row("pending_for_checker", "Pending For Checker"),
                row("in_progress", "In Progress"),
                row("completed", "Completed"),
            ],
        }

    def _widget_flat_hotspots(self, meta, items_qs, units_total, items_total, limit=10):
        agg = (
            items_qs.values("checklist__flat_id")
            .annotate(
                total_items=Count("id"),
                open_items=Count("id", filter=~Q(status="completed")),
                done_items=Count("id", filter=Q(status="completed")),
            )
        )

        rows = []
        for r in agg:
            total_i = int(r["total_items"] or 0)
            open_i = int(r["open_items"] or 0)
            done_i = int(r["done_items"] or 0)
            completion = self._pct(done_i, total_i)
            flat_id = r["checklist__flat_id"]
            rows.append(
                {
                    "flat_id": flat_id,
                    "flat_label": f"Flat#{flat_id}",
                    "units": {"count": 1, "percent_of_all_units": self._pct(1, units_total)},
                    "items": {"total": total_i, "open": open_i, "done": done_i},
                    "completion_percent": completion,
                    "report_url": f"/api/checklists/reports/unit/?flat_id={flat_id}",
                    "logs_url": f"/api/checklists/reports/unit-logs/?flat_id={flat_id}",
                }
            )

        rows.sort(key=lambda x: (x["items"]["open"], -x["completion_percent"]), reverse=True)
        rows = rows[: int(limit or 10)]
        return {"limit": int(limit or 10), "rows": rows}

    def _widget_question_hotspots(self, request, meta, items_qs, units_total, items_total, overrides: dict):
        status_bucket = (overrides.get("status_bucket") or "open_only").strip().lower()
        limit = int(overrides.get("limit") or 20)

        qs = items_qs

        # widget-only filters
        stage_ids = self._parse_int_list(request.query_params, ["question_hotspots__stage_id", "question_hotspots__stage_ids"])
        checklist_ids = self._parse_int_list(request.query_params, ["question_hotspots__checklist_id", "question_hotspots__checklist_ids"])
        building_ids = self._parse_int_list(request.query_params, ["question_hotspots__building_id", "question_hotspots__building_ids", "question_hotspots__tower_id", "question_hotspots__tower_ids"])

        if stage_ids:
            qs = qs.filter(effective_stage_id__in=stage_ids)
        if checklist_ids:
            qs = qs.filter(checklist_id__in=checklist_ids)
        if building_ids and self._has_field(Checklist, "building_id"):
            qs = qs.filter(checklist__building_id__in=building_ids)

        if self._has_field(ChecklistItem, "room_id"):
            room_ids = self._parse_int_list(request.query_params, ["question_hotspots__room_id", "question_hotspots__room_ids"])
            if room_ids:
                qs = qs.filter(room_id__in=room_ids)

        if status_bucket == "open_only":
            qs = qs.exclude(status="completed")

        grouped = (
            qs.values("title")
            .annotate(
                total_items=Count("id"),
                open_items=Count("id", filter=~Q(status="completed")),
                done_items=Count("id", filter=Q(status="completed")),
                open_units=Count("checklist__flat_id", filter=~Q(status="completed"), distinct=True),
                done_units=Count("checklist__flat_id", filter=Q(status="completed"), distinct=True),
                total_units=Count("checklist__flat_id", distinct=True),
            )
        )

        rows = []
        for g in grouped:
            total_i = int(g["total_items"] or 0)
            open_i = int(g["open_items"] or 0)
            done_i = int(g["done_items"] or 0)

            open_u = int(g["open_units"] or 0)
            total_u = int(g["total_units"] or 0)

            rows.append(
                {
                    "question": g["title"] or "",
                    "items": {
                        "total": total_i,
                        "open": open_i,
                        "done": done_i,
                        "open_percent": self._pct(open_i, total_i),
                    },
                    "units": {
                        "total": total_u,
                        "open": open_u,
                        "done": int(g["done_units"] or 0),
                        "open_percent": self._pct(open_u, total_u),
                    },
                }
            )

        rows.sort(key=lambda x: (x["units"]["open"], x["items"]["open"]), reverse=True)
        rows = rows[:limit]
        return {"status_bucket": status_bucket, "limit": limit, "rows": rows}

    def _widget_bottleneck_stages(self, items_qs, units_total):
        """
        Stages with > 50% open items (open = status != completed).
        Uses effective_stage_id (Checklist.stage_id OR StageHistory current stage per flat).
        """
        qs = (
            items_qs.values("effective_stage_id")
            .annotate(
                total_items=Count("id"),
                open_items=Count("id", filter=~Q(status="completed")),
                total_units=Count("checklist__flat_id", distinct=True),
                open_units=Count("checklist__flat_id", filter=~Q(status="completed"), distinct=True),
            )
        )

        rows = []
        for r in qs:
            stage_id = r["effective_stage_id"]
            total_i = int(r["total_items"] or 0)
            open_i = int(r["open_items"] or 0)
            open_pct = self._pct(open_i, total_i)

            if open_pct < 50.0:
                continue

            rows.append(
                {
                    "stage_id": stage_id,
                    "stage": f"Stage#{stage_id}" if stage_id is not None else "Stage#NA",
                    "items": {"total": total_i, "open": open_i, "open_percent": open_pct},
                    "units": {
                        "total": int(r["total_units"] or 0),
                        "open": int(r["open_units"] or 0),
                        "open_percent": self._pct(int(r["open_units"] or 0), int(r["total_units"] or 0)),
                    },
                }
            )

        rows.sort(key=lambda x: (x["items"]["open_percent"], x["items"]["open"]), reverse=True)
        return {"rows": rows}

    def _widget_pareto_pending(self, request, items_qs, overrides: dict):
        dimension = (overrides.get("dimension") or "checklist_title").strip().lower()
        limit = int(overrides.get("limit") or 10)

        qs = items_qs.exclude(status="completed")

        if dimension == "question":
            group_field = "title"
        elif dimension == "stage":
            group_field = "effective_stage_id"
        elif dimension == "checklist_title":
            group_field = "checklist__name"
        elif dimension == "room" and self._has_field(ChecklistItem, "room_id"):
            group_field = "room_id"
        elif dimension.startswith("category_level") and self._has_field(ChecklistItem, dimension):
            group_field = dimension
        else:
            group_field = "checklist__name"

        grouped = (
            qs.values(group_field)
            .annotate(
                open_items=Count("id"),
                open_units=Count("checklist__flat_id", distinct=True),
            )
            .order_by("-open_items")
        )

        rows = []
        for g in grouped[:limit]:
            key = g.get(group_field)
            rows.append(
                {
                    "key": key if key is not None else "",
                    "open_items": int(g["open_items"] or 0),
                    "open_units": int(g["open_units"] or 0),
                }
            )

        total_open = sum(r["open_items"] for r in rows) or 0
        running = 0
        for r in rows:
            running += r["open_items"]
            r["cum_open_items"] = running
            r["cum_percent"] = self._pct(running, total_open)

        return {"dimension": dimension, "limit": limit, "rows": rows}

    def _widget_activity_velocity(self, request, cqs, items_qs, overrides: dict):
        activity_days = overrides.get("activity_days")
        a_from = self._parse_date(overrides.get("activity_from") or request.query_params.get("activity_from"))
        a_to = self._parse_date(overrides.get("activity_to") or request.query_params.get("activity_to"))

        if activity_days:
            try:
                days = int(activity_days)
            except Exception:
                days = 30
            a_to = a_to or timezone.localdate()
            a_from = a_from or (a_to - timedelta(days=max(days - 1, 0)))
        else:
            if not a_from and not a_to:
                a_to = timezone.localdate()
                a_from = a_to - timedelta(days=29)

        cl_to_flat = {r["id"]: r["flat_id"] for r in cqs.values("id", "flat_id")}

        items = list(items_qs.only("id", "checklist_id", "status"))
        item_to_flat = {it.id: cl_to_flat.get(it.checklist_id) for it in items}

        subs = self._load_submissions_for_items([it.id for it in items], activity_from=a_from, activity_to=a_to)

        touched_units_by_day = defaultdict(set)
        completed_units_by_day = defaultdict(set)
        touched_items_by_day = defaultdict(set)
        completed_items_by_day = defaultdict(set)

        for s in subs:
            t = s.checked_at or s.supervised_at or s.maker_at or s.created_at
            if not t:
                continue
            d = t.date()
            if a_from and d < a_from:
                continue
            if a_to and d > a_to:
                continue

            iid = s.checklist_item_id
            fid = item_to_flat.get(iid)
            touched_items_by_day[d].add(iid)
            if fid is not None:
                touched_units_by_day[d].add(fid)

            if (s.status or "") == "completed":
                completed_items_by_day[d].add(iid)
                if fid is not None:
                    completed_units_by_day[d].add(fid)

        series = []
        if a_from and a_to:
            cur = a_from
            while cur <= a_to:
                series.append(
                    {
                        "date": cur.isoformat(),
                        "units_touched": len(touched_units_by_day.get(cur, set())),
                        "units_completed": len(completed_units_by_day.get(cur, set())),
                        "items_touched": len(touched_items_by_day.get(cur, set())),
                        "items_completed": len(completed_items_by_day.get(cur, set())),
                    }
                )
                cur += timedelta(days=1)

        return {"range": {"activity_from": str(a_from), "activity_to": str(a_to)}, "series": series}

    def _widget_team_and_workload(self, request, cqs, items_qs, overrides: dict, mode: str):
        role = (overrides.get("role") or request.query_params.get("role") or "ALL").strip().upper()
        user_id_filter = overrides.get("user_id") or request.query_params.get("user_id")
        try:
            user_id_filter = int(user_id_filter) if user_id_filter not in (None, "", "null", "None") else None
        except Exception:
            user_id_filter = None

        cl_map = {c.id: c for c in cqs}

        items = list(items_qs.only("id", "checklist_id", "status"))
        item_ids = [it.id for it in items]

        subs = self._load_submissions_for_items(item_ids)
        latest = self._latest_submission_map(subs)

        per_user = defaultdict(lambda: {
            "units_completed": set(),
            "units_pending": set(),
            "units_touched": set(),
            "items_completed": 0,
            "items_pending": 0,
            "items_touched": 0,
        })

        user_ids_seen = set()

        for it in items:
            c = cl_map.get(it.checklist_id)
            if not c:
                continue
            flat_id = getattr(c, "flat_id", None)
            st = (it.status or "").strip()

            sub = latest.get(it.id)
            maker_id = getattr(sub, "maker_id", None) if sub else None
            checker_id = getattr(c, "assigned_checker_id", None) or (getattr(sub, "checker_id", None) if sub else None)
            supervisor_id = getattr(sub, "supervisor_id", None) if sub else None

            target_user = None
            target_role = None

            if st in ("pending_for_maker", "tetmpory_Maker"):
                target_user = maker_id
                target_role = "MAKER"
            elif st in ("pending_for_inspector", "tetmpory_inspctor"):
                target_user = checker_id
                target_role = "CHECKER"
            elif st == "pending_for_supervisor":
                target_user = supervisor_id
                target_role = "SUPERVISOR"
            elif st == "not_started":
                target_user = None
                target_role = "INITIALISER"
            elif st == "completed":
                target_user = checker_id or maker_id
                target_role = "CHECKER" if checker_id else "MAKER"
            else:
                target_user = maker_id
                target_role = "MAKER"

            if role not in ("ALL", "", None):
                if target_role != role:
                    continue

            if user_id_filter and target_user != user_id_filter:
                continue

            if target_user is None:
                continue

            user_ids_seen.add(target_user)

            per_user[target_user]["items_touched"] += 1
            if flat_id is not None:
                per_user[target_user]["units_touched"].add(flat_id)

            if st == "completed":
                per_user[target_user]["items_completed"] += 1
                if flat_id is not None:
                    per_user[target_user]["units_completed"].add(flat_id)
            else:
                per_user[target_user]["items_pending"] += 1
                if flat_id is not None:
                    per_user[target_user]["units_pending"].add(flat_id)

        name_map = self._user_name_map(user_ids_seen)

        rows = []
        for uid, r in per_user.items():
            u_completed = len(r["units_completed"])
            u_pending = len(r["units_pending"])
            u_touched = len(r["units_touched"])

            rows.append({
                "user_id": uid,
                "user_name": name_map.get(uid) or f"User#{uid}",
                "role": role if role != "ALL" else "MIXED",
                "units": {
                    "completed": u_completed,
                    "pending": u_pending,
                    "touched": u_touched,
                    "completion_percent": self._pct(u_completed, (u_completed + u_pending)),
                },
                "items": {
                    "completed": r["items_completed"],
                    "pending": r["items_pending"],
                    "touched": r["items_touched"],
                    "completion_percent": self._pct(r["items_completed"], (r["items_completed"] + r["items_pending"])),
                },
            })

        rows.sort(key=lambda x: (x["units"]["touched"], x["items"]["touched"]), reverse=True)
        return {"role": role, "rows": rows}

    def _widget_role_coverage(self, cqs, items_qs):
        units_with_checklists = cqs.values("flat_id").distinct().count()

        # checker assignment exists only if field exists
        if self._has_field(Checklist, "assigned_checker_id"):
            units_with_checker = cqs.exclude(assigned_checker_id__isnull=True).values("flat_id").distinct().count()
        else:
            units_with_checker = 0

        units_with_open = items_qs.exclude(status="completed").values("checklist__flat_id").distinct().count()

        return {
            "units": {
                "with_checklists": {"count": units_with_checklists, "percent": self._pct(units_with_checklists, units_with_checklists)},
                "with_checker_assigned": {"count": units_with_checker, "percent": self._pct(units_with_checker, units_with_checklists)},
                "with_open_items": {"count": units_with_open, "percent": self._pct(units_with_open, units_with_checklists)},
            }
        }

    def _widget_detailed_items(self, request, cqs, items_qs, overrides: dict):
        page = int(overrides.get("page") or 1)
        page_size = int(overrides.get("page_size") or 50)
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)

        cl_map = {c.id: c for c in cqs}
        items = list(items_qs.only("id", "title", "status", "checklist_id"))
        item_ids = [it.id for it in items]

        subs = self._load_submissions_for_items(item_ids)
        latest = self._latest_submission_map(subs)

        user_ids = set()
        for s in latest.values():
            if s.maker_id:
                user_ids.add(s.maker_id)
            if s.checker_id:
                user_ids.add(s.checker_id)
            if s.supervisor_id:
                user_ids.add(s.supervisor_id)
        for c in cqs:
            if getattr(c, "assigned_checker_id", None):
                user_ids.add(c.assigned_checker_id)

        name_map = self._user_name_map(user_ids)

        rows = []
        for it in items:
            c = cl_map.get(it.checklist_id)
            if not c:
                continue
            sub = latest.get(it.id)

            last_at = None
            if sub:
                last_at = sub.checked_at or sub.supervised_at or sub.maker_at or sub.created_at

            rows.append({
                "item_id": it.id,
                "item_title": it.title,
                "status": it.status,
                "checklist_id": c.id,
                "checklist_name": getattr(c, "name", "") or "",
                "flat_id": getattr(c, "flat_id", None),
                "flat_label": f"Flat#{getattr(c,'flat_id',None)}",
                # ✅ effective stage (works even without Checklist.stage_id)
                "effective_stage_id": getattr(it, "effective_stage_id", None),
                "team": {
                    "maker_id": getattr(sub, "maker_id", None) if sub else None,
                    "maker_name": name_map.get(getattr(sub, "maker_id", None)) if sub else "",
                    "checker_id": getattr(c, "assigned_checker_id", None) or (getattr(sub, "checker_id", None) if sub else None),
                    "checker_name": getattr(c, "assigned_checker_name", "") or name_map.get(getattr(c, "assigned_checker_id", None)) or "",
                },
                "attempts": int(getattr(sub, "attempts", 0) or 0) if sub else 0,
                "latest_submission_status": getattr(sub, "status", "") if sub else "",
                "last_activity_at": last_at.isoformat() if last_at else "",
            })

        rows.sort(key=lambda x: (x["last_activity_at"] or ""), reverse=True)

        total = len(rows)
        start = (page - 1) * page_size
        end = start + page_size
        page_rows = rows[start:end]

        return {
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "has_next": end < total,
            },
            "rows": page_rows,
        }

    # ---------- main GET ----------
    def get(self, request):
        only = self._parse_str_list(request.query_params, "only")
        skip = self._parse_str_list(request.query_params, "skip")

        widgets = list(self.ALL_WIDGETS)
        if only:
            widgets = [w for w in widgets if w in only]
        if skip:
            widgets = [w for w in widgets if w not in skip]

        meta, cqs, cl_ids, units_total, items_qs = self._build_scope(request)
        if isinstance(cqs, Response):
            return cqs
        if meta is None:
            return Response({"detail": "scope build failed"}, status=400)

        if not cl_ids:
            return Response({"meta": {**meta, "only": only, "skip": skip}, "widgets": {}}, status=200)

        items_total = meta.get("items_total", 0)

        out = {"meta": {**meta, "only": only, "skip": skip}, "widgets": {}}
        global_limit = request.query_params.get("limit")

        for w in widgets:
            ov = self._widget_overrides(request.query_params, w)

            if w == "flat_progress":
                out["widgets"][w] = self._widget_flat_progress(
                    meta, items_qs, units_total, items_total, limit=ov.get("limit") or global_limit
                )

            elif w == "status_distribution":
                out["widgets"][w] = self._widget_status_distribution(meta, items_qs, units_total, items_total)

            elif w == "flat_hotspots":
                out["widgets"][w] = self._widget_flat_hotspots(
                    meta, items_qs, units_total, items_total, limit=ov.get("limit") or global_limit or 10
                )

            elif w == "question_hotspots":
                out["widgets"][w] = self._widget_question_hotspots(request, meta, items_qs, units_total, items_total, ov)

            elif w == "bottleneck_stages":
                out["widgets"][w] = self._widget_bottleneck_stages(items_qs, units_total)

            elif w == "pareto_pending":
                out["widgets"][w] = self._widget_pareto_pending(request, items_qs, ov)

            elif w == "activity_velocity":
                out["widgets"][w] = self._widget_activity_velocity(request, cqs, items_qs, ov)

            elif w == "team_performance":
                out["widgets"][w] = self._widget_team_and_workload(request, cqs, items_qs, ov, mode="team_performance")

            elif w == "user_workload":
                out["widgets"][w] = self._widget_team_and_workload(request, cqs, items_qs, ov, mode="user_workload")

            elif w == "role_coverage":
                out["widgets"][w] = self._widget_role_coverage(cqs, items_qs)

            elif w == "detailed_items":
                out["widgets"][w] = self._widget_detailed_items(request, cqs, items_qs, ov)

        return Response(out, status=200)

