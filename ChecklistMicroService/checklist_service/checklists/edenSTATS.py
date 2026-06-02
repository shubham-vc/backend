# views_stats.py
import re
from collections import defaultdict

from django.db.models import (
    Count, Q, F, IntegerField, Exists, OuterRef, Sum, Case, When,
    Value as V, Subquery, CharField
)
from django.db.models.functions import Coalesce, Cast, Concat
from rest_framework.viewsets import ViewSet
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import ChecklistItem, ChecklistItemSubmission
# StageHistory is optional; we use it if present for units_progress
try:
    from .models import StageHistory  # noqa
    HAS_STAGE_HISTORY = True
except Exception:
    HAS_STAGE_HISTORY = False

from .serializers_stats import ProjectStatsSerializer
# views_stats.py (ya jaha tum stats views rakhte ho)

from collections import OrderedDict

from django.db.models import Count
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from checklists.models import Checklist, ChecklistItem, StageHistory
from .serializers_stats import ProjectDeepStatsSerializer
from datetime import timedelta

from django.utils import timezone
from django.db.models import Count, Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from .serializers_stats import (
    ProjectStatsSerializer,
    ProjectDeepStatsSerializer,
    ParetoStatsSerializer,
    StatsFilterOptionsSerializer,
    FlatRoomStatsSerializer,
)

from .models import ChecklistItem, ChecklistItemSubmission

# --------------------- Helpers ---------------------

# Project-independent filters (we handle project ids separately and strictly)
FILTER_MAP = {
    # "project_id": "project_id",  # handled separately via __in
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


# ---- Master label helpers (adjust according to your other microservices) ----

def get_room_labels(project_id: int, room_ids):
    """
    room_ids -> {id: 'Bedroom 1', ...}
    TODO: yaha tum apne clientsetup / project microservice se hit karke
    actual names laa sakte ho.
    Abhi ke liye simple fallback.
    """
    ids = {int(r) for r in room_ids if r is not None}
    return {rid: f"Room #{rid}" for rid in ids}


def get_category_labels(project_id: int, category_ids):
    """
    category_ids -> {id: 'Waterproofing – Toilet', ...}
    TODO: yaha tum apne Category master se call laga sakte ho.
    Abhi ke liye simple fallback.
    """
    ids = {int(c) for c in category_ids if c is not None}
    return {cid: f"Category #{cid}" for cid in ids}


# Pareto ke supported dimensions (ChecklistItem based)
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

# Same dimensions, but ChecklistItemSubmission base par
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
    """Filters for StageHistory (optional)."""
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

    # repeated keys
    if hasattr(qd, "getlist"):
        tokens += qd.getlist("project_id")
        tokens += qd.getlist("project_id[]")  # axios array style

    # csv
    csv = qd.get("project_id")
    if csv:
        tokens += str(csv).split(",")

    ids = []
    for tok in tokens:
        if tok in (None, "", "null", "None"):
            continue
        s = str(tok).strip()
        for m in re.findall(r"\d+", s):      # pull numeric chunks (tolerate '64/')
            try:
                ids.append(int(m))
            except Exception:
                pass

    return sorted(set(ids))

# --------------------- ViewSet ---------------------

class StatsViewSet(ViewSet):
    """
    Project-wise analytics (strictly limited to given project_id(s)).
    Mandatory param: project_id (single or multi).
    Features:
      • Snags raised vs inspected/not inspected (strict|status)
      • Lifecycle buckets: repair_in_progress, repaired, reviewed, closed
      • KPI totals (project-level)
      • Category & subcategory breakdowns
      • Category multi-submissions (>1) totals + Top-5 by subcategory (level via ?top_level=1..6)
      • Stage-wise status per role (inspector/maker/supervisor)
      • Multi-submission items grouped by user_id
      • Units progress (inspector raised / verification completed / handover given) if StageHistory exists
    """
    permission_classes = [IsAuthenticated]  # adjust as needed

    @action(detail=False, methods=["GET"])
    def snags(self, request):
        params = request.query_params
        mode = (params.get("mode") or "strict").lower()

        # ---- PROJECT IDS (MANDATORY) ----
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {"detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"},
                status=400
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

        # ---- Base items (snags) strictly for given project ids ----
        items_qs = ChecklistItem.objects.all()
        if not params.get("include_ignored"):
            items_qs = items_qs.filter(ignore_now=False)
        items_qs = _apply_item_filters(items_qs, params)
        items_qs = items_qs.filter(checklist__project_id__in=project_ids)
        items_qs = items_qs.annotate(project=F("checklist__project_id"))

        # ---- Snags inspected / not inspected ----
        if mode == "status":
            not_inspected_q = (
                Q(status__iexact="not_started") |
                Q(status__iexact="pending_for_inspector") |
                Q(status__iexact="tetmpory_inspctor")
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
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .filter(Q(inspector_photo__isnull=False) | Q(extra_images__who_did="inspector"))
            )
            items_qs = items_qs.annotate(inspected_flag=inspected_exists)
            agg = (
                items_qs.values("project")
                .annotate(
                    total=Count("id"),
                    inspected=Sum(Case(When(inspected_flag=True, then=1), default=0, output_field=IntegerField())),
                )
                .annotate(not_inspected=F("total") - F("inspected"))
                .order_by("project")
            )

        # ---- Submission queryset (project-limited) ----
        sub_qs = ChecklistItemSubmission.objects.all()
        # non-project filters on parent checklist
        for p, field in FILTER_MAP.items():
            v = params.get(p)
            if v not in (None, "", "null", "None"):
                sub_qs = sub_qs.filter(**{f"checklist_item__checklist__{field}": v})
        # project restriction
        sub_qs = sub_qs.filter(checklist_item__checklist__project_id__in=project_ids)
        if (df := params.get("date_from")):
            sub_qs = sub_qs.filter(created_at__date__gte=df)
        if (dt := params.get("date_to")):
            sub_qs = sub_qs.filter(created_at__date__lte=dt)

        # ---- KPI totals (project-level) ----
        desgrag_by_repairer = (
            sub_qs.filter(maker_at__isnull=False)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project").annotate(c=Count("id"))
        )
        desgrag_by_repairer_map = {r["project"]: r["c"] for r in desgrag_by_repairer}

        checked_by_reviewer = (
            sub_qs.filter(supervised_at__isnull=False)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project").annotate(c=Count("id"))
        )
        checked_by_reviewer_map = {r["project"]: r["c"] for r in checked_by_reviewer}

        inspector_involved = sub_qs.filter(
            Q(inspector_photo__isnull=False) | Q(extra_images__who_did="inspector")
        )
        resnag_times = (
            inspector_involved
            .annotate(project=F("checklist_item__checklist__project_id"))
            .annotate(extra_attempts=Case(
                When(attempts__gt=1, then=F("attempts") - V(1)),
                default=V(0), output_field=IntegerField()))
            .values("project").annotate(times=Sum("extra_attempts"))
        )
        resnag_times_map = {r["project"]: int(r["times"] or 0) for r in resnag_times}

        rejected_filter = Q(status__iexact="rejected_by_supervisor") | Q(status__iexact="rejected_by_checker")
        reviewer_rejected_times = (
            sub_qs.filter(rejected_filter)
            .annotate(project=F("checklist_item__checklist__project_id"))
            .values("project").annotate(c=Count("id"))
        )
        reviewer_rejected_times_map = {r["project"]: r["c"] for r in reviewer_rejected_times}

        offered_items = (
            items_qs.filter(status__iexact="pending_for_inspector")
            .values("project").annotate(c=Count("id"))
        )
        offered_items_map = {r["project"]: r["c"] for r in offered_items}

        offered_but_rejected_map = reviewer_rejected_times_map.copy()

        # ---- Category & subcategory breakdowns ----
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
                items_qs
                .exclude(**{f"{lvl_field}__isnull": True})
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
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .filter(Q(checked_at__isnull=False) | Q(status__iexact="completed"))
            ),
            sub_supervised=Exists(
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .filter(supervised_at__isnull=False)
            ),
            sub_maker_started=Exists(
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .filter(maker_at__isnull=False)
            ),
            sub_pending_maker=Exists(
                ChecklistItemSubmission.objects
                .filter(checklist_item_id=OuterRef("pk"))
                .filter(status__iexact="Pending for Maker")
            ),
        )

        closed_cond = Q(sub_closed=True) | Q(status__iexact="completed")
        reviewed_cond = Q(sub_supervised=True) & ~closed_cond
        repaired_cond = Q(sub_maker_started=True) & ~Q(sub_supervised=True) & ~closed_cond
        rip_cond = (
            (Q(sub_pending_maker=True) | Q(status__iexact="pending_for_maker") | Q(status__iexact="tetmpory_Maker"))
            & ~Q(sub_maker_started=True) & ~Q(sub_supervised=True) & ~closed_cond
        )

        status_agg = (
            items_flagged.values("project")
            .annotate(
                total=Count("id"),
                repair_in_progress=Sum(Case(When(rip_cond, then=1), default=0, output_field=IntegerField())),
                repaired=Sum(Case(When(repaired_cond, then=1), default=0, output_field=IntegerField())),
                reviewed=Sum(Case(When(reviewed_cond, then=1), default=0, output_field=IntegerField())),
                closed=Sum(Case(When(closed_cond, then=1), default=0, output_field=IntegerField())),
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

        # ---------- Category totals where submissions > 1 + Top-5 by subcategory ----------
        sub_count_sq = (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id").annotate(ct=Count("id"))
            .values("ct")[:1]
        )
        items_subcounted = items_qs.annotate(submissions_count=Coalesce(Subquery(sub_count_sq), V(0)))
        multi_items = items_subcounted.filter(submissions_count__gt=1)

        cat_multi_totals_qs = (
            multi_items.values("project", "checklist__category").annotate(c=Count("id"))
        )
        cat_multi_totals_map = {}
        for r in cat_multi_totals_qs:
            pid, cat, cnt = r["project"], r["checklist__category"], r["c"]
            if cat is None:
                continue
            cat_multi_totals_map.setdefault(pid, {})
            cat_multi_totals_map[pid][cat] = cnt

        try:
            top_level = int(request.query_params.get("top_level") or 1)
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

        # ---------- Stage-wise unit status (Inspector / Maker / Supervisor) ----------
        sub_count_sq_stage = (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id").annotate(ct=Count("id"))
            .values("ct")[:1]
        )
        items_stage_flagged = (
            items_qs
            .annotate(
                stage_id=F("checklist__stage_id"),
                # FIX: Concat with CharField casting to avoid mixed-type error
                unit_key=Concat(
                    Cast(Coalesce(F("checklist__flat_id"), V(0)), output_field=CharField()),
                    V(":", output_field=CharField()),
                    Cast(Coalesce(F("checklist__room_id"), V(0)), output_field=CharField()),
                    V(":", output_field=CharField()),
                    Cast(Coalesce(F("checklist__zone_id"), V(0)), output_field=CharField()),
                    output_field=CharField(),
                ),
                submissions_count=Coalesce(Subquery(sub_count_sq_stage), V(0)),

                # global closed flags
                has_closed_sub=Exists(
                    ChecklistItemSubmission.objects
                    .filter(checklist_item_id=OuterRef("pk"))
                    .filter(Q(checked_at__isnull=False) | Q(status__iexact="completed"))
                ),
                item_closed_flag=Case(
                    When(status__iexact="completed", then=1), default=0, output_field=IntegerField()
                ),

                # maker progress & waits
                has_maker_progress=Exists(
                    ChecklistItemSubmission.objects
                    .filter(checklist_item_id=OuterRef("pk"))
                    .filter(maker_at__isnull=False)
                ),
                maker_wait_item=Case(
                    When(status__iexact="pending_for_maker", then=1),
                    When(status__iexact="tetmpory_Maker", then=1),
                    default=0, output_field=IntegerField(),
                ),
                maker_wait_sub=Exists(
                    ChecklistItemSubmission.objects
                    .filter(checklist_item_id=OuterRef("pk"))
                    .filter(status__iexact="Pending for Maker")
                ),

                # supervisor progress & waits
                has_supervised_progress=Exists(
                    ChecklistItemSubmission.objects
                    .filter(checklist_item_id=OuterRef("pk"))
                    .filter(supervised_at__isnull=False)
                ),
                supervisor_wait_item=Case(
                    When(status__iexact="pending_for_supervisor", then=1),
                    default=0, output_field=IntegerField(),
                ),
                supervisor_wait_sub=Exists(
                    ChecklistItemSubmission.objects
                    .filter(checklist_item_id=OuterRef("pk"))
                    .filter(status__iexact="pending_supervisor")
                ),

                # inspector waits
                inspector_wait_item=Case(
                    When(status__iexact="not_started", then=1),
                    When(status__iexact="pending_for_inspector", then=1),
                    When(status__iexact="tetmpory_inspctor", then=1),
                    default=0, output_field=IntegerField(),
                ),

                # special lever: checklist WIP (for inspector pending rule)
                checklist_wip=Case(
                    When(checklist__status__iexact="work_in_progress", then=1),
                    default=0, output_field=IntegerField(),
                ),
            )
        )

        stage_unit_agg = (
            items_stage_flagged
            .values("project", "stage_id", "unit_key")
            .annotate(
                any_closed_sub=Sum(Case(When(has_closed_sub=True, then=1), default=0, output_field=IntegerField())),
                any_closed_item=Sum("item_closed_flag"),

                any_maker_progress=Sum(Case(When(has_maker_progress=True, then=1), default=0, output_field=IntegerField())),
                any_maker_wait=Sum("maker_wait_item") + Sum(Case(When(maker_wait_sub=True, then=1), default=0, output_field=IntegerField())),

                any_supervised_progress=Sum(Case(When(has_supervised_progress=True, then=1), default=0, output_field=IntegerField())),
                any_supervisor_wait=Sum("supervisor_wait_item") + Sum(Case(When(supervisor_wait_sub=True, then=1), default=0, output_field=IntegerField())),

                any_inspector_wait=Sum("inspector_wait_item"),
                sum_submissions=Sum("submissions_count"),
                any_checklist_wip=Sum("checklist_wip"),
            )
            .values(
                "project", "stage_id",
                "any_closed_sub", "any_closed_item",
                "any_maker_progress", "any_maker_wait",
                "any_supervised_progress", "any_supervisor_wait",
                "any_inspector_wait", "sum_submissions", "any_checklist_wip",
            )
        )

        inspector_stage_map = {}
        maker_stage_map = {}
        supervisor_stage_map = {}

        for r in stage_unit_agg:
            pid = r["project"]
            sid = r["stage_id"]
            if sid is None:
                continue

            def bump(bucket_map, pid, sid, key):
                bucket_map.setdefault(pid, {}).setdefault(sid, {"pending": 0, "work_in_progress": 0, "completed": 0})
                bucket_map[pid][sid][key] += 1

            closed = (r["any_closed_sub"] > 0) or (r["any_closed_item"] > 0)

            # Inspector classification (precedence)
            if closed:
                bump(inspector_stage_map, pid, sid, "completed")
            elif r["any_checklist_wip"] > 0 and (r["sum_submissions"] or 0) > 1:
                bump(inspector_stage_map, pid, sid, "pending")  # special pending rule
            elif r["any_maker_progress"] > 0:
                bump(inspector_stage_map, pid, sid, "work_in_progress")
            elif r["any_inspector_wait"] > 0:
                bump(inspector_stage_map, pid, sid, "pending")
            else:
                bump(inspector_stage_map, pid, sid, "pending")

            # Maker classification
            if closed:
                bump(maker_stage_map, pid, sid, "completed")
            elif r["any_maker_progress"] > 0:
                bump(maker_stage_map, pid, sid, "work_in_progress")
            elif r["any_maker_wait"] > 0:
                bump(maker_stage_map, pid, sid, "pending")
            else:
                bump(maker_stage_map, pid, sid, "pending")

            # Supervisor classification
            if closed:
                bump(supervisor_stage_map, pid, sid, "completed")
            elif r["any_supervised_progress"] > 0:
                bump(supervisor_stage_map, pid, sid, "work_in_progress")
            elif r["any_supervisor_wait"] > 0:
                bump(supervisor_stage_map, pid, sid, "pending")
            else:
                bump(supervisor_stage_map, pid, sid, "pending")

        # ---------- Multi-submission items grouped by user (project-wise) ----------
        sub_count_sq_users = (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id=OuterRef("pk"))
            .values("checklist_item_id").annotate(ct=Count("id"))
            .values("ct")[:1]
        )
        items_with_multi = (
            items_qs
            .annotate(submissions_count=Coalesce(Subquery(sub_count_sq_users), V(0)))
            .filter(submissions_count__gt=1)
            .values_list("id", flat=True)
        )

        pairs = set()
        for row in (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id__in=items_with_multi)
            .values("checklist_item_id", "checklist_item__checklist__project_id", "maker_id", "supervisor_id", "checker_id")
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
            top_users = int(request.query_params.get("top_users") or 0)
        except Exception:
            top_users = 0

        multi_by_user_map = defaultdict(list)
        for (pid, uid), cnt in by_project_user.items():
            multi_by_user_map[pid].append({"user_id": uid, "items_count": int(cnt)})

        for pid, arr in multi_by_user_map.items():
            arr.sort(key=lambda x: (-x["items_count"], x["user_id"]))
            if top_users and top_users > 0:
                multi_by_user_map[pid] = arr[:top_users]

        # ---------- Units progress (via StageHistory if available) ----------
        units_progress_map = {pid: {"raised_by_inspector": 0, "verification_completed": 0, "handover_given": 0}
                              for pid in project_ids}
        if HAS_STAGE_HISTORY:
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
            # raised_by_inspector: status='started' distinct units
            raised_qs = (sh_qs.filter(status__iexact="started")
                         .values("project").annotate(c=Count("unit_key", distinct=True)))
            for r in raised_qs:
                units_progress_map[r["project"]]["raised_by_inspector"] = r["c"]

            # verification_completed: status='completed' distinct units
            ver_qs = (sh_qs.filter(status__iexact="completed")
                      .values("project").annotate(c=Count("unit_key", distinct=True)))
            for r in ver_qs:
                units_progress_map[r["project"]]["verification_completed"] = r["c"]

            # handover_given: crm_hoto True OR crm_completed_by not null
            ho_qs = (sh_qs.filter(Q(crm_hoto=True) | Q(crm_completed_by__isnull=False))
                     .values("project").annotate(c=Count("unit_key", distinct=True)))
            for r in ho_qs:
                units_progress_map[r["project"]]["handover_given"] = r["c"]

        # ---- Build response ----
        def pct(n, d): return round((float(n) * 100.0 / float(d)), 2) if d else 0.0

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
                cat_section.append({
                    "category_id": cat,
                    "snags": int(proj_cat_totals.get(cat, 0)),
                    "subcategories": levels_payload
                })

            s_map = status_map.get(pid, {"repair_in_progress": 0, "repaired": 0, "reviewed": 0, "closed": 0})

            # category multi-submissions payload
            proj_multi_totals = cat_multi_totals_map.get(pid, {}) or {}
            proj_multi_top5   = cat_multi_top5_map.get(pid, {}) or {}

            multi_totals_list = [
                {"category_id": cat, "count": int(cnt)}
                for cat, cnt in sorted(proj_multi_totals.items(), key=lambda t: t[0])
            ]
            multi_top5_list = []
            for cat in sorted(proj_multi_top5.keys()):
                top5_pairs = proj_multi_top5[cat]
                multi_top5_list.append({
                    "category_id": cat,
                    "level_used": top_level,
                    "top5": [{"subcategory_id": sid, "count": c} for sid, c in top5_pairs]
                })

            # stage arrays (sorted for stability)
            inspector_stage_rows = [
                {"stage_id": sid,
                 "pending":  int(v.get("pending", 0)),
                 "work_in_progress": int(v.get("work_in_progress", 0)),
                 "completed": int(v.get("completed", 0))}
                for sid, v in (inspector_stage_map.get(pid, {}) or {}).items()
            ]
            inspector_stage_rows.sort(key=lambda x: x["stage_id"])

            maker_stage_rows = [
                {"stage_id": sid,
                 "pending":  int(v.get("pending", 0)),
                 "work_in_progress": int(v.get("work_in_progress", 0)),
                 "completed": int(v.get("completed", 0))}
                for sid, v in (maker_stage_map.get(pid, {}) or {}).items()
            ]
            maker_stage_rows.sort(key=lambda x: x["stage_id"])

            supervisor_stage_rows = [
                {"stage_id": sid,
                 "pending":  int(v.get("pending", 0)),
                 "work_in_progress": int(v.get("work_in_progress", 0)),
                 "completed": int(v.get("completed", 0))}
                for sid, v in (supervisor_stage_map.get(pid, {}) or {}).items()
            ]
            supervisor_stage_rows.sort(key=lambda x: x["stage_id"])

            rows.append({
                "project_id": pid,

                "snags_raised": total,
                "snags_inspected": {"count": inspected, "percent": pct(inspected, total), "mode": mode},
                "snags_not_inspected": {"count": not_inspected, "percent": pct(not_inspected, total)},

                "snags_status": {
                    "repair_in_progress": {"count": int(s_map["repair_in_progress"]), "percent": pct(s_map["repair_in_progress"], total)},
                    "repaired": {"count": int(s_map["repaired"]), "percent": pct(s_map["repaired"], total)},
                    "reviewed": {"count": int(s_map["reviewed"]), "percent": pct(s_map["reviewed"], total)},
                    "closed": {"count": int(s_map["closed"]), "percent": pct(s_map["closed"], total)},
                },

                "category_wise": cat_section,

                "category_multi_submissions": {
                    "level_used": top_level,
                    "totals": multi_totals_list,          # items with submissions > 1
                    "top5_by_category": multi_top5_list   # top 5 subcategories per category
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
                    "snag_per_sqft": round(total / area_total_sqft, 4) if (area_total_sqft and total) else None,
                    "area_total_sqft_used": area_total_sqft if area_total_sqft else None,
                },

                "units_progress": units_progress_map.get(pid, {"raised_by_inspector": 0, "verification_completed": 0, "handover_given": 0}),
                "multi_submission_items_by_user": multi_by_user_map.get(pid, []),
            })

        # Since project_id(s) are mandatory:
        if len(project_ids) == 1:
            hit = next((r for r in rows if r["project_id"] == project_ids[0]), None)
            if hit:
                return Response(ProjectStatsSerializer(hit).data)
            # empty scaffold if filters remove all rows
            empty = {
                "project_id": project_ids[0],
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
                "units_progress": {"raised_by_inspector": 0, "verification_completed": 0, "handover_given": 0},
                "multi_submission_items_by_user": [],
            }
            return Response(ProjectStatsSerializer(empty).data)

        # multiple projects → list
        return Response({"projects": ProjectStatsSerializer(rows, many=True).data})










class ProjectDeepStatsAPIView(APIView):
    """
    Deep stats:
      - har question kitni baar repeat hua (project / location wise)
      - har flat/room/zone ka current stage kya hai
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

        # optional location filters (agar chaho to narrow karo)
        loc_filters = {}
        for key in ("building_id", "level_id", "flat_id", "room_id", "zone_id"):
            v = request.query_params.get(key)
            if v not in (None, "", "null"):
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

    # ----------------------------------------------------
    # 1) Question repeat stats
    # ----------------------------------------------------
    def _build_question_repeat_stats(self, project_id, loc_filters):
        """
        Har ChecklistItem.title ke liye:
          - total_count (pure project me kitni baar aaya)
          - per checklist + location count
        """
        qs = ChecklistItem.objects.filter(checklist__project_id=project_id)

        # location filter Checklist ke through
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
            .filter(count__gt=1)                      # sirf repeated questions
            .order_by("title")
        )

        per_question = OrderedDict()
        for r in rows:
            title = (r["title"] or "").strip()
            if not title:
                continue

            bucket = per_question.setdefault(
                title,
                {"question": title, "total_count": 0, "locations": []},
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

    # ----------------------------------------------------
    # 2) Per room/flat/zone current stage matrix
    # ----------------------------------------------------
    def _build_stage_location_matrix(self, project_id, loc_filters):
        """
        StageHistory ke hisaab se:
          - har flat/room/zone ka current stage + status
        """
        qs = StageHistory.objects.filter(project=project_id, is_current=True)

        # StageHistory me field names:
        #   flat, room, zone, level_id  (code me yehi use ho rahe hain)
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
                    "stage_id": sh.stage,
                    "status": getattr(sh, "status", None),
                    "flat_id": getattr(sh, "flat", None),
                    "room_id": getattr(sh, "room", None),
                    "zone_id": getattr(sh, "zone", None),
                    "level_id": getattr(sh, "level_id", None)
                    if hasattr(sh, "level_id")
                    else None,
                    "started_at": getattr(sh, "started_at", None),
                    "completed_at": getattr(sh, "completed_at", None),
                }
            )
        return out




from datetime import timedelta

from django.db.models import Count, Sum, Q
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ChecklistItemSubmission, ChecklistItem


class QuestionHotspotStatsAPIView(APIView):
    """
    Deep question-wise stats:

    GET /checklists/stats/questions/?project_id=108&time_range=7d&limit=20&flat_id=5847&stage_id=12

    - Kaunse questions sabse zyada baar repeat ho rahe
    - Maker / Checker / Supervisor count (kis role ne kitni baar kaam kiya)
    - Kitne different flats me aaya
    - Per-question top flats (jin flats me yeh question sabse zyada aaya)
    - Stage-wise breakdown (Checklist.stage_id se)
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
        # default: 7 din
        return now - timedelta(days=7)

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        time_range = request.query_params.get("time_range", "7d")
        limit = int(request.query_params.get("limit", 25))

        flat_id = request.query_params.get("flat_id")
        stage_id = request.query_params.get("stage_id")

        since = self._get_since(time_range)

        # -------- Base queryset: recent submissions --------
        qs = (
            ChecklistItemSubmission.objects
            .select_related("checklist_item", "checklist_item__checklist")
            .filter(created_at__gte=since)
        )

        # 🔹 Project filter (Checklist.project_id)
        if project_id:
            qs = qs.filter(checklist_item__checklist__project_id=project_id)

        # 🔹 Optional flat filter (Checklist.flat_id)
        if flat_id:
            qs = qs.filter(checklist_item__checklist__flat_id=flat_id)

        # 🔹 Optional stage filter (Checklist.stage_id)
        if stage_id:
            qs = qs.filter(checklist_item__checklist__stage_id=stage_id)

        # -------- 1) Per-question aggregation --------
        agg = (
            qs.values("checklist_item_id")
            .annotate(
                total_submissions=Count("id"),                  # total rows
                attempts_sum=Sum("attempts"),                  # total attempts
                maker_count=Count("id", filter=Q(maker_id__isnull=False)),
                checker_count=Count("id", filter=Q(checker_id__isnull=False)),
                supervisor_count=Count("id", filter=Q(supervisor_id__isnull=False)),
                distinct_flats=Count(
                    "checklist_item__checklist__flat_id", distinct=True
                ),
                distinct_stages=Count(
                    "checklist_item__checklist__stage_id", distinct=True
                ),
            )
            .order_by("-total_submissions")[:limit]
        )

        item_ids = [row["checklist_item_id"] for row in agg]

        # -------- 2) Question + checklist meta --------
        items = (
            ChecklistItem.objects
            .filter(id__in=item_ids)
            .select_related("checklist")
        )

        items_map = {}
        for item in items:
            chk = item.checklist
            # aapka question text field = title
            text_val = item.title

            items_map[item.id] = {
                "text": text_val,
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

        # -------- 3) Flat-wise breakdown (top flats per question) --------
        flat_breakdown = (
            qs.filter(checklist_item_id__in=item_ids)
            .values(
                "checklist_item_id",
                "checklist_item__checklist__flat_id",
            )
            .annotate(count=Count("id"))
        )

        flats_map = {}
        for row in flat_breakdown:
            item_id = row["checklist_item_id"]
            flat_val = row["checklist_item__checklist__flat_id"]
            if flat_val is None:
                continue
            flats_map.setdefault(item_id, []).append(
                {"flat_id": flat_val, "count": row["count"]}
            )

        # sort each question’s flats by count desc
        for item_id, rows in flats_map.items():
            rows.sort(key=lambda x: x["count"], reverse=True)

        # -------- 4) Stage-wise breakdown --------
        stage_breakdown = (
            qs.filter(checklist_item_id__in=item_ids)
            .values(
                "checklist_item_id",
                "checklist_item__checklist__stage_id",
            )
            .annotate(count=Count("id"))
        )

        stages_map = {}
        for row in stage_breakdown:
            item_id = row["checklist_item_id"]
            stage_val = row["checklist_item__checklist__stage_id"]
            if stage_val is None:
                continue
            stages_map.setdefault(item_id, []).append(
                {"stage_id": stage_val, "count": row["count"]}
            )

        # -------- 5) Final response build --------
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

                    # location context (same as checklist)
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

                    # counts
                    "total_submissions": row["total_submissions"] or 0,
                    "attempts": row["attempts_sum"] or 0,
                    "maker_count": row["maker_count"] or 0,
                    "checker_count": row["checker_count"] or 0,
                    "supervisor_count": row["supervisor_count"] or 0,
                    "distinct_flats": row["distinct_flats"] or 0,
                    "distinct_stages": row["distinct_stages"] or 0,

                    # breakdowns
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












from collections import defaultdict
from django.db.models import Q, OuterRef, Subquery
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import ChecklistItem, ChecklistItemSubmission
#from .utils import _parse_project_ids, _apply_item_filters  # adjust if your helpers are elsewhere


class ProjectWatcherDeepProgressAPIView(APIView):
    """
    Deep watcher stats for Project Manager / Project Head.

    GET /checklists/stats/watcher-deep/?project_id=108,109&role=MAKER&user_id=123

    - Har ChecklistItem ke level tak detail:
        • Kaun sa project / building / level / flat / room / zone
        • Kaun si checklist, kaun sa stage / phase / purpose / category
        • Latest submission kisne ki (maker / supervisor / checker) + kab
        • Kis INITITALIZER (checklist.user_generated_id) ne checklist banayi

    - Per project summary:
        • total_items
        • by_latest_status (created, completed, pending_checker, ...)
        • roles[INITIALIZER/MAKER/SUPERVISOR/CHECKER] -> items_touched, distinct_users, user_ids
        • by_stage -> per stage kitne items aur unka status-breakdown

    Extra:
    - Agar request.user.role in ("PROJECT_MANAGER", "PROJECT_HEAD") ho,
      to roles[ROLE]["users"] ke andar user details (id, name, email, role) bhi aayenge.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params

        # ---- 1) project_ids parse (multi supported) ----
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response(
                {
                    "detail": "project_id is required. Use ?project_id=<id> or ?project_id=a,b,c"
                },
                status=400,
            )

        # ---- 2) optional filters: user_id + role ----
        raw_user_id = params.get("user_id")
        user_id = None
        if raw_user_id not in (None, "", "null", "None"):
            try:
                user_id = int(raw_user_id)
            except ValueError:
                return Response(
                    {"detail": "Invalid user_id (must be integer)."},
                    status=400,
                )

        role_param = (params.get("role") or "").strip()
        role_upper = role_param.upper() if role_param else None

        # 🔹 normalize typo from User service: 'Intializer' -> 'INITIALIZER'
        if role_upper == "INTIALIZER":
            role_upper = "INITIALIZER"

        # ---- current user's role (for deciding whether to include names) ----
        user_role = getattr(request.user, "role", None)
        show_names = user_role in ("PROJECT_MANAGER", "PROJECT_HEAD")

        # ---- 3) base queryset: ChecklistItem (per-project, with filters) ----
        items_qs = ChecklistItem.objects.all()
        if not params.get("include_ignored"):
            items_qs = items_qs.filter(ignore_now=False)

        items_qs = items_qs.filter(checklist__project_id__in=project_ids)
        items_qs = _apply_item_filters(items_qs, params)  # building/flat/zone/level/stage filters
        items_qs = items_qs.select_related("checklist")

        # ---- 4) latest submission per item (Subquery) ----
        latest_sub_qs = (
            ChecklistItemSubmission.objects
            .filter(checklist_item_id=OuterRef("pk"))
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

        # ---- 5) role + user based filtering on annotated fields ----
        if user_id is not None and role_upper:
            # specific role + specific user
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id=user_id)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id=user_id)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id=user_id)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id=user_id)

        elif user_id is not None:
            # userId diya hai, role nahi -> user jaha bhi involved hai
            items_qs = items_qs.filter(
                Q(checklist__user_generated_id=user_id)
                | Q(latest_maker_id=user_id)
                | Q(latest_supervisor_id=user_id)
                | Q(latest_checker_id=user_id)
            )

        elif role_upper:
            # role diya hai, user nahi -> jaha role ne kaam kiya ho
            if role_upper == "INITIALIZER":
                items_qs = items_qs.filter(checklist__user_generated_id__isnull=False)
            elif role_upper == "MAKER":
                items_qs = items_qs.filter(latest_maker_id__isnull=False)
            elif role_upper == "SUPERVISOR":
                items_qs = items_qs.filter(latest_supervisor_id__isnull=False)
            elif role_upper == "CHECKER":
                items_qs = items_qs.filter(latest_checker_id__isnull=False)

        # ---- 6) values() for JSON (flat rows) ----
        rows = list(
            items_qs.values(
                "id",
                "title",
                "status",
                "checklist_id",

                # checklist meta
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

                # latest submission snapshot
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

        # ---- 7) aggregate per-project summary + build items payload ----
        projects_summary = {}
        items_by_project = defaultdict(list)

        # pre-init roles template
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
                    "by_stage": {},  # stage_id -> dict
                },
            )

            summary["total_items"] += 1

            # status (latest_status preferred, fallback to item.status)
            status_key = r["latest_status"] or r["status"] or "unknown"
            summary["by_latest_status"][status_key] += 1

            if r["latest_submission_id"]:
                summary["total_with_submission"] += 1

            # stage-wise summary
            stage_id = r["checklist__stage_id"]
            if stage_id is not None:
                st = summary["by_stage"].setdefault(
                    stage_id,
                    {
                        "items": 0,
                        "with_submission": 0,
                        "by_latest_status": defaultdict(int),
                    },
                )
                st["items"] += 1
                st["by_latest_status"][status_key] += 1
                if r["latest_submission_id"]:
                    st["with_submission"] += 1

            # role participation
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

            # ---- per-item deep payload ----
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

        # 🔹 7.1 – build user_map (only if needed for PM / Head)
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
                        "name": (getattr(u, "full_name", None)
                                 or u.get_full_name()
                                 or u.username),
                        "email": getattr(u, "email", None),
                        "role": getattr(u, "role", None),
                    }
                    for u in users_qs
                }

        # ---- 8) build final response payload ----
        applied_filters = {
            "project_ids": project_ids,
            "role": role_upper,
            "user_id": user_id,
        }
        # also echo back location filters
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
            # convert defaultdicts + sets to normal JSON types
            by_latest_status = {
                k: int(v) for k, v in summary["by_latest_status"].items()
            }

            by_stage_list = []
            for sid, sdata in summary["by_stage"].items():
                by_stage_list.append(
                    {
                        "stage_id": sid,
                        "items": sdata["items"],
                        "with_submission": sdata["with_submission"],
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

                # 🔹 extra user details ONLY for Project Manager / Head
                if show_names and user_map:
                    roles_out[role_name]["users"] = [
                        user_map[uid] for uid in user_ids if uid in user_map
                    ]

            project_payload = {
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
            projects_out.append(project_payload)

        # same pattern as StatsViewSet: single project -> direct object, else list
        if len(project_ids) == 1:
            # agar koi project_id filter hai lekin rows nahi aaye,
            # to bhi empty scaffold bhej do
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
            # PM / Head ke case me empty me bhi names ka koi sense nahi, isliye user_map nahi chipkaya
            return Response(empty_payload)

        return Response({"projects": projects_out})











class StatsFilterOptionsAPIView(APIView):
    """
    GET /checklists/stats/filter-options/?project_id=108&building_id=1&flat_id=5847

    - project_ids mandatory (single ya multi)
    - jo filters tum pass karoge (building/flat/room/stage/...) unke respect me baaki lists narrow ho jayengi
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

        # building_id / flat_id / room_id / stage_id / date range etc.
        items_qs = _apply_item_filters(items_qs, request.query_params)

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














class FlatRoomStatsAPIView(APIView):
    """
    Flat-wise → room-wise stats (flat report ke liye).

    GET /checklists/stats/flat-room/
        ?project_id=108
        &flat_id=5847
        &stage_id=12
        &category=10
        &date_from=2025-01-01
        &date_to=2025-01-31
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        params = request.query_params
        project_id = params.get("project_id")
        flat_id = params.get("flat_id")

        if not project_id or not flat_id:
            return Response(
                {"detail": "project_id and flat_id are required"},
                status=400,
            )

        try:
            project_id = int(project_id)
            flat_id = int(flat_id)
        except ValueError:
            return Response(
                {"detail": "project_id and flat_id must be integers"},
                status=400,
            )

        qs = ChecklistItem.objects.filter(
            checklist__project_id=project_id,
            checklist__flat_id=flat_id,
        )
        if not params.get("include_ignored"):
            qs = qs.filter(ignore_now=False)

        # extra filters (building/room/zone/level/stage/date window)
        qs = _apply_item_filters(qs, params)

        # optional category filters
        cat = params.get("category")
        if cat not in (None, "", "null", "None"):
            qs = qs.filter(checklist__category=cat)
        for lvl in range(1, 7):
            key = f"category_level{lvl}"
            val = params.get(key)
            if val not in (None, "", "null", "None"):
                qs = qs.filter(**{f"checklist__{key}": val})

        qs = qs.annotate(room_id=F("checklist__room_id")).exclude(room_id__isnull=True)

        # ---- Room-wise total / closed ----
        room_status_rows = (
            qs.values("room_id")
            .annotate(
                total=Count("id"),
                closed=Count("id", filter=Q(status__iexact="completed")),
            )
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

        # ---- Room-wise category breakdown ----
        cat_rows = (
            qs.values("room_id", "checklist__category")
            .annotate(c=Count("id"))
        )
        for r in cat_rows:
            rid = r["room_id"]
            cat_id = r["checklist__category"]
            if rid is None or cat_id is None:
                continue
            if rid not in room_map:
                room_map[rid] = {
                    "room_id": rid,
                    "total": 0,
                    "closed": 0,
                    "open": 0,
                    "by_category": {},
                }
            room_map[rid]["by_category"][cat_id] = int(r["c"] or 0)

        rooms_out = []
        for rid in sorted(room_map.keys()):
            data = room_map[rid]
            by_cat_list = [
                {"category_id": cat_id, "count": cnt}
                for cat_id, cnt in sorted(
                    data["by_category"].items(), key=lambda x: x[0]
                )
            ]
            rooms_out.append(
                {
                    "room_id": rid,
                    # room_label later inject karenge (below)
                    "total": data["total"],
                    "open": data["open"],
                    "closed": data["closed"],
                    "by_category": by_cat_list,
                }
            )

        # ---- 🔹 Labels (room + category) inject ----
        room_ids = [r["room_id"] for r in rooms_out]
        room_labels = get_room_labels(project_id, room_ids)

        category_ids = {
            cat["category_id"]
            for r in rooms_out
            for cat in r["by_category"]
        }
        category_labels = get_category_labels(project_id, category_ids)

        for r in rooms_out:
            rid = r["room_id"]
            r["room_label"] = room_labels.get(rid)

            for cat in r["by_category"]:
                cid = cat["category_id"]
                cat["category_label"] = category_labels.get(cid)

        # filters echo back
        filters_echo = {
            "project_id": project_id,
            "flat_id": flat_id,
        }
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


# ------------------------------------------------------
# 🔹 Generic Pareto API
# ------------------------------------------------------

class SnagParetoStatsAPIView(APIView):
    """
    Generic Pareto API.

    Example:
    GET /checklists/stats/pareto/
        ?project_id=108
        &dimension=category
        &metric=items
        &status_bucket=open
        &building_id=1
        &flat_id=5847
        &category=10

    dimension:
      - category, category_level1..6
      - stage, building, flat, room, zone
      - checklist, question

    metric:
      - items       (ChecklistItem count)
      - submissions (ChecklistItemSubmission count)

    status_bucket:
      - all (default)
      - open   (status != completed)
      - closed (status == completed)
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
            return Response(
                {"detail": "metric must be 'items' or 'submissions'"},
                status=400,
            )

        # ------------ Base queryset select ------------
        if metric == "items":
            field_map = PARETO_DIMENSION_FIELDS_ITEMS
            qs = ChecklistItem.objects.filter(checklist__project_id__in=project_ids)
            if not params.get("include_ignored"):
                qs = qs.filter(ignore_now=False)
            qs = _apply_item_filters(qs, params)

            # category filters (optional)
            cat = params.get("category")
            if cat not in (None, "", "null", "None"):
                qs = qs.filter(checklist__category=cat)
            for lvl in range(1, 7):
                key = f"category_level{lvl}"
                val = params.get(key)
                if val not in (None, "", "null", "None"):
                    qs = qs.filter(**{f"checklist__{key}": val})

            # status bucket
            if status_bucket == "open":
                qs = qs.exclude(status__iexact="completed")
            elif status_bucket == "closed":
                qs = qs.filter(status__iexact="completed")

        else:  # metric == "submissions"
            field_map = PARETO_DIMENSION_FIELDS_SUBS
            qs = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist__project_id__in=project_ids
            )
            qs = _apply_submission_filters(qs, params)

            # category filters
            cat = params.get("category")
            if cat not in (None, "", "null", "None"):
                qs = qs.filter(checklist_item__checklist__category=cat)
            for lvl in range(1, 7):
                key = f"category_level{lvl}"
                val = params.get(key)
                if val not in (None, "", "null", "None"):
                    qs = qs.filter(**{f"checklist_item__checklist__{key}": val})

            # status bucket on submission.status
            if status_bucket == "open":
                qs = qs.exclude(status__iexact="completed")
            elif status_bucket == "closed":
                qs = qs.filter(status__iexact="completed")

        if dimension not in field_map:
            return Response(
                {
                    "detail": (
                        "Invalid dimension. Allowed: "
                        + ", ".join(sorted(field_map.keys()))
                    )
                },
                status=400,
            )

        field = field_map[dimension]

        # ------------ Aggregation ------------
        agg = (
            qs.values(field)
            .annotate(count=Count("id"))
            .order_by("-count")
        )

        rows = list(agg[:limit])
        total = sum(int(r["count"] or 0) for r in rows)

        # ---- 🔹 Pre-build labels for some dimensions ----
        room_labels = {}
        category_labels = {}

        # helper to safely collect int IDs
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

        # NOTE: agar multi-project hai to abhi simple approach: first project_id use
        base_project_id = project_ids[0] if project_ids else None

        # room dimension → room_labels map
        if dimension == "room" and base_project_id is not None:
            ids = _collect_int_ids([r[field] for r in rows])
            room_labels = get_room_labels(base_project_id, ids)

        # category / category_levelX → category_labels map
        if dimension.startswith("category") and base_project_id is not None:
            ids = _collect_int_ids([r[field] for r in rows])
            category_labels = get_category_labels(base_project_id, ids)

        # ------------ Build Pareto rows ------------
        out_rows = []
        running = 0.0
        for r in rows:
            val = r[field]
            if val in (None, ""):
                continue
            c = int(r["count"] or 0)
            pct = (float(c) * 100.0 / float(total)) if total else 0.0
            running += pct

            # default label = raw value (string)
            label = str(val)

            # try to replace with nicer label where possible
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
