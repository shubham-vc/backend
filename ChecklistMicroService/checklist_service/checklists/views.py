import json
import traceback
from collections import defaultdict
from django.conf import settings

import requests
from django.db import models, transaction
from django.db.models import (
    Q,
    Exists,
    OuterRef,
    Subquery,
    F,
    Case,
    When,
    IntegerField,
    Count,
)
from django.utils import timezone
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from .models import Checklist, StageHistory


import requests
from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from django.db import transaction, models
from django.utils import timezone
import requests
from collections import defaultdict

from rest_framework import viewsets, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import LimitOffsetPagination

from .models import (
    StageHistory,
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
    SafetyCategory,
    SafetyChecklistTemplate,
    SafetyTemplateQuestion,
    SafetyChecklistWorkflowAssignment,
    SafetyChecklistCurrentAssignee,
    SafetyChecklistReportRow,
    SafetyChecklistResponseLog,
    SafetyChecklistRuntimeState,
    SafetyReportNumberSequence,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
    SafetyCategorySerializer,
    SafetyChecklistTemplateSerializer,
    SafetyChecklistTemplateListSerializer,
    SafetyChecklistCreateSerializer,
    SafetyChecklistListSerializer,
    SafetyChecklistDetailSerializer,
    ChecklistWithNestedItemsSerializer,
    safety_apply_base64_to_imagefield,
    safety_clear_submission_reviewer_inspector_files,
    safety_submission_display_image_field,
)
from django.db import transaction

# local="192.168.1.14"
local = "konstruct.world"
from checklists.models import StageHistory
import os
import requests
try:
    import weasyprint
except Exception:
    # WeasyPrint may require native GTK/Pango libraries on Windows.
    weasyprint = None
from django.conf import settings
from django.template.loader import render_to_string
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from .models import Checklist
from datetime import datetime
from collections import defaultdict
from django.db import models
from django.db.models import Q, Exists, OuterRef
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response
from rest_framework import status
import requests

from urllib.parse import urlparse, urlunparse
import base64
from django.core.files.base import ContentFile


from .models import (
    StageHistory,
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.generics import ListAPIView
from .services.safety_report_headers import SafetyReportHeaderService

from .models import StageHistory
from .serializers import StageHistorySerializer


from django.utils import timezone

# utils.py (or wherever you keep shared helpers)
import requests


from collections import defaultdict

from django.db.models import Q, Count
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions

from checklists.models import Checklist, ChecklistItem
from .services.user_service import user_is_safety_officer
from pathlib import Path
from urllib.parse import urljoin


class ChecklistStartedPerFlatAPIView(APIView):
    """
    Summary:
      Kis project me, kis stage pe, kis role ke hisaab se
      kaunse flat me checklist START ho chuki hai.
    """

    permission_classes = [permissions.IsAuthenticated]

    # Role-wise default item-statuses jo "started" maana jayega
    ROLE_ITEM_STATUS_MAP = {
        "maker": [
            "pending_for_maker",
            "pending_for_supervisor",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "completed",
        ],
        "supervisor": [
            "pending_for_supervisor",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "completed",
        ],
        "checker": [
            "pending_for_inspector",
            "pending_for_maker",
            "completed",
        ],
    }

    def _parse_csv_param(self, raw):
        if not raw:
            return None
        parts = [p.strip() for p in str(raw).split(",")]
        return [p for p in parts if p]

    def _get_allowed_item_statuses(self, role, explicit_statuses):
        """
        1) Agar FE ne item_statuses=... diya hai -> woh use karo
        2) Warna role ke hisaab se default mapping
        3) Warna fallback: all statuses except 'not_started'
        """
        if explicit_statuses:
            return explicit_statuses

        role = (role or "").lower()
        if role in self.ROLE_ITEM_STATUS_MAP:
            return self.ROLE_ITEM_STATUS_MAP[role]

        # Fallback: koi bhi item jiska status != 'not_started' => started
        all_statuses = [s[0] for s in ChecklistItem.STATUS_CHOICES]
        return [s for s in all_statuses if s != "not_started"]

    def get(self, request):
        # ---------- required params ----------
        project_id = request.query_params.get("project_id")
        if not project_id:
            return Response({"detail": "project_id is required."}, status=400)

        try:
            project_id = int(project_id)
        except (TypeError, ValueError):
            return Response({"detail": "project_id must be integer."}, status=400)

        # ---------- optional filters ----------
        role = request.query_params.get("role") or request.query_params.get("role_id")
        stage_id = request.query_params.get("stage_id")
        flat_id = request.query_params.get("flat_id")

        item_status_param = request.query_params.get(
            "item_statuses"
        ) or request.query_params.get("item_status")
        checklist_status_param = request.query_params.get(
            "checklist_statuses"
        ) or request.query_params.get("checklist_status")

        explicit_item_statuses = self._parse_csv_param(item_status_param)
        checklist_statuses = self._parse_csv_param(checklist_status_param)

        allowed_item_statuses = self._get_allowed_item_statuses(
            role=role,
            explicit_statuses=explicit_item_statuses,
        )

        # ---------- base queryset ----------
        qs = Checklist.objects.filter(project_id=project_id, flat_id__isnull=False)

        if stage_id:
            try:
                qs = qs.filter(stage_id=int(stage_id))
            except (TypeError, ValueError):
                return Response(
                    {"detail": "stage_id must be integer if provided."}, status=400
                )

        if flat_id:
            try:
                qs = qs.filter(flat_id=int(flat_id))
            except (TypeError, ValueError):
                return Response(
                    {"detail": "flat_id must be integer if provided."}, status=400
                )

        if checklist_statuses:
            qs = qs.filter(status__in=checklist_statuses)

        # ---------- annotate item counts ----------
        qs = qs.annotate(
            total_items=Count("items", distinct=True),
            started_items=Count(
                "items",
                filter=Q(items__status__in=allowed_item_statuses),
                distinct=True,
            ),
        ).filter(
            started_items__gt=0
        )  # sirf wahi jaha kuch items started hain

        qs = qs.order_by("flat_id", "stage_id", "id")

        # ---------- group by (flat_id, stage_id) ----------
        grouped = defaultdict(
            lambda: {
                "project_id": project_id,
                "flat_id": None,
                "stage_id": None,
                "total_items": 0,
                "started_items": 0,
                "checklists": [],
            }
        )

        for cl in qs:
            key = (cl.flat_id, cl.stage_id)
            g = grouped[key]
            g["flat_id"] = cl.flat_id
            g["stage_id"] = cl.stage_id
            g["total_items"] += cl.total_items or 0
            g["started_items"] += cl.started_items or 0
            g["checklists"].append(
                {
                    "id": cl.id,
                    "name": cl.name,
                    "status": cl.status,
                    "total_items": cl.total_items,
                    "started_items": cl.started_items,
                }
            )

        # ---------- final output ----------
        results = []
        for (flat, stage), payload in grouped.items():
            payload["started_for_role"] = payload["started_items"] > 0
            results.append(payload)

        # sort for stable response
        results.sort(key=lambda x: (x["flat_id"] or 0, x["stage_id"] or 0))

        return Response(
            {
                "project_id": project_id,
                "role": role,
                "allowed_item_statuses": allowed_item_statuses,
                "results": results,
            },
            status=200,
        )


def get_project_flags(project_id, headers=None):
    """
    Fetch and normalize project flags from project-service.

    Always returns:
        {
            "skip_supervisory": bool,
            "checklist_repoetory": bool,
            "maker_to_checker": bool,        # <- normalized (handles 'maker_to_chechker' typo)
            "maker_to_chechker": bool,       # mirror for legacy callers (optional)
        }
    """

    def _to_bool(v, default=False):
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return v != 0
        if isinstance(v, str):
            return v.strip().lower() in {"1", "true", "yes", "y", "on"}
        return default

    try:
        url = f"https://{local}/projects/projects/{project_id}/"
        resp = requests.get(url, headers=headers or {}, timeout=5)
        if resp.status_code == 200:
            data = resp.json() or {}

            # Handle multiple spellings (including the API’s typo)
            maker_keys = (
                "maker_to_chechker",  # API response you showed
                "maker_to_checker",
                "Maker_to_chechker",
                "Maker_to_checker",
            )
            maker_val = False
            for k in maker_keys:
                if k in data:
                    maker_val = _to_bool(data.get(k), False)
                    break

            return {
                "skip_supervisory": _to_bool(data.get("skip_supervisory", False)),
                "checklist_repoetory": _to_bool(data.get("checklist_repoetory", False)),
                "maker_to_checker": maker_val,  # normalized
                "maker_to_chechker": maker_val,  # legacy mirror (optional)
            }
    except Exception:
        pass

    return {
        "skip_supervisory": False,
        "checklist_repoetory": False,
        "maker_to_checker": False,
        "maker_to_chechker": False,
    }


# views.py
from django.db import transaction
from django.utils import timezone
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
import requests


from .models import ChecklistItemSubmissionImage
import base64, json, mimetypes, re, uuid
from django.core.files.base import ContentFile

DATAURL_RE = re.compile(r"^data:(?P<mime>[\w/+.-]+);base64,(?P<data>.+)$")


def _flatten_list(xs):
    for x in xs or []:
        if isinstance(x, (list, tuple)):
            yield from _flatten_list(x)
        else:
            yield x


def _files_from_json_array(value, *, filename_prefix="upload"):
    """
    Accepts:
      - value: list OR JSON-string of:
          * base64 strings
          * data URLs ("data:image/png;base64,...")
          * dicts: {"name": "...", "data": "<base64 or data-url>"}
    Returns list[ContentFile].
    """
    files = []
    if value is None:
        return files

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except Exception:
            # Not JSON -> treat as single base64/data-url string
            value = [value]

    if not isinstance(value, (list, tuple)):
        return files

    for idx, raw in enumerate(_flatten_list(value)):
        if not raw:
            continue

        name = f"{filename_prefix}_{uuid.uuid4().hex[:8]}"
        data = None

        if isinstance(raw, dict):
            data = raw.get("data") or raw.get("base64")
            name = raw.get("name") or name
        elif isinstance(raw, str):
            data = raw
        else:
            continue

        # data URL?
        m = DATAURL_RE.match(data or "")
        if m:
            b = base64.b64decode(m.group("data"))
            ext = mimetypes.guess_extension(m.group("mime")) or ".bin"
            files.append(ContentFile(b, name=name + ext))
            continue

        # plain base64
        try:
            b = base64.b64decode(data)
        except Exception:
            continue
        files.append(ContentFile(b, name=name))

    return files


class RoleBasedChecklistTRANSFERRULEAPIView(APIView):
    permission_classes = [IsAuthenticated]

    BASE_ROLE_API = f"https://{local}/users"
    USER_ACCESS_API = f"https://{local}/users/user-access/"
    STAGE_HISTORY_API = "https://konstruct.world/checklists/stage-history/"

    ROLE_STATUS_MAP = {
        "checker": ["pending_for_inspector", "completed", "pending_for_maker"],
        "maker": [
            "pending_for_maker",
            "tetmpory_inspctor",
            "completed",
            "pending_for_supervisor",
        ],
        "supervisor": [
            "tetmpory_inspctor",
            "pending_for_supervisor",
            "completed",
            "tetmpory_Maker",
        ],
    }

    # ///////////////////// NEW CHANGES //////////////////////

    # Add after ROLE_STATUS_MAP, before def dbg(...)
    def _normalize_role_for_routing(role):
        """Accept INTIALIZER/Intializer/intializer etc. Return lowercase key for routing."""

        if not role or not isinstance(role, str):
            return None
        r = role.strip().lower()
        if r in ("intializer", "initializer"):
            return "Intializer"  # Keep existing typo for routing
        if r == "supervisor":
            return "SUPERVISOR"
        if r == "checker":
            return "CHECKER"
        if r == "maker":
            return "MAKER"
        return role  # Fallback

    def dbg(self, msg, **kw):
        kv = " ".join(f"{k}={repr(v)}" for k, v in kw.items())
        print(f"🟨 RBCTR | {msg} | {kv}")

    def _abs_media_url(self, request, file_field):
        try:
            url = file_field.url
        except Exception:
            return None
        if not url:
            return None
        return request.build_absolute_uri(url) if not url.startswith("http") else url

    def _inject_multi_images(self, submissions_list, request):
        """
        For each serialized submission dict, add (only if they exist):
          - send_maker_media_multi
          - send_checker_media_multi
          - send_supervisor_media_multi
        """
        if not submissions_list:
            return

        sub_ids = [s.get("id") for s in submissions_list if s.get("id")]
        if not sub_ids:
            return

        from collections import defaultdict
        from checklists.models import ChecklistItemSubmissionImage

        buckets = defaultdict(lambda: {"maker": [], "checker": [], "supervisor": []})
        for img in ChecklistItemSubmissionImage.objects.filter(
            submission_id__in=sub_ids
        ):
            who = (getattr(img, "who_did", "") or "").lower()
            if who not in ("maker", "checker", "supervisor"):
                continue
            url = self._abs_media_url(request, img.image)
            if url:
                buckets[img.submission_id][who].append(url)

        for s in submissions_list:
            sid = s.get("id")
            if not sid or sid not in buckets:
                continue
            b = buckets[sid]
            if b["maker"]:
                s["send_maker_media_multi"] = b["maker"]
            if b["checker"]:
                s["send_checker_media_multi"] = b["checker"]
            if b["supervisor"]:
                s["send_supervisor_media_multi"] = b["supervisor"]

    def _compute_stage_note_and_history(
        self, request, project_id, headers, true_level=None
    ):
        """
        Returns (note:str|None, stage_history:list[dict])

        Logic:
        - Try current row (is_current=True). If it's completed, compute CRM-aware note.
        - If NO current row exists, fall back to the most recent row for this location
        (usually the just-completed one), and compute the same CRM-aware note.
        - If not completed but no next stage ⇒ "Last Stage".
        """
        try:
            if not true_level:
                true_level = self.get_true_level(project_id)

            key, loc_id = self.get_location_for_true_level(request, true_level)
            if not key or not loc_id:
                return (None, [])

            # 1) current row first
            current_rows = self.fetch_stage_history(
                project_id, headers, key=key, loc_id=loc_id, is_current=True
            )
            active = None
            rows_out = []

            if current_rows:
                active = current_rows[0]
                rows_out = current_rows
            else:
                # 2) fallback: last completed (or just most recent) row for this location
                last_rows = self.fetch_stage_history(
                    project_id,
                    headers,
                    key=key,
                    loc_id=loc_id,
                    is_current=None,
                    ordering="-completed_at",
                )
                if last_rows:
                    active = last_rows[0]
                    rows_out = [active]
                else:
                    return (None, [])

            status = (active.get("status") or "").lower()
            stage_id = active.get("stage")

            # ---- CRM-aware note for completed rows
            if status == "completed":
                completed_name = (active.get("completed_by_name") or "").strip() or (
                    f"User {active.get('completed_by')}"
                    if active.get("completed_by")
                    else "Someone"
                )
                crm_name = (active.get("crm_completed_by_name") or "").strip()
                crm_by = active.get("crm_completed_by")
                crm_hoto = active.get("crm_hoto")
                crm_date = active.get("crm_date")

                crm_done = bool(crm_hoto or crm_date or crm_name or crm_by)

                if crm_done:
                    who = crm_name or (f"User {crm_by}" if crm_by else "Someone")
                    if crm_date:
                        return (
                            f"Completed by {completed_name} — Handover done by {who} on {crm_date}",
                            rows_out,
                        )
                    return (
                        f"Completed by {completed_name} — Handover done by {who}",
                        rows_out,
                    )

                # no CRM yet
                return (f"Completed by {completed_name} — Handover not done", rows_out)

            # ---- Not completed: check if there's a next stage to decide "Last Stage"
            try:
                next_stage_api = (
                    f"https://konstruct.world/projects/stages/{int(stage_id)}/next/"
                )
                resp = requests.get(next_stage_api, headers=headers or {}, timeout=5)
                data = resp.json() if resp.status_code == 200 else {}
            except Exception:
                data = {}

            if data.get("workflow_completed") is True or (
                "next_stage_id" not in data and "phase_id" not in data
            ):
                return ("Last Stage", rows_out)

            return (None, rows_out)

        except Exception:
            return (None, [])

    def _crm_gate(self, request, sh: dict) -> bool:
        """
        Only the finisher sees a non-null crm_stagehistory_id
        while CRM is still empty on the completed StageHistory row.
        """
        status = (sh.get("status") or "").lower()
        crm_empty = not (
            sh.get("crm_hoto") or sh.get("crm_date") or sh.get("crm_completed_by")
        )
        return (
            status == "completed"
            and crm_empty
            and sh.get("completed_by") == getattr(request.user, "id", None)
        )

    def _attach_crm_meta(self, response, request, note=None, sh_rows=None):
        """
        Adds:
        response.data["stagehistory_meta"] = {
            "current_id": <id or None>,
            "last_id":    <id or None>,
            "last_status": "...",
            "completed_by": <user_id or None>,
            "completed_by_name": "...",
            "crm": {
            "done": <bool>,
            "by": <user_id or None>,
            "by_name": "...",
            "date": <ISO or None>,
            "hoto": <bool or None>
            },
            "my_completed_stagehistory_id": <id only if request.user completed the last row>
        }
        And, if `note` is empty and we can deduce one, sets a sensible CRM/“handover” note.
        """
        try:
            project_id = int(request.query_params.get("project_id"))
            true_level = self.get_true_level(project_id)
            key, loc_id = self.get_location_for_true_level(request, true_level)
            if not key or not loc_id:
                return response

            # find current and last rows for this location
            current_rows = self.fetch_stage_history(
                project_id, key=key, loc_id=loc_id, is_current=True
            )
            last_rows = self.fetch_stage_history(
                project_id,
                key=key,
                loc_id=loc_id,
                is_current=None,
                ordering=("-completed_at",),
            )
            current = current_rows[0] if current_rows else None
            last = last_rows[0] if last_rows else None

            meta = {
                "current_id": current.get("id") if current else None,
                "last_id": last.get("id") if last else None,
                "last_status": (last.get("status") if last else None),
                "completed_by": (last.get("completed_by") if last else None),
                "completed_by_name": (last.get("completed_by_name") if last else None),
                "crm": {
                    "done": bool(
                        last
                        and (
                            last.get("crm_hoto")
                            or last.get("crm_date")
                            or last.get("crm_completed_by")
                            or (last.get("crm_completed_by_name") or "").strip()
                        )
                    ),
                    "by": (last.get("crm_completed_by") if last else None),
                    "by_name": (last.get("crm_completed_by_name") if last else None),
                    "date": (last.get("crm_date") if last else None),
                    "hoto": (last.get("crm_hoto") if last else None),
                },
            }

            # Only the user who completed sees the concrete id for “their” completion
            if last and last.get("completed_by") == request.user.id:
                meta["my_completed_stagehistory_id"] = last["id"]

            response.data["stagehistory_meta"] = meta

            # If caller didn’t set a note, fill a good one from last row
            if (
                not response.data.get("note")
                and last
                and (last.get("status") or "").lower() == "completed"
            ):
                completed_name = (
                    last.get("completed_by_name") or f"User {last.get('completed_by')}"
                    if last.get("completed_by")
                    else "Someone"
                )
                if meta["crm"]["done"]:
                    who = meta["crm"]["by_name"] or (
                        f"User {meta['crm']['by']}" if meta["crm"]["by"] else "Someone"
                    )
                    if meta["crm"]["date"]:
                        response.data["note"] = (
                            f"Completed by {completed_name} — Handover done by {who} on {meta['crm']['date']}"
                        )
                    else:
                        response.data["note"] = (
                            f"Completed by {completed_name} — Handover done by {who}"
                        )
                else:
                    response.data["note"] = (
                        f"Completed by {completed_name} — Handover not done"
                    )

        except Exception as e:
            self.dbg("_attach_crm_meta_err", err=str(e))
        return response

    def _rewrite_paginator_links(self, response):
        """
        Force https + /checklists base for DRF pagination links.
        Only touches 'next' and 'previous'; preserves the querystring.
        """

        def _fix(url):
            if not url:
                return url
            u = urlparse(url)
            desired_path = "/checklists/Transafer-Rule-getchchklist/"
            return urlunparse(
                (
                    "https",
                    "konstruct.world",
                    desired_path,
                    u.params,
                    u.query,
                    u.fragment,
                )
            )

        try:
            if isinstance(response.data, dict):
                if "next" in response.data:
                    response.data["next"] = _fix(response.data["next"])
                if "previous" in response.data:
                    response.data["previous"] = _fix(response.data["previous"])
        except Exception as e:
            self.dbg("paginate_rewrite_err", err=str(e))
        return response

    @staticmethod
    def get_project_skip_supervisory(project_id, headers=None) -> bool:
        try:
            url = f"https://konstruct.world/projects/projects/{project_id}/"
            resp = requests.get(url, headers=headers or {}, timeout=5)
            if resp.status_code == 200:
                return bool(resp.json().get("skip_supervisory", False))
        except Exception:
            pass
        return False

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}/user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            role = resp.json().get("role")
            self.dbg("get_user_role", role=role)
            return role
        self.dbg("get_user_role_failed", status=resp.status_code, text=resp.text[:200])
        return None

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = f"https://{local}/projects/transfer-rules/"
        try:
            resp = requests.get(
                TRANSFER_RULE_API, params={"project_id": project_id}, timeout=5
            )
            if resp.status_code == 200 and resp.json():
                tl = resp.json()[0].get("true_level")
                self.dbg("get_true_level", project_id=project_id, true_level=tl)
                return tl
        except Exception as e:
            print("TransferRule error:", e)
        self.dbg("get_true_level_none", project_id=project_id)
        return None

    # ---------------------------
    # Purpose / Phases / Stages
    # ---------------------------

    def get_current_purpose(self, project_id, headers):
        try:
            url = f"https://{local}/projects/projects/{project_id}/activate-purpose/"
            resp = requests.get(url, headers=headers, timeout=5)
            if resp.status_code == 200:
                purpose_data = resp.json()
                self.dbg(
                    "get_current_purpose_resp",
                    status=resp.status_code,
                    purpose_id=purpose_data.get("id"),
                    is_current=purpose_data.get("is_current"),
                )
                if purpose_data.get("is_current"):
                    return purpose_data
            self.dbg("get_current_purpose_not_current", status=resp.status_code)
            return None
        except Exception as e:
            print(f"Error fetching current purpose: {e}")
            return None

    def get_phases(self, project_id, headers):
        try:
            url = f"https://{local}/projects/phases/by-project/{project_id}/"
            resp = requests.get(url, headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                self.dbg("get_phases_ok", count=len(data))
                return data
            self.dbg("get_phases_fail", status=resp.status_code)
            return []
        except Exception as e:
            print(f"Error fetching phases: {e}")
            return []

    def get_stages(self, project_id, headers):
        try:
            url = f"https://{local}/projects/get-stage-details-by-project-id/{project_id}/"
            resp = requests.get(url, headers=headers, timeout=5)
            # NOTE: no change needed to stages for gate
            if resp.status_code == 200:
                data = resp.json()
                self.dbg("get_stages_ok", count=len(data))
                return data
            self.dbg("get_stages_fail", status=resp.status_code)
            return []
        except Exception as e:
            print(f"Error fetching stages: {e}")
            return []

    def get_or_create_stage_history(
        self,
        project_id,
        phases,
        stages,
        zone_id=None,
        flat_id=None,
        room_id=None,
        current_purpose_id=None,
    ):
        """
        Location-based StageHistory (no category in Option A).
        """
        try:
            filters = {"project": project_id, "is_current": True}
            if flat_id is not None:
                filters["flat"] = flat_id
            if room_id is not None:
                filters["room"] = room_id
            if zone_id is not None:
                filters["zone"] = zone_id
            self.dbg("StageHistory_lookup", filters=filters)

            stage_history = StageHistory.objects.filter(**filters).first()
            if stage_history:
                self.dbg(
                    "StageHistory_found",
                    stage=stage_history.stage,
                    phase_id=getattr(stage_history, "phase_id", None),
                )
                return stage_history.stage

            if not phases or not stages:
                self.dbg("StageHistory_no_phases_or_stages")
                return None

            purpose_phases = [
                p
                for p in phases
                if (
                    p.get("purpose")
                    and (
                        p.get("purpose").get("id")
                        if isinstance(p.get("purpose"), dict)
                        else p.get("purpose")
                    )
                    == current_purpose_id
                )
            ]
            self.dbg(
                "StageHistory_purpose_phases",
                count=len(purpose_phases),
                current_purpose_id=current_purpose_id,
            )
            if not purpose_phases:
                return None

            lowest_phase = min(purpose_phases, key=lambda x: x.get("sequence", 0))
            phase_stages = [s for s in stages if s.get("phase") == lowest_phase["id"]]
            if not phase_stages:
                self.dbg(
                    "StageHistory_no_phase_stages", lowest_phase=lowest_phase["id"]
                )
                return None

            lowest_stage = min(phase_stages, key=lambda x: x.get("sequence", 0))
            StageHistory.objects.create(
                project=project_id,
                zone=zone_id,
                phase_id=lowest_phase["id"],
                flat=flat_id,
                room=room_id,
                stage=lowest_stage["id"],
                is_current=True,
            )
            self.dbg(
                "StageHistory_created",
                phase_id=lowest_phase["id"],
                stage_id=lowest_stage["id"],
            )
            return lowest_stage["id"]
        except Exception as e:
            print(f"Error in get_or_create_stage_history: {e}")
            return None

    # ---------------------------
    # UserAccess helpers (Option A + stage-gate)
    # ---------------------------

    def get_user_accesses(self, request, user_id, project_id, headers):
        """
        Pulls user-access list. On failure, returns [] (no filter).
        """
        try:
            resp = requests.get(
                self.USER_ACCESS_API,
                params={"user_id": user_id, "project_id": project_id},
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json() or []
                self.dbg("get_user_accesses_ok", count=len(data))
                return data
        except Exception as e:
            print("User access fetch error:", e)
        self.dbg("get_user_accesses_fail")
        return []

    @staticmethod
    def access_has_all_checklist(accesses):
        return any(bool(a.get("All_checklist")) for a in (accesses or []))

    STAGE_INFO_API = "https://konstruct.world/projects/stages/{stage_id}/info/"

    def _get_stage_info(self, stage_id, headers=None):
        """Fetch rich stage info; always return a dict with at least stage_id."""
        info = {"stage_id": stage_id}
        if not stage_id:
            return info
        try:
            url = self.STAGE_INFO_API.format(stage_id=int(stage_id))
            resp = requests.get(url, headers=headers or {}, timeout=5)
            if resp.status_code == 200 and isinstance(resp.json(), dict):
                info.update(resp.json())
        except Exception:
            pass
        return info

    def _format_stage_label(self, info):
        """
        Build a readable label like:
        'Project (Phase: Flat Posession Checklists, Purpose: Snagging)'
        falling back to 'Stage 14' if names are missing.
        """
        name = info.get("stage_name") or f"Stage {info.get('stage_id')}"
        phase = info.get("phase_name")
        purpose = info.get("purpose_name")
        extras = []
        if phase:
            extras.append(f"Phase: {phase}")
        if purpose:
            extras.append(f"Purpose: {purpose}")
        return f'{name} ({", ".join(extras)})' if extras else name

    @staticmethod
    def first_assigned_stage_id(accesses):
        for a in accesses or []:
            sid = a.get("stage_id")
            if sid is not None:
                try:
                    return int(sid)
                except Exception:
                    continue
        return None

    @staticmethod
    def stage_history_param_key(true_level):
        return {
            "flat_level": "flat",
            "room_level": "room",
            "zone_level": "zone",
        }.get(true_level)

    def get_location_for_true_level(self, request, true_level):
        key = self.stage_history_param_key(true_level)
        if not key:
            return (None, None)
        qp_key = f"{key}_id"
        return (key, self.safe_nt(request.query_params.get(qp_key)))

    def fetch_stage_history(
        self,
        project_id,
        headers=None,
        key=None,
        loc_id=None,
        is_current=None,
        ordering=None,
    ):
        try:
            filters = {"project": int(project_id)}
            if key and loc_id:
                filters[key] = loc_id
            if is_current is not None:
                filters["is_current"] = bool(is_current)

            self.dbg("fetch_stage_history_db", filters=filters)
            qs = StageHistory.objects.filter(**filters)

            # ✅ Accept "field1,field2" or ("field1","field2") etc.
            if ordering:
                try:
                    if isinstance(ordering, (list, tuple)):
                        qs = qs.order_by(*ordering)
                    elif isinstance(ordering, str):
                        parts = [p.strip() for p in ordering.split(",") if p.strip()]
                        if parts:
                            qs = qs.order_by(*parts)
                except Exception as e:
                    self.dbg("fetch_stage_history_order_err", err=str(e))
                    # fall through without ordering

            result = [
                {
                    "id": sh.id,
                    "project": sh.project,
                    "stage": sh.stage,
                    "phase_id": sh.phase_id,
                    "flat": sh.flat,
                    "zone": sh.zone,
                    "room": sh.room,
                    "is_current": sh.is_current,
                    "status": sh.status,
                    "started_at": sh.started_at,
                    "completed_at": sh.completed_at,
                    "completed_by": sh.completed_by,
                    "completed_by_name": getattr(sh, "completed_by_name", None),
                    "crm_hoto": getattr(sh, "crm_hoto", None),
                    "crm_date": getattr(sh, "crm_date", None),
                    "crm_completed_by": getattr(sh, "crm_completed_by", None),
                    "crm_completed_by_name": getattr(sh, "crm_completed_by_name", None),
                }
                for sh in qs
            ]
            return result

        except Exception as e:
            self.dbg("fetch_stage_history_err", err=str(e))
            return []

    def empty_paginated_with_stage_history(self, request, stage_history, note=None):
        """
        Build an empty paginated response but include `stage_history` (and optional note).
        """
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated = paginator.paginate_queryset([], request, view=self)
        response = paginator.get_paginated_response(paginated)
        response.data["stage_history"] = stage_history
        if note:
            response.data["note"] = note
        return self._rewrite_paginator_links(response)

    def stage_gate_precheck(self, request, project_id, headers, true_level, accesses):
        """
        Returns (allowed: bool, Response or None).

        Policy:
          - If All_checklist=True in any access -> allow.
          - Else find assigned stage_id:
              - If missing -> BLOCK with empty results + stage_history + "No stage assigned to your access."
              - Else compare with current StageHistory(stage) at this location:
                  - If != -> BLOCK with empty results + stage_history + note "Current stage is X; your access is Y."
                  - If == -> allow.
        """
        if self.access_has_all_checklist(accesses):
            self.dbg("stage_gate", reason="all_checklist_true -> allow")
            return True, None

        assigned_stage_id = self.first_assigned_stage_id(accesses)
        key, loc_id = self.get_location_for_true_level(request, true_level)

        if assigned_stage_id is None:
            history = self.fetch_stage_history(
                project_id,
                headers,
                key,
                loc_id,
                is_current=None,
                ordering="stage,started_at",
            )
            self.dbg("stage_gate", reason="no_assigned_stage_in_access -> block")
            return False, self.empty_paginated_with_stage_history(
                request, history, note="No stage assigned to your access."
            )

        if not key or not loc_id:
            self.dbg(
                "stage_gate", reason="no_location_id -> allow", true_level=true_level
            )
            return True, None

        current_rows = self.fetch_stage_history(
            project_id, headers, key, loc_id, is_current=True
        )
        # no_current_row -> block
        if not current_rows:
            history = self.fetch_stage_history(
                project_id,
                headers,
                key,
                loc_id,
                is_current=None,
                ordering=("stage", "started_at"),
            )
            assigned_info = self._get_stage_info(assigned_stage_id, headers)
            assigned_label = self._format_stage_label(assigned_info)

            resp = self.empty_paginated_with_stage_history(
                request,
                history,
                note=f"Current stage unavailable; your access is {assigned_label}.",
            )
            # Replace/augment note with CRM-aware one and attach meta
            note2, sh2 = self._compute_stage_note_and_history(
                request, project_id, headers, true_level=true_level
            )
            if sh2:
                resp.data["stage_history"] = sh2
            if note2:
                resp.data["note"] = note2
            self._attach_crm_meta(resp, request, note2, sh2)
            return False, resp

        current_stage = int(current_rows[0].get("stage"))
        self.dbg(
            "stage_gate_compare",
            assigned_stage_id=assigned_stage_id,
            current_stage=current_stage,
        )

        if current_stage == int(assigned_stage_id):
            return True, None

        history = self.fetch_stage_history(
            project_id,
            headers,
            key,
            loc_id,
            is_current=None,
            ordering="stage,started_at",
        )
        current_info = self._get_stage_info(current_stage, headers)
        assigned_info = self._get_stage_info(assigned_stage_id, headers)
        current_label = self._format_stage_label(current_info)
        assigned_label = self._format_stage_label(assigned_info)
        note = f"Current stage is {current_label}; your access is for {assigned_label}."

        self.dbg("stage_gate", reason="mismatch -> block")
        return False, self.empty_paginated_with_stage_history(
            request, history, note=note
        )

    # ---------------------------
    # Category helpers (Option A)
    # ---------------------------

    @staticmethod
    def get_branch_q(access):
        """
        Builds a single-branch Q from an access dict:
          {category, CategoryLevel1..6}
        """
        q = Q()
        if access.get("category") is not None:
            q &= Q(category=access.get("category"))
        for i in range(1, 7):
            key = f"CategoryLevel{i}"
            val = access.get(key)
            if val is not None:
                q &= Q(**{f"category_level{i}": val})
            else:
                break
        return q

    def build_category_q(self, request, accesses):
        """
        If query params provide category/category_level*, intersect with access unless all_cat=True.
        Otherwise, use access union. If user has all_cat=True, don't narrow by category unless
        they explicitly pass params (then honor those).
        """
        param_category = request.query_params.get(
            "category"
        ) or request.query_params.get("category_id")
        keys = ["category", "category_id"] + [f"category_level{i}" for i in range(1, 7)]
        has_params = any(k in request.query_params for k in keys)

        # Build Q from query params (if any)
        param_q = Q()
        if has_params:
            try:
                if param_category is not None:
                    param_q &= Q(category=int(param_category))
                for i in range(1, 7):
                    k = f"category_level{i}"
                    v = request.query_params.get(k)
                    if v not in (None, ""):
                        param_q &= Q(**{k: int(v)})
            except Exception:
                # bad input? don't 500; return no narrowing
                return Q()

        # If any access has all_cat=True => pass-through (no narrowing), but still allow user to
        # voluntarily narrow with query params.
        if any(bool(a.get("all_cat")) for a in (accesses or [])):
            return param_q if has_params else Q()

        # Build union of allowed branches from accesses
        union_q = Q()
        added = False
        for acc in accesses or []:
            if acc.get("category") is None:
                continue
            branch = Q(category=acc.get("category"))
            for i in range(1, 7):
                key = f"CategoryLevel{i}"
                val = acc.get(key)
                if val is not None:
                    branch &= Q(**{f"category_level{i}": val})
                else:
                    break
            union_q |= branch
            added = True

        if not added:
            # user has no category rights; if they explicitly asked for a category, return empty
            return Q() if not has_params else Q(pk__in=[])

        # If params provided, intersect with allowed branches; else just return the allowed union
        return (union_q & param_q) if has_params else union_q

    # ---------------------------
    # Core checklist fetchers
    # ---------------------------

    def get_checklists_of_current_stage(self, project_id, true_level, headers, request):
        """
        Returns all checklists for current purpose & stage at the filterable location
        (no category applied here; category will be applied by caller).
        """
        self.dbg(
            "GCCS_enter",
            project_id=project_id,
            true_level=true_level,
            qp=dict(request.query_params),
        )

        current_purpose = self.get_current_purpose(project_id, headers)
        if not current_purpose:
            self.dbg("GCCS_no_current_purpose")
            return Checklist.objects.none()

        purpose_id = current_purpose["id"]
        phases = self.get_phases(project_id, headers)
        stages = self.get_stages(project_id, headers)
        if not phases or not stages:
            self.dbg("GCCS_no_phases_or_stages")
            return Checklist.objects.none()

        location = {}
        if true_level == "flat_level":
            location["flat_id"] = self.safe_nt(request.query_params.get("flat_id"))
            location["zone_id"] = self.safe_nt(request.query_params.get("zone_id"))
            location["room_id"] = None
        elif true_level == "room_level":
            location["room_id"] = self.safe_nt(request.query_params.get("room_id"))
            location["flat_id"] = self.safe_nt(request.query_params.get("flat_id"))
            location["zone_id"] = self.safe_nt(request.query_params.get("zone_id"))
        elif true_level == "zone_level":
            location["zone_id"] = self.safe_nt(request.query_params.get("zone_id"))
            location["flat_id"] = None
            location["room_id"] = None
        else:
            location = {"flat_id": None, "zone_id": None, "room_id": None}
        self.dbg("GCCS_location", **location)

        stage_id = self.get_or_create_stage_history(
            project_id,
            phases,
            stages,
            zone_id=location.get("zone_id"),
            flat_id=location.get("flat_id"),
            room_id=location.get("room_id"),
            current_purpose_id=purpose_id,
        )
        self.dbg("GCCS_stage_resolved", stage_id=stage_id, purpose_id=purpose_id)
        if not stage_id:
            return Checklist.objects.none()

        checklist_filter = Q(
            project_id=project_id, purpose_id=purpose_id, stage_id=stage_id
        )
        if true_level == "flat_level":
            checklist_filter &= Q(flat_id=location["flat_id"])
        elif true_level == "room_level":
            checklist_filter &= Q(room_id=location["room_id"])
        elif true_level == "zone_level":
            checklist_filter &= Q(zone_id=location["zone_id"])

        qs = Checklist.objects.filter(checklist_filter)
        self.dbg(
            "GCCS_base_qs",
            count=qs.count(),
            ids=list(qs.values_list("id", flat=True)),
            names=list(qs.values_list("name", flat=True)),
        )
        return qs

    def all_items_have_status(self, checklists, allowed_statuses):
        """
        Returns list of checklists for which ALL items ∈ allowed_statuses.
        """
        filtered = []
        for checklist in checklists:
            items = ChecklistItem.objects.filter(checklist=checklist)
            item_count = items.count()
            valid_count = items.filter(status__in=allowed_statuses).count()
            self.dbg(
                "all_items_have_status_scan",
                checklist_id=checklist.id,
                item_count=item_count,
                valid_count=valid_count,
            )
            if item_count > 0 and item_count == valid_count:
                filtered.append(checklist)
        return filtered

    def filter_by_level(
        self,
        checklists,
        allowed_statuses,
        true_level,
        project_id,
        headers,
        category_q=None,
    ):
        """
        Applies true_level grouping and checks "all items in allowed_statuses" per location group.
        Category filter is included in group selection (Option A).
        """
        self.dbg(
            "filter_by_level_enter",
            true_level=true_level,
            qs_count=checklists.count(),
            allowed_statuses=allowed_statuses,
        )
        qs = Checklist.objects.none()

        if true_level == "checklist_level":
            base = checklists.filter(category_q) if category_q else checklists
            filtered = self.all_items_have_status(base, allowed_statuses)
            self.dbg(
                "filter_by_level_checklist_level",
                base_count=base.count(),
                filtered_ids=[c.id for c in filtered],
            )
            return base.filter(id__in=[c.id for c in filtered])

        if true_level in ["flat_level", "room_level", "zone_level"]:
            location_field = {
                "flat_level": "flat_id",
                "room_level": "room_id",
                "zone_level": "zone_id",
            }.get(true_level)

            locations = list(
                checklists.values_list(location_field, flat=True).distinct()
            )
            self.dbg(
                "filter_by_level_locations", field=location_field, locations=locations
            )

            current_purpose = self.get_current_purpose(project_id, headers)
            if not current_purpose:
                return Checklist.objects.none()
            purpose_id = current_purpose["id"]
            phases = self.get_phases(project_id, headers)
            stages = self.get_stages(project_id, headers)

            for loc_id in locations:
                if loc_id is None:
                    continue

                stage_id = self.get_or_create_stage_history(
                    project_id,
                    phases=phases,
                    stages=stages,
                    zone_id=loc_id if true_level == "zone_level" else None,
                    flat_id=loc_id if true_level == "flat_level" else None,
                    room_id=loc_id if true_level == "room_level" else None,
                    current_purpose_id=purpose_id,
                )
                if not stage_id:
                    self.dbg("filter_by_level_no_stage_for_loc", loc_id=loc_id)
                    continue

                filters = {
                    location_field: loc_id,
                    "project_id": project_id,
                    "purpose_id": purpose_id,
                    "stage_id": stage_id,
                }
                group_checklists = Checklist.objects.filter(**filters)
                if category_q:
                    group_checklists = group_checklists.filter(category_q)

                ok_len = len(
                    self.all_items_have_status(group_checklists, allowed_statuses)
                )
                self.dbg(
                    "filter_by_level_group",
                    loc_id=loc_id,
                    group_count=group_checklists.count(),
                    ok_count=ok_len,
                )
                if ok_len == group_checklists.count() and group_checklists.count() > 0:
                    qs = qs.union(group_checklists)

            self.dbg("filter_by_level_result", result_count=qs.count())
            return qs.distinct()

        return Checklist.objects.none()

    # ---------------------------
    # Completeness helpers for response
    # ---------------------------
    def compute_group_complete(self, group_checklists, allowed_statuses):
        """
        True if group_checklists exist AND each checklist has all items ∈ allowed_statuses.
        """
        if not group_checklists.exists():
            return False
        ok = self.all_items_have_status(group_checklists, allowed_statuses)
        return group_checklists.count() == len(ok)

    def compute_room_group_complete(
        self,
        project_id,
        purpose_id,
        stage_id,
        true_level,
        loc_id,
        allowed_statuses,
        category_q,
    ):
        """
        Build the exact group (location + purpose + stage [+ category]) and
        compute completeness on it.
        """
        field_map = {
            "flat_level": "flat_id",
            "room_level": "room_id",
            "zone_level": "zone_id",
        }
        lf = field_map.get(true_level)
        if not lf or loc_id is None:
            return False
        filters = {
            "project_id": project_id,
            "purpose_id": purpose_id,
            "stage_id": stage_id,
            lf: loc_id,
        }
        group_qs = Checklist.objects.filter(**filters)
        if category_q:
            group_qs = group_qs.filter(category_q)
        return self.compute_group_complete(group_qs, allowed_statuses)

    # ---------------------------
    # Utils
    # ---------------------------
    def safe_nt(self, val):
        if val is None:
            return None
        try:
            return int(str(val).strip("/"))
        except Exception:
            return None

    # ---------------------------
    # Role handlers
    # ---------------------------

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")
        self.dbg(
            "GET_entry",
            user_id=user_id,
            project_id=project_id,
            qp=dict(request.query_params),
        )

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required"}, status=400)

        role = self.get_user_role(request, user_id, project_id)
        if not role:
            return Response({"detail": "Could not determine role"}, status=403)
        print(f"🔍 BACKEND DEBUG - Detected Role: {role} for User: {user_id}")

        # role_upper = role.upper()
        # if role == "Intializer":
        #     return self.handle_intializer(request, user_id, project_id)
        # elif role_upper == "SUPERVISOR":
        #     return self.handle_supervisor(request, user_id, project_id)
        # elif role_upper == "CHECKER":
        #     return self.handle_checker(request, user_id, project_id)
        # elif role_upper == "MAKER":
        #     return self.handle_maker(request, user_id, project_id)
        # elif role.lower() in ("manager", "client"):
        #     return self.handle_manager_client(request, user_id, project_id)
        # else:
        #     return Response({"detail": f"Role '{role}' not supported"}, status=400)

        normalized = self._normalize_role_for_routing(role)
        if normalized == "Intializer":
            return self.handle_intializer(request, user_id, project_id)
        elif normalized == "SUPERVISOR":
            return self.handle_supervisor(request, user_id, project_id)
        elif normalized == "CHECKER":
            return self.handle_checker(request, user_id, project_id)
        elif normalized == "MAKER":
            return self.handle_maker(request, user_id, project_id)
        elif role and role.strip().lower() in ("manager", "client"):
            return self.handle_manager_client(request, user_id, project_id)
        else:
            return Response({"detail": f"Role '{role}' not supported"}, status=400)

    # ---------- Initializer (NO category filter) ----------

    def handle_intializer(self, request, user_id, project_id):
        """
        Same as before — NO category filter for initializer. Sees all checklists.
        """
        USER_SERVICE_URL = f"https://{local}/users/user-access/"
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        tower_id = self.safe_nt(request.query_params.get("tower_id"))
        flat_id = self.safe_nt(request.query_params.get("flat_id"))
        zone_id = self.safe_nt(request.query_params.get("zone_id"))
        self.dbg(
            "initializer_params", tower_id=tower_id, flat_id=flat_id, zone_id=zone_id
        )

        try:
            resp = requests.get(
                USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
            self.dbg("initializer_user_accesses", count=len(accesses))
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        true_level = self.get_true_level(project_id)
        base_qs = self.get_checklists_of_current_stage(
            project_id, true_level, headers, request
        )
        self.dbg(
            "initializer_base_qs",
            count=base_qs.count(),
            ids=list(base_qs.values_list("id", flat=True)),
            names=list(base_qs.values_list("name", flat=True)),
        )

        checklist_filter = Q()
        if flat_id:
            checklist_filter &= Q(flat_id=flat_id)
        elif zone_id:
            checklist_filter &= Q(
                zone_id=zone_id, flat_id__isnull=True, room_id__isnull=True
            )
        elif tower_id:
            checklist_filter &= Q(
                building_id=tower_id,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )

        filtered_qs = base_qs.filter(checklist_filter)
        self.dbg(
            "initializer_after_location_filter",
            count=filtered_qs.count(),
            ids=list(filtered_qs.values_list("id", flat=True)),
            names=list(filtered_qs.values_list("name", flat=True)),
        )

        status_param = request.query_params.get("status")
        if status_param:
            if "," in status_param:
                statuses = [s.strip() for s in status_param.split(",")]
                filtered_qs = filtered_qs.filter(status__in=statuses).distinct()
                self.dbg(
                    "initializer_status_filter_list",
                    statuses=statuses,
                    count=filtered_qs.count(),
                )
            else:
                filtered_qs = filtered_qs.filter(status=status_param).distinct()
                self.dbg(
                    "initializer_status_filter_single",
                    status=status_param,
                    count=filtered_qs.count(),
                )
        else:
            filtered_qs = filtered_qs.filter(status="not_started").distinct()
            self.dbg(
                "initializer_default_status_filter",
                status="not_started",
                count=filtered_qs.count(),
            )

        return self.paginate_and_group(request, filtered_qs, headers)

    # ---------- Checker ----------

    def handle_checker(self, request, user_id, project_id):
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        true_level = self.get_true_level(project_id)
        accesses = self.get_user_accesses(request, user_id, project_id, headers)

        # Stage gate
        allowed, early = self.stage_gate_precheck(
            request, project_id, headers, true_level, accesses
        )
        if not allowed:
            return early

        base_qs = self.get_checklists_of_current_stage(
            project_id, true_level, headers, request
        )

        category_q = self.build_category_q(request, accesses)
        base_qs = base_qs.filter(category_q) if category_q else base_qs

        allowed_statuses = self.ROLE_STATUS_MAP.get("checker", [])
        filtered_checklists = self.filter_by_level(
            base_qs, allowed_statuses, true_level, project_id, headers, category_q
        )

        assigned_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_inspector",
            submissions__checker_id=user_id,
            submissions__status="pending_checker",
        )
        available_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_inspector",
            submissions__checker_id__isnull=True,
        )
        assigned_to_me = filtered_checklists.annotate(
            has_assigned=Exists(assigned_item_exists)
        ).filter(has_assigned=True)
        available_for_me = filtered_checklists.annotate(
            has_available=Exists(available_item_exists)
        ).filter(has_available=True)

        assigned_ids = set(c.id for c in assigned_to_me)
        available_for_me = [c for c in available_for_me if c.id not in assigned_ids]

        return self.paginate_and_group_checker(
            request,
            assigned_to_me,
            available_for_me,
            headers,
            true_level=true_level,
            allowed_statuses=allowed_statuses,
            category_q=category_q,
        )

    # ---------- Supervisor ----------

    def handle_supervisor(self, request, user_id, project_id):
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        true_level = self.get_true_level(project_id)
        accesses = self.get_user_accesses(request, user_id, project_id, headers)

        # Stage gate
        allowed, early = self.stage_gate_precheck(
            request, project_id, headers, true_level, accesses
        )
        if not allowed:
            return early

        if self.get_project_skip_supervisory(project_id, headers=headers):
            return self.paginate_and_group_supervisor(
                request,
                [],
                [],
                headers,
                true_level=true_level,
                allowed_statuses=self.ROLE_STATUS_MAP["supervisor"],
                category_q=Q(),
            )

        base_qs = self.get_checklists_of_current_stage(
            project_id, true_level, headers, request
        )

        category_q = self.build_category_q(request, accesses)
        base_qs = base_qs.filter(category_q) if category_q else base_qs

        allowed_statuses = self.ROLE_STATUS_MAP["supervisor"]
        filtered_checklists = self.filter_by_level(
            base_qs, allowed_statuses, true_level, project_id, headers, category_q
        )

        assigned_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_supervisor",
            submissions__supervisor_id=user_id,
            submissions__status="pending_supervisor",
        )
        available_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_supervisor",
            submissions__supervisor_id__isnull=True,
        )
        assigned_to_me = filtered_checklists.annotate(
            has_assigned=Exists(assigned_item_exists)
        ).filter(has_assigned=True)
        available_for_me = filtered_checklists.annotate(
            has_available=Exists(available_item_exists)
        ).filter(has_available=True)

        assigned_ids = set(c.id for c in assigned_to_me)
        available_for_me = [c for c in available_for_me if c.id not in assigned_ids]

        return self.paginate_and_group_supervisor(
            request,
            assigned_to_me,
            available_for_me,
            headers,
            true_level=true_level,
            allowed_statuses=allowed_statuses,
            category_q=category_q,
        )

    # ---------- Maker ----------

    def handle_maker(self, request, user_id, project_id):
        true_level = self.get_true_level(project_id)
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        accesses = self.get_user_accesses(request, user_id, project_id, headers)

        # Stage gate
        allowed, early = self.stage_gate_precheck(
            request, project_id, headers, true_level, accesses
        )
        if not allowed:
            return early

        checklist_qs = self.get_checklists_of_current_stage(
            project_id, true_level, headers, request
        )

        category_q = self.build_category_q(request, accesses)
        checklist_qs = checklist_qs.filter(category_q) if category_q else checklist_qs

        skip_super = self.get_project_skip_supervisory(project_id, headers=headers)
        allowed_statuses = (
            ["pending_for_maker", "tetmpory_inspctor", "completed"]
            if skip_super
            else self.ROLE_STATUS_MAP["maker"]
        )

        filtered_checklists = self.filter_by_level(
            checklist_qs, allowed_statuses, true_level, project_id, headers, category_q
        )
        if not filtered_checklists.exists():
            return self.paginate_and_group_supervisor(
                request,
                [],
                [],
                headers,
                true_level=true_level,
                allowed_statuses=allowed_statuses,
                category_q=category_q,
            )

        assigned_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_maker",
            submissions__maker_id=user_id,
            submissions__status="created",
        )
        available_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_maker",
            submissions__maker_id__isnull=True,
        )
        assigned_to_me = filtered_checklists.annotate(
            has_assigned=Exists(assigned_item_exists)
        ).filter(has_assigned=True)
        available_for_me = filtered_checklists.annotate(
            has_available=Exists(available_item_exists)
        ).filter(has_available=True)

        assigned_ids = set(c.id for c in assigned_to_me)
        available_for_me = [c for c in available_for_me if c.id not in assigned_ids]

        return self.paginate_and_group_maker(
            request,
            assigned_to_me,
            available_for_me,
            headers,
            true_level=true_level,
            allowed_statuses=allowed_statuses,
            category_q=category_q,
        )

    def handle_manager_client(self, request, user_id, project_id):
        true_level = self.get_true_level(project_id)
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        accesses = self.get_user_accesses(request, user_id, project_id, headers)

        # Stage gate
        allowed, early = self.stage_gate_precheck(
            request, project_id, headers, true_level, accesses
        )
        if not allowed:
            return early

        base_qs = self.get_checklists_of_current_stage(
            project_id, true_level, headers, request
        )

        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(base_qs, request, view=self)

        data = []
        for checklist in paginated_checklists:
            checklist_data = {
                "id": checklist.id,
                "title": getattr(checklist, "title", None) or checklist.name,
                "flat_id": checklist.flat_id,
                "status": checklist.status,
                "items": [],
            }
            items = ChecklistItem.objects.filter(checklist=checklist)
            for item in items:
                item_data = {
                    "id": item.id,
                    "title": item.title,
                    "status": item.status,
                    "description": item.description,
                    "submissions": [],
                }
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True
                ).data
                self._inject_multi_images(item_data["submissions"], request)
                checklist_data["items"].append(item_data)
            data.append(checklist_data)
        response = paginator.get_paginated_response(data)
        return self._rewrite_paginator_links(response)

    # ---------------------------
    # Grouping / pagination builders
    # ---------------------------

    def paginate_and_group_checker(
        self,
        request,
        assigned_checklists,
        available_checklists,
        headers,
        true_level,
        allowed_statuses,
        category_q,
    ):
        """
        Room-wise grouping + group_complete flag; include only items status=pending_for_inspector
        """
        project_id = int(request.query_params.get("project_id"))
        all_checklists = list(assigned_checklists) + list(available_checklists)
        seen = set()
        unique_checklists = []
        for checklist in all_checklists:
            if checklist.id not in seen:
                unique_checklists.append(checklist)
                seen.add(checklist.id)

        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            unique_checklists, request, view=self
        )

        room_ids = set(
            [c.room_id for c in paginated_checklists if c.room_id is not None]
        )
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://{local}/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "group_complete": False,
                "assigned_to_me": [],
                "available_for_me": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist.id, status="pending_for_inspector"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)
                checklist_data["items"].append(item_data)

            if checklist in assigned_checklists:
                grouped[room_id]["assigned_to_me"].append(checklist_data)
            if checklist in available_checklists:
                grouped[room_id]["available_for_me"].append(checklist_data)

        # compute group_complete per room
        for room_id, payload in grouped.items():
            src = payload["assigned_to_me"] or payload["available_for_me"]
            if src:
                checklist_ids = [c["id"] for c in src]
                any_c = Checklist.objects.filter(id__in=checklist_ids).first()
                if any_c:
                    purpose_id = any_c.purpose_id
                    stage_id = any_c.stage_id
                    payload["group_complete"] = self.compute_room_group_complete(
                        project_id,
                        purpose_id,
                        stage_id,
                        true_level=true_level,
                        loc_id=room_id,
                        allowed_statuses=allowed_statuses,
                        category_q=category_q,
                    )

        user_generated_qs = Checklist.objects.filter(
            user_generated_id__isnull=False, project_id=project_id, room_id__isnull=True
        )
        if category_q:
            user_generated_qs = user_generated_qs.filter(category_q)

        user_generated_serialized = []
        for checklist in user_generated_qs:
            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist, status="pending_for_inspector"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)

                checklist_data["items"].append(item_data)
            user_generated_serialized.append(checklist_data)

        response_data = [
            room_data
            for room_data in grouped.values()
            if room_data["assigned_to_me"] or room_data["available_for_me"]
        ]
        response = paginator.get_paginated_response(response_data)
        note, sh_rows = self._compute_stage_note_and_history(
            request,
            int(request.query_params.get("project_id")),
            headers,
            true_level=true_level,
        )
        if sh_rows:
            response.data["stage_history"] = sh_rows
        if note:
            response.data["note"] = note
        self._attach_crm_meta(response, request, note, sh_rows)

        # <<< END ADD >>>

        response.data["user_generated_checklists"] = user_generated_serialized
        return self._rewrite_paginator_links(response)

    def paginate_and_group_supervisor(
        self,
        request,
        assigned_checklists,
        available_checklists,
        headers,
        true_level,
        allowed_statuses,
        category_q,
    ):
        """
        Room-wise grouping + group_complete flag; items status=pending_for_supervisor
        """
        project_id = int(request.query_params.get("project_id"))

        all_checklists = list(assigned_checklists) + list(available_checklists)
        seen = set()
        unique_checklists = []
        for checklist in all_checklists:
            if checklist.id not in seen:
                unique_checklists.append(checklist)
                seen.add(checklist.id)

        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            unique_checklists, request, view=self
        )

        room_ids = set(
            [c.room_id for c in paginated_checklists if c.room_id is not None]
        )
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://{local}/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "group_complete": False,
                "assigned_to_me": [],
                "available_for_me": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist.id, status="pending_for_supervisor"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)

                checklist_data["items"].append(item_data)

            if checklist in assigned_checklists:
                grouped[room_id]["assigned_to_me"].append(checklist_data)
            if checklist in available_checklists:
                grouped[room_id]["available_for_me"].append(checklist_data)

        for room_id, payload in grouped.items():
            src = payload["assigned_to_me"] or payload["available_for_me"]
            if src:
                checklist_ids = [c["id"] for c in src]
                any_c = Checklist.objects.filter(id__in=checklist_ids).first()
                if any_c:
                    purpose_id = any_c.purpose_id
                    stage_id = any_c.stage_id
                    payload["group_complete"] = self.compute_room_group_complete(
                        project_id,
                        purpose_id,
                        stage_id,
                        true_level=true_level,
                        loc_id=room_id,
                        allowed_statuses=allowed_statuses,
                        category_q=category_q,
                    )

        user_generated_qs = Checklist.objects.filter(
            user_generated_id__isnull=False, project_id=project_id, room_id__isnull=True
        )
        if category_q:
            user_generated_qs = user_generated_qs.filter(category_q)

        user_generated_serialized = []
        for checklist in user_generated_qs:
            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist, status="pending_for_supervisor"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)

                checklist_data["items"].append(item_data)
            user_generated_serialized.append(checklist_data)

        response_data = [
            room_data
            for room_data in grouped.values()
            if room_data["assigned_to_me"] or room_data["available_for_me"]
        ]
        response = paginator.get_paginated_response(response_data)
        note, sh_rows = self._compute_stage_note_and_history(
            request,
            int(request.query_params.get("project_id")),
            headers,
            true_level=true_level,
        )
        if sh_rows:
            response.data["stage_history"] = sh_rows
        if note:
            response.data["note"] = note
        self._attach_crm_meta(response, request, note, sh_rows)

        response.data["user_generated_checklists"] = user_generated_serialized
        return self._rewrite_paginator_links(response)

    def paginate_and_group_maker(
        self,
        request,
        assigned_checklists,
        available_checklists,
        headers,
        true_level,
        allowed_statuses,
        category_q,
    ):
        """
        Room-wise grouping + group_complete flag; items status=pending_for_maker
        """
        project_id = int(request.query_params.get("project_id"))

        all_checklists = list(assigned_checklists) + list(available_checklists)
        seen = set()
        unique_checklists = []
        for checklist in all_checklists:
            if checklist.id not in seen:
                unique_checklists.append(checklist)
                seen.add(checklist.id)

        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            unique_checklists, request, view=self
        )

        room_ids = set(
            [c.room_id for c in paginated_checklists if c.room_id is not None]
        )
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://{local}/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "group_complete": False,
                "assigned_to_me": [],
                "available_for_me": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist, status="pending_for_maker"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)

                checklist_data["items"].append(item_data)

            if checklist in assigned_checklists:
                grouped[room_id]["assigned_to_me"].append(checklist_data)
            if checklist in available_checklists:
                grouped[room_id]["available_for_me"].append(checklist_data)

        for room_id, payload in grouped.items():
            src = payload["assigned_to_me"] or payload["available_for_me"]
            if src:
                checklist_ids = [c["id"] for c in src]
                any_c = Checklist.objects.filter(id__in=checklist_ids).first()
                if any_c:
                    purpose_id = any_c.purpose_id
                    stage_id = any_c.stage_id
                    payload["group_complete"] = self.compute_room_group_complete(
                        project_id,
                        purpose_id,
                        stage_id,
                        true_level=true_level,
                        loc_id=room_id,
                        allowed_statuses=allowed_statuses,
                        category_q=category_q,
                    )

        user_generated_qs = Checklist.objects.filter(
            user_generated_id__isnull=False, project_id=project_id, room_id__isnull=True
        )
        if category_q:
            user_generated_qs = user_generated_qs.filter(category_q)

        user_generated_serialized = []
        for checklist in user_generated_qs:
            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(
                checklist=checklist, status="pending_for_maker"
            )
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                self._inject_multi_images(item_data["submissions"], request)
                checklist_data["items"].append(item_data)
            user_generated_serialized.append(checklist_data)

        response_data = [
            room_data
            for room_data in grouped.values()
            if room_data["assigned_to_me"] or room_data["available_for_me"]
        ]
        response = paginator.get_paginated_response(response_data)
        note, sh_rows = self._compute_stage_note_and_history(
            request,
            int(request.query_params.get("project_id")),
            headers,
            true_level=true_level,
        )
        if sh_rows:
            response.data["stage_history"] = sh_rows
        if note:
            response.data["note"] = note
        self._attach_crm_meta(response, request, note, sh_rows)

        response.data["user_generated_checklists"] = user_generated_serialized
        return self._rewrite_paginator_links(response)

    def paginate_and_group(self, request, checklists, headers):
        """
        Generic room-wise grouping with full item/submission expansion (initializer).
        """
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = set(
            [c.room_id for c in paginated_checklists if c.room_id is not None]
        )
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://{local}/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {"room_id": None, "room_details": None, "checklists": []}
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data
                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                checklist_data["items"].append(item_data)
            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        response = paginator.get_paginated_response(response_data)

        project_id = request.query_params.get("project_id")
        note, sh_rows = self._compute_stage_note_and_history(
            request, int(project_id) if project_id else None, headers, true_level=None
        )
        if sh_rows:
            response.data["stage_history"] = sh_rows
        if note:
            response.data["note"] = note
        self._attach_crm_meta(response, request, note, sh_rows)

        return self._rewrite_paginator_links(response)


from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from django.core.files.base import ContentFile
from checklists.notifications import notify_user


class MAker_DOne_view(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = (JSONParser, MultiPartParser, FormParser)
    USER_ACCESS_API = f"https://{local}/users/user-access/"

    # ------------------------------------------------------------------
    # ✅ NEW: tower/building helpers (non-invasive)
    # ------------------------------------------------------------------

    def _is_tower_floor_scope(self, checklist) -> bool:
        """
        Tower/Floor scope:
        - building_id (tower) set
        - flat/zone/room NULL
        - level_id may be present (floor) or None (tower-level)
        """
        return (
            getattr(checklist, "building_id", None) is not None
            and getattr(checklist, "flat_id", None) is None
            and getattr(checklist, "zone_id", None) is None
            and getattr(checklist, "room_id", None) is None
        )

    def _tower_floor_kwargs_for_checklist(self, checklist) -> dict:
        """
        ✅ Floor/Tower scope should NOT mix with flat/room/zone checklists.
        """
        if not self._is_tower_floor_scope(checklist):
            return {}

        b = getattr(checklist, "building_id", None)
        l = getattr(checklist, "level_id", None)

        kw = {
            "building_id": b,
            "flat_id__isnull": True,
            "zone_id__isnull": True,
            "room_id__isnull": True,
        }

        # floor-level
        if l is not None:
            kw["level_id"] = l
        else:
            # tower-level (no floor)
            kw["level_id__isnull"] = True

        return kw

    def _tower_floor_kwargs_for_stagehistory(self, checklist) -> dict:
        """
        StageHistory me:
        - building field name = 'building'
        - level_id field name = 'level_id'
        """
        if not self._is_tower_floor_scope(checklist):
            return {}

        kw = {}
        b = getattr(checklist, "building_id", None)
        l = getattr(checklist, "level_id", None)

        if b:
            kw["building"] = b
        if l:
            kw["level_id"] = l  # ✅ floor grouping

        return kw

    # ------------------------------------------------------------------ #
    # Existing helpers (unchanged)
    # ------------------------------------------------------------------ #
    def _collect_multi_files(
        self, request, base_keys=("maker_media_multi",), include_single=None
    ):
        files = []

        variants = []
        for k in base_keys:
            variants.extend([k, f"{k}[]"])
        variants.extend(["files", "files[]"])

        for key in variants:
            try:
                files.extend(request.FILES.getlist(key) or [])
            except Exception:
                pass

        if include_single:
            single = request.FILES.get(include_single)
            if single:
                files.append(single)

        try:
            jf = request.data.get(base_keys[0])
            more = _files_from_json_array(jf, filename_prefix="maker") or []
            files.extend(more)
        except Exception:
            pass

        unique, seen = [], set()
        for f in files:
            sig = (getattr(f, "name", None), getattr(f, "size", None))
            if sig not in seen:
                unique.append(f)
                seen.add(sig)
        return unique

    def _save_submission_images(self, *, submission, files, who, remarks, user_id):
        from checklists.models import ChecklistItemSubmissionImage

        saved = 0
        for f in files:
            img = ChecklistItemSubmissionImage(
                submission=submission,
                who_did=who,
                uploaded_by_id=user_id,
                remarks=(remarks or None),
            )
            img.image.save(getattr(f, "name", "upload"), f, save=True)
            saved += 1
        return saved

    def _get_true_level(self, project_id):
        try:
            resp = requests.get(
                f"https://{local}/projects/transfer-rules/",
                params={"project_id": project_id},
                timeout=5,
            )
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception:
            pass
        return None

    def _group_filters_for_checklist(self, checklist, true_level):
        fk = {"project_id": checklist.project_id, "stage_id": checklist.stage_id}

        # ✅ tower/floor override
        if self._is_tower_floor_scope(checklist):
            fk.update(self._tower_floor_kwargs_for_checklist(checklist))
            return fk

        # old behavior (flat/room/zone/level/checklist)
        if true_level == "flat_level":
            fk["flat_id"] = checklist.flat_id
        elif true_level == "room_level":
            fk["room_id"] = checklist.room_id
        elif true_level == "zone_level":
            fk["zone_id"] = checklist.zone_id
        elif true_level == "level_id":
            fk["level_id"] = checklist.level_id
        elif true_level == "checklist_level":
            fk["id"] = checklist.id

        return fk

    def _category_branch_q_from_checklist(self, checklist):
        q = Q(category=checklist.category)
        for i in range(1, 7):
            v = getattr(checklist, f"category_level{i}", None)
            if v is not None:
                q &= Q(**{f"category_level{i}": v})
            else:
                break
        return q

    def _has_all_cat(self, request, user_id, project_id, headers) -> bool:
        try:
            resp = requests.get(
                self.USER_ACCESS_API,
                params={"user_id": user_id, "project_id": project_id},
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json() or []
                return any(bool(a.get("all_cat") or a.get("ALL_CAT")) for a in data)
        except Exception:
            pass
        return False

    @transaction.atomic
    def post(self, request):
        checklist_item_id = request.data.get("checklist_item_id")
        maker_remark = request.data.get("maker_remark", "")
        maker_media = request.FILES.get("maker_media", None)

        resp_logs = []

        def rlog(msg, **kw):
            # response me attach
            entry = {"msg": msg}
            entry.update(kw)
            if len(resp_logs) < 200:
                resp_logs.append(entry)

            # server log me bhi try
            try:
                import logging

                logging.getLogger("gunicorn.error").info(
                    "🟨 MAKER_DONE | %s | %s", msg, kw
                )
            except Exception:
                print(f"🟨 MAKER_DONE | {msg} | {kw}", flush=True)
                print("🟨 MAKER | Content-Type:", request.META.get("CONTENT_TYPE"))
                print("🟨 MAKER | data keys:", list(request.data.keys()))
                print("🟨 MAKER | FILES keys:", list(request.FILES.keys()))

        try:
            for k in request.FILES:
                vals = request.FILES.getlist(k)
                print(
                    f"🟨 MAKER | FILES[{k}] count={len(vals)} -> {[getattr(v,'name',None) for v in vals]}"
                )
        except Exception as e:
            print("🟨 MAKER | error inspecting FILES:", e)

        if not checklist_item_id:
            return Response({"detail": "checklist_item_id required."}, status=400)

        try:
            item = ChecklistItem.objects.select_related("checklist").get(
                id=checklist_item_id, status="pending_for_maker"
            )
        except ChecklistItem.DoesNotExist:
            return Response(
                {"detail": "ChecklistItem not found or not pending for maker."},
                status=404,
            )

        checklist = item.checklist
        project_id = checklist.project_id

        latest_submission = (
            ChecklistItemSubmission.objects.filter(
                checklist_item=item, status="created"
            )
            .order_by("-attempts", "-created_at")
            .first()
        )
        if not latest_submission:
            return Response(
                {"detail": "No matching submission found for rework."},
                status=404,
            )

        if not latest_submission.maker_id:
            latest_submission.maker_id = request.user.id

        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header

        flags = get_project_flags(project_id, headers=headers)
        skip_super = flags.get("skip_supervisory", False)
        repo_on = flags.get("checklist_repoetory", False)
        maker_to_checker = flags.get("maker_to_checker", False)

        # ✅ existing flag logic: when maker_to_checker, send to checker (not complete)
        if skip_super and maker_to_checker:
            latest_submission.status = "pending_checker"
            item.status = "pending_for_inspector"  # checker expects this status
        elif skip_super:
            latest_submission.status = "pending_checker"
            item.status = "tetmpory_inspctor"
        else:
            latest_submission.status = "pending_supervisor"
            item.status = "pending_for_supervisor"

        latest_submission.maker_remarks = maker_remark
        latest_submission.maker_at = timezone.now()
        if maker_media:
            latest_submission.maker_media = maker_media

        latest_submission.save(
            update_fields=[
                "status",
                "maker_id",
                "maker_remarks",
                "maker_media",
                "maker_at",
            ]
        )
        item.save(update_fields=["status"])

        _maker_files = self._collect_multi_files(
            request, base_keys=("maker_media_multi",), include_single=None
        )

        print(
            "🟨 MAKER | multi upload summary:",
            "total=",
            len(_maker_files),
            "names=",
            [getattr(f, "name", None) for f in _maker_files],
            "sizes=",
            [getattr(f, "size", None) for f in _maker_files],
        )

        if _maker_files:
            saved = self._save_submission_images(
                submission=latest_submission,
                files=_maker_files,
                who="maker",
                remarks=maker_remark,
                user_id=getattr(request.user, "id", None),
            )
            print("🟨 MAKER | saved multi images (one-by-one):", saved)
        else:
            print("🟨 MAKER | no multi files found to save")

        # 🔔 NOTIFICATIONS (unchanged)
        try:
            notify_user(
                user_id=getattr(request.user, "id", None),
                title="Checklist item submitted",
                body=f"{getattr(checklist, 'name', 'Checklist')} - '{item.title}' marked as done by maker.",
                data={
                    "type": "CHECKLIST_MAKER_DONE",
                    "project_id": checklist.project_id,
                    "checklist_id": checklist.id,
                    "checklist_item_id": item.id,
                    "submission_id": latest_submission.id,
                    "next_status": latest_submission.status,
                },
            )
        except Exception:
            pass

        try:
            if (
                latest_submission.status == "pending_checker"
                and latest_submission.checker_id
            ):
                notify_user(
                    user_id=latest_submission.checker_id,
                    title="Checklist item awaiting check",
                    body=f"Item '{item.title}' is ready for checking.",
                    data={
                        "type": "CHECKLIST_PENDING_CHECKER",
                        "project_id": checklist.project_id,
                        "checklist_id": checklist.id,
                        "checklist_item_id": item.id,
                        "submission_id": latest_submission.id,
                    },
                )
            elif (
                latest_submission.status == "pending_supervisor"
                and latest_submission.supervisor_id
            ):
                notify_user(
                    user_id=latest_submission.supervisor_id,
                    title="Checklist item awaiting supervisor review",
                    body=f"Item '{item.title}' is ready for supervisor review.",
                    data={
                        "type": "CHECKLIST_PENDING_SUPERVISOR",
                        "project_id": checklist.project_id,
                        "checklist_id": checklist.id,
                        "checklist_item_id": item.id,
                        "submission_id": latest_submission.id,
                    },
                )
        except Exception:
            pass

        if item.status == "completed":
            if not checklist.items.exclude(status="completed").exists():
                checklist.status = "completed"
                checklist.save(update_fields=["status"])

        # ✅ FIX: because _group_filters_for_checklist now includes building_id for tower,
        if skip_super and not maker_to_checker:
            true_level = self._get_true_level(project_id)
            group_fk = self._group_filters_for_checklist(checklist, true_level)

            rlog(
                "SKIP_SUPER_BLOCK_ENTER",
                project_id=project_id,
                checklist_id=checklist.id,
                item_id=item.id,
                item_status_before=item.status,
                submission_status=latest_submission.status,
                true_level=true_level,
                group_fk=group_fk,
            )

            has_all_cat = self._has_all_cat(
                request, request.user.id, project_id, headers
            )
            rlog("HAS_ALL_CAT", has_all_cat=has_all_cat)

            if has_all_cat:
                group_checklists = Checklist.objects.filter(**group_fk)
                branch_used = False
            else:
                branch_q = self._category_branch_q_from_checklist(checklist)
                group_checklists = Checklist.objects.filter(**group_fk).filter(branch_q)
                branch_used = True

            gc_ids = list(group_checklists.values_list("id", flat=True)[:50])
            rlog(
                "GROUP_CHECKLISTS",
                branch_used=branch_used,
                count=group_checklists.count(),
                ids=gc_ids,
                current_checklist_in_group=checklist.id in gc_ids,
            )

            # status distribution in that group
            try:
                from django.db import models

                dist = list(
                    ChecklistItem.objects.filter(checklist__in=group_checklists)
                    .values("status")
                    .annotate(c=models.Count("id"))
                    .order_by("status")
                )
            except Exception as e:
                dist = [{"error": str(e)}]

            rlog("GROUP_ITEM_STATUS_DISTRIBUTION", dist=dist)

            # your existing readiness check (UNCHANGED)
            group_not_ready_for_inspector = (
                ChecklistItem.objects.filter(checklist__in=group_checklists)
                .exclude(status__in=["completed", "tetmpory_inspctor"])
                .exists()
            )

            # sample blockers (WHY ready=false)
            blockers = list(
                ChecklistItem.objects.filter(checklist__in=group_checklists)
                .exclude(status__in=["completed", "tetmpory_inspctor"])
                .values("id", "status", "checklist_id")[:20]
            )

            rlog(
                "INSPECTOR_READY_CHECK",
                group_not_ready_for_inspector=group_not_ready_for_inspector,
                blockers_sample=blockers,
            )

            if not group_not_ready_for_inspector:
                updated = ChecklistItem.objects.filter(
                    checklist__in=group_checklists, status="tetmpory_inspctor"
                ).update(status="pending_for_inspector")

                rlog(
                    "INSPECTOR_UPDATE",
                    updated_count=updated,
                    note="tetmpory_inspctor -> pending_for_inspector",
                )
            else:
                rlog(
                    "INSPECTOR_UPDATE_SKIPPED",
                    reason="group_not_ready_for_inspector=True",
                )

            # maker release block (unchanged) — optional log
            group_not_ready_for_maker = (
                ChecklistItem.objects.filter(checklist__in=group_checklists)
                .exclude(
                    status__in=["completed", "tetmpory_Maker", "tetmpory_inspctor"]
                )
                .exists()
            )

            blockers2 = list(
                ChecklistItem.objects.filter(checklist__in=group_checklists)
                .exclude(
                    status__in=["completed", "tetmpory_Maker", "tetmpory_inspctor"]
                )
                .values("id", "status", "checklist_id")[:20]
            )

            rlog(
                "MAKER_READY_CHECK",
                group_not_ready_for_maker=group_not_ready_for_maker,
                blockers_sample=blockers2,
            )

            if not group_not_ready_for_maker:
                updated2 = ChecklistItem.objects.filter(
                    checklist__in=group_checklists, status="tetmpory_Maker"
                ).update(status="pending_for_maker")
                rlog("MAKER_UPDATE", updated_count=updated2)
            else:
                rlog("MAKER_UPDATE_SKIPPED", reason="group_not_ready_for_maker=True")

        # 4) Maker_to_checker advancement (unchanged intent)
        stage_advanced = False
        advancement_info = None
        note = None

        if skip_super and maker_to_checker:
            try:
                true_level = self._get_true_level(project_id)
                group_fk_full = self._group_filters_for_checklist(checklist, true_level)

                group_checklists = Checklist.objects.filter(**group_fk_full)

                maker_open_exists = ChecklistItem.objects.filter(
                    checklist__in=group_checklists, status="pending_for_maker"
                ).exists()

                if not maker_open_exists:
                    sh_filter = {"project": project_id, "is_current": True}

                    if self._is_tower_floor_scope(checklist):
                        sh_filter.update(
                            self._tower_floor_kwargs_for_stagehistory(checklist)
                        )
                    else:
                        if true_level == "flat_level":
                            sh_filter["flat"] = checklist.flat_id
                        elif true_level == "room_level":
                            sh_filter["room"] = checklist.room_id
                        elif true_level == "zone_level":
                            sh_filter["zone"] = checklist.zone_id
                        elif true_level in ("level_id", "level_level"):
                            sh_filter["level_id"] = checklist.level_id
                        elif true_level == "checklist_level":
                            sh_filter["checklist"] = checklist.id

                    current_sh = StageHistory.objects.filter(**sh_filter).first()
                    if not current_sh:
                        advancement_info = "No current StageHistory found"
                    else:
                        next_stage_api = f"https://konstruct.world/projects/stages/{current_sh.stage}/next/"
                        try:
                            resp = requests.get(
                                next_stage_api, headers=headers, timeout=5
                            )
                            data = resp.json()
                        except Exception as e:
                            data = {}
                            advancement_info = f"Exception during next stage fetch: {e}"

                        completed_by_name = getattr(
                            request.user, "get_full_name", lambda: ""
                        )() or getattr(request.user, "username", str(request.user.id))

                        if data.get("workflow_completed") is True:
                            current_sh.is_current = False
                            current_sh.completed_at = timezone.now()
                            current_sh.completed_by = request.user.id
                            current_sh.completed_by_name = completed_by_name
                            current_sh.status = "completed"
                            current_sh.save()
                            stage_advanced = True
                            advancement_info = "Workflow fully completed"
                            note = "Completed CRM PENDING"

                        elif "next_stage_id" in data and "phase_id" in data:
                            next_stage_id = data["next_stage_id"]
                            next_phase_id = data["phase_id"]

                            if next_phase_id == current_sh.phase_id:
                                current_sh.status = "move_to_next_stage"
                            else:
                                current_sh.status = "move_to_next_phase"

                            current_sh.is_current = False
                            current_sh.completed_at = timezone.now()
                            current_sh.completed_by = request.user.id
                            current_sh.completed_by_name = completed_by_name
                            current_sh.save()

                            # ✅ NEW: StageHistory create includes building for tower
                            create_kwargs = {
                                "project": current_sh.project,
                                "phase_id": next_phase_id,
                                "stage": next_stage_id,
                                "started_at": timezone.now(),
                                "is_current": True,
                                "flat": getattr(checklist, "flat_id", None),
                                "room": getattr(checklist, "room_id", None),
                                "zone": getattr(checklist, "zone_id", None),
                                "level_id": getattr(checklist, "level_id", None),
                                "checklist": (
                                    checklist
                                    if true_level == "checklist_level"
                                    else None
                                ),
                                "status": "started",
                            }
                            create_kwargs.update(
                                self._tower_floor_kwargs_for_stagehistory(checklist)
                            )

                            StageHistory.objects.create(**create_kwargs)

                            stage_advanced = True
                            advancement_info = {
                                "new_phase_id": next_phase_id,
                                "new_stage_id": next_stage_id,
                                "msg": "Advanced to next stage (maker path)",
                            }

                            if repo_on:
                                try:
                                    source_group_qs = group_checklists
                                    if source_group_qs.exists():
                                        VerifyChecklistItemForCheckerNSupervisorAPIView._clone_group_to_next_stage(
                                            source_group_qs=source_group_qs,
                                            next_phase_id=next_phase_id,
                                            next_stage_id=next_stage_id,
                                        )
                                        if advancement_info is None:
                                            advancement_info = {}
                                        if isinstance(advancement_info, dict):
                                            advancement_info["repo_clone"] = (
                                                f"Cloned {source_group_qs.count()} checklists "
                                                f"(with submissions & images) into phase={next_phase_id}, stage={next_stage_id}"
                                            )
                                except Exception as e:
                                    if advancement_info is None:
                                        advancement_info = {}
                                    if isinstance(advancement_info, dict):
                                        advancement_info["repo_clone_error"] = str(e)
                                    else:
                                        advancement_info = f"{advancement_info} | repo_clone_error: {e}"

                        elif (
                            data.get("workflow_completed") is False and "detail" in data
                        ):
                            current_sh.is_current = False
                            current_sh.completed_at = timezone.now()
                            current_sh.completed_by = request.user.id
                            current_sh.completed_by_name = completed_by_name
                            current_sh.status = "completed"
                            current_sh.save()
                            stage_advanced = True
                            advancement_info = data["detail"]
                            note = "Completed CRM PENDING"
                        else:
                            advancement_info = data.get(
                                "detail", "Invalid next stage/phase data"
                            )
                else:
                    advancement_info = "Maker group not complete yet (true-level scope)"
            except Exception as e:
                advancement_info = f"Maker-to-checker advance failed: {e}"

            if stage_advanced:
                try:
                    notify_user(
                        user_id=getattr(request.user, "id", None),
                        title="Stage advanced",
                        body=f"Checklist workflow advanced for project ID {project_id}.",
                        data={
                            "type": "STAGE_HISTORY_ADVANCED_MAKER",
                            "project_id": project_id,
                            "checklist_id": checklist.id,
                            "advancement_info": str(advancement_info),
                        },
                    )
                except Exception:
                    pass

        # 5) Response (unchanged)
        item_data = ChecklistItemSerializer(item).data
        submission_data = {
            "id": latest_submission.id,
            "status": latest_submission.status,
            "maker_remarks": latest_submission.maker_remarks,
            "maker_media": (
                latest_submission.maker_media.url
                if latest_submission.maker_media
                else None
            ),
            "maker_at": latest_submission.maker_at,
            "checker_id": latest_submission.checker_id,
            "maker_id": latest_submission.maker_id,
            "supervisor_id": latest_submission.supervisor_id,
        }

        from checklists.models import ChecklistItemSubmissionImage

        multi_imgs = ChecklistItemSubmissionImage.objects.filter(
            submission=latest_submission, who_did="maker"
        ).only("image")

        multi_urls = []
        for im in multi_imgs:
            try:
                url = im.image.url
                if url and not url.startswith("http"):
                    url = request.build_absolute_uri(url)
                multi_urls.append(url)
            except Exception:
                pass

        submission_data["maker_media_multi"] = multi_urls

        return Response(
            {
                "item": item_data,
                "submission": submission_data,
                "detail": "Checklist item marked as done by maker.",
                "stage_advanced": stage_advanced,
                "advancement_info": advancement_info,
                "note": note,
                "logs": resp_logs,
            },
            status=200,
        )

    def get(self, request):
        user_id = request.user.id
        queryset = ChecklistItemSubmission.objects.filter(
            maker_id=user_id,
            status__in=["created", "pending_supervisor", "pending_checker"],
        ).order_by("-created_at")
        serializer = ChecklistItemSubmissionSerializer(
            queryset, many=True, context={"request": request}
        )
        return Response(serializer.data)


class VerifyChecklistItemForCheckerNSupervisorAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    # ------------------------------------------------------------------
    # ✅ NEW: tower/floor helpers (non-invasive)
    # ------------------------------------------------------------------
    def _is_tower_floor_scope(self, checklist) -> bool:
        return (
            getattr(checklist, "building_id", None) is not None
            and getattr(checklist, "flat_id", None) is None
            and getattr(checklist, "zone_id", None) is None
            and getattr(checklist, "room_id", None) is None
        )

    def _tower_floor_kwargs_for_checklist(self, checklist) -> dict:
        """
        ✅ Floor/Tower scope should NOT mix with flat/room/zone checklists.
        So enforce flat/room/zone NULL in group filter.
        """
        if not self._is_tower_floor_scope(checklist):
            return {}

        b = getattr(checklist, "building_id", None)
        l = getattr(checklist, "level_id", None)

        kw = {
            "building_id": b,
            "flat_id__isnull": True,
            "zone_id__isnull": True,
            "room_id__isnull": True,
        }

        # level exact if present, else enforce level NULL (tower-level)
        if l is not None:
            kw["level_id"] = l
        else:
            kw["level_id__isnull"] = True

        return kw

    def _tower_floor_kwargs_for_stagehistory(self, checklist) -> dict:
        """
        ✅ StageHistory me bhi same separation: floor-level != flat-level.
        """
        if not self._is_tower_floor_scope(checklist):
            return {}

        b = getattr(checklist, "building_id", None)
        l = getattr(checklist, "level_id", None)

        kw = {
            "building": b,
            "flat__isnull": True,
            "zone__isnull": True,
            "room__isnull": True,
        }

        if l is not None:
            kw["level_id"] = l
        else:
            kw["level_id__isnull"] = True

        return kw

    def _collect_multi_files(
        self, request, base_keys=("checker_media_multi",), include_single=None
    ):
        files = []
        variants = []
        for k in base_keys:
            variants.extend([k, f"{k}[]"])
        variants.extend(["files", "files[]"])

        for key in variants:
            try:
                files.extend(request.FILES.getlist(key) or [])
            except Exception:
                pass

        if include_single:
            single = request.FILES.get(include_single)
            if single:
                files.append(single)

        try:
            jf = request.data.get(base_keys[0])
            more = _files_from_json_array(jf, filename_prefix="checker") or []
            files.extend(more)
        except Exception:
            pass

        unique, seen = [], set()
        for f in files:
            sig = (getattr(f, "name", None), getattr(f, "size", None))
            if sig not in seen:
                unique.append(f)
                seen.add(sig)
        return unique

    def _save_submission_images(self, *, submission, files, who, remarks, user_id):
        from checklists.models import ChecklistItemSubmissionImage

        saved = 0
        for f in files:
            img = ChecklistItemSubmissionImage(
                submission=submission,
                who_did=who,
                uploaded_by_id=user_id,
                remarks=(remarks or None),
            )
            img.image.save(getattr(f, "name", "upload"), f, save=True)
            saved += 1
        return saved

    @staticmethod
    def _group_filter_kwargs(checklist, true_level):
        fk = {"project_id": checklist.project_id, "stage_id": checklist.stage_id}

        # ✅ tower/floor override (building + optional level)
        if (
            getattr(checklist, "building_id", None) is not None
            and getattr(checklist, "flat_id", None) is None
            and getattr(checklist, "zone_id", None) is None
            and getattr(checklist, "room_id", None) is None
        ):
            fk["building_id"] = checklist.building_id
            if getattr(checklist, "level_id", None):
                fk["level_id"] = checklist.level_id
            return fk

        # existing true_level behavior (unchanged)
        if true_level == "flat_level":
            fk["flat_id"] = checklist.flat_id
        elif true_level == "room_level":
            fk["room_id"] = checklist.room_id
        elif true_level == "zone_level":
            fk["zone_id"] = checklist.zone_id
        elif true_level == "level_id":
            fk["level_id"] = checklist.level_id
        elif true_level == "checklist_level":
            fk["id"] = checklist.id
        return fk

    @staticmethod
    @transaction.atomic
    def _clone_group_to_next_stage(*, source_group_qs, next_phase_id, next_stage_id):
        """
        Clone all checklists/items/options/submissions/images from source_group_qs into (next_phase_id, next_stage_id).

        - New checklist.status = "work_in_progress"
        - New item.status = "pending_for_inspector"
        - Clone ALL existing submissions (preserving key fields) for each item
        - Clone ALL ChecklistItemSubmissionImage rows of those submissions
        - Then create ONE fresh submission per new item with status="pending_checker" (attempts = old max + 1)
        """
        # Local imports to avoid circulars
        from django.db import models
        from checklists.models import (
            Checklist,
            ChecklistItem,
            ChecklistItemOption,
            ChecklistItemSubmission,
            ChecklistItemSubmissionImage,
        )

        print(
            f"[CLONE] Starting clone for next_phase={next_phase_id}, next_stage={next_stage_id}"
        )
        print(f"[CLONE] Source group has {source_group_qs.count()} checklists to clone")

        # 1) Clone Checklists ---------------------------------------------------
        old_to_new_checklist = {}
        new_checklists = []
        for c in source_group_qs:
            nc = Checklist(
                project_id=c.project_id,
                purpose_id=c.purpose_id,
                phase_id=next_phase_id,
                stage_id=next_stage_id,
                building_id=c.building_id,
                zone_id=c.zone_id,
                flat_id=c.flat_id,
                room_id=c.room_id,
                subzone_id=getattr(c, "subzone_id", None),
                level_id=getattr(c, "level_id", None),
                category=c.category,
                category_level1=c.category_level1,
                category_level2=c.category_level2,
                category_level3=c.category_level3,
                category_level4=c.category_level4,
                category_level5=c.category_level5,
                category_level6=c.category_level6,
                name=c.name,
                description=c.description,
                remarks=c.remarks,
                created_by_id=c.created_by_id,
                user_generated_id=c.user_generated_id,
                status="work_in_progress",
            )
            old_to_new_checklist[c.id] = nc
            new_checklists.append(nc)

        Checklist.objects.bulk_create(new_checklists)
        print(f"[CLONE] Created {len(new_checklists)} new checklists")

        # 2) Clone Items --------------------------------------------------------
        old_to_new_item = {}
        new_items = []
        for oc in source_group_qs:
            items = ChecklistItem.objects.filter(checklist_id=oc.id).order_by("id")
            print(f"[CLONE] Found {items.count()} items for checklist {oc.id}")
            parent_new_checklist = old_to_new_checklist[oc.id]
            for it in items:
                nit = ChecklistItem(
                    checklist=parent_new_checklist,
                    title=it.title,
                    description=it.description,
                    status="pending_for_inspector",
                    ignore_now=getattr(it, "ignore_now", False),
                    photo_required=getattr(it, "photo_required", False),
                )
                old_to_new_item[it.id] = nit
                new_items.append(nit)

        if new_items:
            ChecklistItem.objects.bulk_create(new_items)
        print(f"[CLONE] Created {len(new_items)} new items")

        # 3) Clone Options ------------------------------------------------------
        new_opts = []
        for old_item_id, new_item in old_to_new_item.items():
            opts = ChecklistItemOption.objects.filter(checklist_item_id=old_item_id)
            if opts.exists():
                print(f"[CLONE] Found {opts.count()} options for item {old_item_id}")
            for op in opts:
                new_opts.append(
                    ChecklistItemOption(
                        checklist_item=new_item,
                        name=op.name,
                        choice=op.choice,
                    )
                )
        if new_opts:
            ChecklistItemOption.objects.bulk_create(new_opts)
        print(f"[CLONE] Created {len(new_opts)} new options")

        # 4) Clone ALL existing submissions (history) --------------------------
        #    We must build a reliable mapping: old_submission_id -> new_submission
        old_to_new_submission = {}
        total_cloned_subs = 0

        for old_item_id, new_item in old_to_new_item.items():
            subs = ChecklistItemSubmission.objects.filter(
                checklist_item_id=old_item_id
            ).order_by("created_at", "id")

            if subs.exists():
                print(
                    f"[CLONE] Found {subs.count()} submissions for item {old_item_id}"
                )

            for s in subs:
                new_s = ChecklistItemSubmission(
                    checklist_item=new_item,
                    status=s.status,
                    attempts=s.attempts,
                    maker_id=s.maker_id,
                    maker_remarks=s.maker_remarks,
                    maker_media=s.maker_media,  # keep same file reference
                    maker_at=s.maker_at,
                    supervisor_id=s.supervisor_id,
                    supervisor_remarks=s.supervisor_remarks,
                    reviewer_photo=s.reviewer_photo,  # keep same file reference
                    supervised_at=s.supervised_at,
                    inspector_photo=s.inspector_photo,  # keep same file reference
                    checker_id=s.checker_id,
                    checked_at=s.checked_at,
                    checker_remarks=s.checker_remarks,
                    remarks=s.remarks,
                )
                # Create individually to obtain a PK now
                new_s.save()
                old_to_new_submission[s.id] = new_s
                total_cloned_subs += 1

        print(f"[CLONE] Cloned {total_cloned_subs} submissions from history")

        # 4.1) Clone submission IMAGES tied to those historical submissions ----
        if old_to_new_submission:
            old_sub_ids = list(old_to_new_submission.keys())
            imgs = ChecklistItemSubmissionImage.objects.filter(
                submission_id__in=old_sub_ids
            )

            new_imgs = []
            count_imgs = imgs.count()
            if count_imgs:
                print(f"[CLONE] Found {count_imgs} submission images to clone")

            for img in imgs.iterator():
                # NOTE: we keep the same underlying file reference (no storage duplication)
                new_imgs.append(
                    ChecklistItemSubmissionImage(
                        submission=old_to_new_submission[img.submission_id],
                        image=img.image,  # same file path
                        who_did=getattr(img, "who_did", None),
                        uploaded_by_id=getattr(img, "uploaded_by_id", None),
                        remarks=getattr(img, "remarks", None),
                        captured_at=getattr(img, "captured_at", None),
                    )
                )
            if new_imgs:
                ChecklistItemSubmissionImage.objects.bulk_create(new_imgs)
                print(f"[CLONE] Cloned {len(new_imgs)} submission images")

        # 5) Add one fresh 'pending_checker' submission per new item -----------
        fresh_subs = []
        for _, new_item in old_to_new_item.items():
            max_attempt = (
                ChecklistItemSubmission.objects.filter(
                    checklist_item=new_item
                ).aggregate(m=models.Max("attempts"))["m"]
                or 0
            )

            fresh_subs.append(
                ChecklistItemSubmission(
                    checklist_item=new_item,
                    status="pending_checker",
                    attempts=max_attempt + 1,
                    maker_id=None,
                    maker_remarks=None,
                    maker_media=None,
                    maker_at=None,
                    supervisor_id=None,
                    supervisor_remarks=None,
                    reviewer_photo=None,
                    supervised_at=None,
                    inspector_photo=None,
                    checker_id=None,
                    checked_at=None,
                    checker_remarks=None,
                    remarks=None,
                )
            )
        if fresh_subs:
            ChecklistItemSubmission.objects.bulk_create(fresh_subs)
        print(f"[CLONE] Created {len(fresh_subs)} fresh 'pending_checker' submissions")

        print("[CLONE] ✅ Clone completed successfully")

    USER_ACCESS_API = f"https://{local}/users/user-access/"

    def _has_all_cat(self, request, project_id, headers) -> bool:
        try:
            resp = requests.get(
                self.USER_ACCESS_API,
                params={"user_id": request.user.id, "project_id": project_id},
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json() or []
                return any(
                    bool(a.get("all_cat") or a.get("All_checklist") or a.get("ALL_CAT"))
                    for a in data
                )
        except Exception:
            pass
        return False

    def _category_branch_q_from_checklist(self, checklist):
        q = Q(category=checklist.category)
        for i in range(1, 7):
            v = getattr(checklist, f"category_level{i}", None)
            if v is not None:
                q &= Q(**{f"category_level{i}": v})
            else:
                break
        return q

    def get_active_purpose(self, project_id):
        url = (
            f"https://konstruct.world/projects/projects/{project_id}/activate-purpose/"
        )
        try:
            resp = requests.get(url)
            print(
                f"[DEBUG] get_active_purpose: status {resp.status_code} for project {project_id}"
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("is_current"):
                    print(
                        f"[DEBUG] get_active_purpose: found active purpose id {data['id']}"
                    )
                    return data["id"]
            print("[DEBUG] get_active_purpose: no active purpose found or not current")
        except Exception as e:
            print(f"[ERROR] Purpose fetch error: {e}")
        return None

    def get_phases(self, project_id, purpose_id):
        url = f"https://konstruct.world/projects/phases/by-project/{project_id}/"
        try:
            resp = requests.get(url)
            print(
                f"[DEBUG] get_phases: status {resp.status_code} for project {project_id}, purpose {purpose_id}"
            )
            if resp.status_code == 200:
                data = resp.json()
                phases = [
                    p
                    for p in data
                    if p["purpose"]["id"] == purpose_id and p["is_active"]
                ]
                phases.sort(key=lambda x: x["sequence"])
                print(f"[DEBUG] get_phases: found phases {[p['id'] for p in phases]}")
                return phases
            print(f"[DEBUG] get_phases: failed to get phases or empty list")
        except Exception as e:
            print(f"[ERROR] Phase fetch error: {e}")
        return []

    def get_stages(self, project_id, phase_id):
        url = f"https://konstruct.world/projects/get-stage-details-by-project-id/{project_id}/"
        try:
            resp = requests.get(url)
            print(
                f"[DEBUG] get_stages: status {resp.status_code} for project {project_id}, phase {phase_id}"
            )
            if resp.status_code == 200:
                data = resp.json()
                stages = [s for s in data if s["phase"] == phase_id and s["is_active"]]
                stages.sort(key=lambda x: x["sequence"])
                print(f"[DEBUG] get_stages: found stages {[s['id'] for s in stages]}")
                return stages
            print(f"[DEBUG] get_stages: failed to get stages or empty list")
        except Exception as e:
            print(f"[ERROR] Stage fetch error: {e}")
        return []

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = f"https://{local}/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            print(
                f"[DEBUG] get_true_level: status {resp.status_code} for project {project_id}"
            )
            if resp.status_code == 200 and resp.json():
                true_level = resp.json()[0].get("true_level")
                print(f"[DEBUG] get_true_level: true_level = {true_level}")
                return true_level
            print(f"[DEBUG] get_true_level: no transfer rule found or empty response")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def advance_stage_if_completed(self, checklist, user_id, true_level):
        print(
            f"[DEBUG] advance_stage_if_completed called for checklist id={checklist.id} user_id={user_id} true_level={true_level}"
        )

        project_id = checklist.project_id

        filter_kwargs = {
            "project": project_id,
            "is_current": True,
        }
        if true_level == "flat_level":
            filter_kwargs["flat"] = checklist.flat_id
        elif true_level == "room_level":
            filter_kwargs["room"] = checklist.room_id
        elif true_level == "zone_level":
            filter_kwargs["zone"] = checklist.zone_id
        elif true_level in ("level_id", "level_level"):
            filter_kwargs["level_id"] = checklist.level_id

        elif true_level == "checklist_level":
            filter_kwargs["checklist"] = checklist.id

        print(f"[DEBUG] advance_stage_if_completed: filter_kwargs = {filter_kwargs}")
        current_stagehistory = StageHistory.objects.filter(**filter_kwargs).first()
        if not current_stagehistory:
            print("[DEBUG] advance_stage_if_completed: No current StageHistory found")
            return False, "No current StageHistory found"

        checklists_in_group = Checklist.objects.filter(
            project_id=project_id,
            stage_id=current_stagehistory.stage,
        )
        if true_level == "flat_level":
            checklists_in_group = checklists_in_group.filter(flat_id=checklist.flat_id)
        elif true_level == "room_level":
            checklists_in_group = checklists_in_group.filter(room_id=checklist.room_id)
        elif true_level == "zone_level":
            checklists_in_group = checklists_in_group.filter(zone_id=checklist.zone_id)
        elif true_level in ("level_id", "level_level"):
            checklists_in_group = checklists_in_group.filter(
                level_id=checklist.level_id
            )
        elif true_level == "checklist_level":
            checklists_in_group = checklists_in_group.filter(id=checklist.id)

        all_completed = not checklists_in_group.exclude(status="completed").exists()
        print(
            f"[DEBUG] advance_stage_if_completed: all_checklists_completed = {all_completed}"
        )
        if not all_completed:
            return False, "Not all checklists are completed"

        current_stagehistory.is_current = False
        current_stagehistory.completed_at = timezone.now()
        current_stagehistory.completed_by = user_id
        # optional: if you want here too
        # current_stagehistory.completed_by_name = <provide a name if available in this context>
        current_stagehistory.status = "completed"
        current_stagehistory.save()
        print(
            f"[DEBUG] advance_stage_if_completed: Marked current StageHistory id={current_stagehistory.id} completed"
        )

        purpose_id = self.get_active_purpose(project_id)
        phases = self.get_phases(project_id, purpose_id)
        if not phases:
            print(
                "[DEBUG] advance_stage_if_completed: No phases found, assuming workflow complete"
            )
            return True, "Phases not found, assuming workflow complete"

        current_phase_id = (
            getattr(current_stagehistory, "phase_id", None) or checklist.phase_id
        )
        phase_ids = [p["id"] for p in phases]
        try:
            current_phase_idx = phase_ids.index(current_phase_id)
        except ValueError:
            current_phase_idx = 0

        current_phase = phases[current_phase_idx]
        print(
            f"[DEBUG] advance_stage_if_completed: current_phase id={current_phase['id']}"
        )

        stages = self.get_stages(project_id, current_phase["id"])
        if not stages:
            print(
                "[DEBUG] advance_stage_if_completed: No stages found in current phase, assuming workflow complete"
            )
            return True, "Stages not found, assuming workflow complete"

        stage_ids = [s["id"] for s in stages]
        try:
            current_stage_idx = stage_ids.index(current_stagehistory.stage)
        except ValueError:
            current_stage_idx = 0

        print(
            f"[DEBUG] advance_stage_if_completed: current_stage_idx={current_stage_idx}"
        )

        current_seq = None
        for s in stages:
            if s["id"] == current_stagehistory.stage:
                current_seq = s["sequence"]
                break

        print(f"[DEBUG] Current stage sequence: {current_seq}")

        next_stage = None
        for s in stages:
            if s["sequence"] > current_seq:
                next_stage = s
                break

        if next_stage:
            next_phase = current_phase
            print(
                f"[DEBUG] Advancing to next stage {next_stage['id']} in current phase {next_phase['id']}"
            )
        else:
            current_phase_seq = current_phase["sequence"]
            next_phase = None
            phases_sorted = sorted(phases, key=lambda x: x["sequence"])
            for p in phases_sorted:
                if p["sequence"] > current_phase_seq:
                    next_phase = p
                    break

            if not next_phase:
                print("[DEBUG] No further phases. Workflow complete.")
                return True, "Workflow fully completed"

            next_stages = self.get_stages(project_id, next_phase["id"])
            if not next_stages:
                print("[DEBUG] No stages in next phase. Workflow complete.")
                return True, "No stages in next phase, workflow complete"

            next_stage = sorted(next_stages, key=lambda x: x["sequence"])[0]
            print(
                f"[DEBUG] Advancing to first stage {next_stage['id']} in next phase {next_phase['id']}"
            )

        new_stagehistory = StageHistory.objects.create(
            project=project_id,
            phase_id=next_phase["id"],
            stage=next_stage["id"],
            started_at=timezone.now(),
            level_id=getattr(checklist, "level_id", None),
            is_current=True,
            flat=getattr(checklist, "flat_id", None),
            room=getattr(checklist, "room_id", None),
            zone=getattr(checklist, "zone_id", None),
            checklist=checklist if true_level == "checklist_level" else None,
            status="started",
        )
        print(
            f"[DEBUG] advance_stage_if_completed: Created new StageHistory id={new_stagehistory.id}"
        )

        return True, {
            "new_phase_id": next_phase["id"],
            "new_stage_id": next_stage["id"],
            "msg": "Advanced to next stage",
        }

    def patch(self, request):
        checklist_item_id = request.data.get("checklist_item_id")
        role = request.data.get("role")
        option_id = request.data.get("option_id")

        print(
            f"[DEBUG] patch called with checklist_item_id={checklist_item_id}, role={role}, option_id={option_id}"
        )

        if not checklist_item_id or not role or not option_id:
            print("[DEBUG] patch: missing required parameters")
            return Response(
                {"detail": "checklist_item_id, role, and option_id are required."},
                status=400,
            )

        try:
            item = ChecklistItem.objects.get(id=checklist_item_id)
            print(f"[DEBUG] patch: fetched ChecklistItem id={item.id}")
        except ChecklistItem.DoesNotExist:
            print(f"[DEBUG] patch: ChecklistItem {checklist_item_id} not found")
            return Response({"detail": "ChecklistItem not found."}, status=404)

        try:
            option = ChecklistItemOption.objects.get(id=option_id)
            print(
                f"[DEBUG] patch: fetched ChecklistItemOption id={option.id}, choice={option.choice}"
            )
        except ChecklistItemOption.DoesNotExist:
            print(f"[DEBUG] patch: ChecklistItemOption {option_id} not found")
            return Response({"detail": "ChecklistItemOption not found."}, status=404)

        checklist = item.checklist
        print(f"[DEBUG] patch: checklist id={checklist.id}")

        if role.lower() == "checker":
            check_remark = request.data.get("check_remark", "")
            check_photo = request.FILES.get("inspector_photo", None)

            submission = (
                item.submissions.filter(
                    checker_id=request.user.id, status="pending_checker"
                )
                .order_by("-attempts", "-created_at")
                .first()
            )

            if not submission:
                max_attempts = (
                    item.submissions.aggregate(max_attempts=models.Max("attempts"))[
                        "max_attempts"
                    ]
                    or 0
                )
                submission = ChecklistItemSubmission.objects.create(
                    checklist_item=item,
                    checker_id=request.user.id,
                    status="pending_checker",
                    attempts=max_attempts + 1,
                )
                print(f"[DEBUG] patch: created new submission id={submission.id}")

            submission.checker_remarks = check_remark
            submission.checked_at = timezone.now()
            if check_photo:
                submission.inspector_photo = check_photo

            if option.choice == "P":
                submission.status = "completed"
                item.status = "completed"
                submission.save(
                    update_fields=[
                        "checker_remarks",
                        "checked_at",
                        "inspector_photo",
                        "status",
                    ]
                )
                item.save(update_fields=["status"])
                print(f"[DEBUG] patch: marked item {item.id} completed")
                _chk_files = self._collect_multi_files(
                    request, base_keys=("checker_media_multi",), include_single=None
                )
                print(
                    "🟨 CHECKER | multi upload summary:",
                    len(_chk_files),
                    [getattr(f, "name", None) for f in _chk_files],
                )
                if _chk_files:
                    saved = self._save_submission_images(
                        submission=submission,
                        files=_chk_files,
                        who="checker",
                        remarks=check_remark,
                        user_id=getattr(request.user, "id", None),
                    )
                    print("🟨 CHECKER | saved multi images:", saved)

                if not checklist.items.exclude(status="completed").exists():
                    checklist.status = "completed"
                    checklist.save(update_fields=["status"])
                    print(f"[DEBUG] patch: checklist {checklist.id} marked completed")

                true_level = self.get_true_level(checklist.project_id)
                project_id = checklist.project_id
                user_id = request.user.id

                stagehistory_filter = {"project": project_id, "is_current": True}

                if self._is_tower_floor_scope(checklist):
                    stagehistory_filter.update(
                        self._tower_floor_kwargs_for_stagehistory(checklist)
                    )
                else:
                    if true_level == "flat_level":
                        stagehistory_filter["flat"] = checklist.flat_id
                    elif true_level == "room_level":
                        stagehistory_filter["room"] = checklist.room_id
                    elif true_level == "zone_level":
                        stagehistory_filter["zone"] = checklist.zone_id
                    elif true_level == "level_id":
                        stagehistory_filter["level_id"] = checklist.level_id
                    elif true_level == "checklist_level":
                        stagehistory_filter["checklist"] = checklist.id

                current_stagehistory = StageHistory.objects.filter(
                    **stagehistory_filter
                ).first()
                if not current_stagehistory:
                    print("[DEBUG] No current StageHistory found for filtering")
                    return Response(
                        {"detail": "No current StageHistory found for filtering"},
                        status=400,
                    )

                checklist_filter = {
                    "project_id": project_id,
                    "stage_id": current_stagehistory.stage,
                }

                if self._is_tower_floor_scope(checklist):
                    checklist_filter.update(
                        self._tower_floor_kwargs_for_checklist(checklist)
                    )
                else:
                    if true_level == "flat_level":
                        checklist_filter["flat_id"] = checklist.flat_id
                    elif true_level == "room_level":
                        checklist_filter["room_id"] = checklist.room_id
                    elif true_level == "zone_level":
                        checklist_filter["zone_id"] = checklist.zone_id
                    elif true_level == "level_id":
                        checklist_filter["level_id"] = checklist.level_id
                    elif true_level == "checklist_level":
                        checklist_filter["id"] = checklist.id

                incomplete_exists = (
                    Checklist.objects.filter(**checklist_filter)
                    .exclude(status="completed")
                    .exists()
                )
                all_checklists_completed = not incomplete_exists
                print(f"[DEBUG] all_checklists_completed = {all_checklists_completed}")

                advanced = False
                advancement_info = None
                note = None  # << ensure defined for all paths

                if all_checklists_completed:
                    stagehistory_filter = {"project": project_id, "is_current": True}

                    if self._is_tower_floor_scope(checklist):
                        stagehistory_filter.update(
                            self._tower_floor_kwargs_for_stagehistory(checklist)
                        )
                    else:
                        if true_level == "flat_level":
                            stagehistory_filter["flat"] = checklist.flat_id
                        elif true_level == "room_level":
                            stagehistory_filter["room"] = checklist.room_id
                        elif true_level == "zone_level":
                            stagehistory_filter["zone"] = checklist.zone_id
                        elif true_level in ("level_id", "level_level"):
                            stagehistory_filter["level_id"] = checklist.level_id
                        elif true_level == "checklist_level":
                            stagehistory_filter["checklist"] = checklist.id

                    current_stagehistory = StageHistory.objects.filter(
                        **stagehistory_filter
                    ).first()
                    if not current_stagehistory:
                        print("[DEBUG] No current StageHistory found")
                        advanced = False
                        advancement_info = "No current StageHistory found"

                    else:
                        next_stage_api = f"https://konstruct.world/projects/stages/{current_stagehistory.stage}/next/"

                        headers = {}
                        auth_header = request.headers.get("Authorization")
                        if auth_header:
                            headers["Authorization"] = auth_header

                        try:
                            print(
                                f"[DEBUG] Calling next stage API: {next_stage_api} with headers: {headers}"
                            )
                            resp = requests.get(
                                next_stage_api, headers=headers, timeout=5
                            )
                            print(
                                f"[DEBUG] next stage API response status: {resp.status_code}"
                            )
                            print(
                                f"[DEBUG] next stage API response content: {resp.text}"
                            )
                            data = resp.json()

                            completed_by_name = getattr(
                                request.user, "get_full_name", lambda: ""
                            )() or getattr(
                                request.user, "username", str(request.user.id)
                            )

                            if data.get("workflow_completed") is True:
                                current_stagehistory.is_current = False
                                current_stagehistory.completed_at = timezone.now()
                                current_stagehistory.completed_by = user_id
                                current_stagehistory.completed_by_name = (
                                    completed_by_name
                                )
                                current_stagehistory.status = "completed"
                                current_stagehistory.save()
                                advanced = True
                                advancement_info = "Workflow fully completed"
                                note = "Completed"

                            elif (
                                data.get("workflow_completed") is False
                                and "detail" in data
                            ):
                                current_stagehistory.is_current = False
                                current_stagehistory.completed_at = timezone.now()
                                current_stagehistory.completed_by = user_id
                                current_stagehistory.completed_by_name = (
                                    completed_by_name
                                )
                                current_stagehistory.status = "completed"
                                current_stagehistory.save()
                                advanced = True
                                advancement_info = data["detail"]
                                note = "Completed"

                            elif "next_stage_id" in data and "phase_id" in data:
                                next_stage_id = data["next_stage_id"]
                                next_phase_id = data["phase_id"]

                                if next_phase_id == current_stagehistory.phase_id:
                                    current_stagehistory.status = "move_to_next_stage"
                                else:
                                    current_stagehistory.status = "move_to_next_phase"

                                current_stagehistory.is_current = False
                                current_stagehistory.completed_at = timezone.now()
                                current_stagehistory.completed_by = user_id
                                current_stagehistory.completed_by_name = (
                                    completed_by_name
                                )
                                current_stagehistory.save()

                                print(
                                    f"[DEBUG] Updated StageHistory {current_stagehistory.id} status to {current_stagehistory.status}"
                                )

                                try:
                                    create_kwargs = dict(
                                        project=current_stagehistory.project,
                                        phase_id=next_phase_id,
                                        stage=next_stage_id,
                                        started_at=timezone.now(),
                                        is_current=True,
                                        level_id=getattr(checklist, "level_id", None),
                                        flat=getattr(checklist, "flat_id", None),
                                        room=getattr(checklist, "room_id", None),
                                        zone=getattr(checklist, "zone_id", None),
                                        checklist=(
                                            checklist
                                            if true_level == "checklist_level"
                                            else None
                                        ),
                                        status="started",
                                    )

                                    if self._is_tower_floor_scope(checklist):
                                        create_kwargs.update(
                                            self._tower_floor_kwargs_for_stagehistory(
                                                checklist
                                            )
                                        )

                                    new_stagehistory = StageHistory.objects.create(
                                        **create_kwargs
                                    )

                                    print(
                                        f"[DEBUG] Created new StageHistory id={new_stagehistory.id}"
                                    )
                                    advanced = True
                                    advancement_info = {
                                        "new_phase_id": next_phase_id,
                                        "new_stage_id": next_stage_id,
                                        "msg": "Advanced to next stage",
                                    }
                                    flags = get_project_flags(
                                        project_id, headers=headers
                                    )
                                    print(
                                        f"[DEBUG] checklist_repoetory = {flags.get('checklist_repoetory')} for project {project_id}"
                                    )

                                    if flags.get("checklist_repoetory", False):
                                        true_level = self.get_true_level(project_id)
                                        print(
                                            f"[DEBUG] true_level for project {project_id} = {true_level}"
                                        )
                                        group_fk = self._group_filter_kwargs(
                                            checklist, true_level
                                        )
                                        print(
                                            f"[DEBUG] group_fk for source group: {group_fk}"
                                        )
                                        source_group_qs = Checklist.objects.filter(
                                            **group_fk
                                        )
                                        print(
                                            f"[DEBUG] Found {source_group_qs.count()} checklists in source group"
                                        )

                                        if source_group_qs.exists():
                                            self._clone_group_to_next_stage(
                                                source_group_qs=source_group_qs,
                                                next_phase_id=next_phase_id,
                                                next_stage_id=next_stage_id,
                                            )
                                            print(
                                                f"[DEBUG] Cloning done into phase={next_phase_id}, stage={next_stage_id}"
                                            )
                                        else:
                                            print(
                                                "[DEBUG] No source checklists found — skipping clone"
                                            )

                                except Exception as e:
                                    print(
                                        f"[ERROR] Failed to create new StageHistory: {e}"
                                    )
                                    advanced = False
                                    advancement_info = (
                                        f"Failed to create StageHistory: {e}"
                                    )

                            else:
                                advanced = False
                                advancement_info = data.get(
                                    "detail", "Invalid next stage/phase data"
                                )

                        except Exception as e:
                            advanced = False
                            advancement_info = (
                                f"Exception during next stage fetch: {str(e)}"
                            )
                            print(
                                f"[ERROR] Exception during next stage fetch: {str(e)}"
                            )
                else:
                    advanced = False
                    advancement_info = "Not all checklists are completed"

                return Response(
                    {
                        "detail": "Item completed.",
                        "item_id": item.id,
                        "item_status": item.status,
                        "submission_id": submission.id,
                        "submission_status": submission.status,
                        "checklist_status": checklist.status,
                        "stage_advanced": advanced,
                        "advancement_info": advancement_info,
                        "note": note,  # now "Completed" only on terminal
                    },
                    status=200,
                )

            elif option.choice == "N":
                submission.status = "rejected_by_checker"
                submission.save(
                    update_fields=[
                        "checker_remarks",
                        "checked_at",
                        "inspector_photo",
                        "status",
                    ]
                )
                item.status = "pending_for_maker"
                item.save(update_fields=["status"])
                print(f"[DEBUG] patch: item {item.id} rejected by checker")
                _chk_files = self._collect_multi_files(
                    request,
                    base_keys=("checker_media_multi", "inspector_photos"),
                    include_single=None,
                )
                print(
                    "🟨 CHECKER | multi upload summary (reject):",
                    len(_chk_files),
                    [getattr(f, "name", None) for f in _chk_files],
                )

                if _chk_files:
                    saved = self._save_submission_images(
                        submission=submission,
                        files=_chk_files,
                        who="checker",
                        remarks=check_remark,
                        user_id=getattr(request.user, "id", None),
                    )
                    print("🟨 CHECKER | saved multi images (reject):", saved)

                max_attempts = (
                    item.submissions.aggregate(max_attempts=models.Max("attempts"))[
                        "max_attempts"
                    ]
                    or 0
                )
                ChecklistItemSubmission.objects.create(
                    checklist_item=item,
                    maker_id=submission.maker_id if submission.maker_id else None,
                    checker_id=submission.checker_id,
                    supervisor_id=submission.supervisor_id,
                    attempts=max_attempts + 1,
                    status="created",
                )

                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])
                print(
                    f"[DEBUG] patch: checklist {checklist.id} status set to work_in_progress"
                )

                return Response(
                    {
                        "detail": "Rejected by checker, sent back to maker.",
                        "item_id": item.id,
                        "item_status": item.status,
                        "checklist_status": checklist.status,
                    },
                    status=200,
                )

            else:
                print(
                    f"[DEBUG] patch: invalid option choice for checker: {option.choice}"
                )
                return Response(
                    {"detail": "Invalid option value for checker."}, status=400
                )

        elif role.lower() == "supervisor":
            supervisor_remark = request.data.get("supervisor_remarks", "")
            supervisor_photo = request.FILES.get("reviewer_photo", None)

            submission = (
                item.submissions.filter(
                    supervisor_id=request.user.id, status="pending_supervisor"
                )
                .order_by("-attempts", "-created_at")
                .first()
            )
            if not submission:
                submission = (
                    item.submissions.filter(
                        checker_id__isnull=False,
                        maker_id__isnull=False,
                        status="pending_supervisor",
                        supervisor_id__isnull=True,
                    )
                    .order_by("-attempts", "-created_at")
                    .first()
                )
            if not submission:
                print("[DEBUG] patch: no submission found for supervisor action")
                return Response(
                    {
                        "detail": (
                            "No submission found for supervisor action. "
                            "This usually means the item hasn't been checked by checker or submitted by maker. "
                            "Please check workflow: Maker must submit, Checker must verify before Supervisor can act."
                        ),
                        "item_id": item.id,
                        "item_status": item.status,
                    },
                    status=400,
                )

            if not submission.supervisor_id:
                submission.supervisor_id = request.user.id

            submission.supervisor_remarks = supervisor_remark
            submission.supervised_at = timezone.now()
            if supervisor_photo:
                submission.reviewer_photo = supervisor_photo

            true_level = self.get_true_level(checklist.project_id)
            filter_kwargs = {
                "project_id": checklist.project_id,
                "stage_id": checklist.stage_id,
            }

            if self._is_tower_floor_scope(checklist):
                filter_kwargs.update(self._tower_floor_kwargs_for_checklist(checklist))
            else:
                if true_level == "flat_level":
                    filter_kwargs["flat_id"] = checklist.flat_id
                elif true_level == "room_level":
                    filter_kwargs["room_id"] = checklist.room_id
                elif true_level == "zone_level":
                    filter_kwargs["zone_id"] = checklist.zone_id
                elif true_level in ("level_id", "level_level"):
                    filter_kwargs["level_id"] = checklist.level_id
                elif true_level == "checklist_level":
                    filter_kwargs["id"] = checklist.id

            print(f"[DEBUG] patch: supervisor filter_kwargs = {filter_kwargs}")

            auth_header = request.headers.get("Authorization")
            headers = {"Authorization": auth_header} if auth_header else {}

            if self._has_all_cat(request, checklist.project_id, headers):
                checklists_in_group = Checklist.objects.filter(**filter_kwargs)
            else:
                branch_q = self._category_branch_q_from_checklist(checklist)
                checklists_in_group = Checklist.objects.filter(**filter_kwargs).filter(
                    branch_q
                )

            if option.choice == "P":
                item.status = "tetmpory_inspctor"
                submission.status = "pending_checker"
                item.save(update_fields=["status"])
                submission.save(
                    update_fields=[
                        "supervisor_remarks",
                        "supervised_at",
                        "reviewer_photo",
                        "status",
                        "supervisor_id",
                    ]
                )
                _sup_files = self._collect_multi_files(
                    request, base_keys=("supervisor_media_multi",), include_single=None
                )
                print(
                    "🟨 SUPERVISOR | multi upload summary:",
                    len(_sup_files),
                    [getattr(f, "name", None) for f in _sup_files],
                )
                if _sup_files:
                    saved = self._save_submission_images(
                        submission=submission,
                        files=_sup_files,
                        who="supervisor",
                        remarks=supervisor_remark,
                        user_id=getattr(request.user, "id", None),
                    )
                    print("🟨 SUPERVISOR | saved multi images:", saved)

                group_items = ChecklistItem.objects.filter(
                    checklist__in=checklists_in_group
                )

                # Only flip to inspector-visible when ENTIRE scope (category or true-level) is ready
                all_ready = all(
                    it.status in ["completed", "tetmpory_inspctor"]
                    for it in group_items
                )
                print(f"[DEBUG] patch: all_ready for inspector = {all_ready}")
                if all_ready:
                    ChecklistItem.objects.filter(
                        checklist__in=checklists_in_group, status="tetmpory_inspctor"
                    ).update(status="pending_for_inspector")

                all_ready = all(
                    it.status in ["completed", "tetmpory_Maker", "tetmpory_inspctor"]
                    for it in group_items
                )
                print(f"[DEBUG] patch: all_ready for maker = {all_ready}")
                if all_ready:
                    ChecklistItem.objects.filter(
                        checklist__in=checklists_in_group, status="tetmpory_Maker"
                    ).update(status="pending_for_maker")

                return Response(
                    {
                        "detail": "Sent to inspector.",
                        "item_id": item.id,
                        "item_status": item.status,
                        "submission_id": submission.id,
                        "submission_status": submission.status,
                    },
                    status=200,
                )

            elif option.choice == "N":
                item.status = "tetmpory_Maker"
                submission.status = "rejected_by_supervisor"
                item.save(update_fields=["status"])
                submission.save(
                    update_fields=[
                        "supervisor_remarks",
                        "supervised_at",
                        "reviewer_photo",
                        "status",
                        "supervisor_id",
                    ]
                )
                _sup_files = self._collect_multi_files(
                    request,
                    base_keys=("supervisor_media_multi", "reviewer_photos"),
                    include_single=None,
                )
                print(
                    "🟨 SUPERVISOR | multi upload summary (reject):",
                    len(_sup_files),
                    [getattr(f, "name", None) for f in _sup_files],
                )
                if _sup_files:
                    saved = self._save_submission_images(
                        submission=submission,
                        files=_sup_files,
                        who="supervisor",
                        remarks=supervisor_remark,
                        user_id=getattr(request.user, "id", None),
                    )
                    print("🟨 SUPERVISOR | saved multi images (reject):", saved)

                group_items = ChecklistItem.objects.filter(
                    checklist__in=checklists_in_group
                )

                max_attempts = (
                    item.submissions.aggregate(max_attempts=models.Max("attempts"))[
                        "max_attempts"
                    ]
                    or 0
                )

                ChecklistItemSubmission.objects.create(
                    checklist_item=item,
                    maker_id=submission.maker_id,
                    checker_id=submission.checker_id,
                    supervisor_id=submission.supervisor_id,
                    attempts=max_attempts + 1,
                    status="created",
                )

                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])

                all_ready = all(
                    it.status in ["completed", "tetmpory_inspctor"]
                    for it in group_items
                )
                if all_ready:
                    ChecklistItem.objects.filter(
                        checklist__in=checklists_in_group, status="tetmpory_inspctor"
                    ).update(status="pending_for_inspector")

                all_ready = all(
                    it.status in ["completed", "tetmpory_Maker", "tetmpory_inspctor"]
                    for it in group_items
                )
                if all_ready:
                    ChecklistItem.objects.filter(
                        checklist__in=checklists_in_group, status="tetmpory_Maker"
                    ).update(status="pending_for_maker")

                print(
                    f"[DEBUG] patch: item {item.id} rejected by supervisor and sent back to maker"
                )

                return Response(
                    {
                        "detail": "Rejected by supervisor, sent back to maker.",
                        "item_id": item.id,
                        "item_status": item.status,
                        "checklist_status": checklist.status,
                    },
                    status=200,
                )

            else:
                print(
                    f"[DEBUG] patch: invalid option value for supervisor: {option.choice}"
                )
                return Response(
                    {"detail": "Invalid option value for supervisor."}, status=400
                )


class StageHistorySummaryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    STAGE_INFO_API = "https://konstruct.world/projects/stages/{stage_id}/info/"
    TRANSFER_RULE_API = f"https://{local}/projects/transfer-rules/"

    # ---------- utils
    def dbg(self, msg, **kw):
        kv = " ".join(f"{k}={repr(v)}" for k, v in kw.items())
        print(f"🟩 SH_SUMMARY | {msg} | {kv}")

    def safe_nt(self, val):
        if val in (None, ""):
            return None
        try:
            return int(str(val).strip("/"))
        except Exception:
            return None

    def stage_history_param_key(self, true_level):
        return {
            "flat_level": "flat",
            "room_level": "room",
            "zone_level": "zone",
            "level_id": "level_id",  # if you use this fk in StageHistory
            "checklist_level": "checklist",  # if you use this fk in StageHistory
        }.get(true_level)

    def get_true_level(self, project_id):
        try:
            resp = requests.get(
                self.TRANSFER_RULE_API, params={"project_id": project_id}, timeout=5
            )
            if resp.status_code == 200 and resp.json():
                tl = resp.json()[0].get("true_level")
                self.dbg("true_level", tl=tl)
                return tl
        except Exception as e:
            self.dbg("true_level_err", err=str(e))
        return None

    def get_location_for_true_level(self, request, true_level):
        """
        Resolve the location key + id from query params for the given true_level.
        """
        # allow explicit override: whichever locator the client passed in
        for qp_key in ("flat_id", "room_id", "zone_id", "level_id", "checklist_id"):
            if qp_key in request.query_params:
                return (
                    qp_key.replace("_id", ""),
                    self.safe_nt(request.query_params.get(qp_key)),
                )

        # else map from true_level
        key = self.stage_history_param_key(true_level)
        if not key:
            return (None, None)
        qp_key = f"{key}_id" if not key.endswith("_id") else key
        return (key, self.safe_nt(request.query_params.get(qp_key)))

    def fetch_stage_history(
        self, *, project_id, key=None, loc_id=None, is_current=None, ordering=None
    ):
        """
        Query StageHistory directly with flexible ordering.
        """
        try:
            filters = {"project": int(project_id)}
            if key and loc_id:
                filters[key] = loc_id
            if is_current is not None:
                filters["is_current"] = bool(is_current)

            qs = StageHistory.objects.filter(**filters)
            if ordering:
                if isinstance(ordering, (list, tuple)):
                    qs = qs.order_by(*ordering)
                else:
                    qs = qs.order_by(ordering)

            out = []
            for sh in qs:
                out.append(
                    {
                        "id": sh.id,
                        "project": sh.project,
                        "stage": sh.stage,
                        "phase_id": sh.phase_id,
                        "flat": sh.flat,
                        "zone": sh.zone,
                        "room": sh.room,
                        "is_current": sh.is_current,
                        "status": sh.status,
                        "started_at": sh.started_at,
                        "completed_at": sh.completed_at,
                        "completed_by": sh.completed_by,
                        "completed_by_name": getattr(sh, "completed_by_name", None),
                        "crm_hoto": getattr(sh, "crm_hoto", None),
                        "crm_date": getattr(sh, "crm_date", None),
                        "crm_completed_by": getattr(sh, "crm_completed_by", None),
                        "crm_completed_by_name": getattr(
                            sh, "crm_completed_by_name", None
                        ),
                    }
                )
            return out
        except Exception as e:
            self.dbg("fetch_err", err=str(e))
            return []

    def _crm_note_for_completed_row(self, row: dict) -> str:
        """
        Build NOTE like:
        - "Completed by {completed_name} — Handover not done"
        - "Completed by {completed_name} — Handover done by {who} on {date}"
        """
        completed_name = (row.get("completed_by_name") or "").strip() or (
            f"User {row.get('completed_by')}" if row.get("completed_by") else "Someone"
        )
        crm_name = (row.get("crm_completed_by_name") or "").strip()
        crm_by = row.get("crm_completed_by")
        crm_hoto = row.get("crm_hoto")
        crm_date = row.get("crm_date")

        crm_done = bool(crm_hoto or crm_date or crm_name or crm_by)
        if crm_done:
            who = crm_name or (f"User {crm_by}" if crm_by else "Someone")
            if crm_date:
                return f"Completed by {completed_name} — Handover done by {who} on {crm_date}"
            return f"Completed by {completed_name} — Handover done by {who}"
        return f"Completed by {completed_name} — Handover not done"

    # ---------- GET
    def get(self, request):
        """
        Query params:
          - project_id (required)
          - exactly ONE of: flat_id | room_id | zone_id | level_id | checklist_id
          - include_history=1 (optional)

        Response:
          {
            "note": "...",
            "meta": {
              "current_id": <int|None>,
              "last_id": <int|None>,
              "last_status": "completed|move_to_next_*|started|...",
              "completed_by": <int|None>,
              "completed_by_name": <str|None>,
              "crm": { "done": bool, "by": <int|None>, "by_name": <str|None>, "date": <str|None>, "hoto": <bool|None> },
              "my_completed_stagehistory_id": <int|None>
            },
            "history": [ ... ]   # only when include_history=1
          }
        """
        project_id = self.safe_nt(request.query_params.get("project_id"))
        if not project_id:
            return Response({"detail": "project_id is required"}, status=400)

        true_level = self.get_true_level(project_id)
        key, loc_id = self.get_location_for_true_level(request, true_level)
        if not key or not loc_id:
            return Response(
                {
                    "detail": "Provide one location: flat_id | room_id | zone_id | level_id | checklist_id"
                },
                status=400,
            )

        include_history = str(
            request.query_params.get("include_history", "0")
        ).lower() in ("1", "true", "yes")

        current_rows = self.fetch_stage_history(
            project_id=project_id, key=key, loc_id=loc_id, is_current=True
        )
        last_rows = self.fetch_stage_history(
            project_id=project_id,
            key=key,
            loc_id=loc_id,
            is_current=None,
            ordering="-completed_at",
        )

        current = current_rows[0] if current_rows else None
        last = last_rows[0] if last_rows else None

        # Build note (prefer completed last row; otherwise maybe current == started)
        note = None
        if last and (last.get("status") or "").lower() == "completed":
            note = self._crm_note_for_completed_row(last)
        elif current:
            note = (
                "Current stage in progress"
                if (current.get("status") or "").lower() == "started"
                else None
            )

        # Meta (only expose personal stagehistory id to the finisher)
        meta = {
            "current_id": current.get("id") if current else None,
            "last_id": last.get("id") if last else None,
            "last_status": (last.get("status") if last else None),
            "completed_by": (last.get("completed_by") if last else None),
            "completed_by_name": (last.get("completed_by_name") if last else None),
            "crm": {
                "done": bool(
                    last
                    and (
                        last.get("crm_hoto")
                        or last.get("crm_date")
                        or last.get("crm_completed_by")
                        or (last.get("crm_completed_by_name") or "").strip()
                    )
                ),
                "by": (last.get("crm_completed_by") if last else None),
                "by_name": (last.get("crm_completed_by_name") if last else None),
                "date": (last.get("crm_date") if last else None),
                "hoto": (last.get("crm_hoto") if last else None),
            },
        }
        if last and last.get("completed_by") == request.user.id:
            meta["my_completed_stagehistory_id"] = last["id"]
        else:
            meta["my_completed_stagehistory_id"] = None

        payload = {"note": note, "meta": meta}
        if include_history:
            payload["history"] = last_rows  # already a list of dicts we built above

        return Response(payload, status=200)


class StageHistoryCRMUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = StageHistoryCRMUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        # 1) fetch
        try:
            sh = StageHistory.objects.get(id=data["stagehistory_id"])
        except StageHistory.DoesNotExist:
            return Response({"detail": "StageHistory not found"}, status=404)

        # 2) must be COMPLETED to tag CRM
        if (sh.status or "").lower() != "completed":
            return Response(
                {
                    "detail": "Stage must be completed before CRM tagging.",
                    "current_status": sh.status,
                },
                status=400,
            )

        # 3) basic permission: finisher or privileged user
        is_finisher = sh.completed_by == request.user.id
        is_staff = bool(getattr(request.user, "is_staff", False))
        is_superuser = bool(getattr(request.user, "is_superuser", False))
        has_perm = bool(
            getattr(request.user, "has_perm", None)
            and request.user.has_perm("checklists.change_stagehistory")
        )

        if not (is_finisher or is_staff or is_superuser or has_perm):
            return Response({"detail": "Not allowed"}, status=403)

        # 4) apply fields
        # crm_hoto: default True if not sent; if sent, accept the value
        sh.crm_hoto = data.get("crm_hoto", True)

        # crm_date: if missing/null, set to today
        crm_date = data.get("crm_date") or timezone.now().date()
        sh.crm_date = crm_date

        # always auto-fill who tagged the CRM
        sh.crm_completed_by = request.user.id
        name = None
        if hasattr(request.user, "get_full_name"):
            name = request.user.get_full_name() or None
        if not name and hasattr(request.user, "username"):
            name = request.user.username
        if not name:
            name = str(request.user.id)
        sh.crm_completed_by_name = name

        sh.save(
            update_fields=[
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
            ]
        )

        return Response(
            {
                "detail": "CRM fields updated",
                "stagehistory_id": sh.id,
                "crm": {
                    "crm_hoto": sh.crm_hoto,
                    "crm_date": sh.crm_date,
                    "crm_completed_by": sh.crm_completed_by,
                    "crm_completed_by_name": sh.crm_completed_by_name,
                },
            },
            status=200,
        )


class StageHistoryListView(ListAPIView):
    """
    GET /api/stage-history/?project=...&zone=...&flat=...&room=...&checklist=...
                                &stage=...&phase_id=...&status=...&is_current=true
                                &ordering=stage,started_at
    """

    serializer_class = StageHistorySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None  # <-- disable pagination

    def get_queryset(self):
        qs = StageHistory.objects.all()
        p = self.request.query_params

        # Build filters from query params (empty values ignored)
        filters = {}
        if p.get("project"):
            filters["project"] = p.get("project")
        if p.get("zone"):
            filters["zone"] = p.get("zone")
        if p.get("flat"):
            filters["flat"] = p.get("flat")
        if p.get("room"):
            filters["room"] = p.get("room")
        if p.get("checklist"):
            filters["checklist_id"] = p.get("checklist")
        if p.get("stage"):
            filters["stage"] = p.get("stage")
        if p.get("phase_id"):
            filters["phase_id"] = p.get("phase_id")
        if p.get("status"):
            filters["status"] = p.get("status")

        is_current = p.get("is_current")
        if is_current is not None and is_current != "":
            # truthy values: 1, true, yes, y, t
            v = str(is_current).strip().lower()
            filters["is_current"] = v in ("1", "true", "t", "yes", "y")

        qs = qs.filter(**filters)

        # Safe ordering support
        ordering = p.get("ordering")
        if ordering:
            allowed = {
                "stage",
                "-stage",
                "started_at",
                "-started_at",
                "completed_at",
                "-completed_at",
                "id",
                "-id",
            }
            fields = [f.strip() for f in ordering.split(",") if f.strip() in allowed]
            if fields:
                return qs.order_by(*fields)

        # default ordering: stage → started_at → id
        return qs.order_by("stage", "started_at", "id")


"""
class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        checklists = Checklist.objects.filter(flat_id=flat_id)
        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        data = {
            "flat": flat_data,
            "summary": self._build_summary(checklists),
            "report_date": self._current_date(),
        }

        # StageHistory → completion banner block
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        data["completion"] = self._compute_completion_banner(sh_rows, token)

        if true_level == "flat_level":
            # --- GROUP BY STAGE ID ---
            stages = {}
            for checklist in checklists:
                stage_id = checklist.stage_id
                if not stage_id:
                    continue
                if stage_id not in stages:
                    stage_name = self._get_stage_name(stage_id, token)
                    stages[stage_id] = {
                        "stage_id": stage_id,
                        "stage_name": stage_name,
                        "checklists": []
                    }
                checklist_data = self._serialize_checklist(checklist, token)
                stages[stage_id]["checklists"].append(checklist_data)
            # Sort stages by stage_id (optional)
            data["stages"] = sorted(stages.values(), key=lambda x: x["stage_id"])
        else:
            # Non-flat true_level: fall back to flat list of checklists
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = {
                    "id": checklist.id,
                    "name": checklist.name,
                    "is_user_generated": getattr(checklist, "user_generated", False),
                    "items": []
                }
                for item in checklist.items.all():
                    submissions = []
                    for sub in item.submissions.all():
                        submissions.append({
                            "status": sub.status,
                            "maker_name": self._get_user_name(sub.maker_id, token),
                            "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                            "checker_name": self._get_user_name(sub.checker_id, token),
                            "maker_remarks": sub.maker_remarks,
                            "supervisor_remarks": sub.supervisor_remarks,
                            "checker_remarks": sub.checker_remarks,
                            "remarks": sub.remarks,
                            "maker_at": sub.maker_at,
                            "supervised_at": sub.supervised_at,
                            "checked_at": sub.checked_at,
                            "maker_media": self._get_file_url(sub.maker_media),
                            "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                            "inspector_photo": self._get_file_url(sub.inspector_photo),
                        })

                    checklist_data["items"].append({
                        "title": item.title,
                        "status": item.status,
                        "submissions": submissions
                    })

                data["checklists"].append(checklist_data)

        # --- Generate PDF ---
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = f"https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # If already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                # Fix missing /checklists/
                return file_str.replace("https://konstruct.world/", "https://konstruct.world/checklists/")
            return file_str

        # If it's relative path (e.g. maker_media/filename.jpg)
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # --- Resolve names ---
        if flat.get("project"):
            project_resp = requests.get(f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers)
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers)
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers)
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers)
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("stage_name") or data.get("name") or f"Stage {stage_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"



    def _serialize_checklist(self, checklist, token):
        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "items": []
        }
        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                submissions.append({
                    "status": sub.status,
                    "maker_name": self._get_user_name(sub.maker_id, token),
                    "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                    "checker_name": self._get_user_name(sub.checker_id, token),
                    "maker_remarks": sub.maker_remarks,
                    "supervisor_remarks": sub.supervisor_remarks,
                    "checker_remarks": sub.checker_remarks,
                    "remarks": sub.remarks,
                    "maker_at": sub.maker_at,
                    "supervised_at": sub.supervised_at,
                    "checked_at": sub.checked_at,
                    "maker_media": self._get_file_url(sub.maker_media),
                    "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                    "inspector_photo": self._get_file_url(sub.inspector_photo),
                })
            checklist_data["items"].append({
                "title": item.title,
                "status": item.status,
                "submissions": submissions
            })
        return checklist_data

    def _build_summary(self, checklists):
        total = pending = completed = rejected = 0
        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in ["not_started", "pending_for_maker", "pending_for_supervisor"]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1
        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected
        }

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf")
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # NEW: StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        Return recent StageHistory rows for this flat (most-recent first).
        qs = (
            StageHistory.objects
            .filter(project=project_id, flat=flat_id)
            .order_by('-completed_at', '-started_at', '-id')
        )
        return list(qs.values(
            'id', 'status', 'is_current', 'completed_at',
            'completed_by', 'completed_by_name',
            'crm_hoto', 'crm_date', 'crm_completed_by', 'crm_completed_by_name',
            'stage', 'phase_id'
        ))

    def _compute_completion_banner(self, sh_rows, token):
        Decide what to show in the header:
        - If any row with status='completed' exists, show the latest one:
          Completed by <name> on <completed_at> + Handover (CRM) status
        - Else, no completion banner.
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [r for r in sh_rows if (r.get('status') or '').lower() == 'completed']
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        # Resolve finisher name if missing
        completed_by_name = latest.get('completed_by_name')
        if not completed_by_name and latest.get('completed_by'):
            completed_by_name = self._get_user_name(latest['completed_by'], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }




"""


import os
from datetime import datetime

import requests
from django.conf import settings
from django.template.loader import render_to_string
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
try:
    import weasyprint
except Exception:
    weasyprint = None

from .models import Checklist, StageHistory  # adjust import paths if needed

"""
class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        checklists = Checklist.objects.filter(flat_id=flat_id)
        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # --- NEW: read filters from query params ---
        filters = self._get_filters(request)

        data = {
            "flat": flat_data,
            "summary": self._build_summary(checklists, filters),
            "report_date": self._current_date(),
            "filters": self._filters_to_payload(filters),  # for showing in template if you want
        }

        # StageHistory → completion banner block
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        data["completion"] = self._compute_completion_banner(sh_rows, token)

        if true_level == "flat_level":
            # --- GROUP BY STAGE ID ---
            stages = {}
            for checklist in checklists:
                stage_id = checklist.stage_id
                if not stage_id:
                    continue

                # Serialize checklist WITH filters
                checklist_data = self._serialize_checklist(checklist, token, filters)

                # If filters applied and this checklist has no items after filtering → skip
                if filters and not checklist_data["items"]:
                    continue

                if stage_id not in stages:
                    stage_name = self._get_stage_name(stage_id, token)
                    stages[stage_id] = {
                        "stage_id": stage_id,
                        "stage_name": stage_name,
                        "checklists": []
                    }

                stages[stage_id]["checklists"].append(checklist_data)

            # Sort stages by stage_id (optional)
            data["stages"] = sorted(stages.values(), key=lambda x: x["stage_id"])
        else:
            # Non-flat true_level: flat list of checklists (same shape as before, but filtered)
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)

                # If filters applied and this checklist has no items after filtering → skip
                if filters and not checklist_data["items"]:
                    continue

                data["checklists"].append(checklist_data)

        # --- Generate PDF (unchanged) ---
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Filters helpers (NEW)
    # --------------------------

    def _get_filters(self, request):
        Read and parse filter params from query string.

        Supported:
          - from_date (YYYY-MM-DD)
          - to_date   (YYYY-MM-DD)
          - decision_role: maker | supervisor | checker
          - outcome: pass | fail | rework | pending
          - with_photos: true | false
        qp = request.query_params

        from_date_raw = qp.get("from_date")
        to_date_raw = qp.get("to_date")
        decision_role = qp.get("decision_role") or None
        outcome = qp.get("outcome") or None
        with_photos_raw = qp.get("with_photos")

        from_date = self._parse_date(from_date_raw)
        to_date = self._parse_date(to_date_raw)
        with_photos = self._parse_bool(with_photos_raw)

        # If no filter passed → return None to keep old behavior exactly
        if not any([from_date, to_date, decision_role, outcome, with_photos]):
            return None

        # Normalize role / outcome to lowercase
        if decision_role:
            decision_role = decision_role.lower()
        if outcome:
            outcome = outcome.lower()

        return {
            "from_date": from_date,
            "to_date": to_date,
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
        }

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _parse_bool(self, value):
        if value is None:
            return False
        return str(value).lower() in ["1", "true", "yes", "y"]

    def _filters_to_payload(self, filters):
        Convert filters dict into something template-friendly.
        If no filters, return {}.
        if not filters:
            return {}

        def _fmt(d):
            return d.strftime("%d-%m-%Y") if d else None

        return {
            "from_date": _fmt(filters.get("from_date")),
            "to_date": _fmt(filters.get("to_date")),
            "decision_role": filters.get("decision_role"),
            "outcome": filters.get("outcome"),
            "with_photos": bool(filters.get("with_photos")),
        }

    def _filter_submissions_for_item(self, submissions_qs, filters):
        Given item.submissions.all() and filters, return the list of Submission
        instances that pass the filters. If filters is None → all submissions.
        subs = list(submissions_qs)
        if not filters:
            return subs

        filtered = []
        for sub in subs:
            if self._submission_passes_filters(sub, filters):
                filtered.append(sub)
        return filtered

    def _submission_passes_filters(self, sub, filters):
        if not filters:
            return True

        from_date = filters.get("from_date")
        to_date = filters.get("to_date")
        decision_role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # --- Decision date based on role ---
        decision_dt = None
        if decision_role == "maker":
            decision_dt = sub.maker_at
        elif decision_role == "checker":
            decision_dt = sub.checked_at
        elif decision_role == "supervisor":
            decision_dt = sub.supervised_at
        else:
            # if no specific role: prefer checker > supervisor > maker
            decision_dt = sub.checked_at or sub.supervised_at or sub.maker_at

        decision_date = decision_dt.date() if decision_dt else None

        # Date range filter
        if (from_date or to_date) and not decision_date:
            return False
        if from_date and decision_date and decision_date < from_date:
            return False
        if to_date and decision_date and decision_date > to_date:
            return False

        # Role filter: require that submission actually has that role filled
        if decision_role == "maker" and not sub.maker_id:
            return False
        if decision_role == "checker" and not sub.checker_id:
            return False
        if decision_role == "supervisor" and not sub.supervisor_id:
            return False

        # Outcome filter – based on sub.status
        if outcome:
            status_val = (sub.status or "").lower()

            if outcome == "pass":
                if status_val != "completed":
                    return False
            elif outcome == "fail":
                if not status_val.startswith("rejected"):
                    return False
            elif outcome == "rework":
                if status_val != "work_in_progress":
                    return False
            elif outcome == "pending":
                if status_val not in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                ]:
                    return False

        # With photos filter
        if with_photos:
            if not (sub.maker_media or sub.reviewer_photo or sub.inspector_photo):
                return False

        return True

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = f"https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # If already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                # Fix missing /checklists/
                return file_str.replace("https://konstruct.world/", "https://konstruct.world/checklists/")
            return file_str

        # If it's relative path (e.g. maker_media/filename.jpg)
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # --- Resolve names ---
        if flat.get("project"):
            project_resp = requests.get(f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers)
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers)
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers)
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers)
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("stage_name") or data.get("name") or f"Stage {stage_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _serialize_checklist(self, checklist, token, filters=None):
        Existing checklist serializer, now with optional filtering on items/submissions.
        If filters is None, behavior is EXACTLY same as before.
        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "items": []
        }

        for item in checklist.items.all():
            submissions_qs = item.submissions.all()
            filtered_subs = self._filter_submissions_for_item(submissions_qs, filters)

            # If filters are applied and no submissions for this item ⇒ skip item
            if filters and not filtered_subs:
                continue

            submissions = []
            for sub in filtered_subs:
                submissions.append({
                    "status": sub.status,
                    "maker_name": self._get_user_name(sub.maker_id, token),
                    "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                    "checker_name": self._get_user_name(sub.checker_id, token),
                    "maker_remarks": sub.maker_remarks,
                    "supervisor_remarks": sub.supervisor_remarks,
                    "checker_remarks": sub.checker_remarks,
                    "remarks": sub.remarks,
                    "maker_at": sub.maker_at,
                    "supervised_at": sub.supervised_at,
                    "checked_at": sub.checked_at,
                    "maker_media": self._get_file_url(sub.maker_media),
                    "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                    "inspector_photo": self._get_file_url(sub.inspector_photo),
                })

            # If filters applied and submissions list is empty after filtering, skip
            if filters and not submissions:
                continue

            checklist_data["items"].append({
                "title": item.title,
                "status": item.status,
                "submissions": submissions
            })

        return checklist_data

    def _build_summary(self, checklists, filters=None):
        Existing summary logic, now respecting filters:
        - If filters is None: original behavior.
        - If filters present: only counts items that have at least one submission
          matching the filters (and match outcome filter if provided).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                # If filters applied, skip items without matching submissions
                if filters:
                    subs = self._filter_submissions_for_item(item.submissions.all(), filters)
                    if not subs:
                        continue

                    outcome = filters.get("outcome")
                    if outcome:
                        # Additional outcome check on item.status (same as your existing mapping)
                        status_val = (item.status or "").lower()
                        if outcome == "pass" and status_val != "completed":
                            continue
                        if outcome == "fail" and not status_val.startswith("rejected"):
                            continue
                        if outcome == "rework" and status_val != "work_in_progress":
                            continue
                        if outcome == "pending" and status_val not in [
                            "not_started",
                            "pending_for_maker",
                            "pending_for_supervisor",
                        ]:
                            continue

                total += 1
                if item.status in ["not_started", "pending_for_maker", "pending_for_supervisor"]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected
        }

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf")
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        Return recent StageHistory rows for this flat (most-recent first).
        qs = (
            StageHistory.objects
            .filter(project=project_id, flat=flat_id)
            .order_by('-completed_at', '-started_at', '-id')
        )
        return list(qs.values(
            'id', 'status', 'is_current', 'completed_at',
            'completed_by', 'completed_by_name',
            'crm_hoto', 'crm_date', 'crm_completed_by', 'crm_completed_by_name',
            'stage', 'phase_id'
        ))

    def _compute_completion_banner(self, sh_rows, token):
        Decide what to show in the header:
        - If any row with status='completed' exists, show the latest one:
          Completed by <name> on <completed_at> + Handover (CRM) status
        - Else, no completion banner.
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [r for r in sh_rows if (r.get('status') or '').lower() == 'completed']
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        # Resolve finisher name if missing
        completed_by_name = latest.get('completed_by_name')
        if not completed_by_name and latest.get('completed_by'):
            completed_by_name = self._get_user_name(latest['completed_by'], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

"""


"""


class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 🔹 1) Read filters from query params (from_date, to_date, decision_role, outcome, with_photos)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        checklists = Checklist.objects.filter(flat_id=flat_id)
        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # StageHistory → completion banner block (unchanged)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # 🔹 summary = old logic (no change) – still based on full data
        data = {
            "flat": flat_data,
            "summary": self._build_summary(checklists),
            "report_date": self._current_date(),
            "completion": completion,
            # pass only human-facing filter values (no *_obj here)
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
            },
        }

        # 🔹 2) Build stages / checklists, but serialize with filters applied
        if true_level == "flat_level":
            # --- GROUP BY STAGE ID ---
            stages = {}
            for checklist in checklists:
                stage_id = checklist.stage_id
                if not stage_id:
                    continue
                if stage_id not in stages:
                    stage_name = self._get_stage_name(stage_id, token)
                    stages[stage_id] = {
                        "stage_id": stage_id,
                        "stage_name": stage_name,
                        "checklists": [],
                    }
                # ✅ serialize with filters
                checklist_data = self._serialize_checklist(checklist, token, filters)
                stages[stage_id]["checklists"].append(checklist_data)

            # Sort stages by stage_id (optional)
            data["stages"] = sorted(stages.values(), key=lambda x: x["stage_id"])
        else:
            # Non-flat true_level: use same serializer (no duplication)
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                data["checklists"].append(checklist_data)

        # --- Generate PDF (unchanged) ---
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = f"https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # If already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                # Fix missing /checklists/
                return file_str.replace("https://konstruct.world/", "https://konstruct.world/checklists/")
            return file_str

        # If it's relative path (e.g. maker_media/filename.jpg)
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # --- Resolve names ---
        if flat.get("project"):
            project_resp = requests.get(f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers)
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers)
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers)
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers)
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("stage_name") or data.get("name") or f"Stage {stage_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    # 🔹 UPDATED: accept filters and drop submissions that don't match
    def _serialize_checklist(self, checklist, token, filters=None):
        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "items": [],
        }
        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append({
                    "status": sub.status,
                    "maker_name": self._get_user_name(sub.maker_id, token),
                    "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                    "checker_name": self._get_user_name(sub.checker_id, token),
                    "maker_remarks": sub.maker_remarks,
                    "supervisor_remarks": sub.supervisor_remarks,
                    "checker_remarks": sub.checker_remarks,
                    "remarks": sub.remarks,
                    "maker_at": sub.maker_at,
                    "supervised_at": sub.supervised_at,
                    "checked_at": sub.checked_at,
                    "maker_media": self._get_file_url(sub.maker_media),
                    "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                    "inspector_photo": self._get_file_url(sub.inspector_photo),
                })

            checklist_data["items"].append({
                "title": item.title,
                "status": item.status,
                "submissions": submissions,
            })
        return checklist_data

    def _build_summary(self, checklists):
        # 🔸 summary logic stays as-is (no filter impact)
        total = pending = completed = rejected = 0
        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in ["not_started", "pending_for_maker", "pending_for_supervisor"]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1
        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf")
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects
            .filter(project=project_id, flat=flat_id)
            .order_by('-completed_at', '-started_at', '-id')
        )
        return list(qs.values(
            'id', 'status', 'is_current', 'completed_at',
            'completed_by', 'completed_by_name',
            'crm_hoto', 'crm_date', 'crm_completed_by', 'crm_completed_by_name',
            'stage', 'phase_id',
        ))

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [r for r in sh_rows if (r.get('status') or '').lower() == 'completed']
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get('completed_by_name')
        if not completed_by_name and latest.get('completed_by'):
            completed_by_name = self._get_user_name(latest['completed_by'], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # NEW: Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else -> pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (sub.maker_id or sub.maker_remarks or sub.maker_at or sub.maker_media):
                return False
        elif role == "supervisor":
            if not (sub.supervisor_id or sub.supervisor_remarks or sub.supervised_at or sub.reviewer_photo):
                return False
        elif role == "checker":
            if not (sub.checker_id or sub.checker_remarks or sub.checked_at or sub.inspector_photo or sub.status):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (sub.maker_media or sub.reviewer_photo or sub.inspector_photo):
                return False

        return True


"""

"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # Base queryset
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # Completion banner (StageHistory)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # Summary: respects stage (via filtered queryset) + category
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                "category": filters.get("category"),
            },
        }

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    # --------------------------
    # Checklist serialization (with filters)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        # Category filter text
        category = (filters or {}).get("category") if filters else None
        if category:
            category = category.strip()

        # Whether we have submission-level filters (date/role/outcome/photos)
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "items": [],
        }

        for item in checklist.items.all():
            # Category-wise filter at item level
            if category:
                item_cat = (
                    getattr(item, "category", None)
                    or getattr(item, "category_name", None)
                    or getattr(item, "category_label", None)
                )
                if not item_cat or str(item_cat).strip() != category:
                    continue

            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Summary (stage + category aware)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category (item-level)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        category = (filters or {}).get("category") if filters else None
        if category:
            category = category.strip()

        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                # Category filter
                if category:
                    item_cat = (
                        getattr(item, "category", None)
                        or getattr(item, "category_name", None)
                        or getattr(item, "category_label", None)
                    )
                    if not item_cat or str(item_cat).strip() != category:
                        continue

                total += 1
                if item.status in ["not_started", "pending_for_maker", "pending_for_supervisor"]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # NEW: stage & category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True

"""

"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, integer ID on Checklist.category)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    # --------------------------
    # Checklist serialization (with submission filters only)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe ho gaya (category_id se).
        Yahan sirf submission-level filters (date/role/outcome/photos) lagenge.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "items": [],
        }

        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Summary (stage + category via queryset)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display
            "category_id": category_id,   # for actual filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True

"""
"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, integer ID on Checklist.category)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_room_name(self, room_id, token):
        room_id (Checklist.room_id) se human friendly room name laata hai
        jaise 'Living Room', 'Master Bedroom' etc. Project microservice se.
        if not room_id:
            return None

        # per-request cache so same room_id ke liye baar-baar HTTP call na ho
        if not hasattr(self, "_room_name_cache"):
            self._room_name_cache = {}

        cache = self._room_name_cache
        if room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            # NOTE: yaha endpoint apne project service ke hisaab se adjust karo
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                name = (
                    data.get("name")
                    or data.get("room_name")
                    or data.get("label")
                    or data.get("display_name")
                )
                cache[room_id] = name
                return name
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")

        cache[room_id] = None
        return None

    # --------------------------
    # Checklist serialization (with submission filters only)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe ho gaya (category_id se).
        Yahan sirf submission-level filters (date/role/outcome/photos) lagenge.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            # NEW: room info for PDF/UI, models/logic unchanged
            "room_id": checklist.room_id,
            "room_name": self._get_room_name(checklist.room_id, token),
            "items": [],
        }

        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Summary (stage + category via queryset)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display
            "category_id": category_id,   # for actual filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True
"""


# enwnewnew


import os
from datetime import datetime

import requests
try:
    import weasyprint
except Exception:
    weasyprint = None
from django.conf import settings
from django.template.loader import render_to_string
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Checklist, ChecklistItem, ChecklistItemSubmission, StageHistory


class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"
    FLAT_OVERVIEW_API = "https://konstruct.world/checklists/flat-overview"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response(
                {"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND
            )

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id is not None:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level)
        category_id = filters.get("category_id")
        if category_id is not None:
            # Checklist.category is IntegerField
            checklists = checklists.filter(category=category_id)
        else:
            # Optional fallback: if ?category=117 (numeric string), treat as ID
            category_label = filters.get("category")
            if category_label and category_label.isdigit():
                checklists = checklists.filter(category=int(category_label))

        # Prefetch to avoid N+1
        checklists = checklists.prefetch_related("items", "items__submissions")

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset + label) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id is not None:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # room name cache for this request
        self._room_cache = {}

        # 🔹 Build overview-type stats locally (rooms + questions matrix)
        rooms, questions = self._build_overview_from_checklists(
            checklists, token, filters
        )
        data["rooms"] = rooms
        data["questions"] = questions
        data["stage"] = (
            {"id": stage_id, "name": stage_name} if stage_id is not None else None
        )

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return (
            auth_header.split(" ")[1]
            if auth_header and " " in auth_header
            else auth_header
        )

    def _get_file_url(self, file_field):
        """
        Ensure all file/media URLs are absolute and contain /checklists/media/
        """
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(
            settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api"
        )
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(
                f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)"
            )
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/",
                headers=headers,
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/",
                headers=headers,
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = (
                    f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                )
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get("stage_name") or data.get("name") or f"Stage {stage_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_flat_overview(self, flat_id, token, filters):
        """
        (Currently unused) – Old helper to reuse /checklists/flat-overview/{flat_id}/
        Kept for reference; matrix is now built locally for full control.
        """
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        params = {}
        if filters.get("stage_id") is not None:
            params["stage_id"] = filters["stage_id"]
        if filters.get("category_id") is not None:
            params["category_id"] = filters["category_id"]
        elif filters.get("category"):
            params["category"] = filters["category"]

        try:
            resp = requests.get(
                f"{self.FLAT_OVERVIEW_API}/{flat_id}/",
                headers=headers,
                params=params,
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
            else:
                print(
                    f"[WARN] flat-overview {flat_id} returned {resp.status_code}: {resp.text[:200]}"
                )
        except Exception as e:
            print(f"[ERROR] flat-overview error for flat {flat_id}: {e}")

        return None

    # 🔹 resolve room_id → room_name using Projects API (same logic as FlatOverview)
    def _get_room_name(self, room_id, token, cache=None):
        """
        Room ka naam nikaalne ke liye helper.
        Room API typical response:
        {"id":195,"rooms":"Living-Dining","Project":103}
        """
        if not room_id:
            # Jis checklist ka room assign nahi hai -> overall flat
            return "Flat"

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                # 🔹 "rooms" field is the real label (Living-Dining, Bedroom, etc.)
                name = (
                    data.get("rooms")
                    or data.get("name")
                    or data.get("room_name")
                    or data.get("title")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Category helper
    # --------------------------

    def _item_matches_category(self, checklist, item, filters):
        """
        Category filter:
        - If no category filter is set → True
        - If category_id is provided → filter by that numeric id
        - If only category label is provided:
            * for text-based category fields, do case-insensitive label match
            * for purely integer-coded categories (your case), we **do not** hard-filter
              to avoid accidentally hiding everything; in that case we treat it like
              no filter unless the label itself is numeric.
        """
        if not filters:
            return True

        category_id = filters.get("category_id")
        category_label = (filters.get("category") or "").strip()

        # No category filter → allow all
        if category_id is None and not category_label:
            return True

        # 1) Numeric ID match (works for FK fields as well: category_id attribute)
        if category_id is not None:
            if getattr(checklist, "category_id", None) == category_id:
                return True
            if getattr(item, "category_id", None) == category_id:
                return True
            if getattr(checklist, "category", None) == category_id:
                return True
            if getattr(item, "category", None) == category_id:
                return True

        # 2) Label match
        if category_label:
            target = category_label.lower()
            candidates = []

            for obj in (item, checklist):
                if hasattr(obj, "category"):
                    candidates.append(getattr(obj, "category"))
                for attr in ("category_name", "category_label", "category_title"):
                    if hasattr(obj, attr):
                        candidates.append(getattr(obj, attr))

            # If all candidates are ints and label is non-numeric → cannot safely match.
            # Treat as "no filter" so that we don't drop everything.
            if (
                candidates
                and all(isinstance(v, int) for v in candidates)
                and not target.isdigit()
            ):
                return True

            # Normal text-based comparison (CharField / FK __str__)
            for val in candidates:
                if val is None:
                    continue
                val_str = str(val).strip()
                if not val_str:
                    continue
                if val_str.lower() == target:
                    return True

            # Fallback: if label itself is numeric, treat as ID
            if target.isdigit():
                try:
                    label_id = int(target)
                except ValueError:
                    label_id = None
                if label_id is not None:
                    if getattr(checklist, "category_id", None) == label_id:
                        return True
                    if getattr(item, "category_id", None) == label_id:
                        return True
                    if getattr(checklist, "category", None) == label_id:
                        return True
                    if getattr(item, "category", None) == label_id:
                        return True

        return False

    # --------------------------
    # Checklist serialization (with submission filters + category filter)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        """
        Category-wise filtering ab Checklist level pe DB se ho sakta hai (category_id se),
        plus yahan per-item category label filter bhi lagta hai.
        Yahan submission-level filters (date/role/outcome/photos) bhi lagte hain.
        """
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            room_name = self._get_room_name(
                room_id, token, cache=getattr(self, "_room_cache", None)
            )
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            # 🚩 Category filter (label + id)
            if not self._item_matches_category(checklist, item, filters):
                continue

            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(
                            sub.supervisor_id, token
                        ),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Overview matrix (local builder, respects filters)
    # --------------------------

    def _build_overview_from_checklists(self, checklists, token, filters=None):
        """
        Build `rooms` + `questions` matrix from Checklist + ChecklistItem.
        Respects:
          - stage/category via filtered queryset + _item_matches_category
          - submission filters via _submission_matches_filters
        """
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        rooms_set = set()
        questions_map = {}  # title -> row dict

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None)
            if not room_id:
                # Treat "no room" as "Flat" column.
                room_id = 0
            rooms_set.add(room_id)

            for item in checklist.items.all():
                # Category filter
                if not self._item_matches_category(checklist, item, filters):
                    continue

                # Submission-level filters
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = questions_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "cells": {},  # room_id -> cell dict
                    }
                    questions_map[title] = row

                outcome = self._map_status_to_outcome(item.status)

                # overall counts
                row["total_count"] += 1
                if outcome == "pass":
                    row["completed"] += 1
                elif outcome == "fail":
                    row["rejected"] += 1
                elif outcome == "rework":
                    # treat rework as pending in counts
                    row["pending"] += 1
                else:
                    row["pending"] += 1

                # per-room cell
                cell = row["cells"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells"][room_id] = cell

                cell["total"] += 1
                if outcome == "pass":
                    cell["completed"] += 1
                elif outcome == "fail":
                    cell["rejected"] += 1
                else:
                    cell["pending"] += 1

                # derive a simple cell status
                if cell["rejected"] > 0:
                    cell["status"] = "rejected"
                elif cell["pending"] > 0:
                    cell["status"] = "pending"
                elif cell["completed"] == cell["total"] and cell["total"] > 0:
                    cell["status"] = "completed"
                else:
                    cell["status"] = "pending"

        # Build rooms list (sorted by id) with names
        rooms = []
        cache = getattr(self, "_room_cache", None)
        for rid in sorted(rooms_set):
            name = self._get_room_name(rid, token, cache=cache)
            rooms.append({"id": rid, "name": name})

        # Build questions list with cells as list sorted by room_id
        questions = []
        for title, q in questions_map.items():
            cells = list(q["cells"].values())
            cells.sort(key=lambda c: c["room_id"])
            q["cells"] = cells
            questions.append(q)

        # Sort questions by title
        questions.sort(key=lambda x: x["title"].lower())
        return rooms, questions

    # --------------------------
    # Summary (stage + category via queryset + label)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        """
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
          - category label (via _item_matches_category)

        It is based on ChecklistItemSubmission statuses (like flat-overview):
          - total_checkpoints = total submissions
          - completed        = submissions with "pass" outcome
          - rejected         = submissions with "fail" outcome
          - pending          = everything else (created, rework, etc.)

        Submission-level filters (date/role/outcome/photos) are **not** applied here.
        """
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                if not self._item_matches_category(checklist, item, filters):
                    continue

                for sub in item.submissions.all():
                    total += 1
                    mapped = self._map_status_to_outcome(sub.status)
                    if mapped == "pass":
                        completed += 1
                    elif mapped == "fail":
                        rejected += 1
                    else:
                        pending += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = StageHistory.objects.filter(project=project_id, flat=flat_id).order_by(
            "-completed_at", "-started_at", "-id"
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        """
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        """
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,  # for display / label-filter
            "category_id": category_id,  # for DB-level filtering
        }

    def _map_status_to_outcome(self, status):
        """
        Convert raw status into one of: pass / fail / rework / pending
        """
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        """
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        """
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if (
            not from_date
            and not to_date
            and not role
            and not outcome
            and not with_photos
        ):
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id or sub.maker_remarks or sub.maker_at or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (sub.maker_media or sub.reviewer_photo or sub.inspector_photo):
                return False

        return True


"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"
    FLAT_OVERVIEW_API = "https://konstruct.world/checklists/flat-overview"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, if numeric ID provided)
        category_id = filters.get("category_id")
        if category_id:
            # If Checklist.category is a FK this will work (category_id)
            # If it's an IntegerField this also works.
            checklists = checklists.filter(category=category_id)

        # Prefetch to avoid N+1
        checklists = checklists.prefetch_related("items", "items__submissions")

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset + category label) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # room name cache for this request
        self._room_cache = {}

        # 🔹 Build overview-type stats locally (rooms + questions matrix)
        rooms, questions = self._build_overview_from_checklists(checklists, token, filters)
        data["rooms"] = rooms
        data["questions"] = questions
        data["stage"] = {"id": stage_id, "name": stage_name} if stage_id else None

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_flat_overview(self, flat_id, token, filters):
        (Currently unused) – Old helper to reuse /checklists/flat-overview/{flat_id}/
        Kept for reference; matrix is now built locally for full control.
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        params = {}
        if filters.get("stage_id"):
            params["stage_id"] = filters["stage_id"]
        if filters.get("category_id"):
            params["category_id"] = filters["category_id"]
        elif filters.get("category"):
            params["category"] = filters["category"]

        try:
            resp = requests.get(
                f"{self.FLAT_OVERVIEW_API}/{flat_id}/",
                headers=headers,
                params=params,
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
            else:
                print(
                    f"[WARN] flat-overview {flat_id} returned {resp.status_code}: {resp.text[:200]}"
                )
        except Exception as e:
            print(f"[ERROR] flat-overview error for flat {flat_id}: {e}")

        return None

    # 🔹 resolve room_id → room_name using Projects API (same logic as FlatOverview)
    def _get_room_name(self, room_id, token, cache=None):
        Room ka naam nikaalne ke liye helper.
        Room API typical response:
        {"id":195,"rooms":"Living-Dining","Project":103}
        if not room_id:
            # Jis checklist ka room assign nahi hai -> overall flat
            return "Flat"

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                # 🔹 "rooms" field is the real label (Living-Dining, Bedroom, etc.)
                name = (
                    data.get("rooms")
                    or data.get("name")
                    or data.get("room_name")
                    or data.get("title")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Category helper
    # --------------------------

    def _item_matches_category(self, checklist, item, filters):
        Category filter ko item/checklist par apply kare.
        - Agar koi category filter nahi hai → True
        - Supports:
            * category_id (numeric)
            * category label string (?category=MEP services),
              including FK objects whose __str__() is the label.
        if not filters:
            return True

        category_id = filters.get("category_id")
        category_label = (filters.get("category") or "").strip()

        # No category filter → sab allow
        if category_id is None and not category_label:
            return True

        # 1) Numeric ID match (works for FK fields as well: category_id attribute)
        if category_id is not None:
            # Checklist.category_id / item.category_id
            try:
                if getattr(checklist, "category_id", None) == category_id:
                    return True
            except Exception:
                pass
            try:
                if getattr(item, "category_id", None) == category_id:
                    return True
            except Exception:
                pass
            # Sometimes integer is stored directly on `category`
            try:
                if getattr(checklist, "category", None) == category_id:
                    return True
            except Exception:
                pass
            try:
                if getattr(item, "category", None) == category_id:
                    return True
            except Exception:
                pass

        # 2) Label match (case-insensitive). Works for:
        #    - CharField on `category`
        #    - ForeignKey where __str__ returns label ("MEP services")
        if category_label:
            target = category_label.lower()
            candidates = []

            for obj in (item, checklist):
                # Primary field
                if hasattr(obj, "category"):
                    candidates.append(getattr(obj, "category"))

                # Optional extra label attributes if you ever add them
                for attr in ("category_name", "category_label", "category_title"):
                    if hasattr(obj, attr):
                        candidates.append(getattr(obj, attr))

            for val in candidates:
                if val is None:
                    continue
                val_str = str(val).strip()
                if not val_str:
                    continue
                if val_str.lower() == target:
                    return True

        # No match
        return False

    # --------------------------
    # Checklist serialization (with submission filters + category filter)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe DB se ho sakta hai (category_id se),
        plus yahan per-item category label filter bhi lagta hai.
        Yahan submission-level filters (date/role/outcome/photos) bhi lagte hain.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            room_name = self._get_room_name(
                room_id, token, cache=getattr(self, "_room_cache", None)
            )
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            # 🚩 Category filter (label + id)
            if not self._item_matches_category(checklist, item, filters):
                continue

            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Overview matrix (local builder, respects filters)
    # --------------------------

    def _build_overview_from_checklists(self, checklists, token, filters=None):
        Build `rooms` + `questions` matrix from Checklist + ChecklistItem.
        Respects:
          - stage/category via filtered queryset + _item_matches_category
          - submission filters via _submission_matches_filters
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        rooms_set = set()
        questions_map = {}  # title -> row dict

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None)
            if not room_id:
                # You can decide whether to treat "no room" as "Flat" column.
                # Here we include it using id=0
                room_id = 0
            rooms_set.add(room_id)

            for item in checklist.items.all():
                # Category filter
                if not self._item_matches_category(checklist, item, filters):
                    continue

                # Submission-level filters
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = questions_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "cells": {},  # room_id -> cell dict
                    }
                    questions_map[title] = row

                outcome = self._map_status_to_outcome(item.status)

                # overall counts
                row["total_count"] += 1
                if outcome == "pass":
                    row["completed"] += 1
                elif outcome == "fail":
                    row["rejected"] += 1
                elif outcome == "rework":
                    # treat rework as pending in counts
                    row["pending"] += 1
                else:
                    row["pending"] += 1

                # per-room cell
                cell = row["cells"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells"][room_id] = cell

                cell["total"] += 1
                if outcome == "pass":
                    cell["completed"] += 1
                elif outcome == "fail":
                    cell["rejected"] += 1
                else:
                    cell["pending"] += 1

                # derive a simple cell status
                if cell["rejected"] > 0:
                    cell["status"] = "rejected"
                elif cell["pending"] > 0:
                    cell["status"] = "pending"
                elif cell["completed"] == cell["total"] and cell["total"] > 0:
                    cell["status"] = "completed"
                else:
                    cell["status"] = "pending"

        # Build rooms list (sorted by id) with names
        rooms = []
        cache = getattr(self, "_room_cache", None)
        for rid in sorted(rooms_set):
            name = self._get_room_name(rid, token, cache=cache)
            rooms.append({"id": rid, "name": name})

        # Build questions list with cells as list sorted by room_id
        questions = []
        for title, q in questions_map.items():
            cells = list(q["cells"].values())
            cells.sort(key=lambda c: c["room_id"])
            q["cells"] = cells
            questions.append(q)

        # Sort questions by title
        questions.sort(key=lambda x: x["title"].lower())
        return rooms, questions

    # --------------------------
    # Summary (stage + category via queryset + label)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
          - category label (via _item_matches_category)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                if not self._item_matches_category(checklist, item, filters):
                    continue

                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display / label-filter
            "category_id": category_id,   # for DB-level filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True


"""


"""



class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"
    FLAT_OVERVIEW_API = "https://konstruct.world/checklists/flat-overview"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, if numeric ID provided)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        # Prefetch to avoid N+1
        checklists = checklists.prefetch_related("items", "items__submissions")

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset + category label) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # room name cache for this request
        self._room_cache = {}

        # 🔹 Build overview-type stats locally (rooms + questions matrix)
        rooms, questions = self._build_overview_from_checklists(checklists, token, filters)
        data["rooms"] = rooms
        data["questions"] = questions
        data["stage"] = {"id": stage_id, "name": stage_name} if stage_id else None

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_flat_overview(self, flat_id, token, filters):
        (Currently unused) – Old helper to reuse /checklists/flat-overview/{flat_id}/
        Kept for reference; matrix is now built locally for full control.
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        params = {}
        if filters.get("stage_id"):
            params["stage_id"] = filters["stage_id"]
        if filters.get("category_id"):
            params["category_id"] = filters["category_id"]
        elif filters.get("category"):
            params["category"] = filters["category"]

        try:
            resp = requests.get(
                f"{self.FLAT_OVERVIEW_API}/{flat_id}/",
                headers=headers,
                params=params,
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
            else:
                print(
                    f"[WARN] flat-overview {flat_id} returned {resp.status_code}: {resp.text[:200]}"
                )
        except Exception as e:
            print(f"[ERROR] flat-overview error for flat {flat_id}: {e}")

        return None

    # 🔹 resolve room_id → room_name using Projects API (same logic as FlatOverview)
    def _get_room_name(self, room_id, token, cache=None):
        Room ka naam nikaalne ke liye helper.
        Room API typical response:
        {"id":195,"rooms":"Living-Dining","Project":103}
        if not room_id:
            # Jis checklist ka room assign nahi hai -> overall flat
            return "Flat"

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                # 🔹 "rooms" field is the real label (Living-Dining, Bedroom, etc.)
                name = (
                    data.get("rooms")
                    or data.get("name")
                    or data.get("room_name")
                    or data.get("title")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Category helper
    # --------------------------

    def _item_matches_category(self, checklist, item, filters):
        Category filter ko item/checklist par apply kare.
        - Agar koi category filter nahi hai → True
        - Supports:
            * category_id (numeric)
            * category label string (?category=MEP services)
        if not filters:
            return True

        category_id = filters.get("category_id")
        category_label = (filters.get("category") or "").strip()

        if category_id is None and not category_label:
            return True

        # 1) Numeric ID match
        if category_id is not None:
            try:
                if getattr(checklist, "category_id", None) == category_id:
                    return True
            except Exception:
                pass
            try:
                if getattr(checklist, "category", None) == category_id:
                    return True
            except Exception:
                pass
            try:
                if getattr(item, "category_id", None) == category_id:
                    return True
            except Exception:
                pass

        # 2) Label match (case-insensitive) on common attributes
        if category_label:
            target = category_label.lower()
            label_candidates = []

            for obj in (item, checklist):
                for attr in (
                    "category",
                    "category_name",
                    "category_label",
                    "category_title",
                ):
                    val = getattr(obj, attr, None)
                    if isinstance(val, str):
                        v = val.strip()
                        if v:
                            label_candidates.append(v)

            for lbl in label_candidates:
                if lbl.lower() == target:
                    return True

        # No match
        return False

    # --------------------------
    # Checklist serialization (with submission filters + category filter)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe DB se ho sakta hai (category_id se),
        plus yahan per-item category label filter bhi lagta hai.
        Yahan submission-level filters (date/role/outcome/photos) bhi lagte hain.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            room_name = self._get_room_name(
                room_id, token, cache=getattr(self, "_room_cache", None)
            )
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            # 🚩 Category filter (label + id)
            if not self._item_matches_category(checklist, item, filters):
                continue

            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Overview matrix (local builder, respects filters)
    # --------------------------

    def _build_overview_from_checklists(self, checklists, token, filters=None):
        Build `rooms` + `questions` matrix from Checklist + ChecklistItem.
        Respects:
          - stage/category via filtered queryset + _item_matches_category
          - submission filters via _submission_matches_filters
        Output format:

        rooms: [
          {"id": <room_id>, "name": "<Room Name>"},
          ...
        ]

        questions: [
          {
            "title": "<Question text>",
            "total_count": N,
            "pending": ...,
            "completed": ...,
            "rejected": ...,
            "cells": [
              {
                "room_id": <rid>,
                "total": ...,
                "pending": ...,
                "completed": ...,
                "rejected": ...,
                "status": "pending|completed|rejected|empty"
              },
              ...
            ]
          },
          ...
        ]
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        rooms_set = set()
        questions_map = {}  # title -> row dict

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None)
            if not room_id:
                # You can decide whether to treat "no room" as "Flat" column.
                # Here we include it using id=0
                room_id = 0
            rooms_set.add(room_id)

            for item in checklist.items.all():
                # Category filter
                if not self._item_matches_category(checklist, item, filters):
                    continue

                # Submission-level filters
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = questions_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "cells": {},  # room_id -> cell dict
                    }
                    questions_map[title] = row

                outcome = self._map_status_to_outcome(item.status)

                # overall counts
                row["total_count"] += 1
                if outcome == "pass":
                    row["completed"] += 1
                elif outcome == "fail":
                    row["rejected"] += 1
                elif outcome == "rework":
                    # treat rework as pending in counts
                    row["pending"] += 1
                else:
                    row["pending"] += 1

                # per-room cell
                cell = row["cells"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells"][room_id] = cell

                cell["total"] += 1
                if outcome == "pass":
                    cell["completed"] += 1
                elif outcome == "fail":
                    cell["rejected"] += 1
                else:
                    cell["pending"] += 1

                # derive a simple cell status
                if cell["rejected"] > 0:
                    cell["status"] = "rejected"
                elif cell["pending"] > 0:
                    cell["status"] = "pending"
                elif cell["completed"] == cell["total"] and cell["total"] > 0:
                    cell["status"] = "completed"
                else:
                    cell["status"] = "pending"

        # Build rooms list (sorted by id) with names
        rooms = []
        cache = getattr(self, "_room_cache", None)
        for rid in sorted(rooms_set):
            name = self._get_room_name(rid, token, cache=cache)
            rooms.append({"id": rid, "name": name})

        # Build questions list with cells as list sorted by room_id
        questions = []
        for title, q in questions_map.items():
            cells = list(q["cells"].values())
            cells.sort(key=lambda c: c["room_id"])
            q["cells"] = cells
            questions.append(q)

        # Sort questions by title
        questions.sort(key=lambda x: x["title"].lower())
        return rooms, questions

    # --------------------------
    # Summary (stage + category via queryset + label)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
          - category label (via _item_matches_category)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                if not self._item_matches_category(checklist, item, filters):
                    continue

                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display / label-filter
            "category_id": category_id,   # for DB-level filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True


"""


"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"
    FLAT_OVERVIEW_API = "https://konstruct.world/checklists/flat-overview"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, integer ID on Checklist.category)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        # Prefetch to avoid N+1
        checklists = checklists.prefetch_related("items", "items__submissions")

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # room name cache for this request
        self._room_cache = {}

        # 🔹 OVERVIEW-TYPE STATS: rooms + questions matrix (same as /flat-overview/)
        overview_data = self._get_flat_overview(flat_id, token, filters)

        if overview_data and overview_data.get("rooms") and overview_data.get("questions"):
            # ✅ Use existing flat-overview API output if it worked
            data["rooms"] = overview_data.get("rooms", [])
            data["questions"] = overview_data.get("questions", [])
            data["stage"] = overview_data.get("stage") or (
                {"id": stage_id, "name": stage_name} if stage_id else None
            )
        else:
            # 🔁 Fallback: build matrix from DB checklists directly
            rooms, questions = self._build_overview_from_checklists(checklists, token)
            data["rooms"] = rooms
            data["questions"] = questions
            data["stage"] = {"id": stage_id, "name": stage_name} if stage_id else None

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_flat_overview(self, flat_id, token, filters):
        Try to reuse existing /checklists/flat-overview/{flat_id}/
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        params = {}
        if filters.get("stage_id"):
            params["stage_id"] = filters["stage_id"]
        if filters.get("category"):
            params["category"] = filters["category"]

        try:
            resp = requests.get(
                f"{self.FLAT_OVERVIEW_API}/{flat_id}/",
                headers=headers,
                params=params,
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
            else:
                print(
                    f"[WARN] flat-overview {flat_id} returned {resp.status_code}: {resp.text[:200]}"
                )
        except Exception as e:
            print(f"[ERROR] flat-overview error for flat {flat_id}: {e}")

        return None

    # 🔹 resolve room_id → room_name using Projects API
    def _get_room_name(self, room_id, token, cache=None):
        if not room_id:
            return None

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                name = (
                    data.get("name")
                    or data.get("room_name")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Checklist serialization (with submission filters only)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe ho gaya (category_id se).
        Yahan sirf submission-level filters (date/role/outcome/photos) lagenge.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            room_name = self._get_room_name(
                room_id, token, cache=getattr(self, "_room_cache", None)
            )
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Overview matrix (fallback when flat-overview API not used)
    # --------------------------

    def _build_overview_from_checklists(self, checklists, token):
        Build `rooms` + `questions` matrix from Checklist + ChecklistItem
        when /flat-overview/ API is not available.
        rooms_set = set()
        questions_map = {}  # title -> {title, total_count, pending, completed, rejected, cells{room_id->...}}

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None)
            if not room_id:
                continue

            rooms_set.add(room_id)

            for item in checklist.items.all():
                title = item.title or ""
                if not title:
                    continue

                q = questions_map.get(title)
                if not q:
                    q = {
                        "title": title,
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "cells": {},
                    }
                    questions_map[title] = q

                outcome = self._map_status_to_outcome(item.status)

                # overall counts
                q["total_count"] += 1
                if outcome == "pass":
                    q["completed"] += 1
                elif outcome == "fail":
                    q["rejected"] += 1
                else:
                    q["pending"] += 1

                # per-room cell
                cell = q["cells"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": None,
                    }
                    q["cells"][room_id] = cell

                cell["total"] += 1
                if outcome == "pass":
                    cell["completed"] += 1
                elif outcome == "fail":
                    cell["rejected"] += 1
                else:
                    cell["pending"] += 1

                # derive a simple cell status
                if cell["rejected"] > 0:
                    cell["status"] = "rejected"
                elif cell["pending"] > 0:
                    cell["status"] = "pending"
                elif cell["completed"] == cell["total"]:
                    cell["status"] = "completed"
                else:
                    cell["status"] = "pending"

        # Build rooms list (sorted by id) with names
        rooms = []
        cache = getattr(self, "_room_cache", None)
        for rid in sorted(rooms_set):
            name = self._get_room_name(rid, token, cache=cache)
            rooms.append({"id": rid, "name": name})

        # Build questions list with cells as list sorted by room_id
        questions = []
        for title, q in questions_map.items():
            cells = list(q["cells"].values())
            cells.sort(key=lambda c: c["room_id"])
            q["cells"] = cells
            questions.append(q)

        # For consistency, sort questions by title
        questions.sort(key=lambda x: x["title"])
        return rooms, questions

    # --------------------------
    # Summary (stage + category via queryset)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display
            "category_id": category_id,   # for actual filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True

"""


"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    BASE_PROJECT_API = "https://konstruct.world/projects"
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"
    FLAT_OVERVIEW_API = "https://konstruct.world/checklists/flat-overview"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, integer ID on Checklist.category)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # 🔹 OVERVIEW-TYPE STATS: rooms + questions matrix (same as /flat-overview/)
        overview_data = self._get_flat_overview(flat_id, token, filters)
        if overview_data:
            data["rooms"] = overview_data.get("rooms", [])
            data["questions"] = overview_data.get("questions", [])
            data["stage"] = overview_data.get("stage")
        else:
            # fallback – structure same rakho
            data["rooms"] = []
            data["questions"] = []
            data["stage"] = {"id": stage_id, "name": stage_name} if stage_id else None

        # room name cache for this request (detail checklist part ke liye)
        self._room_cache = {}

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    def _get_flat_overview(self, flat_id, token, filters):
        Existing /checklists/flat-overview/{flat_id}/ ko call karke
        rooms + questions matrix le aata hai.
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        params = {}
        if filters.get("stage_id"):
            params["stage_id"] = filters["stage_id"]
        if filters.get("category"):
            params["category"] = filters["category"]

        try:
            resp = requests.get(
                f"{self.FLAT_OVERVIEW_API}/{flat_id}/",
                headers=headers,
                params=params,
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            print(f"[ERROR] flat-overview error: {e}")

        return None

    # 🔹 resolve room_id → room_name using Projects API
    def _get_room_name(self, room_id, token, cache=None):
        if not room_id:
            return None

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                name = (
                    data.get("name")
                    or data.get("room_name")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Checklist serialization (with submission filters only)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe ho gaya (category_id se).
        Yahan sirf submission-level filters (date/role/outcome/photos) lagenge.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            # self._room_cache set in get()
            room_name = self._get_room_name(room_id, token, cache=getattr(self, "_room_cache", None))
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Summary (stage + category via queryset)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display
            "category_id": category_id,   # for actual filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True
"""

"""

class FlatReportAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Project service base URL – read from settings (default local so flat-report works without env)
    BASE_PROJECT_API = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
    BASE_USER_API = "https://konstruct.world/users/users"
    BASE_STAGE_API = "https://konstruct.world/projects/stages"

    def get(self, request, flat_id):
        token = self._get_token(request)

        # 1) Read all filters (dates, role, outcome, photos, stage, category/category_id)
        filters = self._extract_filters(request)

        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---------- Base queryset ----------
        checklists = Checklist.objects.filter(flat_id=flat_id)

        # 🔸 Stage-wise filter (DB level)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔸 Category-wise filter (DB level, integer ID on Checklist.category)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        project_id = flat_data.get("project")
        true_level = self.get_true_level(project_id)

        # ---------- Completion banner (StageHistory) ----------
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # ---------- Summary (respects stage + category via queryset) ----------
        summary = self._build_summary(checklists, filters)

        # For filter-display in PDF
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        data = {
            "flat": flat_data,
            "summary": summary,
            "report_date": self._current_date(),
            "completion": completion,
            "filters": {
                "from_date": filters.get("from_date"),
                "to_date": filters.get("to_date"),
                "decision_role": filters.get("decision_role"),
                "outcome": filters.get("outcome"),
                "with_photos": filters.get("with_photos"),
                "stage_id": stage_id,
                "stage_name": stage_name,
                # For display only – category is text, category_id is numeric
                "category": filters.get("category"),
                "category_id": filters.get("category_id"),
            },
        }

        # room name cache for this request
        self._room_cache = {}

        # 2) Build stages/checklists with item + submission filters applied
        if true_level == "flat_level":
            stages = {}
            for checklist in checklists:
                sid = checklist.stage_id
                if not sid:
                    continue

                if sid not in stages:
                    s_name = self._get_stage_name(sid, token)
                    stages[sid] = {
                        "stage_id": sid,
                        "stage_name": s_name,
                        "checklists": [],
                    }

                checklist_data = self._serialize_checklist(checklist, token, filters)

                # Skip checklists that ended up empty after filters
                if checklist_data["items"]:
                    stages[sid]["checklists"].append(checklist_data)

            # Drop stages with no checklists
            non_empty_stages = [s for s in stages.values() if s["checklists"]]
            data["stages"] = sorted(non_empty_stages, key=lambda x: x["stage_id"])
        else:
            data["checklists"] = []
            for checklist in checklists:
                checklist_data = self._serialize_checklist(checklist, token, filters)
                if checklist_data["items"]:
                    data["checklists"].append(checklist_data)

        # 3) Generate PDF
        pdf_url = self._generate_pdf(flat_id, data)
        data["pdf_url"] = pdf_url
        return Response(data, status=status.HTTP_200_OK)

    # --------------------------
    # Helpers
    # --------------------------

    def get_true_level(self, project_id):
        TRANSFER_RULE_API = "https://konstruct.world/projects/transfer-rules/"
        try:
            resp = requests.get(TRANSFER_RULE_API, params={"project_id": project_id})
            if resp.status_code == 200 and resp.json():
                return resp.json()[0].get("true_level")
        except Exception as e:
            print(f"[ERROR] TransferRule error: {e}")
        return None

    def _get_token(self, request):
        auth_header = request.headers.get("Authorization")
        return auth_header.split(" ")[1] if auth_header and " " in auth_header else auth_header

    def _get_file_url(self, file_field):
        Ensure all file/media URLs are absolute and contain /checklists/media/
        if not file_field:
            return None

        file_str = str(file_field)

        # Already a full URL
        if file_str.startswith("http"):
            if "checklists/" not in file_str:
                return file_str.replace(
                    "https://konstruct.world/",
                    "https://konstruct.world/checklists/",
                )
            return file_str

        # Relative path → prefix with /checklists/media/
        return f"https://konstruct.world/checklists/media/{file_str}"

    def _get_flat_details(self, flat_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        base = getattr(settings, "PROJECT_SERVICE_API_BASE", "http://127.0.0.1:8002/api")
        base = (base or "").rstrip("/")
        flat_url = f"{base}/flats/{flat_id}/"
        flat_resp = requests.get(flat_url, headers=headers, timeout=10)
        if flat_resp.status_code != 200:
            print(f"[flat-report] Project service returned {flat_resp.status_code} for GET {flat_url} (ensure project service on 8002 and flat {flat_id} exists)")
            return None
        flat = flat_resp.json()

        # Resolve names
        if flat.get("project"):
            project_resp = requests.get(
                f"{self.BASE_PROJECT_API}/projects/{flat['project']}/", headers=headers
            )
            if project_resp.status_code == 200:
                flat["project_name"] = project_resp.json().get("name")

        if flat.get("building"):
            building_resp = requests.get(
                f"{self.BASE_PROJECT_API}/buildings/{flat['building']}/", headers=headers
            )
            if building_resp.status_code == 200:
                flat["building_name"] = building_resp.json().get("name")

        if flat.get("level"):
            level_resp = requests.get(
                f"{self.BASE_PROJECT_API}/levels/{flat['level']}/", headers=headers
            )
            if level_resp.status_code == 200:
                flat["level_name"] = level_resp.json().get("name")

        if flat.get("flattype"):
            ft_resp = requests.get(
                f"{self.BASE_PROJECT_API}/flattypes/{flat['flattype']}/", headers=headers
            )
            if ft_resp.status_code == 200:
                flat["flattype_name"] = ft_resp.json().get("type_name")

        return flat

    def _get_user_name(self, user_id, token):
        if not user_id:
            return None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(f"{self.BASE_USER_API}/{user_id}/", headers=headers)
            if resp.status_code == 200:
                user = resp.json()
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                return full_name or user.get("username")
        except Exception:
            pass
        return None

    def _get_stage_name(self, stage_id, token):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_STAGE_API}/{stage_id}/info/", headers=headers, timeout=5
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    data.get("stage_name")
                    or data.get("name")
                    or f"Stage {stage_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch stage name for {stage_id}: {e}")
        return f"Stage {stage_id}"

    # 🔹 NEW: resolve room_id → room_name using Projects API
    def _get_room_name(self, room_id, token, cache=None):
        if not room_id:
            return None

        if cache is not None and room_id in cache:
            return cache[room_id]

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        name = None
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                name = (
                    data.get("name")
                    or data.get("room_name")
                    or f"Room {room_id}"
                )
            else:
                name = f"Room {room_id}"
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")
            name = f"Room {room_id}"

        if cache is not None:
            cache[room_id] = name
        return name

    # --------------------------
    # Checklist serialization (with submission filters only)
    # --------------------------

    def _serialize_checklist(self, checklist, token, filters=None):
        Category-wise filtering ab Checklist level pe ho gaya (category_id se).
        Yahan sirf submission-level filters (date/role/outcome/photos) lagenge.
        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    filters.get("from_date_obj"),
                    filters.get("to_date_obj"),
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # 🔹 room_id + room_name resolve
        room_id = getattr(checklist, "room_id", None)
        room_name = None
        try:
            # self._room_cache set in get()
            room_name = self._get_room_name(room_id, token, cache=getattr(self, "_room_cache", None))
        except Exception:
            # best-effort; don't break report
            room_name = None

        checklist_data = {
            "id": checklist.id,
            "name": checklist.name,
            "is_user_generated": getattr(checklist, "user_generated", False),
            "room_id": room_id,
            "room_name": room_name,
            "items": [],
        }

        for item in checklist.items.all():
            submissions = []
            for sub in item.submissions.all():
                if not self._submission_matches_filters(sub, filters):
                    continue

                submissions.append(
                    {
                        "status": sub.status,
                        "maker_name": self._get_user_name(sub.maker_id, token),
                        "supervisor_name": self._get_user_name(sub.supervisor_id, token),
                        "checker_name": self._get_user_name(sub.checker_id, token),
                        "maker_remarks": sub.maker_remarks,
                        "supervisor_remarks": sub.supervisor_remarks,
                        "checker_remarks": sub.checker_remarks,
                        "remarks": sub.remarks,
                        "maker_at": sub.maker_at,
                        "supervised_at": sub.supervised_at,
                        "checked_at": sub.checked_at,
                        "maker_media": self._get_file_url(sub.maker_media),
                        "reviewer_photo": self._get_file_url(sub.reviewer_photo),
                        "inspector_photo": self._get_file_url(sub.inspector_photo),
                    }
                )

            # If we have submission-level filters and nothing matched,
            # hide this question completely.
            if has_sub_filters and not submissions:
                continue

            checklist_data["items"].append(
                {
                    "title": item.title,
                    "status": item.status,
                    "submissions": submissions,
                }
            )

        return checklist_data

    # --------------------------
    # Summary (stage + category via queryset)
    # --------------------------

    def _build_summary(self, checklists, filters=None):
        Summary respects:
          - stage_id (via filtered queryset)
          - category_id (via filtered queryset)
        It does NOT apply submission-level filters (date/role/outcome/photos).
        total = pending = completed = rejected = 0

        for checklist in checklists:
            for item in checklist.items.all():
                total += 1
                if item.status in [
                    "not_started",
                    "pending_for_maker",
                    "pending_for_supervisor",
                    "pending_for_inspector",
                    "tetmpory_inspctor",
                    "tetmpory_Maker",
                ]:
                    pending += 1
                elif item.status == "completed":
                    completed += 1
                elif str(item.status).startswith("rejected"):
                    rejected += 1

        return {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

    # --------------------------
    # PDF generator
    # --------------------------

    def _generate_pdf(self, flat_id, data):
        html = render_to_string("reports/flat_report.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT, f"reports/flat_{flat_id}_report.pdf"
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)
        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_report.pdf"

    def _current_date(self):
        return datetime.now().strftime("%d-%m-%Y")

    # --------------------------
    # StageHistory helpers
    # --------------------------

    def _get_flat_stagehistory(self, project_id, flat_id):
        qs = (
            StageHistory.objects.filter(project=project_id, flat=flat_id)
            .order_by("-completed_at", "-started_at", "-id")
        )
        return list(
            qs.values(
                "id",
                "status",
                "is_current",
                "completed_at",
                "completed_by",
                "completed_by_name",
                "crm_hoto",
                "crm_date",
                "crm_completed_by",
                "crm_completed_by_name",
                "stage",
                "phase_id",
            )
        )

    def _compute_completion_banner(self, sh_rows, token):
        if not sh_rows:
            return {"is_completed": False}

        completed_rows = [
            r for r in sh_rows if (r.get("status") or "").lower() == "completed"
        ]
        if not completed_rows:
            return {"is_completed": False}

        latest = completed_rows[0]

        completed_by_name = latest.get("completed_by_name")
        if not completed_by_name and latest.get("completed_by"):
            completed_by_name = self._get_user_name(latest["completed_by"], token)

        return {
            "is_completed": True,
            "stagehistory_id": latest["id"],
            "completed_by_name": completed_by_name,
            "completed_at": latest.get("completed_at"),
            "crm_hoto": bool(latest.get("crm_hoto")),
            "crm_date": latest.get("crm_date"),
            "crm_completed_by_name": latest.get("crm_completed_by_name"),
        }

    # --------------------------
    # Filter helpers
    # --------------------------

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _extract_filters(self, request):
        Read filters from query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&
         decision_role=maker|supervisor|checker&
         outcome=pass|fail|rework|pending&
         with_photos=true&
         stage_id=<id>&
         category=<string>&
         category_id=<int>
        params = getattr(request, "query_params", request.GET)

        from_date_str = params.get("from_date")
        to_date_str = params.get("to_date")
        decision_role = (params.get("decision_role") or "").lower().strip()
        outcome = (params.get("outcome") or "").lower().strip()
        with_photos_raw = params.get("with_photos")

        # Stage + Category
        stage_id_str = params.get("stage_id") or params.get("stage")
        category = (params.get("category") or "").strip()
        category_id_str = params.get("category_id")

        if decision_role not in ("maker", "supervisor", "checker"):
            decision_role = ""
        if outcome not in ("pass", "fail", "rework", "pending"):
            outcome = ""

        with_photos = False
        if isinstance(with_photos_raw, str):
            with_photos = with_photos_raw.lower() in ("1", "true", "yes", "on")
        elif with_photos_raw:
            with_photos = bool(with_photos_raw)

        # Parse stage_id → int
        stage_id = None
        if stage_id_str:
            try:
                stage_id = int(stage_id_str)
            except ValueError:
                stage_id = None

        # Parse category_id → int
        category_id = None
        if category_id_str:
            try:
                category_id = int(category_id_str)
            except ValueError:
                category_id = None

        return {
            "from_date": from_date_str,
            "to_date": to_date_str,
            "from_date_obj": self._parse_date(from_date_str),
            "to_date_obj": self._parse_date(to_date_str),
            "decision_role": decision_role,
            "outcome": outcome,
            "with_photos": with_photos,
            "stage_id": stage_id,
            "category": category,         # for display
            "category_id": category_id,   # for actual filtering
        }

    def _map_status_to_outcome(self, status):
        Convert raw status into one of: pass / fail / rework / pending
        s = (status or "").lower()

        if s in ("completed", "complete", "done"):
            return "pass"
        if "reject" in s or "fail" in s:
            return "fail"
        if "rework" in s or "work_in_progress" in s or "wip" in s:
            return "rework"
        # everything else → pending-ish
        return "pending"

    def _submission_matches_filters(self, sub, filters):
        Check if a ChecklistItemSubmission matches filter conditions.
        If no filters are actually set, this returns True.
        if not filters:
            return True

        from_date = filters.get("from_date_obj")
        to_date = filters.get("to_date_obj")
        role = filters.get("decision_role")
        outcome = filters.get("outcome")
        with_photos = filters.get("with_photos")

        # If no submission-level filters are set, always True
        if not from_date and not to_date and not role and not outcome and not with_photos:
            return True

        # --- Date filter: choose timestamp based on role, otherwise any available ---
        ts = None
        if role == "maker":
            ts = sub.maker_at
        elif role == "supervisor":
            ts = sub.supervised_at
        elif role == "checker":
            ts = sub.checked_at
        else:
            ts = sub.checked_at or sub.supervised_at or sub.maker_at

        if (from_date or to_date) and not ts:
            return False

        if ts is not None:
            ts_date = ts.date()
            if from_date and ts_date < from_date:
                return False
            if to_date and ts_date > to_date:
                return False

        # --- decision_role filter: require data for that role ---
        if role == "maker":
            if not (
                sub.maker_id
                or sub.maker_remarks
                or sub.maker_at
                or sub.maker_media
            ):
                return False
        elif role == "supervisor":
            if not (
                sub.supervisor_id
                or sub.supervisor_remarks
                or sub.supervised_at
                or sub.reviewer_photo
            ):
                return False
        elif role == "checker":
            if not (
                sub.checker_id
                or sub.checker_remarks
                or sub.checked_at
                or sub.inspector_photo
                or sub.status
            ):
                return False

        # --- outcome filter ---
        if outcome:
            mapped = self._map_status_to_outcome(sub.status)
            if mapped != outcome:
                return False

        # --- with_photos filter ---
        if with_photos:
            if not (
                sub.maker_media
                or sub.reviewer_photo
                or sub.inspector_photo
            ):
                return False

        return True

"""


"""

class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}/user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    def post(self, request):
        data = request.data
        user = request.user

        required_fields = [
            'flat_id', 'project_id', 'name', 'purpose_id'
        ]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400
            )

        flat_id = data['flat_id']
        project_id = data['project_id']

        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {"detail": f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} can create this checklist."},
                status=403
            )

        checklist_fields = {
            'name': data['name'],
            'description': data.get('description', ''),
            'status': data.get('status', 'not_started'),
            'project_id': project_id,
            'flat_id': flat_id,
            'user_generated_id': user.id,
            'purpose_id': data['purpose_id'],
            'phase_id': data.get('phase_id'),
            'stage_id': data.get('stage_id'),
            'category': data.get('category'),
            'category_level1': data.get('category_level1'),
            'category_level2': data.get('category_level2'),
            'category_level3': data.get('category_level3'),
            'category_level4': data.get('category_level4'),
            'category_level5': data.get('category_level5'),
            'category_level6': data.get('category_level6'),
            'remarks': data.get('remarks', ''),
        }

        items = data.get('items')
        if not items or not isinstance(items, list):
            return Response({"error": "At least one item (list) is required."}, status=400)

        for idx, item in enumerate(items):
            if not item.get('title'):
                return Response({"error": f"Item at index {idx} missing 'title'."}, status=400)
            options = item.get('options')
            if not options or not isinstance(options, list):
                return Response({"error": f"Item '{item.get('title', idx)}' must have at least one option."}, status=400)

        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get('title'),
                        description=item.get('description', ''),
                        status=item.get('status', 'not_started'),
                        ignore_now=item.get('ignore_now', False),
                        photo_required=item.get('photo_required', False)
                    )

                    for option in item['options']:
                        if not option.get('name'):
                            return Response(
                                {"error": f"Checklist item '{item.get('title')}' option missing 'name'."},
                                status=400
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get('name'),
                            choice=option.get('choice', 'P')
                        )

                # Set checklist status to work_in_progress and save
                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])

                for checklist_item in checklist.items.all():
                    # 1. Create the "rejected_by_checker" submission
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="rejected_by_checker",
                        checker_id=user.id,
                        checker_remarks=data.get("checker_remarks", ""),  # Optionally accept from data
                        checked_at=timezone.now(),
                        inspector_photo=request.FILES.get("inspector_photo"),
                        attempts=1
                    )
                    # 2. Create the new "created" submission (for maker, attempt=2)
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="created",
                        checker_id=user.id,
                        attempts=2
                    )
        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=500
            )

        return Response(
            {"message": "Checklist created successfully.", "checklist_id": checklist.id},
            status=201
        )

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(checklists, request, view=self)

        room_ids = set([c.room_id for c in paginated_checklists if c.room_id is not None])
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(f"https://{local}/projects/rooms/{room_id}", headers=headers, timeout=5)
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(lambda: {
            "room_id": None,
            "room_details": None,
            "checklists": []
        })

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data['items'] = []
            for item in items:
                item_data = ChecklistItemSerializer(item).data
                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data['options'] = ChecklistItemOptionSerializer(options, many=True).data
                submissions = ChecklistItemSubmission.objects.filter(checklist_item=item.id)
                item_data['submissions'] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data
                checklist_data['items'].append(item_data)
            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [room_data for room_data in grouped.values() if room_data["checklists"]]
        return paginator.get_paginated_response(response_data)

"""


"""

from collections import defaultdict

import requests
from django.db import transaction
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from rest_framework.pagination import LimitOffsetPagination

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)


class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}/user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    def post(self, request):
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        flat_id = data["flat_id"]
        project_id = data["project_id"]

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} can create this checklist."
                },
                status=403,
            )

        # ---------- Checklist base fields ----------
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            "status": data.get("status", "not_started"),
            "project_id": project_id,
            "flat_id": flat_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."}, status=400
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."}, status=400
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": f"Item '{item.get('title', idx)}' must have at least one option."
                    },
                    status=400,
                )

        # ---------- Creation + submissions ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        status=item.get("status", "not_started"),
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # 2) Checklist ko work_in_progress kar do
                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])

                # 3) Har item ke liye 2 submissions:
                #    - rejected_by_checker (attempt=1)
                #    - Pending for Maker   (attempt=2)
                checker_remarks = data.get("checker_remarks", "")
                inspector_photo = request.FILES.get("inspector_photo")

                for checklist_item in checklist.items.all():
                    # Item status -> Maker ke liye visible
                    checklist_item.status = "pending_for_maker"
                    checklist_item.save(update_fields=["status"])

                    # Old attempt: rejected by checker
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="rejected_by_checker",
                        checker_id=user.id,
                        checker_remarks=checker_remarks,
                        checked_at=timezone.now(),
                        inspector_photo=inspector_photo,
                        attempts=1,
                    )

                    # New attempt: Maker queue me dikhega
                    # NOTE: Status EXACTLY "Pending for Maker" hi rakha hai (choices me jo hai).
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="Pending for Maker",
                        maker_id=None,  # agar kisi specific maker ko assign karna ho to yahan ID do
                        attempts=2,
                    )

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=500,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=201,
        )

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = set(
            [c.room_id for c in paginated_checklists if c.room_id is not None]
        )
        room_details = {}
        for room_id in room_ids:
            try:
                # NOTE: assuming `local` defined somewhere in your settings/module
                room_resp = requests.get(
                    f"https://{local}/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions, many=True, context={"request": self.request}
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)





from collections import defaultdict

import requests
from django.db import transaction
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from rest_framework.pagination import LimitOffsetPagination

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)


class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Fix domain as per your env; currently pointing to main domain
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    # ------------------------ helpers ------------------------

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    # ------------------------ POST: create checklist ------------------------

    def post(self, request):
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        flat_id = data["flat_id"]
        project_id = data["project_id"]

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": (
                        f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} "
                        f"can create this checklist."
                    )
                },
                status=403,
            )

        # ---------- Checklist base fields ----------
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            "status": data.get("status", "not_started"),
            "project_id": project_id,
            "flat_id": flat_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."},
                status=400,
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."},
                    status=400,
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": (
                            f"Item '{item.get('title', idx)}' must have at least "
                            "one option."
                        )
                    },
                    status=400,
                )

        # ---------- Creation + submissions ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        # creator ne abhi tak fill nahi kiya, but we will
                        # immediately move to "pending_for_maker"
                        status=item.get("status", "not_started"),
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' "
                                f"option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # 2) Checklist ko immediately work_in_progress kar do
                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])

                # 3) Har item ke liye 2 submissions:
                #    - rejected_by_checker (attempt=1)
                #    - Pending for Maker   (attempt=2)
                checker_remarks = data.get("checker_remarks", "")
                inspector_photo = request.FILES.get("inspector_photo")

                for checklist_item in checklist.items.all():
                    # Item status -> maker ke queue me dikhane ke liye
                    checklist_item.status = "pending_for_maker"
                    checklist_item.save(update_fields=["status"])

                    # Old attempt: rejected by checker
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="rejected_by_checker",
                        checker_id=user.id,
                        checker_remarks=checker_remarks,
                        checked_at=timezone.now(),
                        inspector_photo=inspector_photo,
                        attempts=1,
                    )

                    # New attempt: Maker queue me dikhega
                    # NOTE: yahan status EXACTLY wohi rakho jo tumhari choices
                    # me hai (jaise "Pending for Maker").
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="Pending for Maker",
                        maker_id=None,  # agar kisi specific maker ko assign karna ho to yahan ID do
                        attempts=2,
                    )

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=500,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=201,
        )

    # ------------------------ (optional) GET helper ------------------------

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        (Currently not used by POST, but reusable if you add GET on this view.)
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = {
            c.room_id for c in paginated_checklists if c.room_id is not None
        }
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://konstruct.world/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(
                    checklist_item=item.id
                )
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions,
                    many=True,
                    context={"request": self.request},
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)


"""


from collections import defaultdict

import requests
from django.db import transaction
from django.utils import (
    timezone,
)  # (currently unused, but kept in case you log times later)

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from rest_framework.pagination import LimitOffsetPagination

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)

"""

class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Fix domain as per your env; currently pointing to main domain
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    # ------------------------ helpers ------------------------

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    # ------------------------ POST: create checklist ------------------------

    def post(self, request):
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        flat_id = data["flat_id"]
        project_id = data["project_id"]

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": (
                        f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} "
                        f"can create this checklist."
                    )
                },
                status=403,
            )

        # ---------- Checklist base fields ----------
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            "status": data.get("status", "not_started"),
            "project_id": project_id,
            "flat_id": flat_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."},
                status=400,
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."},
                    status=400,
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": (
                            f"Item '{item.get('title', idx)}' must have at least "
                            "one option."
                        )
                    },
                    status=400,
                )

        # ---------- Creation + submissions ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        # ✅ Directly checker queue flow: pending_for_inspector
                        status="pending_for_inspector",
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' "
                                f"option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # 2) Checklist ko work_in_progress kar do
                checklist.status = "work_in_progress"
                checklist.save(update_fields=["status"])

                # 3) ✅ Har item ke liye 1 hi submission:
                #    - status = "pending_checker"
                #    - checker_id = jisne checklist banaya
                checker_remarks = data.get("checker_remarks", "")  # optional
                inspector_photo = request.FILES.get("inspector_photo")

                for checklist_item in checklist.items.all():
                    # Ensure item status correct hai
                    checklist_item.status = "pending_for_inspector"
                    checklist_item.save(update_fields=["status"])

                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        status="pending_checker",
                        checker_id=user.id,
                        checker_remarks=checker_remarks,
                        inspector_photo=inspector_photo,
                        attempts=1,
                    )

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=500,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=201,
        )

    # ------------------------ (optional) GET helper ------------------------

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        (Currently not used by POST, but reusable if you add GET on this view.)
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = {
            c.room_id for c in paginated_checklists if c.room_id is not None
        }
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://konstruct.world/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(
                    checklist_item=item.id
                )
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions,
                    many=True,
                    context={"request": self.request},
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)


"""


from collections import defaultdict

import requests
from django.db import transaction

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from rest_framework.pagination import LimitOffsetPagination

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)

"""

class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Fix domain as per your env; currently pointing to main domain
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    # ------------------------ helpers ------------------------

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    # ------------------------ POST: create checklist ------------------------

    def post(self, request):
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        flat_id = data["flat_id"]
        project_id = data["project_id"]

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": (
                        f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} "
                        f"can create this checklist."
                    )
                },
                status=403,
            )

        # ---------- Checklist base fields ----------
        # ✅ Status hard-coded to "in_progress" (same as initializer flow)
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            "status": "in_progress",
            "project_id": project_id,
            "flat_id": flat_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."},
                status=400,
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."},
                    status=400,
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": (
                            f"Item '{item.get('title', idx)}' must have at least "
                            "one option."
                        )
                    },
                    status=400,
                )

        # ---------- Creation (no submissions here) ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        # ✅ Same as initializer: pending_for_inspector
                        status="pending_for_inspector",
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' "
                                f"option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # ✅ IMPORTANT:
                # No ChecklistItemSubmission created here.
                # Submissions will be created by the normal inspector/maker flow,
                # exactly like initializer-generated checklists.

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=500,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=201,
        )

    # ------------------------ (optional) GET helper ------------------------

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        (Currently not used by POST, but reusable if you add GET on this view.)
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = {
            c.room_id for c in paginated_checklists if c.room_id is not None
        }
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://konstruct.world/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(
                    checklist_item=item.id
                )
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions,
                    many=True,
                    context={"request": self.request},
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)


"""


# views.py

from collections import defaultdict

import requests
from django.db import transaction

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.views import APIView

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)

"""

class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Fix domain as per your env; currently pointing to main domain
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    # ------------------------ helpers ------------------------

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    # ------------------------ POST: create checklist ------------------------

    def post(self, request):
        CHECKER creates a user-generated checklist.

        Flow:
        - Only CHECKER can create.
        - Checklist.status      = in_progress
        - ChecklistItem.status  = pending_for_inspector
        - For EACH item, one ChecklistItemSubmission is created:
            - status      = pending_checker
            - checker_id  = current checker (creator)
        -> Isse checker ke "pending" queue me turant dikhega.
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        flat_id = data["flat_id"]
        project_id = data["project_id"]

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": (
                        f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} "
                        f"can create this checklist."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # ---------- Checklist base fields ----------
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            # ✅ Same as initializer: in_progress when created
            "status": "in_progress",
            "project_id": project_id,
            "flat_id": flat_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": (
                            f"Item '{item.get('title', idx)}' must have at least "
                            "one option."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ---------- Creation + initial submissions for CHECKER ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                created_items = []

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        # ✅ Same as initializer
                        status="pending_for_inspector",
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )
                    created_items.append(checklist_item)

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' "
                                f"option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # 2) Initial submissions so that CHECKER sees in his queue
                checker_remarks = data.get("checker_remarks", "")  # optional
                inspector_photo = request.FILES.get("inspector_photo")  # optional

                for checklist_item in created_items:
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        # 👇 yahi status tumhari checker queue filter karegi
                        status="pending_checker",
                        checker_id=user.id,  # jisne banaya wohi checker
                        checker_remarks=checker_remarks,
                        inspector_photo=inspector_photo,
                        attempts=1,
                    )

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=status.HTTP_201_CREATED,
        )

    # ------------------------ (optional) GET helper ------------------------

    def paginate_and_group(self, request, checklists, headers):
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        (Currently not used by POST, but reusable if you add GET on this view.)
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = {
            c.room_id for c in paginated_checklists if c.room_id is not None
        }
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://konstruct.world/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(
                    checklist_item=item.id
                )
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions,
                    many=True,
                    context={"request": self.request},
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)


"""
from collections import defaultdict

import requests
from django.db import transaction

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.views import APIView

from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
)
from .serializers import (
    ChecklistSerializer,
    ChecklistItemSerializer,
    ChecklistItemOptionSerializer,
    ChecklistItemSubmissionSerializer,
)


class UserGeneratedChecklist(APIView):
    permission_classes = [permissions.IsAuthenticated]

    # Fix domain as per your env; currently pointing to main domain
    BASE_ROLE_API = "https://konstruct.world/users/"
    ALLOWED_ROLES = ["CHECKER"]

    # ------------------------ helpers ------------------------

    def _safe_int(self, val):
        """Convert to int or return None (for blank/null)."""
        try:
            if val in (None, "", "null"):
                return None
            return int(val)
        except (TypeError, ValueError):
            return None

    def get_user_role(self, request, user_id, project_id):
        url = f"{self.BASE_ROLE_API}user-role-for-project/?user_id={user_id}&project_id={project_id}"
        headers = {}
        auth_header = request.headers.get("Authorization")
        if auth_header:
            headers["Authorization"] = auth_header
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("role")
        return None

    # ------------------------ POST: create checklist ------------------------

    def post(self, request):
        """
        CHECKER creates a user-generated checklist.

        Flow:
        - Only CHECKER can create.
        - Checklist.status      = in_progress
        - ChecklistItem.status  = pending_for_inspector
        - For EACH item, one ChecklistItemSubmission is created:
            - status      = pending_checker
            - checker_id  = current checker (creator)
        -> Isse checker ke "pending" queue me turant dikhega.
        """
        data = request.data
        user = request.user

        # ---------- Required field validation ----------
        required_fields = ["flat_id", "project_id", "name", "purpose_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]
        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Safely cast project/flat to int
        project_id = self._safe_int(data.get("project_id"))
        flat_id = self._safe_int(data.get("flat_id"))

        if not project_id or not flat_id:
            return Response(
                {"error": "project_id and flat_id must be valid integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---------- Location-related IDs (NEW) ----------
        room_id = self._safe_int(data.get("room_id"))
        building_id = self._safe_int(data.get("building_id"))
        zone_id = self._safe_int(data.get("zone_id"))
        subzone_id = self._safe_int(data.get("subzone_id"))
        level_id = self._safe_int(data.get("level_id"))

        # ---------- Role check (only CHECKER can create) ----------
        role = self.get_user_role(request, user.id, project_id)
        if not role or role.upper() not in self.ALLOWED_ROLES:
            return Response(
                {
                    "detail": (
                        f"Only users with roles: {', '.join(self.ALLOWED_ROLES)} "
                        f"can create this checklist."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # ---------- Checklist base fields ----------
        checklist_fields = {
            "name": data["name"],
            "description": data.get("description", ""),
            # ✅ Same as initializer: in_progress when created
            "status": "in_progress",
            "project_id": project_id,
            "flat_id": flat_id,
            # ✅ NEW: ye ab DB me save honge
            "room_id": room_id,
            "building_id": building_id,
            "zone_id": zone_id,
            "subzone_id": subzone_id,
            "level_id": level_id,
            "user_generated_id": user.id,
            "purpose_id": data["purpose_id"],
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks", ""),
        }

        # ---------- Items validation ----------
        items = data.get("items")
        if not items or not isinstance(items, list):
            return Response(
                {"error": "At least one item (list) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        for idx, item in enumerate(items):
            if not item.get("title"):
                return Response(
                    {"error": f"Item at index {idx} missing 'title'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            options = item.get("options")
            if not options or not isinstance(options, list):
                return Response(
                    {
                        "error": (
                            f"Item '{item.get('title', idx)}' must have at least "
                            "one option."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ---------- Creation + initial submissions for CHECKER ----------
        try:
            with transaction.atomic():
                checklist = Checklist.objects.create(**checklist_fields)

                created_items = []

                # 1) Create checklist items + options
                for item in items:
                    checklist_item = ChecklistItem.objects.create(
                        checklist=checklist,
                        title=item.get("title"),
                        description=item.get("description", ""),
                        # ✅ Same as initializer
                        status="pending_for_inspector",
                        ignore_now=item.get("ignore_now", False),
                        photo_required=item.get("photo_required", False),
                    )
                    created_items.append(checklist_item)

                    for option in item["options"]:
                        if not option.get("name"):
                            raise ValueError(
                                f"Checklist item '{item.get('title')}' "
                                f"option missing 'name'."
                            )
                        ChecklistItemOption.objects.create(
                            checklist_item=checklist_item,
                            name=option.get("name"),
                            choice=option.get("choice", "P"),
                        )

                # 2) Initial submissions so that CHECKER sees in his queue
                checker_remarks = data.get("checker_remarks", "")  # optional
                inspector_photo = request.FILES.get("inspector_photo")  # optional

                for checklist_item in created_items:
                    ChecklistItemSubmission.objects.create(
                        checklist_item=checklist_item,
                        # 👇 yahi status tumhari checker queue filter karegi
                        status="pending_checker",
                        checker_id=user.id,  # jisne banaya wohi checker
                        checker_remarks=checker_remarks,
                        inspector_photo=inspector_photo,
                        attempts=1,
                    )

        except Exception as e:
            return Response(
                {"error": f"Failed to create checklist: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "message": "Checklist created successfully.",
                "checklist_id": checklist.id,
            },
            status=status.HTTP_201_CREATED,
        )

    # ------------------------ (optional) GET helper ------------------------

    def paginate_and_group(self, request, checklists, headers):
        """
        Generic room-wise (RIS) grouping for checklists, with item and submission expansion.
        (Currently not used by POST, but reusable if you add GET on this view.)
        """
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginated_checklists = paginator.paginate_queryset(
            checklists, request, view=self
        )

        room_ids = {c.room_id for c in paginated_checklists if c.room_id is not None}
        room_details = {}
        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"https://konstruct.world/projects/rooms/{room_id}",
                    headers=headers,
                    timeout=5,
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        grouped = defaultdict(
            lambda: {
                "room_id": None,
                "room_details": None,
                "checklists": [],
            }
        )

        for checklist in paginated_checklists:
            room_id = checklist.room_id
            if room_id and room_id in room_details:
                grouped[room_id]["room_details"] = room_details[room_id]
            grouped[room_id]["room_id"] = room_id

            checklist_data = ChecklistSerializer(checklist).data
            items = ChecklistItem.objects.filter(checklist=checklist)
            checklist_data["items"] = []

            for item in items:
                item_data = ChecklistItemSerializer(item).data

                options = ChecklistItemOption.objects.filter(checklist_item=item.id)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                submissions = ChecklistItemSubmission.objects.filter(
                    checklist_item=item.id
                )
                item_data["submissions"] = ChecklistItemSubmissionSerializer(
                    submissions,
                    many=True,
                    context={"request": self.request},
                ).data

                checklist_data["items"].append(item_data)

            grouped[room_id]["checklists"].append(checklist_data)

        response_data = [
            room_data for room_data in grouped.values() if room_data["checklists"]
        ]
        return paginator.get_paginated_response(response_data)


"""

from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
import requests

# assuming these are already available in your file:
# from .models import Checklist, ChecklistItem, ChecklistItemOption
# local = ...


class CreateChecklistforUnit(APIView):
    permission_classes = [permissions.IsAuthenticated]
    UNIT_DETAILS_URL = f"https://{local}/projects/units-by-id/"

    def _parse_bool(self, val):
        Accepts: True/False, 1/0, "true"/"false", "yes"/"no", "on"/"off"
        if isinstance(val, bool):
            return val
        if val is None:
            return False
        if isinstance(val, (int, float)):
            return bool(val)
        if isinstance(val, str):
            v = val.strip().lower()
            return v in ("1", "true", "yes", "y", "t", "on")
        return False

    def post(self, request):
        data = request.data
        required_fields = ["name", "project_id", "created_by_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]

        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        user = request.user

        checklist_fields = {
            "name": data.get("name"),
            "description": data.get("description"),
            "status": data.get("status", "not_started"),
            "project_id": data.get("project_id"),
            "purpose_id": data.get("purpose_id"),
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks"),
            "created_by_id": user.id,
        }

        # -------------------------------
        # ✅ NEW: Tower-level mode
        # If ONLY building_id is provided, and for_units is false,
        # create ONE checklist on the tower (not distributed to units).
        # -------------------------------
        for_units = self._parse_bool(data.get("for_units"))

        is_building_only = (
            bool(data.get("building_id"))
            and not data.get("flat_id")
            and not data.get("unit_ids")
            and not data.get("zone_id")
            and not data.get("level_id")
            and not data.get("floor_id")
            and not data.get("subzone_id")
        )

        if is_building_only and not for_units:
            created_checklists = []
            try:
                with transaction.atomic():
                    fields = checklist_fields.copy()
                    fields["building_id"] = data.get("building_id")

                    # tower-level: no flat/room/location distribution
                    fields["flat_id"] = None
                    fields["room_id"] = None
                    fields["zone_id"] = None
                    fields["subzone_id"] = None
                    fields["level_id"] = None

                    checklist_instance = Checklist.objects.create(**fields)

                    for item in data.get("items", []):
                        checklist_item = ChecklistItem.objects.create(
                            checklist=checklist_instance,
                            title=item.get("title"),
                            description=item.get("description"),
                            status=item.get("status", "not_started"),
                            ignore_now=item.get("ignore_now", False),
                            photo_required=item.get("photo_required", False),
                        )

                        for option in item.get("options", []):
                            ChecklistItemOption.objects.create(
                                checklist_item=checklist_item,
                                name=option.get("name"),
                                choice=option.get("choice", "P"),
                            )

                    created_checklists.append(checklist_instance.id)

            except Exception as e:
                return Response(
                    {"error": f"Failed to create checklist for tower {data.get('building_id')}: {str(e)}"},
                    status=500,
                )

            return Response(
                {"message": "Checklists created successfully.", "checklist_ids": created_checklists},
                status=201,
            )

        # -------------------------------
        # ⬇️ OLD LOGIC (UNCHANGED)
        # -------------------------------
        unit_ids = []
        project_data = {}

        # Detect which unit_ids to process (flat, list, or hierarchy filter)
        if data.get("flat_id"):
            unit_ids = [data["flat_id"]]
        elif data.get("unit_ids"):
            unit_ids = data["unit_ids"]
        elif any(
            [
                data.get("zone_id"),
                data.get("building_id"),
                data.get("project_id"),
                data.get("level_id"),
                data.get("floor_id"),
                data.get("subzone_id"),
            ]
        ):
            params = {}
            if data.get("zone_id"):
                params["zone_id"] = data.get("zone_id")
            if data.get("building_id"):
                params["building_id"] = data.get("building_id")
            if data.get("project_id"):
                params["project_id"] = data.get("project_id")
            if data.get("level_id"):
                params["level_id"] = data.get("level_id")
            if data.get("floor_id"):
                params["level_id"] = data.get("floor_id")  # possible alias!
            if data.get("subzone_id"):
                params["subzone_id"] = data.get("subzone_id")

            try:
                headers = {}
                auth_header = request.headers.get("Authorization")
                if auth_header:
                    headers["Authorization"] = auth_header

                resp = requests.get(self.UNIT_DETAILS_URL, params=params, headers=headers)
                resp.raise_for_status()
                resp_data = resp.json()
                unit_ids = [unit["unit_id"] for unit in resp_data.get("units", [])]
                project_data = {
                    str(unit["unit_id"]): unit for unit in resp_data.get("units", [])
                }
            except Exception as e:
                return Response({"error": f"Failed to fetch units: {str(e)}"}, status=500)
        else:
            return Response(
                {"error": "No flat_id/unit_ids/zone/building/project/level/subzone provided."},
                status=400,
            )

        if not unit_ids:
            return Response({"error": "No unit ids found/provided."}, status=404)

        selected_room_ids = data.get("rooms", [])  # This can be empty list
        created_checklists = []

        for unit_id in unit_ids:
            # This flat_info (unit details) is required for hierarchy/room lookup
            flat_info = project_data.get(str(unit_id)) if project_data else None
            if not flat_info and not data.get("flat_id"):
                continue  # skip if not found in project_data (except direct flat_id create)

            allowed_room_ids = set()
            if flat_info and flat_info.get("rooms"):
                allowed_room_ids = set([r["id"] for r in flat_info["rooms"]])

            # Get all hierarchy info from flat_info if present, else None
            building_id = flat_info.get("building_id") if flat_info else None
            zone_id = flat_info.get("zone_id") if flat_info else None
            subzone_id = flat_info.get("subzone_id") if flat_info else None
            level_id = flat_info.get("level_id") if flat_info else None
            project_id = flat_info.get("project_id") if flat_info else data.get("project_id")

            # Determine target_room_ids:
            if selected_room_ids:
                # Filter to only valid rooms for this flat
                target_room_ids = [
                    int(rid)
                    for rid in selected_room_ids
                    if (not allowed_room_ids or int(rid) in allowed_room_ids)
                ]
            elif allowed_room_ids:
                # All rooms for this unit
                target_room_ids = list(allowed_room_ids)
            else:
                # No rooms at all: create checklist for flat without room
                target_room_ids = [None]

            for room_id in target_room_ids:
                try:
                    with transaction.atomic():
                        fields = checklist_fields.copy()
                        fields["flat_id"] = unit_id
                        fields["room_id"] = room_id
                        fields["building_id"] = building_id
                        fields["zone_id"] = zone_id
                        fields["subzone_id"] = subzone_id
                        fields["level_id"] = level_id
                        fields["project_id"] = project_id

                        checklist_instance = Checklist.objects.create(**fields)

                        for item in data.get("items", []):
                            checklist_item = ChecklistItem.objects.create(
                                checklist=checklist_instance,
                                title=item.get("title"),
                                description=item.get("description"),
                                status=item.get("status", "not_started"),
                                ignore_now=item.get("ignore_now", False),
                                photo_required=item.get("photo_required", False),
                            )

                            for option in item.get("options", []):
                                ChecklistItemOption.objects.create(
                                    checklist_item=checklist_item,
                                    name=option.get("name"),
                                    choice=option.get("choice", "P"),
                                )

                        created_checklists.append(checklist_instance.id)
                except Exception as e:
                    return Response(
                        {"error": f"Failed to create checklist for unit {unit_id}, room {room_id}: {str(e)}"},
                        status=500,
                    )

        return Response(
            {"message": "Checklists created successfully.", "checklist_ids": created_checklists},
            status=201,
        )

"""


class CreateChecklistforUnit(APIView):
    permission_classes = [permissions.IsAuthenticated]
    UNIT_DETAILS_URL = f"https://{local}/projects/units-by-id/"

    def post(self, request):
        data = request.data
        required_fields = ["name", "project_id", "created_by_id"]
        missing_fields = [field for field in required_fields if not data.get(field)]

        if missing_fields:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing_fields)}"},
                status=400,
            )

        user = request.user
        checklist_fields = {
            "name": data.get("name"),
            "description": data.get("description"),
            "status": data.get("status", "not_started"),
            "project_id": data.get("project_id"),
            "purpose_id": data.get("purpose_id"),
            "phase_id": data.get("phase_id"),
            "stage_id": data.get("stage_id"),
            "category": data.get("category"),
            "category_level1": data.get("category_level1"),
            "category_level2": data.get("category_level2"),
            "category_level3": data.get("category_level3"),
            "category_level4": data.get("category_level4"),
            "category_level5": data.get("category_level5"),
            "category_level6": data.get("category_level6"),
            "remarks": data.get("remarks"),
            "created_by_id": user.id,
        }

        unit_ids = []
        project_data = {}

        # Detect which unit_ids to process (flat, list, or hierarchy filter)
        if data.get("flat_id"):
            unit_ids = [data["flat_id"]]
        elif data.get("unit_ids"):
            unit_ids = data["unit_ids"]
        elif any(
            [
                data.get("zone_id"),
                data.get("building_id"),
                data.get("project_id"),
                data.get("level_id"),
                data.get("floor_id"),
                data.get("subzone_id"),
            ]
        ):
            params = {}
            if data.get("zone_id"):
                params["zone_id"] = data.get("zone_id")
            if data.get("building_id"):
                params["building_id"] = data.get("building_id")
            if data.get("project_id"):
                params["project_id"] = data.get("project_id")
            if data.get("level_id"):
                params["level_id"] = data.get("level_id")
            if data.get("floor_id"):
                params["level_id"] = data.get("floor_id")  # possible alias!
            if data.get("subzone_id"):
                params["subzone_id"] = data.get("subzone_id")

            try:
                headers = {}
                auth_header = request.headers.get("Authorization")
                if auth_header:
                    headers["Authorization"] = auth_header

                resp = requests.get(
                    self.UNIT_DETAILS_URL, params=params, headers=headers
                )
                resp.raise_for_status()
                resp_data = resp.json()
                unit_ids = [unit["unit_id"] for unit in resp_data.get("units", [])]
                project_data = {
                    str(unit["unit_id"]): unit for unit in resp_data.get("units", [])
                }
            except Exception as e:
                return Response(
                    {"error": f"Failed to fetch units: {str(e)}"}, status=500
                )
        else:
            return Response(
                {
                    "error": "No flat_id/unit_ids/zone/building/project/level/subzone provided."
                },
                status=400,
            )

        if not unit_ids:
            return Response({"error": "No unit ids found/provided."}, status=404)

        selected_room_ids = data.get("rooms", [])  # This can be empty list
        created_checklists = []

        for unit_id in unit_ids:
            # This flat_info (unit details) is required for hierarchy/room lookup
            flat_info = project_data.get(str(unit_id)) if project_data else None
            if not flat_info and not data.get("flat_id"):
                continue  # skip if not found in project_data (except direct flat_id create)

            allowed_room_ids = set()
            if flat_info and flat_info.get("rooms"):
                allowed_room_ids = set([r["id"] for r in flat_info["rooms"]])

            # Get all hierarchy info from flat_info if present, else None
            building_id = flat_info.get("building_id") if flat_info else None
            zone_id = flat_info.get("zone_id") if flat_info else None
            subzone_id = flat_info.get("subzone_id") if flat_info else None
            level_id = flat_info.get("level_id") if flat_info else None
            project_id = (
                flat_info.get("project_id") if flat_info else data.get("project_id")
            )

            # Determine target_room_ids:
            if selected_room_ids:
                # Filter to only valid rooms for this flat
                target_room_ids = [
                    int(rid)
                    for rid in selected_room_ids
                    if (not allowed_room_ids or int(rid) in allowed_room_ids)
                ]
            elif allowed_room_ids:
                # All rooms for this unit
                target_room_ids = list(allowed_room_ids)
            else:
                # No rooms at all: create checklist for flat without room
                target_room_ids = [None]

            for room_id in target_room_ids:
                try:
                    with transaction.atomic():
                        fields = checklist_fields.copy()
                        fields["flat_id"] = unit_id
                        fields["room_id"] = room_id
                        fields["building_id"] = building_id
                        fields["zone_id"] = zone_id
                        fields["subzone_id"] = subzone_id
                        fields["level_id"] = level_id
                        fields["project_id"] = project_id

                        checklist_instance = Checklist.objects.create(**fields)

                        for item in data.get("items", []):
                            checklist_item = ChecklistItem.objects.create(
                                checklist=checklist_instance,
                                title=item.get("title"),
                                description=item.get("description"),
                                status=item.get("status", "not_started"),
                                ignore_now=item.get("ignore_now", False),
                                photo_required=item.get("photo_required", False),
                            )

                            for option in item.get("options", []):
                                ChecklistItemOption.objects.create(
                                    checklist_item=checklist_item,
                                    name=option.get("name"),
                                    choice=option.get("choice", "P"),
                                )

                        created_checklists.append(checklist_instance.id)
                except Exception as e:
                    return Response(
                        {
                            "error": f"Failed to create checklist for unit {unit_id}, room {room_id}: {str(e)}"
                        },
                        status=500,
                    )

        return Response(
            {
                "message": "Checklists created successfully.",
                "checklist_ids": created_checklists,
            },
            status=201,
        )


class ChecklistRoleAnalyticsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.query_params.get("user_id") or request.user.id
        project_id = request.query_params.get("project_id")
        role = request.query_params.get("role")

        if not user_id or not project_id or not role:
            return Response(
                {"detail": "user_id, project_id, and role are required"}, status=400
            )

        try:
            role_upper = role.upper()
            if role_upper == "SUPERVISOR":
                data = get_supervisor_analytics(user_id, project_id)
            elif role_upper == "MAKER":
                data = get_maker_analytics(user_id, project_id)
            elif role_upper == "CHECKER":
                data = get_checker_analytics(user_id, project_id)
            elif role_upper == "INTIALIZER":
                data = get_intializer_analytics(user_id, project_id, request)
            else:
                return Response({"detail": f"Role '{role}' not supported"}, status=400)
        except Exception as e:
            print("Exception in ChecklistRoleAnalyticsAPIView:", str(e))
            traceback.print_exc()
            return Response(
                {"detail": "Internal Server Error", "error": str(e)}, status=500
            )

        return Response(data, status=200)


def get_intializer_analytics(user_id, project_id, request):
    USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    #  USER_SERVICE_URL = "https://{local}:8000/api/user-access/"
    token = None
    auth_header = request.headers.get("Authorization")
    if auth_header:
        token = auth_header.split(" ")[1] if " " in auth_header else auth_header
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = requests.get(
            USER_SERVICE_URL,
            params={"user_id": user_id, "project_id": project_id},
            timeout=5,
            headers=headers,
        )
        if resp.status_code != 200:
            return {"detail": "Could not fetch user access"}
        accesses = resp.json()
    except Exception as e:
        return {"detail": "User service error", "error": str(e)}

    q = Q()
    for access in accesses:
        cat_q = Q()
        if access.get("category"):
            cat_q &= Q(category=access["category"])
            for i in range(1, 7):
                key = f"CategoryLevel{i}"
                if access.get(key) is not None:
                    cat_q &= Q(**{f"category_level{i}": access[key]})
                else:
                    break

        loc_q = Q()
        if access.get("flat_id"):
            loc_q &= Q(flat_id=access["flat_id"])
        elif access.get("zone_id"):
            loc_q &= Q(zone_id=access["zone_id"])
        elif access.get("building_id"):
            loc_q &= Q(building_id=access["building_id"])

        q |= cat_q & loc_q

    checklists = Checklist.objects.filter(project_id=project_id)
    if q:
        checklists = checklists.filter(q).distinct()
    else:
        checklists = Checklist.objects.none()

    # Count how many can be initialized (status='not_started')
    not_started_count = checklists.filter(status="not_started").count()
    total_accessible = checklists.count()

    return {
        "not_started_count": not_started_count,
        "total_accessible_checklists": total_accessible,
    }


def get_supervisor_analytics(user_id, project_id):
    latest_submission_subq = (
        ChecklistItemSubmission.objects.filter(checklist_item=OuterRef("pk"))
        .order_by("-attempts", "-created_at")
        .values("id")[:1]
    )

    base_items = ChecklistItem.objects.filter(
        checklist__project_id=project_id, status="pending_for_supervisor"
    ).annotate(latest_submission_id=Subquery(latest_submission_subq))

    assigned_to_me_count = (
        base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__supervisor_id=user_id,
            submissions__status="pending_supervisor",
        )
        .distinct()
        .count()
    )

    available_for_me_count = (
        base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__supervisor_id__isnull=True,
            submissions__status="pending_supervisor",
        )
        .distinct()
        .count()
    )
    return {
        "pending_for_me_count": assigned_to_me_count,
        "available_for_me_count": available_for_me_count,
    }


def get_maker_analytics(user_id, project_id):
    from .models import ChecklistItem, ChecklistItemSubmission

    latest_submission_subq = (
        ChecklistItemSubmission.objects.filter(checklist_item=OuterRef("pk"))
        .order_by("-attempts", "-created_at")
        .values("id")[:1]
    )

    base_items = ChecklistItem.objects.filter(
        checklist__project_id=project_id, status="pending_for_maker"
    ).annotate(latest_submission_id=Subquery(latest_submission_subq))

    assigned_to_me_count = (
        base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__maker_id=user_id,
            submissions__status="created",
        )
        .distinct()
        .count()
    )

    available_for_me_count = (
        base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__maker_id__isnull=True,
            submissions__status="created",
        )
        .distinct()
        .count()
    )

    return {
        "assigned_to_me_count": assigned_to_me_count,
        "available_for_me_count": available_for_me_count,
    }


def get_checker_analytics(user_id, project_id):
    from .models import Checklist, ChecklistItem

    assigned_item_exists = ChecklistItem.objects.filter(
        checklist=OuterRef("pk"),
        status="pending_for_inspector",
        submissions__checker_id=user_id,
        submissions__status="pending_checker",
    )
    available_item_exists = ChecklistItem.objects.filter(
        checklist=OuterRef("pk"),
        status="pending_for_inspector",
        submissions__checker_id__isnull=True,
    )

    base_qs = Checklist.objects.filter(project_id=project_id)
    assigned_to_me_count = (
        base_qs.annotate(has_assigned=Exists(assigned_item_exists))
        .filter(has_assigned=True)
        .count()
    )

    available_for_me_count = (
        base_qs.annotate(has_available=Exists(available_item_exists))
        .filter(has_available=True)
        .count()
    )

    return {
        "assigned_to_me_count": assigned_to_me_count,
        "available_for_me_count": available_for_me_count,
    }


class ChecklistByCreatorAndProjectAPIView(APIView):
    """
    Get all checklists filtered by created_by_id and/or project_id.
    GET params: ?created_by_id=123&project_id=99
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        created_by_id = request.query_params.get("created_by_id")
        project_id = request.query_params.get("project_id")

        qs = Checklist.objects.all()
        if created_by_id:
            qs = qs.filter(created_by_id=created_by_id)
        if project_id:
            qs = qs.filter(project_id=project_id)

        serializer = ChecklistSerializer(qs, many=True)
        return Response(serializer.data, status=200)


class CHecklist_View_FOr_INtializer(APIView):
    permission_classes = [IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    # ROOM_SERVICE_URL = "https://konstruct.world/project/rooms/"
    USER_SERVICE_URL = f"http://{local}:8000/api/user-access/"
    ROOM_SERVICE_URL = f"http://{local}:8001/api/rooms/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")
        tower_id = request.query_params.get("tower_id")
        flat_id = request.query_params.get("flat_id")
        zone_id = request.query_params.get("zone_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header

        headers = {"Authorization": f"Bearer {token}"} if token else {}

        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        # Step 1: Filter by location
        checklist_filter = Q(project_id=project_id)

        if flat_id:
            checklist_filter &= Q(flat_id=flat_id)
        elif zone_id:
            checklist_filter &= Q(
                zone_id=zone_id, flat_id__isnull=True, room_id__isnull=True
            )
        elif tower_id:
            checklist_filter &= Q(
                building_id=tower_id,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )
        else:
            checklist_filter &= Q(
                building_id__isnull=True,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )

        checklists = Checklist.objects.filter(checklist_filter)

        category_filter = Q()
        for access in accesses:
            if access.get("category"):
                category_filter |= self.get_branch_q(access)

        if category_filter:
            checklists = checklists.filter(category_filter).distinct()
        else:
            checklists = Checklist.objects.none()

        # Step 3: Room enrichment
        room_ids = (
            checklists.values_list("room_id", flat=True)
            .distinct()
            .exclude(room_id__isnull=True)
        )
        room_details = {}

        for room_id in room_ids:
            try:
                room_resp = requests.get(
                    f"{self.ROOM_SERVICE_URL}{room_id}", headers=headers, timeout=5
                )
                if room_resp.status_code == 200:
                    room_details[room_id] = room_resp.json()
            except Exception:
                continue

        serialized_checklists = ChecklistSerializer(checklists, many=True).data

        grouped = defaultdict(lambda: {"room_id": None, "count": 0, "checklists": []})

        for checklist in serialized_checklists:
            room_id = checklist.get("room_id")

            if room_id and room_id in room_details:
                checklist["room_details"] = room_details[room_id]

            grouped[room_id]["room_id"] = room_id
            grouped[room_id]["checklists"].append(checklist)
            grouped[room_id]["count"] += 1

        response_data = list(grouped.values())
        return Response(response_data, status=200)


#
# class IntializeChechklistView(APIView):
#    def post(self, request, checklist_id):
#        try:
#            checklist = Checklist.objects.get(
#                id=checklist_id, status="not_started")
#        except Checklist.DoesNotExist:
#            return Response(
#                {"error": "Checklist not found or All ready Offered."},
#                status=status.HTTP_404_NOT_FOUND,
#            )
#
#        checklist.status = "in_progress"
#        checklist.save()
#
#        items_qs = checklist.items.filter(status="not_started")
#        updated_count = items_qs.update(status="pending_for_inspector")
#
#        return Response(
#            {
#                "checklist": ChecklistSerializer(checklist).data,
#                "items_updated_count": updated_count,
#            },
#            status=status.HTTP_200_OK,
#        )


class IntializeChechklistView(APIView):
    """
    Initialize Checklist (only when checklist.status == not_started)
    - checklist.status -> in_progress
    - checklist.initialized_at -> now (ONLY if field exists on model)
    - all items status not_started -> pending_for_inspector
    """

    def post(self, request, checklist_id):
        try:
            checklist = Checklist.objects.get(
                id=checklist_id,
                status="not_started",
                safety_template_id__isnull=True,
            )
        except Checklist.DoesNotExist:
            return Response(
                {"error": "Checklist not found or already offered/initialized."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ✅ store init time if you added this field on model
        # (safe: won't break if field not present)
        if hasattr(checklist, "initialized_at") and not getattr(
            checklist, "initialized_at", None
        ):
            checklist.initialized_at = timezone.now()

        checklist.status = "in_progress"
        checklist.save()

        # ✅ bulk update items
        items_qs = checklist.items.filter(status="not_started")
        updated_count = items_qs.update(status="pending_for_inspector")

        return Response(
            {
                "checklist": ChecklistSerializer(checklist).data,
                "items_updated_count": updated_count,
                "initialized_at": getattr(checklist, "initialized_at", None),
            },
            status=status.HTTP_200_OK,
        )


class CheckerInprogressAccessibleChecklists(APIView):
    permission_classes = [IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    USER_SERVICE_URL = "https://{local}:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")
        tower_id = request.query_params.get("tower_id")
        zone_id = request.query_params.get("zone_id")
        flat_id = request.query_params.get("flat_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        # Fetch user access
        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        # Build location + category access filter
        q = Q()
        for access in accesses:
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"category_level{i}": access[key]})
                    else:
                        break

            q |= cat_q

        checklist_filter = Q(project_id=project_id)
        if flat_id:
            checklist_filter &= Q(flat_id=flat_id)
        elif zone_id:
            checklist_filter &= Q(
                zone_id=zone_id, flat_id__isnull=True, room_id__isnull=True
            )
        elif tower_id:
            checklist_filter &= Q(
                building_id=tower_id,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )
        else:
            checklist_filter &= Q(
                building_id__isnull=True,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )

        base_qs = Checklist.objects.filter(checklist_filter)
        if q:
            base_qs = base_qs.filter(q).distinct()
        else:
            base_qs = Checklist.objects.none()

        # Annotate assignment state
        assigned_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_inspector",
            submissions__checker_id=user_id,
            submissions__status="pending_checker",
        )

        available_item_exists = ChecklistItem.objects.filter(
            checklist=OuterRef("pk"),
            status="pending_for_inspector",
            submissions__checker_id__isnull=True,
        )

        assigned_to_me = base_qs.annotate(
            has_assigned=Exists(assigned_item_exists)
        ).filter(has_assigned=True)

        available_for_me = base_qs.annotate(
            has_available=Exists(available_item_exists)
        ).filter(has_available=True)

        response = {
            "assigned_to_me": ChecklistWithItemsAndSubmissionsSerializer(
                assigned_to_me, many=True
            ).data,
            "available_for_me": ChecklistWithItemsAndSubmissionsSerializer(
                available_for_me, many=True
            ).data,
        }

        return Response(response, status=200)


class ChecklistItemsByChecklistAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, checklist_id):
        items = ChecklistItem.objects.filter(checklist_id=checklist_id)
        serializer = ChecklistItemSerializer(items, many=True)
        print(serializer.data, "this is data")
        return Response(serializer.data, status=status.HTTP_200_OK)


class PendingForMakerItemsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    USER_SERVICE_URL = "https://{local}:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")
        flat_id = request.query_params.get("flat_id")
        zone_id = request.query_params.get("zone_id")
        tower_id = request.query_params.get("tower_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        # Auth headers
        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            parts = auth_header.strip().split(" ")
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1]
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        # Fetch access from user service
        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        # Build category/location filter Q
        q = Q()
        for access in accesses:
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"category_level{i}": access[key]})
                    else:
                        break

            loc_q = Q()
            if access.get("flat_id"):
                loc_q &= Q(flat_id=access["flat_id"])
            elif access.get("zone_id"):
                loc_q &= Q(
                    zone_id=access["zone_id"],
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )
            elif access.get("building_id"):
                loc_q &= Q(
                    building_id=access["building_id"],
                    zone_id__isnull=True,
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )
            elif access.get("project_id"):
                loc_q &= Q(
                    building_id__isnull=True,
                    zone_id__isnull=True,
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )

            q |= cat_q & loc_q

        # Direct checklist filter from query params (UI)
        checklist_filter = Q(project_id=project_id)
        if flat_id:
            checklist_filter &= Q(flat_id=flat_id)
        elif zone_id:
            checklist_filter &= Q(
                zone_id=zone_id, flat_id__isnull=True, room_id__isnull=True
            )
        elif tower_id:
            checklist_filter &= Q(
                building_id=tower_id,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )
        else:
            checklist_filter &= Q(
                building_id__isnull=True,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )

        checklist_qs = Checklist.objects.filter(checklist_filter)
        if q:
            checklist_qs = checklist_qs.filter(q).distinct()
        else:
            checklist_qs = Checklist.objects.none()

        # Get latest submission per item
        latest_submission_subq = (
            ChecklistItemSubmission.objects.filter(checklist_item=OuterRef("pk"))
            .order_by("-attempts", "-created_at")
            .values("id")[:1]
        )

        base_items = ChecklistItem.objects.filter(
            checklist__in=checklist_qs, status="pending_for_maker"
        ).annotate(latest_submission_id=Subquery(latest_submission_subq))

        # Assigned to current maker
        rework_items = base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__maker_id=user_id,
            submissions__status="created",
        ).distinct()

        # Not yet assigned to any maker
        fresh_items = base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__maker_id__isnull=True,
            submissions__status="created",
        ).distinct()

        # Serialize items
        def serialize_items_with_submission(qs):
            out = []
            for item in qs:
                item_data = ChecklistItemSerializer(item).data
                latest_sub = (
                    ChecklistItemSubmission.objects.filter(checklist_item=item)
                    .order_by("-attempts", "-created_at")
                    .first()
                )

                item_data["latest_submission"] = (
                    ChecklistItemSubmissionSerializer(
                        latest_sub, context={"request": self.request}
                    ).data
                    if latest_sub
                    else None
                )
                out.append(item_data)
            return out

        response = {
            "assigned_to_me": serialize_items_with_submission(rework_items),
            "available_for_me": serialize_items_with_submission(fresh_items),
        }

        return Response(response, status=200)


class PendingForSupervisorItemsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    USER_SERVICE_URL = "https://{local}:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")
        flat_id = request.query_params.get("flat_id")
        zone_id = request.query_params.get("zone_id")
        tower_id = request.query_params.get("tower_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        # --- Fetch user access
        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        # --- Build Q filter based on user access
        q = Q()
        for access in accesses:
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"category_level{i}": access[key]})
                    else:
                        break

            loc_q = Q()
            if access.get("flat_id"):
                loc_q &= Q(flat_id=access["flat_id"])
            elif access.get("zone_id"):
                loc_q &= Q(
                    zone_id=access["zone_id"],
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )
            elif access.get("building_id"):
                loc_q &= Q(
                    building_id=access["building_id"],
                    zone_id__isnull=True,
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )
            elif access.get("project_id"):
                loc_q &= Q(
                    building_id__isnull=True,
                    zone_id__isnull=True,
                    flat_id__isnull=True,
                    room_id__isnull=True,
                )

            q |= cat_q & loc_q

        # --- User-applied filtering (UI dropdowns)
        checklist_filter = Q(project_id=project_id)
        if flat_id:
            checklist_filter &= Q(flat_id=flat_id)
        elif zone_id:
            checklist_filter &= Q(
                zone_id=zone_id, flat_id__isnull=True, room_id__isnull=True
            )
        elif tower_id:
            checklist_filter &= Q(
                building_id=tower_id,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )
        else:
            checklist_filter &= Q(
                building_id__isnull=True,
                zone_id__isnull=True,
                flat_id__isnull=True,
                room_id__isnull=True,
            )

        checklist_qs = Checklist.objects.filter(checklist_filter)
        if q:
            checklist_qs = checklist_qs.filter(q).distinct()
        else:
            checklist_qs = Checklist.objects.none()

        # --- Subquery to get latest submission
        latest_submission_subq = (
            ChecklistItemSubmission.objects.filter(checklist_item=OuterRef("pk"))
            .order_by("-attempts", "-created_at")
            .values("id")[:1]
        )

        base_items = ChecklistItem.objects.filter(
            checklist__in=checklist_qs, status="pending_for_supervisor"
        ).annotate(latest_submission_id=Subquery(latest_submission_subq))

        # Assigned to supervisor
        assigned_to_me = base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__supervisor_id=user_id,
            submissions__status="pending_supervisor",
        ).distinct()

        # Available for supervisor
        available_for_me = base_items.filter(
            submissions__id=F("latest_submission_id"),
            submissions__supervisor_id__isnull=True,
            submissions__status="pending_supervisor",
        ).distinct()

        # --- Serialize each item + its latest submission + options
        def serialize_items_with_details(qs):
            out = []
            for item in qs:
                item_data = ChecklistItemSerializer(item).data

                latest_sub = (
                    ChecklistItemSubmission.objects.filter(checklist_item=item)
                    .order_by("-attempts", "-created_at")
                    .first()
                )

                item_data["latest_submission"] = (
                    ChecklistItemSubmissionSerializer(latest_sub).data
                    if latest_sub
                    else None
                )

                options = ChecklistItemOption.objects.filter(checklist_item=item)
                item_data["options"] = ChecklistItemOptionSerializer(
                    options, many=True
                ).data

                out.append(item_data)
            return out

        response = {
            "pending_for_me": serialize_items_with_details(assigned_to_me),
            "available_for_me": serialize_items_with_details(available_for_me),
        }

        return Response(response, status=200)


class StartChecklistItemAPIView(APIView):
    def post(self, request, item_id):
        try:
            item = ChecklistItem.objects.get(id=item_id, status="NOT_STARTED")
        except ChecklistItem.DoesNotExist:
            return Response(
                {"error": "ChecklistItem not found or not in NOT_STARTED status."},
                status=404,
            )

        item.status = "IN_PROGRESS"
        item.save()

        # submission = ChecklistItemSubmission.objects.create(
        #     checklist_item=item,
        #     status='IN_PROGRESS',
        #     user=user_id
        # )

        return Response(
            {
                "item": ChecklistItemSerializer(item).data,
                # 'submission': ChecklistItemSubmissionSerializer(submission).data
            },
            status=201,
        )


# //////////////////////////////////////////////// SAFETY VIEWSETS ///////////////////////////////////////////////


class SafetyCategoryViewSet(viewsets.ModelViewSet):
    """
    CRUD for safety categories (SafetyCategory).
    Used in Safety Setup step 1 to manage category dropdown.
    """

    permission_classes = [permissions.IsAuthenticated]
    queryset = SafetyCategory.objects.all().order_by("name")
    serializer_class = SafetyCategorySerializer

    def get_queryset(self):
        """
        Optional filters:
        - org_id
        - project_id
        - active (true/false/1/0)
        """
        qs = super().get_queryset()
        request = self.request

        org_id = request.query_params.get("org_id") or None
        project_id = request.query_params.get("project_id") or None
        active = request.query_params.get("active")

        if org_id is not None and str(org_id).strip():
            qs = qs.filter(org_id=org_id)
        if project_id is not None and str(project_id).strip():
            qs = qs.filter(project_id=project_id)

        if active is not None and str(active).strip():
            val = str(active).lower()
            if val in ("1", "true", "yes"):
                qs = qs.filter(active=True)
            elif val in ("0", "false", "no"):
                qs = qs.filter(active=False)

        return qs

    def perform_create(self, serializer):
        # attach created_by_id from logged-in user if available
        user = self.request.user
        created_by_id = getattr(user, "id", None)
        serializer.save(created_by_id=created_by_id)


class SafetyChecklistTemplateViewSet(viewsets.ModelViewSet):
    """
    Manage safety checklist templates (SafetyChecklistTemplate) + their questions.

    - list: lightweight list (for dropdowns) with filters
    - retrieve: full template with nested questions
    - create: new version with nested questions (versioning logic is in serializer)
    """

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    queryset = (
        SafetyChecklistTemplate.objects.all()
        .select_related("category")
        .prefetch_related("questions", "header_fields")
    )

    def get_serializer_class(self):
        # Lightweight serializer for list, full serializer for others
        if self.action == "list":
            return SafetyChecklistTemplateListSerializer
        return SafetyChecklistTemplateSerializer

    def get_queryset(self):
        """
        Optional filters:
        - org_id
        - project_id
        - category (category id)
        - status (DRAFT/ACTIVE/ARCHIVED)
        - is_latest (true/false)
        """
        qs = super().get_queryset()
        request = self.request

        org_id = request.query_params.get("org_id") or None
        project_id = request.query_params.get("project_id") or None
        category_id = (request.query_params.get("category") or "").strip() or None
        status_param = (request.query_params.get("status") or "").strip() or None
        is_latest = request.query_params.get("is_latest")

        if org_id is not None and str(org_id).strip():
            qs = qs.filter(org_id=org_id)
        if project_id is not None and str(project_id).strip():
            qs = qs.filter(project_id=project_id)
        if category_id is not None and category_id:
            qs = qs.filter(category_id=category_id)
        if status_param is not None and status_param:
            qs = qs.filter(status=status_param)

        if is_latest is not None and str(is_latest).strip():
            val = str(is_latest).lower()
            if val in ("1", "true", "yes"):
                qs = qs.filter(is_latest=True)
            elif val in ("0", "false", "no"):
                qs = qs.filter(is_latest=False)

        return qs

    def _normalized_template_payload(self, request):
        payload = {}

        # copy all non-file fields as plain values
        for key in request.data.keys():
            payload[key] = request.data.get(key)

        # parse JSON-string fields sent via multipart/form-data
        for key in (
            "report_header_meta",
            "report_number_config",
            "report_layout",
            "header_fields",
            "questions",
            "flow_config",
        ):
            raw = payload.get(key)
            if isinstance(raw, str):
                try:
                    payload[key] = json.loads(raw)
                except Exception:
                    pass

        # attach uploaded files
        if "report_logo" in request.FILES:
            payload["report_logo"] = request.FILES.get("report_logo")

        if "report_logo_right" in request.FILES:
            payload["report_logo_right"] = request.FILES.get("report_logo_right")
            
        if "authorizer_signature" in request.FILES:
            payload["authorizer_signature"] = request.FILES.get("authorizer_signature")

        return payload

    def perform_create(self, serializer):
        """
        Attach created_by_id from logged-in user.
        Versioning + is_latest handling is inside the serializer.create().
        """
        user = self.request.user
        created_by_id = getattr(user, "id", None)
        serializer.save(created_by_id=created_by_id)

    def create(self, request, *args, **kwargs):
        payload = self._normalized_template_payload(request)

        serializer = self.get_serializer(data=payload)
        serializer.is_valid(raise_exception=True)

        user = request.user
        created_by_id = getattr(user, "id", None)
        template = serializer.save(created_by_id=created_by_id)
        
        # Process question images
        # The frontend sends them under keys like "question_{index}_images" where index is 0-based
        from .models import SafetyTemplateQuestionImage
        questions = template.questions.all()
        for q in questions:
            idx = q.order_index - 1
            images = request.FILES.getlist(f"question_{idx}_images")
            for img in images:
                SafetyTemplateQuestionImage.objects.create(question=q, image=img)

        headers = self.get_success_headers(serializer.data)
        # Return updated serializer data to include the saved images
        updated_serializer = self.get_serializer(template)
        return Response(
            updated_serializer.data, status=status.HTTP_201_CREATED, headers=headers
        )


class SafetyChecklistViewSet(
    viewsets.GenericViewSet,
    viewsets.mixins.CreateModelMixin,
    viewsets.mixins.RetrieveModelMixin,
    viewsets.mixins.ListModelMixin,
):
    """
    Safety checklist instances: Manager creates from template, assigns movement.
    Only operates on checklists with safety_template_id set. Does NOT affect legacy checklists.
    """

    permission_classes = [permissions.IsAuthenticated]
    queryset = Checklist.objects.filter(safety_template_id__isnull=False)
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    lookup_url_kwarg = "pk"

    def _request_user_id(self):
        return getattr(self.request.user, "id", None)

    # def _request_user_is_safety_officer(self):
    #     """
    #     Detect safety officer from:
    #     1. request.user.is_safetyOfficer
    #     2. SimpleJWT token payload
    #     3. dict auth payload
    #     """

    #     user = getattr(self.request, "user", None)

    #     direct = getattr(user, "is_safetyOfficer", None)
    #     if direct is not None:
    #         return bool(direct)

    #     auth_payload = getattr(self.request, "auth", None)

    #     # SimpleJWT AccessToken usually has .payload
    #     payload = getattr(auth_payload, "payload", None)

    #     if isinstance(payload, dict):
    #         return bool(
    #             payload.get("is_safetyOfficer")
    #             or payload.get("is_safety_officer")
    #         )

    #     # Some setups expose request.auth like dict/token object with .get()
    #     if hasattr(auth_payload, "get"):
    #         try:
    #             return bool(
    #                 auth_payload.get("is_safetyOfficer")
    #                 or auth_payload.get("is_safety_officer")
    #             )
    #         except Exception:
    #             pass

    #     if isinstance(auth_payload, dict):
    #         return bool(
    #             auth_payload.get("is_safetyOfficer")
    #             or auth_payload.get("is_safety_officer")
    #         )

    #     return False
    
    
    def _request_user_is_safety_officer(self):
        user = getattr(self.request, "user", None)

        direct = getattr(user, "is_safetyOfficer", None)
        if direct is not None:
            return bool(direct)

        payload = self._request_auth_payload()

        return bool(
            payload.get("is_safetyOfficer")
            or payload.get("is_safety_officer")
        )
    

    def _resolve_current_role(self, checklist, current):
        if current and getattr(current, "role", ""):
            return current.role

        if not current:
            return ""

        assignment = SafetyChecklistWorkflowAssignment.objects.filter(
            checklist=checklist,
            order_index=current.step_index,
        ).first()

        return assignment.role if assignment else ""

    def _can_user_act_on_current_step(self, checklist, current):
        """
        Specific user assignment:
        current.user_id == request.user.id

        Checker pool assignment:
        role=CHECKER and current.user_id is NULL and request user is safety officer.
        """
        user_id = self._request_user_id()
        if not user_id or not current:
            return False

        if current.user_id and int(current.user_id) == int(user_id):
            return True

        current_role = self._resolve_current_role(checklist, current)

        if (
            current_role == "CHECKER"
            and current.user_id is None
            and self._request_user_is_safety_officer()
        ):
            allowed_project_ids = self._request_user_project_ids()

            if allowed_project_ids and int(checklist.project_id) in allowed_project_ids:
                return True

            return False

        return False

    def _set_current_assignee_from_assignment(self, checklist, current, assignment):
        current.role = assignment.role
        current.user_id = assignment.user_id
        current.user_name = assignment.user_name or ""
        current.step_index = assignment.order_index
        current.save()

        checklist.assigned_checker_id = (
            assignment.user_id
            if assignment.role == "CHECKER" and assignment.user_id
            else None
        )
        checklist.save(update_fields=["assigned_checker_id"])

    def _set_current_assignee_to_specific_checker(self, checklist, current, checker_id):
        checker_assignment = (
            SafetyChecklistWorkflowAssignment.objects.filter(
                checklist=checklist,
                role="CHECKER",
            )
            .order_by("order_index")
            .first()
        )

        current.role = "CHECKER"
        current.user_id = checker_id
        current.user_name = f"User {checker_id}"

        if checker_assignment:
            current.step_index = checker_assignment.order_index

        current.save()

        checklist.assigned_checker_id = checker_id
        checklist.save(update_fields=["assigned_checker_id"])

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get("project_id")
        org_id = (self.request.query_params.get("org_id") or "").strip()
        assigned_to_me = self.request.query_params.get("assigned_to_me")

        # Enforce organization scoping for safety checklist listing/retrieval.
        # Without org_id, queryset would expose checklists across organizations.
        if self.action in ("list", "retrieve") and not org_id:
            return Checklist.objects.none()

        if project_id:
            qs = qs.filter(project_id=project_id)
        if org_id:
            qs = qs.filter(
                safety_template_id__in=SafetyChecklistTemplate.objects.filter(
                    org_id=org_id
                ).values_list("id", flat=True)
            )

        if assigned_to_me and str(assigned_to_me).lower() in ("1", "true", "yes"):
            user_id = getattr(self.request.user, "id", None)

            if user_id:
                is_safety_officer = self._request_user_is_safety_officer()
                print("SAFETY CHECKLIST ASSIGNED_TO_ME DEBUG:", {
                    "user_id": user_id,
                    "is_safety_officer": is_safety_officer,
                    "org_id": org_id,
                    "project_id": project_id,
                    "auth_type": type(getattr(self.request, "auth", None)).__name__,
                    "auth_payload": getattr(getattr(self.request, "auth", None), "payload", None),
                })

                assigned_filter = (
                    # Specific current assignee: Maker / Initializer / specific Checker
                    Q(safety_current_assignee__user_id=user_id)

                    # Maker should continue seeing own checklist even after it moves to checker pool
                    | Q(safety_workflow_assignments__user_id=user_id)

                    # Checker should see re-submitted checklist after maker sends fix back
                    | Q(
                        items__submissions__checker_id=user_id,
                        items__submissions__status="pending_checker",
                    )

                    # Checker should continue seeing rejected checklist while it is with Maker for rectification
                    | Q(
                        status="in_progress",
                        items__submissions__checker_id=user_id,
                        items__submissions__status="rejected_by_checker",
                    )

                    # Checker should see both approved completed and closed-with-reject checklists
                    | Q(
                        status__in=["completed", "closed_rejected"],
                        items__submissions__checker_id=user_id,
                    )
                )

                if is_safety_officer:
                    allowed_project_ids = self._request_user_project_ids()

                    if allowed_project_ids:
                        assigned_filter = assigned_filter | Q(
                            safety_current_assignee__role="CHECKER",
                            safety_current_assignee__user_id__isnull=True,
                            status="in_progress",
                            project_id__in=list(allowed_project_ids),
                        )

                qs = qs.filter(assigned_filter).distinct()

        status_param = self.request.query_params.get("status")
        if status_param:
            statuses = [s.strip() for s in str(status_param).split(",")]
            if statuses:
                qs = qs.filter(status__in=statuses)

        return (
            qs.select_related()
            .annotate(
                _safety_items_count=Count("items", distinct=True),
                _safety_maker_rejected_count=Count(
                    "items__submissions",
                    filter=Q(
                        items__submissions__status__in=[
                            "rejected_by_checker",
                            "rejected_by_supervisor",
                        ]
                    ),
                    distinct=True,
                ),
            )
            .prefetch_related("safety_workflow_assignments")
            .order_by("-created_at")
        )

    # HELPER
    
    def _latest_maker_answer_for_report_item(self, checklist, item_id):
        """
        Returns latest Maker answer for this checklist question from response logs.
        This is the source of truth for report Yes/No/N/A ticks.
        """
        log = (
            SafetyChecklistResponseLog.objects.filter(
                checklist=checklist,
                checklist_item_id=item_id,
                actor_role="MAKER",
            )
            .exclude(answer__isnull=True)
            .exclude(answer__exact="")
            .order_by("-round_no", "-created_at", "-id")
            .first()
        )

        return (log.answer or "").strip() if log else ""

    def _read_json_field(self, request, key, default):
        raw = request.data.get(key)
        if raw in (None, "", []):
            return default
        if isinstance(raw, (list, dict)):
            return raw
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except Exception:
                return default
        return default

    def _read_json_list_field(self, request, key):
        raw = request.data.get(key)
        if raw in (None, "", []):
            return []

        if isinstance(raw, list):
            return raw

        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, list) else []
            except Exception:
                return []

        return []

    def _read_submission_ids(self, request):
        if hasattr(request.data, "getlist"):
            vals = request.data.getlist("submission_ids")
            if vals:
                out = []
                for v in vals:
                    if str(v).isdigit():
                        out.append(int(v))
                if out:
                    return out

        raw = request.data.get("submission_ids")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = [raw]

        if not isinstance(raw, list):
            raw = []

        return [int(x) for x in raw if str(x).isdigit()]

    def _get_submission_file(self, request, prefix, submission_id):
        # backward-compatible: old style key still works
        explicit = request.FILES.get(f"{prefix}_{submission_id}")
        if explicit:
            return explicit
        return None

    def _build_same_key_file_map(self, request, entries, generic_key, prefixed_key):
        """
        Supports BOTH styles:
        1) maker_media_<submission_id> / reviewer_media_<submission_id>
        2) repeated same key: maker_media / reviewer_media
        mapped in the SAME ORDER as entries
        """
        file_map = {}
        ordered_ids = []

        for ent in entries or []:
            sid = ent.get("submission_id") if isinstance(ent, dict) else ent
            if str(sid).isdigit():
                sid = int(sid)
                ordered_ids.append(sid)

                explicit = request.FILES.get(f"{prefixed_key}_{sid}")
                if explicit:
                    file_map[sid] = explicit

        generic_files = (
            request.FILES.getlist(generic_key)
            if hasattr(request.FILES, "getlist")
            else []
        )
        remaining_ids = [sid for sid in ordered_ids if sid not in file_map]

        for sid, uploaded in zip(remaining_ids, generic_files):
            file_map[sid] = uploaded

        return file_map

    def _safety_detail_response(self, checklist, status_code=status.HTTP_200_OK):
        return Response(
            SafetyChecklistDetailSerializer(
                checklist, context={"request": self.request}
            ).data,
            status=status_code,
        )

    def _read_submissions_payload(self, request):
        payload = request.data.get("submissions")
        if payload in (None, "", []):
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, str):
            try:
                parsed = json.loads(payload)
            except Exception:
                return []
            return parsed if isinstance(parsed, list) else []
        return []


    def _request_auth_payload(self):
        auth_payload = getattr(self.request, "auth", None)

        payload = getattr(auth_payload, "payload", None)
        if isinstance(payload, dict):
            return payload

        if isinstance(auth_payload, dict):
            return auth_payload

        if hasattr(auth_payload, "get"):
            try:
                return {
                    "is_safetyOfficer": auth_payload.get("is_safetyOfficer"),
                    "is_safety_officer": auth_payload.get("is_safety_officer"),
                    "accesses": auth_payload.get("accesses"),
                }
            except Exception:
                return {}

        return {}
    
    
    # def _request_contractor_name(self):
    #     """
    #     Fallback contractor name when frontend does not send name_of_contractor.

    #     External maker:
    #     use contractor_name from token/user profile.

    #     Internal maker:
    #     normally frontend dropdown sends name_of_contractor.
    #     fallback uses org_name/company_name if available.
    #     """
    #     user = getattr(self.request, "user", None)

    #     direct_contractor = getattr(user, "contractor_name", None)
    #     if direct_contractor:
    #         return str(direct_contractor).strip()

    #     payload = self._request_auth_payload()

    #     contractor_name = (
    #         payload.get("contractor_name")
    #         or payload.get("name_of_contractor")
    #         or ""
    #     )

    #     if contractor_name:
    #         return str(contractor_name).strip()

    #     user_type = str(payload.get("user_type") or "").upper()

    #     if user_type == "INTERNAL":
    #         return str(
    #             payload.get("org_name")
    #             or payload.get("organization_name")
    #             or payload.get("company_name")
    #             or ""
    #         ).strip()

    #     return ""
    
    
    def _request_contractor_name(self):
        """
        Fallback contractor name for report header.

        External maker:
        use contractor_name from token/user.

        Internal maker:
        use org_name from token/user.
        If org_name is empty, return blank because ChecklistMicroService
        does not know organization name unless User Service provides it.
        """
        user = getattr(self.request, "user", None)
        payload = self._request_auth_payload()

        user_type = str(
            payload.get("user_type")
            or getattr(user, "user_type", "")
            or ""
        ).upper()

        contractor_name = str(
            payload.get("contractor_name")
            or payload.get("name_of_contractor")
            or getattr(user, "contractor_name", "")
            or ""
        ).strip()

        if user_type == "EXTERNAL" and contractor_name:
            return contractor_name

        org_name = str(
            payload.get("org_name")
            or payload.get("organization_name")
            or payload.get("company_name")
            or getattr(user, "org_name", "")
            or ""
        ).strip()

        if user_type == "INTERNAL" and org_name:
            return org_name

        # Last fallback only for external/old tokens
        if contractor_name:
            return contractor_name

        return ""


    def _set_date_of_inspection(self, checklist, value=None):
        """
        Sets report header date_of_inspection when checklist is approved/rejected.

        Stored in checklist.safety_report_meta so existing report generation
        automatically uses it.
        Format: DD-MM-YYYY
        """
        if value is None:
            value = timezone.localdate().strftime("%d-%m-%Y")

        meta = checklist.safety_report_meta or {}
        meta["date_of_inspection"] = value

        checklist.safety_report_meta = meta
        checklist.save(update_fields=["safety_report_meta"])




    def _request_user_project_ids(self):
        """
        Project ids where logged-in user has active access.
        Used to keep safety-officer pool project-specific.
        """
        payload = self._request_auth_payload()
        accesses = payload.get("accesses") or []

        project_ids = set()

        if isinstance(accesses, list):
            for access in accesses:
                if not isinstance(access, dict):
                    continue

                if access.get("active") is False:
                    continue

                project_id = access.get("project_id")

                if project_id:
                    try:
                        project_ids.add(int(project_id))
                    except Exception:
                        pass

        return project_ids


    def _save_signature_upload(self, checklist, field_name, uploaded_file):
        if not uploaded_file:
            return False
        field = getattr(checklist, field_name)
        if field:
            field.delete(save=False)
        ext = os.path.splitext(getattr(uploaded_file, "name", "") or "")[1] or ".png"
        field.save(f"{field_name}_{checklist.id}{ext}", uploaded_file, save=False)
        return True

    def _get_report_no_prefix(self, checklist):
        """
        Prefix source:
        1. template.report_header_meta.inspection_report_prefix
        2. backward compatibility: template.report_header_meta.inspection_report_no
        3. fallback old prefix without trailing number
        """
        default_prefix = "SAFETY-TEMPLATE"

        if not checklist.safety_template_id:
            return default_prefix

        try:
            template_obj = SafetyChecklistTemplate.objects.get(
                id=checklist.safety_template_id
            )
        except SafetyChecklistTemplate.DoesNotExist:
            return default_prefix

        meta = template_obj.report_header_meta or {}

        prefix = (
            meta.get("inspection_report_prefix")
            or meta.get("inspection_report_no")
            or default_prefix
        )

        prefix = str(prefix or "").strip()

        # Remove trailing dash if user entered ADL-NEST-AC-
        prefix = prefix.rstrip("-").strip()

        return prefix or default_prefix


    # def _next_safety_report_no(self, checklist):
    #     """
    #     Generate stable inspection report number.

    #     Example:
    #     Prefix = ADL-NEST-AC
    #     First checklist from same template = ADL-NEST-AC-01
    #     Second checklist from same template = ADL-NEST-AC-02

    #     Uses sequence table to avoid duplicate numbers.
    #     """
    #     if checklist.safety_report_no:
    #         return checklist.safety_report_no

    #     prefix = self._get_report_no_prefix(checklist)
    #     template_id = checklist.safety_template_id or 0

    #     with transaction.atomic():
    #         sequence, _ = SafetyReportNumberSequence.objects.select_for_update().get_or_create(
    #             template_id=template_id,
    #             prefix=prefix,
    #             defaults={"last_number": 0},
    #         )

    #         sequence.last_number += 1
    #         sequence.save(update_fields=["last_number", "updated_at"])

    #         report_no = f"{prefix}-{sequence.last_number:02d}"

    #         checklist.safety_report_no = report_no
    #         checklist.save(update_fields=["safety_report_no"])

    #     return report_no
    
    
    def _next_safety_report_no(self, checklist):
        return SafetyReportHeaderService.assign_report_number(checklist)
    
    

    # def _build_safety_report_meta(self, checklist, request):
    #     """
    #     Final per-checklist report meta.
    #     Template meta = base defaults
    #     Checklist.safety_report_meta = editable overrides
    #     """
    #     template_obj = None
    #     if checklist.safety_template_id:
    #         try:
    #             template_obj = SafetyChecklistTemplate.objects.get(
    #                 id=checklist.safety_template_id
    #             )
    #         except SafetyChecklistTemplate.DoesNotExist:
    #             template_obj = None

    #     base_meta = {}
    #     if template_obj and template_obj.report_header_meta:
    #         base_meta = dict(template_obj.report_header_meta or {})

    #     saved_meta = dict(getattr(checklist, "safety_report_meta", {}) or {})

    #     checklist_created_date = (
    #         checklist.created_at.strftime("%d-%m-%Y") if checklist.created_at else ""
    #     )

    #     template_issued_date = str(base_meta.get("issued_date") or "").strip()
        
    #     report_no = self._next_safety_report_no(checklist)

    #     project_name = base_meta.get("project") or ""
    #     project_id = checklist.project_id

    #     if project_id and not project_name:
    #         try:
    #             base = getattr(
    #                 settings,
    #                 "PROJECT_SERVICE_API_BASE",
    #                 "http://127.0.0.1:8002/api",
    #             ).rstrip("/")
    #             url = f"{base}/projects/{project_id}/"
    #             headers = {"Authorization": f"Bearer {request.auth}"}
    #             resp = requests.get(url, headers=headers, timeout=5)
    #             if resp.status_code == 200:
    #                 data = resp.json() or {}
    #                 project_name = data.get("name") or data.get("project_name") or ""
    #         except Exception:
    #             project_name = ""

    #     if not project_name and checklist.project_id:
    #         project_name = f"Project {checklist.project_id}"

    #     final_meta = {
    #         "format_no": base_meta.get("format_no", ""),
    #         "revision_no": "R01",
    #         "issued_date": (
    #             saved_meta.get("issued_date")
    #             or template_issued_date
    #             or ""
    #         ),
    #         "revision_date": (
    #             saved_meta.get("revision_date")
    #             or base_meta.get("revision_date")
    #             or ""
    #         ),
    #         "project": project_name,
    #         "inspection_report_no": report_no,
    #         "name_of_contractor": saved_meta.get(
    #             "name_of_contractor", base_meta.get("name_of_contractor", "")
    #         ),
    #         "date_of_inspection": (
    #             saved_meta.get("date_of_inspection")
    #             or base_meta.get("date_of_inspection")
    #             or checklist_created_date
    #         ),
    #         "make_model": saved_meta.get("make_model", base_meta.get("make_model", "")),
    #         "identification_no": saved_meta.get(
    #             "identification_no", base_meta.get("identification_no", "")
    #         ),
    #         "location": saved_meta.get("location", base_meta.get("location", "")),
    #         "name_of_operator": saved_meta.get(
    #             "name_of_operator", base_meta.get("name_of_operator", "")
    #         ),
    #     }
    #     return final_meta
    
    
    
    def _build_safety_report_meta(self, checklist, request):
        return SafetyReportHeaderService.resolve_values(
            checklist,
            request=request,
        )["meta"]
    


    def _clean_media_path_for_pdf(self, file_or_path):
        """
        Convert saved media paths like:
        media/maker_media/a.jpg
        /media/maker_media/a.jpg
        /checklist/media/maker_media/a.jpg
        maker_media/a.jpg

        into storage-relative path:
        maker_media/a.jpg
        """
        if not file_or_path:
            return ""

        raw_path = getattr(file_or_path, "name", None) or str(file_or_path or "")
        raw_path = raw_path.strip()

        if not raw_path:
            return ""

        if raw_path.startswith("http://") or raw_path.startswith("https://"):
            return raw_path

        if raw_path.startswith("file://"):
            return raw_path

        clean_path = raw_path.lstrip("/")

        media_url = str(getattr(settings, "MEDIA_URL", "/media/")).strip("/")

        if media_url and clean_path.startswith(media_url + "/"):
            clean_path = clean_path[len(media_url) + 1 :]

        if clean_path.startswith("media/"):
            clean_path = clean_path[len("media/") :]

        if clean_path.startswith("checklist/media/"):
            clean_path = clean_path[len("checklist/media/") :]

        return clean_path


    def _build_public_media_url_for_pdf(self, clean_path):
        """
        Build absolute public media URL for PDF rendering.
        Example:
        maker_media/a.jpg
        -> https://konstruct.world/checklist/media/maker_media/a.jpg
        """
        if not clean_path:
            return ""

        if clean_path.startswith("http://") or clean_path.startswith("https://"):
            return clean_path

        public_base_url = getattr(settings, "CHECKLIST_PUBLIC_BASE_URL", "").strip()
        media_url = getattr(settings, "MEDIA_URL", "/media/")

        public_path = media_url.rstrip("/") + "/" + clean_path.lstrip("/")

        if public_base_url:
            return urljoin(public_base_url.rstrip("/") + "/", public_path.lstrip("/"))

        request = getattr(self, "request", None)
        if request:
            return request.build_absolute_uri(public_path)

        return public_path


    def _pdf_image_src(self, file_or_path):
        """
        PDF-safe image source.

        Priority:
        1. Use local file path if file exists on backend server.
        2. Otherwise use public absolute URL.
        """
        if not file_or_path:
            return ""

        try:
            field_path = getattr(file_or_path, "path", None)
            if field_path and os.path.exists(field_path):
                return Path(field_path).as_uri()
        except Exception:
            pass

        try:
            field_url = getattr(file_or_path, "url", None)
        except Exception:
            field_url = None

        if field_url:
            if field_url.startswith("http://") or field_url.startswith("https://"):
                return field_url

            clean_from_url = self._clean_media_path_for_pdf(field_url)
            return self._build_public_media_url_for_pdf(clean_from_url)

        clean_path = self._clean_media_path_for_pdf(file_or_path)

        if not clean_path:
            return ""

        if clean_path.startswith("http://") or clean_path.startswith("https://"):
            return clean_path

        if clean_path.startswith("file://"):
            return clean_path

        abs_path = os.path.join(settings.MEDIA_ROOT, clean_path)

        if os.path.exists(abs_path):
            return Path(abs_path).as_uri()

        return self._build_public_media_url_for_pdf(clean_path)

    def _get_runtime_state(self, checklist):
        state, _ = SafetyChecklistRuntimeState.objects.get_or_create(
            checklist=checklist,
            defaults={
                "approval_mode": "TILL_APPROVED",
                "max_review_rounds": None,
                "completed_review_rounds": 0,
                "current_round": 1,
            },
        )
        return state


    def _record_checker_review_round(self, checklist):
        state = self._get_runtime_state(checklist)

        state.completed_review_rounds += 1
        state.current_round = state.completed_review_rounds + 1
        state.last_reviewed_at = timezone.now()
        state.save(
            update_fields=[
                "completed_review_rounds",
                "current_round",
                "last_reviewed_at",
                "updated_at",
            ]
        )

        return state


    def _has_reached_max_review_rounds(self, checklist):
        state = self._get_runtime_state(checklist)

        if state.approval_mode != "COUNT":
            return False

        max_rounds = int(state.max_review_rounds or 1)

        return state.completed_review_rounds >= max_rounds


    def _close_checklist_after_max_rounds(self, checklist, current):
        state = self._get_runtime_state(checklist)

        checklist.status = "closed_rejected"
        checklist.assigned_checker_id = None
        checklist.save(update_fields=["status", "assigned_checker_id"])

        state.is_closed = True
        state.closed_reason = "Maximum review rounds reached with unresolved rejection."
        state.closed_at = timezone.now()
        state.save(
            update_fields=[
                "is_closed",
                "closed_reason",
                "closed_at",
                "updated_at",
            ]
        )

        current.role = ""
        current.user_id = None
        current.user_name = "Closed"
        current.save(update_fields=["role", "user_id", "user_name"])


    def _request_user_display_name(self):
        """
        Returns actual logged-in user's display name.
        Important for checker pool flow because current.user_name = Safety Officer Pool.
        """
        user = getattr(self.request, "user", None)

        if user:
            try:
                full_name = user.get_full_name()
            except Exception:
                full_name = ""

            name = (
                full_name
                or getattr(user, "first_name", "")
                or getattr(user, "username", "")
                or ""
            )

            if name:
                return str(name).strip()

        auth_payload = getattr(self.request, "auth", None)
        payload = getattr(auth_payload, "payload", None)

        if not isinstance(payload, dict):
            payload = auth_payload if isinstance(auth_payload, dict) else {}

        first_name = str(payload.get("first_name") or "").strip()
        last_name = str(payload.get("last_name") or "").strip()
        full_name = f"{first_name} {last_name}".strip()

        return (
            full_name
            or str(payload.get("username") or "").strip()
            or str(payload.get("email") or "").strip()
            or f"User {getattr(user, 'id', '')}"
        )


    def _latest_response_log(self, *, checklist, submission, actor_role=None, action=None):
        qs = SafetyChecklistResponseLog.objects.filter(
            checklist=checklist,
            submission=submission,
        )

        if actor_role:
            qs = qs.filter(actor_role=actor_role)

        if action:
            qs = qs.filter(action=action)

        return qs.order_by("-round_no", "-created_at", "-id").first()


    def _latest_maker_answer(self, checklist, submission):
        log = self._latest_response_log(
            checklist=checklist,
            submission=submission,
            actor_role="MAKER",
        )
        return (log.answer or "").strip() if log else ""


    def _answer_to_report_value(self, answer):
        value = str(answer or "").strip().upper()

        if value in ("YES", "Y"):
            return "YES"

        if value in ("NO", "N"):
            return "NO"

        if value in ("NA", "N/A", "NOT APPLICABLE"):
            return "NA"

        return ""    

    def _next_round_no(self, checklist):
        latest = (
            SafetyChecklistResponseLog.objects.filter(checklist=checklist)
            .order_by("-round_no")
            .values_list("round_no", flat=True)
            .first()
        )
        return int(latest or 0) + 1


    def _history_media_url(self, field):
        if not field:
            return None

        try:
            return field.url
        except Exception:
            return None


    def _log_payload_for_history(self, log):
        if not log:
            return None

        return {
            "id": log.id,
            "round_no": log.round_no,
            "actor_role": log.actor_role,
            "actor_id": log.actor_id,
            "actor_name": log.actor_name,
            "action": log.action,
            "answer": log.answer or "",
            "remarks": log.remarks or "",
            "photo_url": self._history_media_url(log.photo),
            "signature_url": self._history_media_url(getattr(log, "signature", None)),
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }


    def _log_safety_response(
        self,
        *,
        checklist,
        item,
        submission,
        round_no,
        actor_role,
        action,
        answer="",
        remarks="",
        photo_file=None,
        signature_file=None,
        status_from="",
        status_to="",
        extra=None,
    ):
        actor_id = self._request_user_id() or 0
        actor_name = self._request_user_display_name() or f"User {actor_id}"
        
        log = SafetyChecklistResponseLog.objects.create(
            checklist=checklist,
            checklist_item=item,
            submission=submission,
            round_no=round_no,
            actor_role=actor_role,
            # actor_id=actor_id,
            # actor_name=actor_name,
            actor_id=self._request_user_id(),
            actor_name=self._request_user_display_name(),
            action=action,
            answer=answer or "",
            remarks=remarks or "",
            status_from=status_from or "",
            status_to=status_to or "",
            extra=extra or {},
        )

        if photo_file:
            photo_file.seek(0)
            log.photo.save(
                f"log_{checklist.id}_{item.id}_r{round_no}_{photo_file.name}",
                ContentFile(photo_file.read()),
                save=True,
            )
            
        if signature_file:
            signature_file.seek(0)
            log.signature.save(
                f"signature_{checklist.id}_{item.id}_r{round_no}_{signature_file.name}",
                ContentFile(signature_file.read()),
                save=True,
            )

        return log


    def _next_assignment_after_current(self, checklist, current):
        return (
            SafetyChecklistWorkflowAssignment.objects.filter(
                checklist=checklist,
                order_index__gt=current.step_index,
            )
            .order_by("order_index")
            .first()
        )


    def get_serializer_class(self):
        if self.action == "create":
            return SafetyChecklistCreateSerializer
        if self.action == "retrieve":
            return SafetyChecklistDetailSerializer
        return SafetyChecklistListSerializer

    def create(self, request, *args, **kwargs):
        serializer = SafetyChecklistCreateSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        out_serializer = SafetyChecklistDetailSerializer(
            instance, context={"request": self.request}
        )
        return Response(out_serializer.data, status=status.HTTP_201_CREATED)

    def _update_item_status_from_submissions(self, checklist):
        """Set ChecklistItem.status from its submissions (completed if all completed, else pending_for_maker)."""
        for item in ChecklistItem.objects.filter(checklist=checklist):
            subs = ChecklistItemSubmission.objects.filter(checklist_item=item)
            if not subs.exists():
                continue
            if subs.filter(status="completed").count() == subs.count():
                item.status = "completed"
            else:
                item.status = "pending_for_maker"
            item.save(update_fields=["status"])

    
    def _reopen_all_submissions_for_checker_rework(self, checklist):
        """
        Maker rework submit ke baad Checker ko ALL questions dubara review karne dena hai.

        Previously approved/completed questions ko bhi pending_checker me laana zaroori hai,
        warna checker side pe sirf re-submitted questions dikhenge.

        Important:
        - Old checker remarks/photos/logs delete nahi kar rahe.
        - Sirf current live review status reset kar rahe hain.
        """
        ChecklistItemSubmission.objects.filter(
            checklist_item__checklist=checklist,
        ).exclude(
            status="pending_checker",
        ).update(
            status="pending_checker",
            checker_id=None,
            checked_at=None,
        )
    
    
    def _reopen_completed_submissions_for_checker_rework(self, checklist):
        """
        When Maker submits rework back to Checker, Checker must see ALL questions again.

        Earlier non-rejected questions may have been marked completed/approved during
        the reject review. For next checker review, reopen them to pending_checker.

        History/report approval remains safe because approval is already stored in
        SafetyChecklistResponseLog. This only changes current live review state.
        """
        ChecklistItemSubmission.objects.filter(
            checklist_item__checklist=checklist,
            status="completed",
        ).update(
            status="pending_checker",
            checker_id=None,
            checked_at=None,
        )
    
    # NEW INITILIZE METHOD
    @action(detail=True, methods=["post"], url_path="initialize")
    def initialize(self, request, pk=None):
        """
        Initialize a safety checklist (INITIALIZER step).
        - Only for safety_template_id != NULL.
        - Only when status == 'not_started'.
        - Sets checklist.status -> 'in_progress'.
        - Does NOT change legacy item statuses like 'pending_for_inspector'.
        Returns full safety detail shape.
        """
        checklist = self.get_object()
        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if checklist.status != "not_started":
            return Response(
                {"detail": "Checklist is already initialized or in progress."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Optional: permission check – only Initializer should be allowed
        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response(
                {"detail": "User not identified."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        # (Optional) Verify current assignee is initializer
        try:
            current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            current = None
        # If you want to enforce that only INITIALIZER can press this:
        if current and not self._can_user_act_on_current_step(checklist, current):
            return Response(
                {"detail": "Only the initializer can initialize this checklist."},
                status=status.HTTP_403_FORBIDDEN,
            )
        # Set checklist in progress; leave item statuses as 'not_started' and submissions as 'created'
        checklist.status = "in_progress"
        checklist.save(update_fields=["status"])

        try:
            current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            current = None
        assignments = list(
            SafetyChecklistWorkflowAssignment.objects.filter(
                checklist=checklist
            ).order_by("order_index")
        )
        # Find the initializer step (where current is now)
        initializer_step = None
        if current:
            initializer_step = next(
                (
                    a
                    for a in assignments
                    if a.order_index == current.step_index
                    and a.user_id == current.user_id
                ),
                None,
            )
        # Compute next step after initializer (expected MAKER)
        next_a = None
        if initializer_step:
            for a in assignments:
                if a.order_index > initializer_step.order_index:
                    next_a = a
                    break
        # If there is a next step, move SafetyChecklistCurrentAssignee there
        if next_a:
            if current:
                # update existing current_assignee
                current.user_id = next_a.user_id
                current.user_name = next_a.user_name or ""
                current.step_index = next_a.order_index
                current.save()
            else:
                # create if it didn't exist for some reason
                SafetyChecklistCurrentAssignee.objects.create(
                    checklist=checklist,
                    user_id=next_a.user_id,
                    user_name=next_a.user_name or "",
                    step_index=next_a.order_index,
                )
            # Only set assigned_checker_id when the new role is CHECKER
            checklist.assigned_checker_id = (
                next_a.user_id if next_a.role == "CHECKER" else None
            )
            checklist.save(update_fields=["assigned_checker_id"])

        # Optionally, you can also set initialized_at here if needed:
        # if hasattr(checklist, "initialized_at") and not getattr(checklist, "initialized_at", None):
        #     checklist.initialized_at = timezone.now()
        #     checklist.save(update_fields=["status", "initialized_at"])
        return self._safety_detail_response(checklist)

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        """
        Body (multipart/form-data):

        submissions: JSON string

        Files:
        - maker_media_<submission_id>: image file
        """
        checklist = self.get_object()
        signature_file = request.FILES.get("maker_signature")
        
        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response(
                {"detail": "User not identified."}, status=status.HTTP_401_UNAUTHORIZED
            )
        try:
            current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return Response(
                {"detail": "No current assignee."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not self._can_user_act_on_current_step(checklist, current):
            return Response(
                {"detail": "Only the current assignee can submit."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Optional: update specific submissions with maker_remarks / maker_media before moving.
        # Supports BOTH:
        # - bulk submit (no "submissions" key or empty list)  -> submit all maker-pending items
        # - per-question submit (non-empty "submissions" list) -> submit only listed items
        submissions_payload = self._read_submissions_payload(request)
        maker_files_by_id = self._build_same_key_file_map(
            request,
            submissions_payload,
            generic_key="maker_media",
            prefixed_key="maker_media",
        )
        maker_statuses = [
            "Pending for Maker",
            "rejected_by_checker",
            "rejected_by_supervisor",
            "created",
        ]
        maker_moves_count = 0
        rework_touched = False

        with transaction.atomic():
            
            
            incoming_report_meta = self._read_json_field(request, "report_meta", {})

            if isinstance(incoming_report_meta, dict) and incoming_report_meta:
                if not incoming_report_meta.get("name_of_contractor"):
                    incoming_report_meta["name_of_contractor"] = self._request_contractor_name()

                cleaned_report_meta = SafetyReportHeaderService.clean_maker_values(
                    checklist,
                    incoming_report_meta,
                    require_all=False,
                )

                checklist.safety_report_meta = {
                    **(checklist.safety_report_meta or {}),
                    **cleaned_report_meta,
                }

                checklist.save(update_fields=["safety_report_meta"])
            
            
            if isinstance(submissions_payload, list) and submissions_payload:
                # Per-question (or partial) submit: only touch the listed submissions.
                for entry in submissions_payload:
                    sub_id = entry.get("submission_id")
                    if not sub_id:
                        continue
                    try:
                        sub = ChecklistItemSubmission.objects.get(
                            id=sub_id,
                            checklist_item__checklist=checklist,
                        )
                    except ChecklistItemSubmission.DoesNotExist:
                        continue

                    # Only maker-owned statuses can be moved forward from here.
                    if sub.status not in maker_statuses:
                        continue
                    if sub.status in (
                        "rejected_by_checker",
                        "rejected_by_supervisor",
                    ):
                        rework_touched = True
                    # if sub.checklist_item.photo_required and not (
                    #     entry.get("maker_media_base64") or sub.maker_media
                    # ):
                    #     raise ValidationError(
                    #         {
                    #             "detail": (
                    #                 f'Photo is required for question "{sub.checklist_item.title}". '
                    #                 "Please upload photo before submitting."
                    #             )
                    #         }
                    #     )

                    uploaded_file = maker_files_by_id.get(
                        int(sub_id)
                    ) or self._get_submission_file(request, "maker_media", int(sub_id))

                    if sub.checklist_item.photo_required and not (
                        uploaded_file or sub.maker_media
                    ):
                        raise ValidationError(
                            {
                                "detail": (
                                    f'Photo is required for question "{sub.checklist_item.title}". '
                                    "Please upload photo before submitting."
                                )
                            }
                        )

                    maker_answer = str(entry.get("answer") or "").strip()

                    item_options = [
                        (
                            getattr(opt, "label", None)
                            or getattr(opt, "name", None)
                            or getattr(opt, "title", None)
                            or getattr(opt, "text", None)
                            or ""
                        ).strip()
                        for opt in sub.checklist_item.options.all()
                    ]

                    item_options = [x for x in item_options if x]

                    if item_options and maker_answer and maker_answer not in item_options:
                        raise ValidationError(
                            {
                                "detail": (
                                    f'Invalid answer "{maker_answer}" for question '
                                    f'"{sub.checklist_item.title}". Allowed: {item_options}'
                                )
                            }
                        )

                    if item_options and not maker_answer:
                        raise ValidationError(
                            {
                                "detail": (
                                    f'Answer is required for question "{sub.checklist_item.title}".'
                                )
                            }
                        )

                    if entry.get("maker_remarks") is not None:
                        sub.maker_remarks = entry.get("maker_remarks")

                    sub.maker_id = user_id
                    sub.maker_at = timezone.now()
                    
                    uploaded_file = maker_files_by_id.get(
                        int(sub_id)
                    ) or self._get_submission_file(request, "maker_media", int(sub_id))

                    # ✅ validation first
                    if sub.checklist_item.photo_required and not (
                        uploaded_file or sub.maker_media
                    ):
                        raise ValidationError(
                            {
                                "detail": (
                                    f'Photo is required for question "{sub.checklist_item.title}". '
                                    "Please upload photo before submitting."
                                )
                            }
                        )

                    if uploaded_file:
                        sub.maker_media.save(
                            f"maker_{sub_id}_{uploaded_file.name}",
                            uploaded_file,
                            save=False,
                        )
                        
                        uploaded_file.seek(0)
                        safety_clear_submission_reviewer_inspector_files(sub)
                    # Move this single submission to checker bucket.

                    # Determine next assignee role from workflow
                    assignments = list(
                        SafetyChecklistWorkflowAssignment.objects.filter(
                            checklist=checklist
                        ).order_by("order_index")
                    )
                    next_a = None
                    for i, a in enumerate(assignments):
                        if a.order_index > current.step_index:
                            next_a = a
                            break
                    next_status = (
                        "pending_supervisor"
                        if (next_a and next_a.role == "SUPERVISOR")
                        else "pending_checker"
                    )
                    
                    old_status = sub.status

                    # Then when updating each submission:
                    sub.status = next_status
                    if next_status == "pending_supervisor":
                        # Optionally set supervisor_id when you assign; or leave for approve step
                        pass
                    sub.save()
                    maker_moves_count += 1
                    
                    sub.status = next_status
                    if next_status == "pending_checker":
                        sub.checker_id = None
                    sub.save()
                    maker_moves_count += 1
                    
                    self._log_safety_response(
                        checklist=checklist,
                        item=sub.checklist_item,
                        submission=sub,
                        round_no=self._next_round_no(checklist),
                        actor_role="MAKER",
                        action="REWORK_SUBMITTED" if rework_touched else "SUBMITTED",
                        answer=maker_answer,
                        remarks=sub.maker_remarks or "",
                        photo_file=uploaded_file,
                        signature_file=signature_file,
                        status_from=old_status if "old_status" in locals() else "",
                        status_to=next_status,
                        extra={"source": "maker_submit"},
                    )
            else:
                # Legacy/bulk behaviour: no explicit list sent -> move ALL maker-pending
                # submissions on this checklist to pending_checker for this Maker.
                bulk_subs = list(
                    ChecklistItemSubmission.objects.filter(
                        checklist_item__checklist=checklist,
                        status__in=maker_statuses,
                    ).order_by("id")
                )

                maker_files_by_id = self._build_same_key_file_map(
                    request,
                    [{"submission_id": sub.id} for sub in bulk_subs],
                    generic_key="maker_media",
                    prefixed_key="maker_media",
                )

                rework_touched = any(
                    sub.status in ["rejected_by_checker", "rejected_by_supervisor"]
                    for sub in bulk_subs
                )
                now = timezone.now()
                for sub in bulk_subs:
                    uploaded_file = maker_files_by_id.get(sub.id)

                    if sub.checklist_item.photo_required and not (
                        uploaded_file or sub.maker_media
                    ):
                        raise ValidationError(
                            {
                                "detail": (
                                    f'Photo is required for question "{sub.checklist_item.title}". '
                                    "Please upload photo before submitting."
                                )
                            }
                        )

                    sub.maker_id = user_id
                    sub.maker_at = now

                    if uploaded_file:
                        sub.maker_media.save(
                            f"maker_{sub.id}_{uploaded_file.name}",
                            uploaded_file,
                            save=False,
                        )
                        
                        uploaded_file.seek(0)
                        safety_clear_submission_reviewer_inspector_files(sub)

                    assignments = list(
                        SafetyChecklistWorkflowAssignment.objects.filter(
                            checklist=checklist
                        ).order_by("order_index")
                    )
                    next_a = None
                    for a in assignments:
                        if a.order_index > current.step_index:
                            next_a = a
                            break

                    next_status = (
                        "pending_supervisor"
                        if (next_a and next_a.role == "SUPERVISOR")
                        else "pending_checker"
                    )

                    sub.status = next_status
                    sub.save()
                    maker_moves_count += 1

            # Ensure checklist is in progress
            if checklist.status == "not_started":
                checklist.status = "in_progress"
                checklist.save(update_fields=["status"])

            self._update_item_status_from_submissions(checklist)

            # If there are still any maker-owned submissions, keep the checklist with Maker.
            remaining_maker = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist,
                status__in=maker_statuses,
            ).exists()

            signature_file = request.FILES.get("maker_signature")

            if maker_moves_count > 0:
                if not signature_file:
                    raise ValidationError(
                        {"detail": "Maker signature is required before submitting."}
                    )
                
                signature_file.seek(0)

                self._save_signature_upload(checklist, "maker_signature", signature_file)
                checklist.save(update_fields=["maker_signature"])

            if not remaining_maker:
                SafetyReportHeaderService.clean_maker_values(
                    checklist,
                    {},
                    require_all=True,
                )

                next_a = self._next_assignment_after_current(checklist, current)

                # Maker rework submit ke baad Checker ko ALL questions review karne dena hai.
                # Isliye previously completed/approved questions bhi pending_checker me reopen honge.
                if next_a and next_a.role == "CHECKER" and rework_touched:
                    self._reopen_all_submissions_for_checker_rework(checklist)
                    self._update_item_status_from_submissions(checklist)

                if next_a:
                    self._set_current_assignee_from_assignment(
                        checklist,
                        current,
                        next_a,
                    )

        return self._safety_detail_response(checklist)


    @action(detail=False, methods=["post"], url_path="create-and-submit")
    def create_and_submit(self, request):
        """
        Maker creates a safety checklist from template, answers questions,
        uploads photos, and submits directly to next workflow step.
        """

        answers = self._read_json_list_field(request, "answers")

        if not answers:
            return Response(
                {"detail": "answers list is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
            
        # Maker signature is mandatory for first checklist submission.
        # Define it here before serializer.save() so we don't create checklist without signature.
        signature_file = request.FILES.get("maker_signature")

        if not signature_file:
            return Response(
                {"detail": "Maker signature is required before submitting checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        template_id = request.data.get("template_id")
        project_id = request.data.get("project_id")
        org_id = request.data.get("org_id")
        title = request.data.get("title") or ""

        serializer = SafetyChecklistCreateSerializer(
            data={
                "template_id": template_id,
                "project_id": project_id,
                "org_id": org_id,
                "title": title,
            },
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            checklist = serializer.save()
            
            report_meta = self._read_json_field(request, "report_meta", {})

            if not isinstance(report_meta, dict):
                report_meta = {}

            if not report_meta.get("name_of_contractor"):
                report_meta["name_of_contractor"] = self._request_contractor_name()

            clean_report_meta = SafetyReportHeaderService.clean_maker_values(
                checklist,
                report_meta,
                require_all=True,
            )

            checklist.safety_report_meta = {
                **(checklist.safety_report_meta or {}),
                **clean_report_meta,
            }

            checklist.save(update_fields=["safety_report_meta"])

            # Safe and idempotent. Usually already assigned in checklist creation serializer.
            self._next_safety_report_no(checklist)

            try:
                current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
            except SafetyChecklistCurrentAssignee.DoesNotExist:
                return Response(
                    {"detail": "No current assignee created."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            current_role = self._resolve_current_role(checklist, current)
            if current_role != "MAKER":
                return Response(
                    {"detail": "First workflow step must be MAKER for create-and-submit."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            

            if not self._can_user_act_on_current_step(checklist, current):
                return Response(
                    {"detail": "Only maker can create and submit this checklist."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            answer_by_template_qid = {}
            ordered_template_qids = []

            for row in answers:
                qid = row.get("template_question_id")
                if qid and str(qid).isdigit():
                    qid = int(qid)
                    answer_by_template_qid[qid] = row
                    ordered_template_qids.append(qid)

            # Map repeated maker_media in same order as answers.
            media_map = {}

            # Preferred for create-and-submit:
            # maker_media_<template_question_id>
            for qid in ordered_template_qids:
                explicit_file = request.FILES.get(f"maker_media_{qid}")
                if explicit_file:
                    media_map[qid] = explicit_file

            # Backward fallback: repeated same-key maker_media in answers order
            if not media_map:
                uploaded_files = (
                    request.FILES.getlist("maker_media")
                    if hasattr(request.FILES, "getlist")
                    else []
                )

                for qid, file in zip(ordered_template_qids, uploaded_files):
                    media_map[qid] = file

            template = SafetyChecklistTemplate.objects.get(id=checklist.safety_template_id)

            template_questions = list(template.questions.all().order_by("order_index", "id"))
            items = list(ChecklistItem.objects.filter(checklist=checklist).order_by("id"))

            round_no = self._next_round_no(checklist)
            
            # Optional maker signature for first full submission.
            signature_file = request.FILES.get("maker_signature")

            if not signature_file:
                raise ValidationError(
                    {"detail": "Maker signature is required before submitting checklist."}
                )

            for template_question, item in zip(template_questions, items):
                row = answer_by_template_qid.get(template_question.id)

                if not row:
                    raise ValidationError(
                        {
                            "detail": (
                                f'Answer is required for question "{template_question.text}".'
                            )
                        }
                    )

                answer = str(row.get("answer") or "").strip()
                remarks = str(row.get("maker_remarks") or row.get("remarks") or "").strip()
                uploaded_file = media_map.get(template_question.id)

                allowed_options = [
                    str(opt).strip()
                    for opt in (template_question.options or [])
                    if str(opt).strip()
                ]

                if allowed_options and answer not in allowed_options:
                    raise ValidationError(
                        {
                            "detail": (
                                f'Invalid answer "{answer}" for question '
                                f'"{template_question.text}". Allowed: {allowed_options}'
                            )
                        }
                    )

                if item.photo_required and not uploaded_file:
                    raise ValidationError(
                        {
                            "detail": (
                                f'Photo is required for question "{item.title}".'
                            )
                        }
                    )

                sub = item.submissions.first()
                if not sub:
                    sub = ChecklistItemSubmission.objects.create(
                        checklist_item=item,
                        status="Pending for Maker",
                        attempts=0,
                    )

                old_status = sub.status

                sub.maker_id = self._request_user_id()
                sub.maker_remarks = remarks
                sub.maker_at = timezone.now()
                sub.status = "pending_checker"

                if uploaded_file:
                    sub.maker_media.save(
                        f"maker_{sub.id}_{uploaded_file.name}",
                        uploaded_file,
                        save=False,
                    )
                    
                    uploaded_file.seek(0)

                sub.save()

                self._log_safety_response(
                    checklist=checklist,
                    item=item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="MAKER",
                    action="SUBMITTED",
                    answer=answer,
                    remarks=remarks,
                    photo_file=uploaded_file,
                    signature_file=signature_file,
                    status_from=old_status,
                    status_to="pending_checker",
                    extra={
                        "template_question_id": template_question.id,
                        "source": "create_and_submit",
                    },
                )
                
            signature_file.seek(0)

            

            self._save_signature_upload(checklist, "maker_signature", signature_file)
            checklist.save(update_fields=["maker_signature"])

            self._update_item_status_from_submissions(checklist)

            next_a = self._next_assignment_after_current(checklist, current)
            if not next_a:
                return Response(
                    {"detail": "Next workflow step not found after maker."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            self._set_current_assignee_from_assignment(checklist, current, next_a)

            checklist.status = "in_progress"
            checklist.save(update_fields=["status"])

        return self._safety_detail_response(checklist, status_code=status.HTTP_201_CREATED)


    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):

        checklist = self.get_object()
        round_no = self._next_round_no(checklist)
        
        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response(
                {"detail": "User not identified."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return Response(
                {"detail": "No current assignee."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not self._can_user_act_on_current_step(checklist, current):
            return Response(
                {"detail": "Only the current assignee can approve."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Resolve current role
        current_role = self._resolve_current_role(checklist, current)

        if not current_role:
            return Response({"detail": "Workflow assignment not found"}, status=400)

        # ------------------------------------------------
        # SUPERVISOR APPROVAL
        # ------------------------------------------------
        if current_role == "SUPERVISOR":

            submissions_payload = self._read_submissions_payload(request)
            inspector_by_id = {}
            supervisor_remarks_by_id = {}
            answer_by_id = {}
            for ent in submissions_payload:
                sid = ent.get("submission_id")
                if not sid:
                    continue
                if sid and ent.get("inspector_media_base64"):
                    inspector_by_id[int(sid)] = ent["inspector_media_base64"]
                if ent.get("supervisor_remarks") is not None:
                    supervisor_remarks_by_id[int(sid)] = str(
                        ent.get("supervisor_remarks") or ""
                    ).strip()
                answer_by_id[int(sid)] = str(ent.get("answer") or "yes").strip().lower()

            pending_super_qs = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist,
                status="pending_supervisor",
            )
            if answer_by_id:
                pending_super_qs = pending_super_qs.filter(
                    id__in=list(answer_by_id.keys())
                )
            pending_super = list(pending_super_qs)
            now_sv = timezone.now()
            has_rejected = False
            for sub in pending_super:
                sid = sub.id
                answer = answer_by_id.get(sid, "yes")
                remark = supervisor_remarks_by_id.get(sid, "")
                if answer == "na" and not remark:
                    return Response(
                        {
                            "detail": (
                                f'N/A requires remark for question "{sub.checklist_item.title}".'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if sid in inspector_by_id:
                    safety_apply_base64_to_imagefield(
                        sub,
                        "inspector_photo",
                        inspector_by_id[sid],
                        f"inspector_{sid}.jpg",
                    )
                if sid in supervisor_remarks_by_id:
                    sub.supervisor_remarks = remark
                if answer == "no":
                    sub.status = "rejected_by_supervisor"
                    has_rejected = True
                else:
                    sub.status = "pending_checker"
                sub.supervisor_id = user_id
                sub.supervised_at = now_sv
                sub.save()
                
                self._log_safety_response(
                    checklist=checklist,
                    item=sub.checklist_item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="SUPERVISOR",
                    action="REJECTED" if answer == "no" else "APPROVED",
                    answer=answer,
                    remarks=remark,
                    photo_file=None,
                    status_from="pending_supervisor",
                    status_to=sub.status,
                    extra={"source": "supervisor_approve"},
                )

            self._update_item_status_from_submissions(checklist)

            if has_rejected:
                maker = (
                    SafetyChecklistWorkflowAssignment.objects.filter(
                        checklist=checklist,
                        role="MAKER",
                    )
                    .order_by("order_index")
                    .first()
                )
                if maker:
                    current.user_id = maker.user_id
                    current.user_name = maker.user_name or ""
                    current.step_index = maker.order_index
                    current.save()
                    checklist.assigned_checker_id = None
                    checklist.save(update_fields=["assigned_checker_id"])
            else:
                # Move to next step (Checker)
                next_a = (
                    SafetyChecklistWorkflowAssignment.objects.filter(
                        checklist=checklist, order_index__gt=current.step_index
                    )
                    .order_by("order_index")
                    .first()
                )

                if next_a:
                    self._set_current_assignee_from_assignment(
                        checklist, current, next_a
                    )

            return self._safety_detail_response(checklist)

        # ------------------------------------------------
        # CHECKER APPROVAL
        # ------------------------------------------------
        if current_role == "CHECKER":
            submissions_payload = self._read_json_list_field(request, "submissions")

            requested_ids = []
            for ent in submissions_payload:
                sid = ent.get("submission_id")
                if sid and str(sid).isdigit():
                    requested_ids.append(int(sid))

            pending_chk = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist,
                status="pending_checker",
            )

            if requested_ids:
                pending_chk = pending_chk.filter(id__in=requested_ids)

            pending_chk = list(pending_chk)

            if not pending_chk:
                return Response(
                    {"detail": "No pending checker submissions found."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            round_no = self._next_round_no(checklist)
            now_ck = timezone.now()
            
            signature_file = request.FILES.get("checker_signature")
            checker_display_name = self._request_user_display_name()

            checklist.assigned_checker_id = user_id
            checklist.assigned_checker_name = checker_display_name or f"User {user_id}"

            self._save_signature_upload(
                checklist,
                "checker_signature",
                signature_file,
            )

            checklist.save(
                update_fields=[
                    "status",
                    "assigned_checker_id",
                    "assigned_checker_name",
                    "checker_signature",
                ]
            )

            for sub in pending_chk:
                old_status = sub.status
                maker_answer = self._latest_maker_answer(checklist, sub)
                report_value = self._answer_to_report_value(maker_answer)

                sub.status = "completed"
                sub.checker_id = user_id
                sub.checked_at = now_ck
                sub.save()

                row, _ = SafetyChecklistReportRow.objects.get_or_create(
                    checklist=checklist,
                    item_id=sub.checklist_item_id,
                    defaults={
                        "item_order": sub.checklist_item_id,
                        "question": sub.checklist_item.title,
                    },
                )

                # Report should reflect maker answer, not checker answer.
                

                row.before_status = row.before_status or report_value
                row.after_status = report_value
                row.approved_by_name = checker_display_name
                row.save()

                self._log_safety_response(
                    checklist=checklist,
                    item=sub.checklist_item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="CHECKER",
                    action="APPROVED",
                    answer=maker_answer,
                    remarks="",
                    photo_file=None,
                    signature_file=signature_file,
                    status_from=old_status,
                    status_to="completed",
                    extra={"source": "checker_approve_readonly_maker_answer"},
                )

            self._save_signature_upload(checklist, "checker_signature", signature_file)
            checklist.save(update_fields=["status", "checker_signature"])

            self._update_item_status_from_submissions(checklist)
            self._record_checker_review_round(checklist)

            all_subs = ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist
            )

            if all_subs.exists() and all_subs.filter(status="completed").count() == all_subs.count():
                signature_file = request.FILES.get("checker_signature")

                if not signature_file and not checklist.checker_signature:
                    return Response(
                        {"detail": "Digital signature is required for final submission."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if signature_file and not self._save_signature_upload(
                    checklist,
                    "checker_signature",
                    signature_file,
                ):
                    return Response(
                        {"detail": "Invalid signature payload."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                checklist.status = "completed"
                update_fields = ["status"]

                if signature_file:
                    update_fields.append("checker_signature")

                checklist.save(update_fields=update_fields)
                self._set_date_of_inspection(checklist)

                state = self._get_runtime_state(checklist)
                state.is_closed = True
                state.closed_reason = "Approved"
                state.closed_at = timezone.now()
                state.save(
                    update_fields=[
                        "is_closed",
                        "closed_reason",
                        "closed_at",
                        "updated_at",
                    ]
                )

            return self._safety_detail_response(checklist)

    from rest_framework.decorators import action
    from rest_framework.response import Response
    from rest_framework import status
    from django.utils import timezone
    import json

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):

        # ---------------------------
        # submission_ids parsing
        # ---------------------------
        # submission_ids = request.data.get("submission_ids") or []
        submission_ids = self._read_submission_ids(request)
        rejections = self._read_json_list_field(request, "rejections")
        global_remarks = request.data.get("remarks", "")

        reviewer_files_by_id = self._build_same_key_file_map(
            request,
            rejections if rejections else submission_ids,
            generic_key="reviewer_media",
            prefixed_key="reviewer_media",
        )

        global_remarks = request.data.get("remarks", "")

        remarks_by_id = {}

        for r in rejections:
            sid = r.get("submission_id")
            if sid and str(sid).isdigit():
                remarks_by_id[int(sid)] = str(
                    r.get("checker_remarks")
                    or r.get("remarks")
                    or global_remarks
                    or ""
                ).strip()

        # handle JSON string (FormData case)
        if isinstance(submission_ids, str):
            try:
                submission_ids = json.loads(submission_ids)
            except Exception:
                submission_ids = []

        # ensure list
        if not isinstance(submission_ids, list):
            submission_ids = []

        # convert to int safely
        submission_ids = [int(x) for x in submission_ids if str(x).isdigit()]

        # ---------------------------
        # checklist + auth validation
        # ---------------------------
        checklist = self.get_object()
        round_no = self._next_round_no(checklist)

        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_id = getattr(request.user, "id", None)
        if not user_id:
            return Response(
                {"detail": "User not identified."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            current = SafetyChecklistCurrentAssignee.objects.get(checklist=checklist)
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return Response(
                {"detail": "No current assignee."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not self._can_user_act_on_current_step(checklist, current):
            return Response(
                {"detail": "Only the current assignee can reject."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # ---------------------------
        # resolve role
        # ---------------------------
        current_role = self._resolve_current_role(checklist, current)
        
        if current_role == "MAKER" and not signature_file:
            return Response(
                {"detail": "Maker signature is required before submitting."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not current_role:
            return Response({"detail": "Workflow assignment not found"}, status=400)

        global_remarks = request.data.get("remarks", "")

        # ---------------------------
        # rejections parsing
        # ---------------------------
        rejections = request.data.get("rejections") or []

        # 1. JSON string case
        if isinstance(rejections, str):
            try:
                rejections = json.loads(rejections)
            except Exception:
                rejections = []

        # 2. FormData fallback (rejections[0][...])
        if not rejections:
            rejections = []
            for key in request.data.keys():
                if key.startswith("rejections["):
                    parts = key.replace("]", "").split("[")
                    index = int(parts[1])
                    field = parts[2]

                    while len(rejections) <= index:
                        rejections.append({})

                    rejections[index][field] = request.data.get(key)

        # ---------------------------
        # fallback submission_ids from rejections
        # ---------------------------
        if not submission_ids and rejections:
            submission_ids = [
                int(r.get("submission_id"))
                for r in rejections
                if r.get("submission_id") and str(r.get("submission_id")).isdigit()
            ]

        if not submission_ids:
            return Response(
                {"detail": "Provide submission_ids or rejections list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---------------------------
        # maps (FIXED: int keys)
        # ---------------------------
        # remarks_by_id = {
        #     int(r.get("submission_id")): r.get("remarks", global_remarks)
        #     for r in rejections
        #     if r.get("submission_id") and str(r.get("submission_id")).isdigit()
        # }

        # reviewer_photo_b64_by_id = {
        #     int(r.get("submission_id")): r["reviewer_media_base64"]
        #     for r in rejections
        #     if r.get("submission_id")
        #     and r.get("reviewer_media_base64")
        #     and str(r.get("submission_id")).isdigit()
        # }
        reviewer_photo_file_by_id = {}

        for key, file in request.FILES.items():
            if key.startswith("rejections["):
                parts = key.replace("]", "").split("[")
                index = int(parts[1])
                field = parts[2]

                if field == "reviewer_media":
                    submission_id = int(
                        request.data.get(f"rejections[{index}][submission_id]")
                    )
                    reviewer_photo_file_by_id[submission_id] = file

        inspector_photo_b64_by_id = {
            int(r.get("submission_id")): r["inspector_media_base64"]
            for r in rejections
            if r.get("submission_id")
            and r.get("inspector_media_base64")
            and str(r.get("submission_id")).isdigit()
        }

        # ============================================================
        # SUPERVISOR REJECT
        # ============================================================
        if current_role == "SUPERVISOR":

            for sub_id in submission_ids:
                sub = ChecklistItemSubmission.objects.filter(
                    id=sub_id,
                    checklist_item__checklist=checklist,
                    status="pending_supervisor",
                ).first()

                if not sub:
                    continue

                if sub_id in inspector_photo_b64_by_id:
                    safety_apply_base64_to_imagefield(
                        sub,
                        "inspector_photo",
                        inspector_photo_b64_by_id[sub_id],
                        f"inspector_{sub_id}.jpg",
                    )

                sub.status = "rejected_by_supervisor"
                sub.supervisor_id = user_id
                sub.supervisor_remarks = remarks_by_id.get(sub_id, global_remarks)
                sub.supervised_at = timezone.now()
                sub.save()
                
                self._log_safety_response(
                    checklist=checklist,
                    item=sub.checklist_item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="SUPERVISOR",
                    action="REJECTED",
                    answer="No",
                    remarks=sub.supervisor_remarks,
                    photo_file=None,
                    status_from="pending_supervisor",
                    status_to="rejected_by_supervisor",
                    extra={"source": "supervisor_reject"},
                )

            self._update_item_status_from_submissions(checklist)

        # ============================================================
        # CHECKER REJECT
        # ============================================================
        elif current_role == "CHECKER":
            if not submission_ids:
                return Response(
                    {"detail": "Select at least one question to reject."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            round_no = self._next_round_no(checklist)

            rejected_count = 0
            rejected_submission_ids = set()

            # Capture all questions that were pending for checker in this review.
            # Questions not selected for rejection should be treated as approved.
            pending_checker_before_review = list(
                ChecklistItemSubmission.objects.filter(
                    checklist_item__checklist=checklist,
                    status="pending_checker",
                )
                .select_related("checklist_item")
                .order_by("id")
            )
# OLD LOGIC
            # checker_signature_file = request.FILES.get("checker_signature")
            

            # if not checker_signature_file:
            #     return Response(
            #         {"detail": "Checker signature is required before rejecting checklist."},
            #         status=status.HTTP_400_BAD_REQUEST,
            #     )
            
            # checker_signature_file.seek(0)
            
            
            
            # NEW LOGIC
            checker_signature_file = request.FILES.get("checker_signature")

            if not checker_signature_file:
                return Response(
                    {"detail": "Checker signature is required before rejecting checklist."},
                    status=status.HTTP_400_BAD_REQUEST,
                )


            checker_display_name = self._request_user_display_name()

            checklist.assigned_checker_id = user_id
            checklist.assigned_checker_name = checker_display_name or f"User {user_id}"
            checklist.save(
                update_fields=[
                    "assigned_checker_id",
                    "assigned_checker_name",
                ]
            )

            # Save latest checker signature on the checklist itself.
            # This is required for readonly View modal / Sign Off section.
            checker_signature_file.seek(0)

            if not self._save_signature_upload(
                checklist,
                "checker_signature",
                checker_signature_file,
            ):
                return Response(
                    {"detail": "Invalid checker signature payload."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            checklist.save(update_fields=["checker_signature"])

            # Reset file pointer because the same file is also used for audit logs below.
            checker_signature_file.seek(0)
            
            

            for sub_id in submission_ids:
                try:
                    sub = ChecklistItemSubmission.objects.get(
                        id=sub_id,
                        checklist_item__checklist=checklist,
                        status="pending_checker",
                    )
                except ChecklistItemSubmission.DoesNotExist:
                    continue

                uploaded_file = reviewer_files_by_id.get(sub_id) or self._get_submission_file(
                    request,
                    "reviewer_media",
                    sub_id,
                )

                checker_comment = str(
                    remarks_by_id.get(sub_id) or global_remarks or ""
                ).strip()

                if not str(checker_comment or "").strip() and not uploaded_file:
                    return Response(
                        {
                            "detail": (
                                f'Please add comment or photo for rejected question '
                                f'"{sub.checklist_item.title}".'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                old_status = sub.status
                maker_answer = self._latest_maker_answer(checklist, sub)

                if uploaded_file:
                    sub.reviewer_photo.save(
                        f"reviewer_{sub_id}_{uploaded_file.name}",
                        uploaded_file,
                        save=False,
                    )
                    
                    uploaded_file.seek(0)

                sub.status = "rejected_by_checker"
                sub.checker_id = user_id
                sub.checked_at = timezone.now()
                sub.checker_remarks = checker_comment or ""
                sub.save()
                
                
                rejected_submission_ids.add(sub.id)

                row, _ = SafetyChecklistReportRow.objects.get_or_create(
                    checklist=checklist,
                    item_id=sub.checklist_item_id,
                    defaults={
                        "item_order": sub.checklist_item_id,
                        "question": sub.checklist_item.title,
                    },
                )

                # Report still reflects maker answer.
                row.before_status = self._answer_to_report_value(maker_answer)
                row.save(update_fields=["before_status"])
                
                checker_signature_file.seek(0)

                self._log_safety_response(
                    checklist=checklist,
                    item=sub.checklist_item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="CHECKER",
                    action="REJECTED",
                    answer=maker_answer,
                    remarks=checker_comment,
                    photo_file=uploaded_file,
                    signature_file=checker_signature_file,
                    status_from=old_status,
                    status_to="rejected_by_checker",
                    extra={"source": "checker_reject_objection"},
                )

                rejected_count += 1

            if rejected_count == 0:
                return Response(
                    {"detail": "No valid pending checker questions found to reject."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # All pending checker questions that were NOT rejected are approved by default.
            checker_display_name = self._request_user_display_name()
            now_ck = timezone.now()

            for sub in pending_checker_before_review:
                if sub.id in rejected_submission_ids:
                    continue

                old_status = sub.status
                maker_answer = self._latest_maker_answer(checklist, sub)
                report_value = self._answer_to_report_value(maker_answer)

                sub.status = "completed"
                sub.checker_id = user_id
                sub.checked_at = now_ck
                sub.save(update_fields=["status", "checker_id", "checked_at"])

                row, _ = SafetyChecklistReportRow.objects.get_or_create(
                    checklist=checklist,
                    item_id=sub.checklist_item_id,
                    defaults={
                        "item_order": sub.checklist_item_id,
                        "question": sub.checklist_item.title,
                    },
                )

                row.before_status = row.before_status or report_value
                row.after_status = report_value
                row.approved_by_name = checker_display_name
                row.save()

                self._log_safety_response(
                    checklist=checklist,
                    item=sub.checklist_item,
                    submission=sub,
                    round_no=round_no,
                    actor_role="CHECKER",
                    action="APPROVED",
                    answer=maker_answer,
                    remarks="",
                    photo_file=None,
                    signature_file=checker_signature_file,
                    status_from=old_status,
                    status_to="completed",
                    extra={
                        "source": "checker_reject_auto_approved_unrejected",
                        "reason": "Checker rejected checklist but did not reject this question.",
                    },
                )

            self._update_item_status_from_submissions(checklist)
            
            self._set_date_of_inspection(checklist)

            self._record_checker_review_round(checklist)

            if self._has_reached_max_review_rounds(checklist):
                self._close_checklist_after_max_rounds(checklist, current)
                return self._safety_detail_response(checklist)

        # ============================================================
        # MOVE BACK TO MAKER
        # ============================================================
        maker = (
            SafetyChecklistWorkflowAssignment.objects.filter(
                checklist=checklist,
                role="MAKER",
            )
            .order_by("order_index")
            .first()
        )

        if maker:
            self._set_current_assignee_from_assignment(checklist, current, maker)

        return self._safety_detail_response(checklist)

    # @action(detail=True, methods=["get", "patch"], url_path="report-meta")
    # def report_meta(self, request, pk=None):
    #     checklist = self.get_object()

    #     if not checklist.safety_template_id:
    #         return Response(
    #             {"detail": "Not a safety checklist."},
    #             status=status.HTTP_400_BAD_REQUEST,
    #         )

    #     if request.method.lower() == "get":
    #         meta = self._build_safety_report_meta(checklist, request)
    #         return Response(meta, status=status.HTTP_200_OK)

    #     allowed_fields = {
    #         "name_of_contractor",
    #         "date_of_inspection",
    #         "make_model",
    #         "identification_no",
    #         "location",
    #         "name_of_operator",
    #     }

    #     incoming = request.data or {}
    #     current_meta = dict(getattr(checklist, "safety_report_meta", {}) or {})

    #     for key, value in incoming.items():
    #         if key in allowed_fields:
    #             current_meta[key] = value or ""

    #     checklist.safety_report_meta = current_meta
    #     checklist.save(update_fields=["safety_report_meta"])

    #     meta = self._build_safety_report_meta(checklist, request)
    #     return Response(meta, status=status.HTTP_200_OK)



    @action(detail=True, methods=["get", "patch"], url_path="report-meta")
    def report_meta(self, request, pk=None):
        checklist = self.get_object()

        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if request.method.lower() == "get":
            resolved = SafetyReportHeaderService.resolve_values(
                checklist,
                request=request,
            )

            # Preserve old frontend response structure for now.
            return Response(
                resolved["meta"],
                status=status.HTTP_200_OK,
            )

        try:
            current = checklist.safety_current_assignee
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return Response(
                {"detail": "No current assignee."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        current_role = self._resolve_current_role(checklist, current)

        if current_role != "MAKER" or not self._can_user_act_on_current_step(
            checklist,
            current,
        ):
            return Response(
                {"detail": "Only the current Maker can update report fields."},
                status=status.HTTP_403_FORBIDDEN,
            )

        incoming = request.data or {}

        if not isinstance(incoming, dict):
            incoming = {}

        if not incoming.get("name_of_contractor"):
            incoming["name_of_contractor"] = self._request_contractor_name()

        cleaned_values = SafetyReportHeaderService.clean_maker_values(
            checklist,
            incoming,
            require_all=False,
        )

        checklist.safety_report_meta = {
            **(checklist.safety_report_meta or {}),
            **cleaned_values,
        }

        checklist.save(update_fields=["safety_report_meta"])

        resolved = SafetyReportHeaderService.resolve_values(
            checklist,
            request=request,
        )

        return Response(
            resolved["meta"],
            status=status.HTTP_200_OK,
        )


    @action(detail=True, methods=["get"], url_path="report")
    def report(self, request, pk=None):
        """
        GET /api/safety/checklists/{id}/report/
        Returns PDF for completed checklists only.
        """
        checklist = self.get_object()
        # if checklist.status != "completed":
        #     return Response(
        #         {"detail": "Report available only for completed checklists."},
        #         status=status.HTTP_400_BAD_REQUEST,
        #     )

        mode = (request.query_params.get("mode") or "download").strip().lower()
        show_images = mode == "view"

        from .models import SafetyChecklistReportRow
        from .util.pdf import render_html_to_pdf

        rows_qs = SafetyChecklistReportRow.objects.filter(checklist=checklist).order_by(
            "item_order", "item_id"
        )
        template_obj = None
        if checklist.safety_template_id:
            try:
                template_obj = SafetyChecklistTemplate.objects.get(
                    id=checklist.safety_template_id
                )
            except SafetyChecklistTemplate.DoesNotExist:
                pass
            
        logo_url = self._pdf_image_src(template_obj.report_logo) if template_obj else ""
        right_logo_url = (
            self._pdf_image_src(template_obj.report_logo_right)
            if template_obj
            else ""
        )

        meta = {}
        if template_obj and template_obj.report_header_meta:
            meta = template_obj.report_header_meta
        layout = {}
        if template_obj and template_obj.report_layout:
            layout = template_obj.report_layout

        logo_url = ""
        if template_obj and template_obj.report_logo:
            logo_url = self._pdf_image_src(template_obj.report_logo)

        right_logo_url = ""
        if template_obj and getattr(template_obj, "report_logo_right", None):
            right_logo_url = self._pdf_image_src(template_obj.report_logo_right)

        checker_signature_url = ""
        if checklist.checker_signature:
            checker_signature_url = self._pdf_image_src(checklist.checker_signature)



        maker_signature_url = ""
        if getattr(checklist, "maker_signature", None) and checklist.maker_signature:
            maker_signature_url = self._pdf_image_src(checklist.maker_signature)


# ////////////////////////////////////// old logic //////////////////////////////////
        # approved_by_name = ""
        # if rows_qs.exists():
        #     first_with_approver = rows_qs.exclude(approved_by_name="").first()
        #     if first_with_approver:
        #         approved_by_name = first_with_approver.approved_by_name
        
        
# ////////////////////////////////////// New logic //////////////////////////////////
        
        approved_by_name = ""

        # Final approved report: prefer APPROVED checker.
        latest_checker_approve_log = (
            SafetyChecklistResponseLog.objects.filter(
                checklist=checklist,
                actor_role="CHECKER",
                action="APPROVED",
            )
            .exclude(actor_name="")
            .order_by("-created_at", "-id")
            .first()
        )

        # Rejected / rework report: fallback to latest REJECTED checker.
        latest_checker_reject_log = (
            SafetyChecklistResponseLog.objects.filter(
                checklist=checklist,
                actor_role="CHECKER",
                action="REJECTED",
            )
            .exclude(actor_name="")
            .order_by("-created_at", "-id")
            .first()
        )

        latest_checker_review_log = latest_checker_approve_log or latest_checker_reject_log

        if latest_checker_review_log:
            approved_by_name = latest_checker_review_log.actor_name or ""

        # Fallback to report row approved_by_name for old completed records.
        if not approved_by_name and rows_qs.exists():
            first_with_approver = rows_qs.exclude(approved_by_name="").first()
            if first_with_approver:
                approved_by_name = first_with_approver.approved_by_name

        # Avoid showing pool name on report.
        if str(approved_by_name or "").strip().lower() == "safety officer pool":
            approved_by_name = ""

        # Important:
        # Do NOT save rejected checker signature into checklist.checker_signature.
        # For rejected/rework report, read latest checker signature from response logs.
        if not checker_signature_url:
            latest_checker_signature_log = (
                SafetyChecklistResponseLog.objects.filter(
                    checklist=checklist,
                    actor_role="CHECKER",
                    action__in=["APPROVED", "REJECTED"],
                    signature__isnull=False,
                )
                .exclude(signature="")
                .order_by("-created_at", "-id")
                .first()
            )

            if latest_checker_signature_log and latest_checker_signature_log.signature:
                checker_signature_url = self._pdf_image_src(
                    latest_checker_signature_log.signature
                )

        # Fallback to report row approved_by_name.
        if not approved_by_name and rows_qs.exists():
            first_with_approver = rows_qs.exclude(approved_by_name="").first()
            if first_with_approver:
                approved_by_name = first_with_approver.approved_by_name

        # Avoid showing pool name on report.
        if str(approved_by_name or "").strip().lower() == "safety officer pool":
            approved_by_name = ""
        
        
        
        checker_remarks_by_item = {}
        for sub in (
            ChecklistItemSubmission.objects.filter(checklist_item__checklist=checklist)
            .select_related("checklist_item")
            .order_by("id")
        ):
            if sub.checker_remarks:
                checker_remarks_by_item[sub.checklist_item_id] = sub.checker_remarks
        # rows = [
        #     {
        #         "item_order": r.item_order,
        #         "item_id": r.item_id,
        #         "question": r.question,
        #         "before_status": r.before_status,
        #         "after_status": r.after_status,
        #         "remark": checker_remarks_by_item.get(r.item_id, ""),
        #     }
        #     for r in rows_qs
        # ]

        rows = []

        for r in rows_qs:
            latest_sub = (
                ChecklistItemSubmission.objects.filter(
                    checklist_item_id=r.item_id,
                    checklist_item__checklist=checklist,
                )
                .order_by(
                    "-checked_at", "-supervised_at", "-maker_at", "-created_at", "-id"
                )
                .first()
            )

            image_url = ""
            if latest_sub and show_images:
                image_field = safety_submission_display_image_field(latest_sub)
                if image_field:
                    image_url = self._pdf_image_src(image_field)

            # Source of truth for report ticks:
            # latest Maker response log.
            # Fallback to cached report row status for old records.
            latest_maker_answer = self._latest_maker_answer_for_report_item(
                checklist,
                r.item_id,
            )

            effective_answer = (
                latest_maker_answer
                or r.after_status
                or r.before_status
                or ""
            )

            raw_answer = self._answer_to_report_value(effective_answer)

            if raw_answer not in ("YES", "NO", "NA"):
                raw_answer = ""

            rows.append(
                {
                    "item_order": r.item_order,
                    "item_id": r.item_id,
                    "question": r.question,
                    "remark": checker_remarks_by_item.get(r.item_id, ""),
                    "image_url": image_url,
                    "answer_mark": raw_answer,
                }
            )

        # --- NEW: derive maker name from workflow assignments ---
        maker_name = ""
        maker_assignment = (
            checklist.safety_workflow_assignments.filter(role="MAKER")
            .order_by("order_index")
            .first()
        )
        if maker_assignment:
            maker_name = maker_assignment.user_name or ""

        # For convenience, treat "checker_name" as the approved_by_name
        checker_name = approved_by_name

        last_maker_at = (
            ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist, maker_at__isnull=False
            )
            .order_by("-maker_at")
            .values_list("maker_at", flat=True)
            .first()
        )

        last_checker_at = (
            ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=checklist, checked_at__isnull=False
            )
            .order_by("-checked_at")
            .values_list("checked_at", flat=True)
            .first()
        )

        maker_reviewed_at = (
            last_maker_at.strftime("%d-%m-%Y %H:%M") if last_maker_at else ""
        )
        checker_reviewed_at = (
            last_checker_at.strftime("%d-%m-%Y %H:%M") if last_checker_at else ""
        )

        # --- NEW: override header meta with live values ---
        # Make a shallow copy so we can safely mutate
        # meta = self._build_safety_report_meta(checklist, request)
        
        
        resolved_header = SafetyReportHeaderService.resolve_values(
            checklist,
            request=request,
        )

        meta = resolved_header["meta"]
        header_rows = resolved_header["rows"]
        

        context = {
            "checklist": checklist,
            "rows": rows,
            "meta": meta,
            "layout": layout,
            "header_rows": header_rows,
            "logo_url": logo_url,
            "right_logo_url": right_logo_url,
            "show_images": show_images,
            "checker_signature_url": checker_signature_url,
            "maker_signature_url": maker_signature_url,
            "approved_by_name": approved_by_name,
            "maker_name": maker_name,
            "checker_name": checker_name,
            "maker_reviewed_at": maker_reviewed_at,
            "checker_reviewed_at": checker_reviewed_at,
        }
        
        print("PDF LOGO:", logo_url)
        print("PDF RIGHT LOGO:", right_logo_url)
        print("PDF MAKER SIGN:", maker_signature_url)
        print("PDF CHECKER SIGN:", checker_signature_url)
        print(self._build_public_media_url_for_pdf("maker_media/maker_25987_Screenshot_12.png"))

        for r in rows:
            print("PDF ROW IMAGE:", r.get("image_url"))

        pdf_bytes = render_html_to_pdf("safety/report.html", context)

        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        disposition = "inline" if show_images else "attachment"
        response["Content-Disposition"] = (
            f'{disposition}; filename="safety-report-{checklist.id}.pdf"'
        )
        return response


    def _latest_safety_actor_name(self, checklist, actor_role, fallback=""):
        log = (
            SafetyChecklistResponseLog.objects.filter(
                checklist=checklist,
                actor_role=actor_role,
            )
            .exclude(actor_name="")
            .order_by("-created_at", "-id")
            .first()
        )

        if log and log.actor_name:
            return str(log.actor_name).strip()

        return fallback or ""



    def _file_relative_url(self, file_field):
        """
        Return relative media URL/path for ImageField/FileField.

        Keeps history API consistent with checklist detail API:
        - checklists/media/maker_signatures/xxx.png
        - checklists/media/checker_signatures/xxx.png

        Also safely converts accidental absolute URLs back to relative paths.
        """
        if not file_field:
            return None

        try:
            url = file_field.url
        except Exception:
            return None

        if not url:
            return None

        parsed = urlparse(str(url))

        # If url is absolute, keep only path.
        if parsed.scheme and parsed.netloc:
            url = parsed.path

        # Match existing checklist detail response style: no leading slash.
        return str(url).lstrip("/")


    def _build_safety_history_checklist_payload(self, checklist, request):
        """
        Shared checklist header payload for history/activity log modal.
        Uses the same dynamic field resolver as detail screens and PDF.
        """

        resolved_header = SafetyReportHeaderService.resolve_values(
            checklist,
            request=request,
        )
        
        maker_name = self._latest_safety_actor_name(
            checklist,
            actor_role="MAKER",
            fallback="Maker",
        )

        checker_name = self._latest_safety_actor_name(
            checklist,
            actor_role="CHECKER",
            fallback=getattr(checklist, "assigned_checker_name", "") or "Checker",
        )


        return {
            "id": checklist.id,
            "name": checklist.name,
            "status": checklist.status,
            "project_id": checklist.project_id,
            "created_at": (
                checklist.created_at.isoformat()
                if checklist.created_at
                else None
            ),

            # Compatibility for any old frontend usage.
            "report_header_meta": resolved_header["meta"],

            # New dynamic fields for History modal.
            "report_header_fields": resolved_header["fields"],
            
             # Sign-off data
            "maker_name": maker_name,
            "checker_name": checker_name,
            "maker_signature": self._file_relative_url(
                getattr(checklist, "maker_signature", None),
            ),
            "checker_signature": self._file_relative_url(
                getattr(checklist, "checker_signature", None),
            ),
        }
        
        
        
    

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        """
        Attempt-wise safety checklist history.

        Attempt = Maker submission round + following checker review round before next maker round.

        Returns all checklist questions for every attempt.
        For rework attempts, non-edited questions are shown as carried forward.
        """
        checklist = self.get_object()

        if not checklist.safety_template_id:
            return Response(
                {"detail": "Not a safety checklist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        items = list(
            ChecklistItem.objects.filter(checklist=checklist)
            .prefetch_related("submissions")
            .order_by("id")
        )

        logs = list(
            SafetyChecklistResponseLog.objects.filter(checklist=checklist)
            .select_related("checklist_item", "submission")
            .order_by("round_no", "created_at", "id")
        )

# OLD LOGIC
        # if not logs:
        #     return Response(
        #         {
        #             "checklist": {
        #                 "id": checklist.id,
        #                 "name": checklist.name,
        #                 "status": checklist.status,
        #                 "project_id": checklist.project_id,
        #                 "created_at": checklist.created_at.isoformat()
        #                 if checklist.created_at
        #                 else None,
        #                 "report_header_meta": self._build_safety_report_meta(checklist, request),
        #             },
        #             "summary": {
        #                 "attempt_count": 0,
        #                 "history_available": False,
        #                 "message": "No history logs found for this checklist.",
        #             },
        #             "attempts": [],
        #         },
        #         status=status.HTTP_200_OK,
        #     )
        
        if not logs:
            return Response(
                {
                    "checklist": self._build_safety_history_checklist_payload(
                        checklist,
                        request,
                    ),
                    "summary": {
                        "attempt_count": 0,
                        "history_available": False,
                        "message": "No history logs found for this checklist.",
                    },
                    "attempts": [],
                },
                status=status.HTTP_200_OK,
            )

        maker_rounds = sorted(
            {
                log.round_no
                for log in logs
                if str(log.actor_role).upper() == "MAKER"
            }
        )

        attempts = []

        for index, maker_round in enumerate(maker_rounds):
            next_maker_round = (
                maker_rounds[index + 1]
                if index + 1 < len(maker_rounds)
                else None
            )

            attempt_no = index + 1

            # Checker logs after this maker round and before next maker round.
            checker_window_logs = [
                log
                for log in logs
                if str(log.actor_role).upper() == "CHECKER"
                and log.round_no > maker_round
                and (next_maker_round is None or log.round_no < next_maker_round)
            ]

            checker_actions = {str(log.action).upper() for log in checker_window_logs}

            if "REJECTED" in checker_actions:
                attempt_status = "rejected"
            elif "APPROVED" in checker_actions:
                attempt_status = "approved"
            else:
                attempt_status = "pending_review"

            maker_logs_this_round = [
                log
                for log in logs
                if str(log.actor_role).upper() == "MAKER"
                and log.round_no == maker_round
            ]

            submitted_at = (
                maker_logs_this_round[0].created_at.isoformat()
                if maker_logs_this_round
                else None
            )

            reviewed_at = (
                checker_window_logs[-1].created_at.isoformat()
                if checker_window_logs
                else None
            )

            question_rows = []

            for item in items:
                submission = item.submissions.first()

                # Direct maker log for this attempt/question.
                direct_maker_log = (
                    SafetyChecklistResponseLog.objects.filter(
                        checklist=checklist,
                        checklist_item=item,
                        actor_role="MAKER",
                        round_no=maker_round,
                    )
                    .order_by("-created_at", "-id")
                    .first()
                )

                # If question was not edited in rework attempt,
                # carry forward latest maker response before this round.
                carried_forward = False

                maker_log = direct_maker_log

                if not maker_log:
                    maker_log = (
                        SafetyChecklistResponseLog.objects.filter(
                            checklist=checklist,
                            checklist_item=item,
                            actor_role="MAKER",
                            round_no__lte=maker_round,
                        )
                        .order_by("-round_no", "-created_at", "-id")
                        .first()
                    )
                    carried_forward = bool(maker_log)

                checker_log = (
                    SafetyChecklistResponseLog.objects.filter(
                        checklist=checklist,
                        checklist_item=item,
                        actor_role="CHECKER",
                        round_no__gt=maker_round,
                    )
                    .filter(
                        round_no__lt=next_maker_round
                        if next_maker_round is not None
                        else 999999999
                    )
                    .order_by("-round_no", "-created_at", "-id")
                    .first()
                )
                
                
                
                checker_action = (
                    str(checker_log.action or "").upper()
                    if checker_log
                    else ""
                )

                if checker_action == "APPROVED":
                    history_status = "completed"
                elif checker_action == "REJECTED":
                    history_status = "rejected_by_checker"
                elif checker_window_logs and maker_log:
                    # Backward compatibility:
                    # Old rejected reviews logged only rejected questions.
                    # Non-rejected questions had no checker log and remained pending_checker.
                    # In the intended flow, these questions are approved by omission.
                    history_status = "completed"
                else:
                    history_status = submission.status if submission else ""
                

                question_rows.append(
                    {
                        "item_id": item.id,
                        "submission_id": submission.id if submission else None,
                        "question": item.title,
                        "photo_required": bool(item.photo_required),
                        "status": history_status,
                        "carried_forward": carried_forward,
                        "maker": self._log_payload_for_history(maker_log),
                        "checker": self._log_payload_for_history(checker_log),
                    }
                )

            attempts.append(
                {
                    "attempt_no": attempt_no,
                    "maker_round_no": maker_round,
                    "status": attempt_status,
                    "submitted_at": submitted_at,
                    "reviewed_at": reviewed_at,
                    "questions": question_rows,
                }
            )

        return Response(
            {
                # "checklist": {
                #     "id": checklist.id,
                #     "name": checklist.name,
                #     "status": checklist.status,
                #     "project_id": checklist.project_id,
                #     "created_at": checklist.created_at.isoformat()
                #     if checklist.created_at
                #     else None,
                #     "report_header_meta": self._build_safety_report_meta(checklist, request),
                # },
                
                "checklist": self._build_safety_history_checklist_payload(
                    checklist,
                    request,
                ),
                "summary": {
                    "attempt_count": len(attempts),
                    "history_available": True,
                },
                "attempts": attempts,
            },
            status=status.HTTP_200_OK,
        )



class ChecklistItemOptionViewSet(viewsets.ModelViewSet):
    queryset = ChecklistItemOption.objects.all()
    serializer_class = ChecklistItemOptionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def create(self, request, *args, **kwargs):
        print("Creating ChecklistItemOption with data:", request.data)
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("ChecklistItemOption Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)
        self.perform_create(serializer)
        print("ChecklistItemOption created successfully:", serializer.data)
        return Response(serializer.data, status=201)


class ChecklistViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]
    queryset = Checklist.objects.all()
    serializer_class = ChecklistSerializer

    def perform_create(self, serializer):
        serializer.save(created_by_id=self.request.user.id)

    def create(self, request, *args, **kwargs):
        not_initialized = request.data.get("not_initialized", False)
        print("Received not_initialized:", not_initialized, type(not_initialized))
        print("Creating Checklist with data:", request.data)

        for field in ["project_id", "purpose_id", "category", "name"]:
            if not request.data.get(field):
                return Response({field: [f"This field is required."]}, status=400)

        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("Checklist Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)

        instance = serializer.save(created_by_id=self.request.user.id)

        if not_initialized in [True, "true", "True", 1, "1"]:
            instance.status = "in_progress"
            instance.save(update_fields=["status"])
            print("Checklist status updated to in_progress")

        out_serializer = self.get_serializer(instance)
        print("Checklist created successfully:", out_serializer.data)
        return Response(out_serializer.data, status=201)

    def get_queryset(self):
        queryset = super().get_queryset()
        # Legacy checklist views: exclude safety checklists (safety uses /safety/checklists/)
        queryset = queryset.filter(safety_template_id__isnull=True)
        project_id = self.request.query_params.get("project")
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        return queryset

    @action(detail=False, methods=["get"], url_path="my-checklists")
    def my_checklists(self, request):
        user_id = request.user.id
        checklists = self.get_queryset().filter(created_by_id=user_id)
        serializer = self.get_serializer(checklists, many=True)
        return Response(serializer.data)

class ChecklistItemViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]
    queryset = ChecklistItem.objects.all()
    serializer_class = ChecklistItemSerializer

    def create(self, request, *args, **kwargs):
        print("Creating ChecklistItem with data:", request.data)

        if not request.data.get("checklist"):
            return Response({"checklist": ["This field is required."]}, status=400)

        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("ChecklistItem Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)

        # Get the parent checklist instance
        checklist_id = request.data.get("checklist")
        try:
            checklist = Checklist.objects.get(id=checklist_id)
        except Checklist.DoesNotExist:
            return Response({"checklist": ["Invalid checklist ID."]}, status=400)

        # Save the item first (so you get an instance)
        item = serializer.save()

        # Set status if parent checklist is in_progress
        if checklist.status == "in_progress":
            item.status = "pending_for_inspector"
            item.save(update_fields=["status"])

        out_serializer = self.get_serializer(item)
        print("ChecklistItem created successfully:", out_serializer.data)
        return Response(out_serializer.data, status=201)

    @action(detail=False, methods=["get"])
    def by_checklist(self, request):
        checklist_id = request.query_params.get("checklist_id")
        if not checklist_id:
            return Response({"error": "checklist_id is required"}, status=400)
        items = self.get_queryset().filter(checklist_id=checklist_id)
        serializer = self.get_serializer(items, many=True)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        print("PATCH data:", request.data)
        instance = self.get_object()
        print(
            "PATCH for ChecklistItem ID:",
            instance.id,
            "Current status:",
            instance.status,
        )

        serializer = self.get_serializer(instance, data=request.data, partial=True)
        if not serializer.is_valid():
            print("PATCH Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)

        updated_item = serializer.save()
        print(
            "PATCH successful for ChecklistItem ID:",
            updated_item.id,
            "Updated status:",
            updated_item.status,
        )
        return Response(self.get_serializer(updated_item).data)


class ChecklistItemSubmissionViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]
    queryset = ChecklistItemSubmission.objects.all()
    serializer_class = ChecklistItemSubmissionSerializer

    def create(self, request, *args, **kwargs):
        # print("Creating ChecklistItemSubmission with data:", request.data)
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("ChecklistItemSubmission Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)
        self.perform_create(serializer)
        # print("ChecklistItemSubmission created successfully:", serializer.data)
        return Response(serializer.data, status=201)

    @action(detail=False, methods=["get"])
    def All_Checklist_Record(self, request):
        check_listItem_id = request.query_params.get("check_listItem_id")
        if not check_listItem_id:
            return Response({"error": "checklistItem_id is required"}, status=400)
        items = self.get_queryset().filter(checklist_item_id=check_listItem_id)
        serializer = self.get_serializer(items, many=True)
        return Response(serializer.data)


class StartChecklistItemAPIView(APIView):
    def post(self, request, user_id, item_id):
        try:
            item = ChecklistItem.objects.get(id=item_id, status="NOT_STARTED")
        except ChecklistItem.DoesNotExist:
            return Response(
                {"error": "ChecklistItem not found or not in NOT_STARTED status."},
                status=404,
            )

        item.status = "IN_PROGRESS"
        item.save()

        submission = ChecklistItemSubmission.objects.create(
            checklist_item=item, status="IN_PROGRESS", user=user_id
        )

        return Response(
            {
                "item": ChecklistItemSerializer(
                    item, context={"request": request}
                ).data,
                "submission": ChecklistItemSubmissionSerializer(
                    submission, context={"request": request}
                ).data,
            },
            status=201,
        )


class ChecklistItemInProgressByUserView(APIView):
    def get(self, request, user_id):
        submissions = ChecklistItemSubmission.objects.filter(
            status="IN_PROGRESS", user=user_id
        )
        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class ChecklistItemCompletedByUserView(APIView):
    def get(self, request, user_id):
        submissions = ChecklistItemSubmission.objects.filter(
            status="COMPLETED", user=user_id
        )
        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class ChecklistItemByCategoryStatusView(APIView):
    def get(self, request, cat_or_subcat_id):
        checklist_ids = (
            Checklist.objects.filter(status="NOT_STARTED")
            .filter(Q(category=cat_or_subcat_id) | Q(category_level1=cat_or_subcat_id))
            .values_list("id", flat=True)
        )
        items = ChecklistItem.objects.filter(
            checklist_id__in=checklist_ids, status="NOT_STARTED"
        )
        serializer = ChecklistItemSerializer(items, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AccessibleChecklistsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    USER_SERVICE_URL = "https://{local}:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header

        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        q = Q()
        for access in accesses:
            # Category containment logic
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"category_level{i}": access[key]})
                    else:
                        break

            # Location containment logic
            loc_q = Q()
            if access.get("flat_id"):
                loc_q &= Q(flat_id=access["flat_id"])
            elif access.get("zone_id"):
                loc_q &= Q(zone_id=access["zone_id"])
            elif access.get("building_id"):
                loc_q &= Q(building_id=access["building_id"])
            # If only project-level access, don't filter further (loc_q empty =
            # all)

            q |= cat_q & loc_q

        checklists = Checklist.objects.filter(
            project_id=project_id, status="NOT_STARTED"
        )
        if q:  # Only apply if any access was provided
            checklists = checklists.filter(q).distinct()
        else:
            checklists = Checklist.objects.none()

        serializer = ChecklistSerializer(checklists, many=True)
        print(serializer.data)
        return Response(serializer.data, status=200)


# class MyInProgressChecklistItemSubmissions(APIView):
class AccessibleChecklistsWithPendingCheckerSubmissionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # USER_SERVICE_URL = "https://konstruct.world/users/user-access/"
    USER_SERVICE_URL = "https://{local}:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header

        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()
        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )

        q = Q()
        for access in accesses:
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"category_level{i}": access[key]})
                    else:
                        break
            loc_q = Q()
            if access.get("flat_id"):
                loc_q &= Q(flat_id=access["flat_id"])
            elif access.get("zone_id"):
                loc_q &= Q(zone_id=access["zone_id"])
            elif access.get("building_id"):
                loc_q &= Q(building_id=access["building_id"])
            q |= cat_q & loc_q

        checklists = Checklist.objects.filter(
            project_id=project_id, status="IN_PROGRESS"
        )
        if q:
            checklists = checklists.filter(q).distinct()
        else:
            checklists = Checklist.objects.none()

        serializer = ChecklistWithItemsAndPendingSubmissionsSerializer(
            checklists, many=True
        )
        data = serializer.data

        # Filter out checklists with no items or where all items have no
        # pending submissions
        filtered_data = []
        for cl in data:
            items_with_pending = [
                item for item in cl.get("items", []) if item.get("submissions")
            ]
            if items_with_pending:
                cl["items"] = items_with_pending
                filtered_data.append(cl)
        print(filtered_data)
        return Response(filtered_data, status=200)


class CreateSubmissionsForChecklistItemsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        checklist_id = request.data.get("checklist_id")
        user_id = request.user.id

        if not checklist_id:
            return Response({"detail": "checklist_id is required."}, status=400)
        checklist = Checklist.objects.get(id=checklist_id)
        checklist.status = "IN_PROGRESS"
        checklist.save()

        items = ChecklistItem.objects.filter(checklist_id=checklist_id)
        created = []
        for item in items:
            obj, created_flag = ChecklistItemSubmission.objects.get_or_create(
                checklist_item=item,
                user=user_id,
            )
            item.status = "IN_PROGRESS"
            item.save()
            created.append(obj.id)

        return Response(
            {
                "message": f"Submissions created for checklist {checklist_id}",
                "submission_ids": created,
            },
            status=status.HTTP_201_CREATED,
        )


class PatchChecklistItemSubmissionAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        submission_id = request.data.get("submission_id")
        maker_photo = request.FILES.get("maker_photo")

        if not submission_id:
            return Response({"detail": "submission_id is required."}, status=400)

        try:
            submission = ChecklistItemSubmission.objects.get(id=submission_id)
        except ChecklistItemSubmission.DoesNotExist:
            return Response(
                {"detail": "ChecklistItemSubmission not found."}, status=404
            )

        submission.status = "COMPLETED"
        submission.save()
        if maker_photo:
            submission.maker_photo = maker_photo

            submission.save(update_fields=["maker_photo"])
            item = submission.checklist_item
            item.status = "DONE"
            item.save(update_fields=["status"])
            return Response(
                {
                    "message": "Photo uploaded to ChecklistItemSubmission.",
                    "submission_id": submission.id,
                    "maker_photo": (
                        submission.maker_photo.url if submission.maker_photo else None
                    ),
                },
                status=200,
            )
        else:
            item = submission.checklist_item
            item.status = "DONE"
            item.save(update_fields=["status"])
            return Response(
                {
                    "message": "ChecklistItem marked as DONE.",
                    "checklist_item_id": item.id,
                    "status": item.status,
                },
                status=200,
            )


class MyHierarchicalVerificationsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user_id = request.user.id
        print(f"🔍 Fetching verifications for checker user_id: {user_id}")

        try:
            # Method 1: Try direct ORM query first
            print("🔄 Attempting direct ORM query...")

            try:
                checklists = Checklist.objects.filter(
                    items_submissions_checked_by_id=user_id,
                    items_submissionsselected_option_isnull=True,
                ).distinct()
                print(f"📊 Direct query found {checklists.count()} checklists")
            except Exception as orm_error:
                print(f"⚠ Direct ORM query failed: {orm_error}")
                checklists = Checklist.objects.none()

            # Method 2: Fallback to submission-based lookup
            if checklists.count() == 0:
                print("🔄 Using fallback method: submission-based lookup...")

                # Get all pending submissions for this checker
                pending_submissions = ChecklistItemSubmission.objects.filter(
                    checked_by_id=user_id, selected_option__isnull=True
                )

                print(
                    f"📝 Found {pending_submissions.count()} pending submissions for checker {user_id}"
                )

                if pending_submissions.exists():
                    # Get checklist IDs from those submissions
                    checklist_ids = set()
                    for submission in pending_submissions:
                        if (
                            submission.checklist_item
                            and submission.checklist_item.checklist
                        ):
                            checklist_ids.add(submission.checklist_item.checklist.id)

                    print(f"📋 Found checklist IDs: {list(checklist_ids)}")

                    # Get the checklists
                    checklists = Checklist.objects.filter(id__in=checklist_ids)
                    print(f"📊 Fallback method found {checklists.count()} checklists")

            if checklists.count() == 0:
                print("ℹ No checklists found needing verification")
                return Response([], status=200)

            # Serialize the checklists
            serializer = ChecklistWithNestedItemsSerializer(
                checklists, many=True, context={"request": request}
            )

            print(f"📦 Serialized {len(serializer.data)} checklists")

            # Filter to only include items with pending submissions
            data = []
            for checklist in serializer.data:
                items_with_pending_subs = []

                for item in checklist["items"]:
                    # Only include items that have submissions needing
                    # verification
                    pending_subs = [
                        sub
                        for sub in item["submissions"]
                        if (
                            sub["selected_option"] is None
                            and sub["checked_by_id"] == user_id
                        )
                    ]

                    if pending_subs:
                        # Create a copy of the item with only pending
                        # submissions
                        item_copy = item.copy()
                        item_copy["submissions"] = pending_subs
                        items_with_pending_subs.append(item_copy)
                        print(
                            f"  📝 Item {item['id']}: {len(pending_subs)} pending submissions"
                        )

                if items_with_pending_subs:
                    checklist_copy = checklist.copy()
                    checklist_copy["items"] = items_with_pending_subs
                    checklist_copy["total_pending_verifications"] = sum(
                        len(item["submissions"]) for item in items_with_pending_subs
                    )
                    data.append(checklist_copy)
                    print(
                        f"✅ Checklist {checklist['id']}: {checklist['name']} has {len(items_with_pending_subs)} items to verify"
                    )

            print(f"🎯 Returning {len(data)} checklists for verification")

            # Debug: Print sample data structure
            if data:
                sample_checklist = data[0]
                print(f"📋 Sample checklist structure:")
                print(f"  - ID: {sample_checklist.get('id')}")
                print(f"  - Name: {sample_checklist.get('name')}")
                print(f"  - Items count: {len(sample_checklist.get('items', []))}")
                if sample_checklist.get("items"):
                    sample_item = sample_checklist["items"][0]
                    print(
                        f"  - Sample item submissions: {len(sample_item.get('submissions', []))}"
                    )

            return Response(data, status=200)

        except Exception as e:
            print(f"❌ Error in MyHierarchicalVerificationsAPIView: {str(e)}")
            import traceback

            traceback.print_exc()
            return Response(
                {"error": f"Failed to fetch verifications: {str(e)}"}, status=500
            )


class BulkVerifyChecklistItemSubmissionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        ids = request.data.get("submission_ids")
        user_id = request.user.id

        if not ids or not isinstance(ids, list):
            return Response({"detail": "submission_ids (list) required."}, status=400)

        updated = []
        for submission_id in ids:
            try:
                submission = ChecklistItemSubmission.objects.get(id=submission_id)
            except ChecklistItemSubmission.DoesNotExist:
                continue

            submission.checked_by_id = user_id
            submission.checked_at = timezone.now()
            submission.save(update_fields=["checked_by_id", "checked_at"])

            # Update related item
            item = submission.checklist_item
            # item.status = "VERIFYING"
            item.save(update_fields=["status"])

            updated.append(submission_id)

        return Response(
            {
                "message": "Submissions verified and checklist items set to VERIFYING.",
                "verified_submission_ids": updated,
            },
            status=200,
        )


class VerifyChecklistItemSubmissionAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        # Print the whole request.data and request.FILES for debugging
        # print("PATCH DATA:", request.data)
        # print("PATCH FILES:", request.FILES)

        submission_id = request.data.get("submission_id")
        role = request.data.get("role")  # "checker" or "inspector"
        option_id = request.data.get("option_id")
        check_remark = request.data.get("check_remark", "")
        check_photo = request.FILES.get("check_photo", None)

        # Print parsed values
        print("submission_id:", submission_id)
        print("role:", role)
        print("option_id:", option_id)
        print("check_remark:", check_remark)
        print("check_photo:", check_photo)

        if not submission_id or not role or not option_id:
            print("❌ Required field missing in request")
            return Response(
                {"detail": "submission_id, role, and option_id are required."},
                status=400,
            )

        # Get objects
        try:
            submission = ChecklistItemSubmission.objects.select_related(
                "checklist_item"
            ).get(id=submission_id)
        except ChecklistItemSubmission.DoesNotExist:
            print("❌ Submission not found")
            return Response(
                {"detail": "ChecklistItemSubmission not found."}, status=404
            )

        try:
            option = ChecklistItemOption.objects.get(id=option_id)
        except ChecklistItemOption.DoesNotExist:
            print("❌ Option not found")
            return Response({"detail": "ChecklistItemOption not found."}, status=404)

        item = submission.checklist_item
        print("item", item.status)
        print("item", item.id)
        # --- Checker Logic ---
        if role == "checker":
            print("Checker logic triggered. Current item.status:", item.status)
            if item.status not in ["DONE", "IN_PROGRESS"]:
                print("❌ Item status is not DONE (it's %s)" % item.status)
                return Response(
                    {"detail": "Item must be DONE before checker can act."}, status=400
                )
            submission.check_remark = check_remark
            submission.checked_by_id = request.user.id
            submission.checked_at = timezone.now()
            # submission.selected_option = option

            if option.value == "N":
                # Mark the current submission as rejected and item not started
                item.status = "NOT_STARTED"
                submission.status = "REJECTED"
                item.save(update_fields=["status"])
                submission.save(
                    update_fields=[
                        "check_remark",
                        "checked_by_id",
                        "checked_at",
                        "status",
                    ]
                )
                item.status = "IN_PROGRESS"
                item.save(update_fields=["status"])
                new_submission = ChecklistItemSubmission.objects.create(
                    checklist_item=item,
                    status="IN_PROGRESS",
                    user=submission.user,  # reassign to the original maker
                )

                print(
                    f"Reopened item {item.id} for Maker {submission.user}, new submission {new_submission.id}"
                )

            elif option.value == "P":
                item.status = "VERIFIED"
            else:
                print("❌ Invalid option value for checker:", option.value)
                return Response({"detail": "Invalid option for checker."}, status=400)

            item.save(update_fields=["status"])
            submission.save(
                update_fields=["check_remark", "checked_by_id", "checked_at", "status"]
            )

        # --- Inspector Logic ---
        elif role == "SUPERVISOR":
            print("Supervisor logic triggered. Current item.status:", item.status)
            if item.status != "VERIFIED":
                print("❌ Item status is not VERIFIED (it's %s)" % item.status)
                return Response(
                    {"detail": "Item must be VERIFIED before supervisor can act."},
                    status=400,
                )
            if check_photo:
                submission.check_photo = check_photo
            submission.check_remark = check_remark
            submission.inspected_by_id = request.user.id
            submission.inspected_at = timezone.now()
            # submission.selected_option = option

            if option.value == "P":
                item.status = "COMPLETED"
                submission.status = "COMPLETED"
                item.save(update_fields=["status"])
                submission.save(
                    update_fields=[
                        "check_photo",
                        "check_remark",
                        "inspected_by_id",
                        "inspected_at",
                        "status",
                    ]
                )
            elif option.value == "N":
                # Supervisor rejected: restart for maker
                item.status = "NOT_STARTED"
                submission.status = "REJECTED"
                item.save(update_fields=["status"])
                submission.save(
                    update_fields=[
                        "check_photo",
                        "check_remark",
                        "inspected_by_id",
                        "inspected_at",
                        "status",
                    ]
                )
                # Mark item as IN_PROGRESS for new submission
                item.status = "IN_PROGRESS"
                item.save(update_fields=["status"])
                new_submission = ChecklistItemSubmission.objects.create(
                    checklist_item=item,
                    status="IN_PROGRESS",
                    user=submission.user,  # original maker
                )
                print(
                    f"Reopened item {item.id} for Maker {submission.user}, new submission {new_submission.id}"
                )
            else:
                print("❌ Invalid option value for supervisor:", option.value)
                return Response(
                    {"detail": "Invalid option for supervisor."}, status=400
                )

            item.save(update_fields=["status"])
            submission.save(
                update_fields=[
                    "check_photo",
                    "check_remark",
                    "inspected_by_id",
                    "inspected_at",
                    "status",
                ]
            )
        else:
            print("❌ Invalid role:", role)
            return Response(
                {"detail": "Invalid role. Must be 'checker' or 'inspector'."},
                status=400,
            )

        print("✅ Success! Item and submission updated.")
        return Response(
            {
                "item_id": item.id,
                "item_status": item.status,
                "submission_id": submission.id,
                "submission_status": submission.status,
            },
            status=200,
        )


class VerifiedByCheckerPendingInspectorAPIView(APIView):
    permission_classes = [IsAuthenticated]
    USER_SERVICE_URL = "http://192.168.23.214:8000/api/user-access/"

    def get(self, request):
        user_id = request.user.id
        project_id = request.query_params.get("project_id")

        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header:
            token = auth_header.split(" ")[1] if " " in auth_header else auth_header

        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            resp = requests.get(
                self.USER_SERVICE_URL,
                params={"user_id": user_id, "project_id": project_id},
                timeout=5,
                headers=headers,
            )
            if resp.status_code != 200:
                return Response({"detail": "Could not fetch user access"}, status=400)
            accesses = resp.json()

        except Exception as e:
            return Response(
                {"detail": "User service error", "error": str(e)}, status=400
            )
        print(accesses)
        print(Checklist.objects.filter(project_id=34))
        q = Q()
        for access in accesses:
            cat_q = Q()
            if access.get("category"):
                cat_q &= Q(checklist__category=access["category"])
                for i in range(1, 7):
                    key = f"CategoryLevel{i}"
                    if access.get(key) is not None:
                        cat_q &= Q(**{f"checklist__category_level{i}": access[key]})
                    else:
                        break

            loc_q = Q()
            if access.get("flat_id"):
                loc_q &= Q(checklist__flat_id=access["flat_id"])
            elif access.get("zone_id"):
                loc_q &= Q(checklist__zone_id=access["zone_id"])
            elif access.get("building_id"):
                loc_q &= Q(checklist__building_id=access["building_id"])

            q |= cat_q & loc_q

        checklist_items = ChecklistItem.objects.filter(status="VERIFIED")

        submissions = ChecklistItemSubmission.objects.filter(
            checklist_item__in=checklist_items,
            status="COMPLETED",
            checked_by_id__isnull=False,
            checked_at__isnull=False,
            inspected_by_id__isnull=True,
            inspected_at__isnull=True,
            # selected_option__isnull=True,
        ).order_by("-accepted_at")

        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )

        print("🔍 Submissions Data:", serializer.data)

        return Response(serializer.data, status=200)


class MyChecklistItemSubmissions(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.user.id
        submissions = ChecklistItemSubmission.objects.filter(user=user_id)
        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )
        return Response(serializer.data)


class PendingVerificationsForCheckerAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.user.id
        # Find all checklists where this user is a checker
        checklists = Checklist.objects.filter(roles_json__checker__contains=[user_id])
        submissions = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__in=checklists,
            checked_by_id__isnull=True,  # Not yet checked
            status="DONE",
        )
        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )
        return Response(serializer.data)


class PendingVerificationsForSupervisorAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.user.id
        checklists = Checklist.objects.filter(
            roles_json__supervisor__contains=[user_id]
        )
        submissions = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist__in=checklists,
            inspected_by_id__isnull=True,
            status="VERIFIED",
        )
        serializer = ChecklistItemSubmissionSerializer(
            submissions, many=True, context={"request": request}
        )
        return Response(serializer.data)


class PatchChecklistRolesJsonAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, checklist_id):
        # Accept roles_json as a dict or string
        roles_json = request.data.get("roles_json")
        if not roles_json:
            return Response({"roles_json": "This field is required."}, status=400)
        # Parse JSON if sent as a string
        if isinstance(roles_json, str):
            try:
                roles_json = json.loads(roles_json)
            except Exception as e:
                return Response({"roles_json": "Invalid JSON format."}, status=400)
        # Get the checklist
        try:
            checklist = Checklist.objects.get(id=checklist_id)
        except Checklist.DoesNotExist:
            return Response({"error": "Checklist not found."}, status=404)
        # Update and save
        checklist.roles_json = roles_json
        checklist.save(update_fields=["roles_json"])
        return Response(
            {"message": "roles_json updated.", "roles_json": checklist.roles_json},
            status=200,
        )


class ChecklistProjectDeepDeleteAPIView(APIView):
    """
    🔴 INTERNAL ONLY
    DELETE /internal/projects/<project_id>/deep-delete/

    Deletes *all* checklist-related data for a project:
      - StageHistory rows with project = project_id
      - Checklist rows with project_id = project_id
        (ChecklistItem, ChecklistItemSubmission, ChecklistItemSubmissionImage, etc.
         are removed via CASCADE)
    """

    permission_classes = [IsAuthenticated]

    def delete(self, request, project_id: int):
        user = request.user
        if not user.is_staff:
            return Response(
                {"detail": "Only SUPERADMIN can deep-delete project checklists."},
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            stage_hist_qs = StageHistory.objects.filter(project=project_id)
            sh_deleted, _ = stage_hist_qs.delete()

            checklist_qs = Checklist.objects.filter(project_id=project_id)
            cl_deleted, _ = checklist_qs.delete()

        return Response(
            {
                "project_id": project_id,
                "deleted": {
                    "stage_history": sh_deleted,
                    "checklists": cl_deleted,
                },
            },
            status=status.HTTP_200_OK,
        )


# views.py  (FlatReportAPIView ke just neeche daal do)
from collections import defaultdict
import os
import requests
from django.conf import settings
from django.template.loader import render_to_string
try:
    import weasyprint
except Exception:
    weasyprint = None

from rest_framework.views import APIView
from rest_framework.response import Response
from django.http import HttpResponse
from django.template.loader import render_to_string
from rest_framework import permissions, status

from .models import Checklist

"""
class FlatOverviewAPIView(FlatReportAPIView):
    Flat ka OVERVIEW matrix:

    - Left side rows  = questions (ChecklistItem.title)
    - Columns         = rooms (Living, Kitchen, Bedroom, ...)
    - Har cell mein   = total / pending / completed / rejected counts
                        + derived "status" (pending/completed/rejected)

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, flat_id):
        token = self._get_token(request)
        filters = self._extract_filters(request)

        # ---- Flat details (for top header) ----
        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response({"error": "Flat not found"}, status=status.HTTP_404_NOT_FOUND)

        # ---- Checklist base queryset (flat-wise) ----
        checklists = (
            Checklist.objects
            .filter(flat_id=flat_id)
            .prefetch_related("items__submissions")
        )

        # Stage filter (same as report)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        project_id = flat_data.get("project")

        # Completion banner (StageHistory)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # Stage name (table top ke upar dikhane ke liye)
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        # ---- MAIN: room x question matrix ----
        matrix = self._build_room_question_matrix(checklists, filters, token)

        data = {
            "flat": flat_data,                      # flat ke full details (project, building, level, etc.)
            "stage": {
                "id": stage_id,
                "name": stage_name,
            },
            "rooms": matrix["rooms"],              # [{id, name}, ...]  -> columns
            "questions": matrix["questions"],      # rows + cells
            "summary": matrix["summary"],          # overall counts
            "completion": completion,
            "report_date": self._current_date(),
            "filters": filters,                    # same structure as report
        }

        # PDF generate karega (flat_overview.html se)
        pdf_url = self._generate_overview_pdf(flat_id, data)
        data["pdf_url"] = pdf_url

        return Response(data, status=status.HTTP_200_OK)

    # ----------------------------------------------------
    # Room helper
    # ----------------------------------------------------
    def _get_room_name(self, room_id, token):
        Room ka naam nikaalne ke liye helper.
        if not room_id:
            return "Flat"

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                body = resp.json()
                return (
                    body.get("name")
                    or body.get("room_name")
                    or body.get("title")
                    or f"Room {room_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")

        return f"Room {room_id}"

    # ----------------------------------------------------
    # Matrix builder: questions x rooms
    # ----------------------------------------------------
    def _build_room_question_matrix(self, checklists, filters, token):
        Output structure:

        {
          "rooms": [
            {"id": 10, "name": "LIVING DINING"},
            {"id": 11, "name": "KITCHEN"},
            ...
          ],
          "questions": [
            {
              "title": "Water Lines Height and Place",
              "total_count": 8,
              "pending": 2,
              "completed": 6,
              "rejected": 0,
              "cells": [
                 {
                   "room_id": 10,
                   "total": 1,
                   "pending": 1,
                   "completed": 0,
                   "rejected": 0,
                   "status": "pending"
                 },
                 ...
              ]
            },
            ...
          ],
          "summary": { total_checkpoints, pending, completed, rejected }
        }

        category = (filters or {}).get("category") if filters else None
        if category:
            category = category.strip()

        from_date_obj = filters.get("from_date_obj") if filters else None
        to_date_obj = filters.get("to_date_obj") if filters else None

        has_sub_filters = False
        if filters:
            has_sub_filters = any(
                [
                    from_date_obj,
                    to_date_obj,
                    filters.get("decision_role"),
                    filters.get("outcome"),
                    filters.get("with_photos"),
                ]
            )

        # item.status ko pending/completed/rejected me group karne ke liye
        PENDING_STATUSES = {
            "not_started",
            "pending_for_inspector",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "pending_for_maker",
            "pending_for_supervisor",
        }

        total = pending = completed = rejected = 0

        room_ids = set()
        room_name_cache = {}
        question_map = {}   # key = item.title, value = row

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None) or 0
            room_ids.add(room_id)

            for item in checklist.items.all():
                # --- Category filter (agar FE se bheja ho) ---
                if category:
                    item_cat = (
                        getattr(item, "category", None)
                        or getattr(item, "category_name", None)
                        or getattr(item, "category_label", None)
                    )
                    if not item_cat or str(item_cat).strip() != category:
                        continue

                # --- Submission-level filters (date, role, outcome, photos) ---
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = question_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "cells": {},        # room_id -> cell
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                    }
                    question_map[title] = row

                status = (item.status or "").lower()

                row["total_count"] += 1
                total += 1

                if status in PENDING_STATUSES:
                    row["pending"] += 1
                    pending += 1
                elif status == "completed":
                    row["completed"] += 1
                    completed += 1
                elif "reject" in status:
                    row["rejected"] += 1
                    rejected += 1

                # ---- Cell (room-wise) ----
                cell = row["cells"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "pending",
                    }
                    row["cells"][room_id] = cell

                cell["total"] += 1
                if status in PENDING_STATUSES:
                    cell["pending"] += 1
                elif status == "completed":
                    cell["completed"] += 1
                elif "reject" in status:
                    cell["rejected"] += 1

        # -------- Rooms list (columns) --------
        rooms = []
        for rid in sorted(room_ids):
            if rid not in room_name_cache:
                room_name_cache[rid] = self._get_room_name(rid, token)
            rooms.append(
                {
                    "id": rid,
                    "name": room_name_cache.get(rid),
                }
            )

        # -------- Questions list (rows + per-room cells) --------
        questions = []
        for row in question_map.values():
            cells = list(row["cells"].values())
            cells.sort(key=lambda c: c["room_id"])

            # derived cell status -> FE circle ka colour yahi se nikal sakta hai
            for cell in cells:
                if cell["rejected"] > 0:
                    cell["status"] = "rejected"
                elif cell["pending"] > 0:
                    cell["status"] = "pending"
                elif cell["completed"] == cell["total"] and cell["total"] > 0:
                    cell["status"] = "completed"
                else:
                    cell["status"] = "pending"

            row["cells"] = cells
            questions.append(row)

        # Questions ko alphabetically sort kar diya
        questions.sort(key=lambda r: r["title"].lower())

        summary = {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

        return {
            "rooms": rooms,
            "questions": questions,
            "summary": summary,
        }

    # ----------------------------------------------------
    # PDF generator for overview (different template)
    # ----------------------------------------------------
    def _generate_overview_pdf(self, flat_id, data):
        'reports/flat_overview.html' template ko render karke
        ek naya PDF banayega.
        html = render_to_string("reports/flat_overview.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT,
            f"reports/flat_{flat_id}_overview.pdf",
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)

        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)

        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_overview.pdf"
"""


"""


class FlatOverviewAPIView(FlatReportAPIView):
    Flat ka OVERVIEW matrix:

    - Left side rows  = questions (ChecklistItem.title)
    - Columns         = rooms (Living, Kitchen, Bedroom, ...)
    - Har cell mein   = total / pending / completed / rejected counts
                        + derived "status" (pending/completed/rejected/empty)

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, flat_id):
        token = self._get_token(request)
        filters = self._extract_filters(request)

        # ---- Flat details (for top header) ----
        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response(
                {"error": "Flat not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ---- Checklist base queryset (flat-wise) ----
        checklists = (
            Checklist.objects
            .filter(flat_id=flat_id)
            .prefetch_related("items__submissions")
        )

        # Stage filter (same as report)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        project_id = flat_data.get("project")

        # Completion banner (StageHistory)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # Stage name (table top ke upar dikhane ke liye)
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        # ---- MAIN: room x question matrix ----
        matrix = self._build_room_question_matrix(checklists, filters, token)

        data = {
            "flat": flat_data,          # flat ke details (project, building, level, etc.)
            "stage": {
                "id": stage_id,
                "name": stage_name,
            },
            "rooms": matrix["rooms"],          # [{id, name}, ...]  -> columns
            "questions": matrix["questions"],  # rows + cells
            "summary": matrix["summary"],      # overall counts
            "completion": completion,
            "report_date": self._current_date(),
            "filters": filters,                # same structure as report
        }

        # PDF generate karega (flat_overview.html se)
        pdf_url = self._generate_overview_pdf(flat_id, data)
        data["pdf_url"] = pdf_url

        return Response(data, status=status.HTTP_200_OK)

    # ----------------------------------------------------
    # Room helper
    # ----------------------------------------------------
    def _get_room_name(self, room_id, token):
        Room ka naam nikaalne ke liye helper.
        if not room_id:
            return "Flat"

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            if resp.status_code == 200:
                body = resp.json()
                return (
                    body.get("name")
                    or body.get("room_name")
                    or body.get("title")
                    or f"Room {room_id}"
                )
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")

        return f"Room {room_id}"

    # ----------------------------------------------------
    # Matrix builder: questions x rooms
    # ----------------------------------------------------
    def _build_room_question_matrix(self, checklists, filters, token):
        Output structure:

        {
          "rooms": [
            {"id": 10, "name": "LIVING DINNING"},
            {"id": 11, "name": "KITCHEN"},
            ...
          ],
          "questions": [
            {
              "title": "Water Lines Height and Place",
              "total_count": 8,
              "pending": 2,
              "completed": 6,
              "rejected": 0,
              "cells": [
                 {
                   "room_id": 10,
                   "total": 1,
                   "pending": 1,
                   "completed": 0,
                   "rejected": 0,
                   "status": "pending"   # pending / completed / rejected / empty
                 },
                 ...
              ]
            },
            ...
          ],
          "summary": { total_checkpoints, pending, completed, rejected }
        }
        filters = filters or {}

        # Category filter (agar FE se bheja ho)
        category = (filters.get("category") or "").strip() or None

        # Submission-level filters (date, role, outcome, photos) lagi hain ya nahi
        has_sub_filters = any(
            [
                filters.get("from_date_obj"),
                filters.get("to_date_obj"),
                filters.get("decision_role"),
                filters.get("outcome"),
                filters.get("with_photos"),
            ]
        )

        # item.status ko pending/completed/rejected me group karne ke liye
        PENDING_STATUSES = {
            "not_started",
            "pending_for_inspector",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "pending_for_maker",
            "pending_for_supervisor",
        }

        total = pending = completed = rejected = 0

        room_ids = set()
        room_name_cache = {}
        question_map = {}  # key = item.title, value = row

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None) or 0
            room_ids.add(room_id)

            for item in checklist.items.all():
                # --- Category filter (agar item/category info hai) ---
                if category:
                    item_cat = (
                        getattr(item, "category", None)
                        or getattr(item, "category_name", None)
                        or getattr(item, "category_label", None)
                    )
                    if not item_cat or str(item_cat).strip() != category:
                        continue

                # --- Submission-level filters (date, role, outcome, photos) ---
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = question_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "cells_by_room": {},  # room_id -> cell
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                    }
                    question_map[title] = row

                status = (item.status or "").lower()

                row["total_count"] += 1
                total += 1

                if status in PENDING_STATUSES:
                    row["pending"] += 1
                    pending += 1
                elif status == "completed":
                    row["completed"] += 1
                    completed += 1
                elif "reject" in status:
                    row["rejected"] += 1
                    rejected += 1

                # ---- Cell (room-wise) ----
                cell = row["cells_by_room"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells_by_room"][room_id] = cell

                cell["total"] += 1
                if status in PENDING_STATUSES:
                    cell["pending"] += 1
                elif status == "completed":
                    cell["completed"] += 1
                elif "reject" in status:
                    cell["rejected"] += 1

        # -------- Rooms list (columns) --------
        room_ids_sorted = sorted(room_ids)
        rooms = []
        for rid in room_ids_sorted:
            if rid not in room_name_cache:
                room_name_cache[rid] = self._get_room_name(rid, token)
            rooms.append(
                {
                    "id": rid,
                    "name": room_name_cache.get(rid),
                }
            )

        # -------- Questions list (rows + per-room cells) --------
        questions = []
        for row in question_map.values():
            cells_list = []
            for rid in room_ids_sorted:
                cell = row["cells_by_room"].get(rid)
                if not cell:
                    # Jis room me koi question nahi tha – empty cell
                    cell = {
                        "room_id": rid,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                else:
                    # derived cell status -> circle ka colour
                    if cell["rejected"] > 0:
                        cell["status"] = "rejected"
                    elif cell["pending"] > 0:
                        cell["status"] = "pending"
                    elif cell["completed"] == cell["total"] and cell["total"] > 0:
                        cell["status"] = "completed"
                    else:
                        cell["status"] = "pending"
                cells_list.append(cell)

            questions.append(
                {
                    "title": row["title"],
                    "total_count": row["total_count"],
                    "pending": row["pending"],
                    "completed": row["completed"],
                    "rejected": row["rejected"],
                    "cells": cells_list,
                }
            )

        # Questions ko alphabetically sort kar diya
        questions.sort(key=lambda r: r["title"].lower())

        summary = {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

        return {
            "rooms": rooms,
            "questions": questions,
            "summary": summary,
        }

    # ----------------------------------------------------
    # PDF generator for overview (different template)
    # ----------------------------------------------------
    def _generate_overview_pdf(self, flat_id, data):
        'reports/flat_overview.html' template ko render karke
        ek naya PDF banayega.
        html = render_to_string("reports/flat_overview.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT,
            f"reports/flat_{flat_id}_overview.pdf",
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)

        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)

        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_overview.pdf"

"""

"""

class FlatOverviewAPIView(FlatReportAPIView):
    Flat ka OVERVIEW matrix:

    - Left side rows  = questions (ChecklistItem.title)
    - Columns         = rooms (Living, Kitchen, Bedroom, ...)
    - Har cell mein   = total / pending / completed / rejected counts
                        + derived "status" (pending/completed/rejected/empty)

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, flat_id):
        token = self._get_token(request)
        filters = self._extract_filters(request)

        # ---- Flat details (for top header) ----
        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response(
                {"error": "Flat not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ---- Checklist base queryset (flat-wise) ----
        checklists = (
            Checklist.objects
            .filter(flat_id=flat_id)
            .prefetch_related("items__submissions")
        )

        # Stage filter (same as report)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        project_id = flat_data.get("project")

        # Completion banner (StageHistory)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # Stage name (table top ke upar dikhane ke liye)
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        # ---- MAIN: room x question matrix ----
        matrix = self._build_room_question_matrix(checklists, filters, token)

        data = {
            "flat": flat_data,          # flat ke details (project, building, level, etc.)
            "stage": {
                "id": stage_id,
                "name": stage_name,
            },
            "rooms": matrix["rooms"],          # [{id, name}, ...]  -> columns
            "questions": matrix["questions"],  # rows + cells
            "summary": matrix["summary"],      # overall counts
            "completion": completion,
            "report_date": self._current_date(),
            "filters": filters,                # same structure as report
        }

        # PDF generate karega (flat_overview.html se)
        pdf_url = self._generate_overview_pdf(flat_id, data)
        data["pdf_url"] = pdf_url

        return Response(data, status=status.HTTP_200_OK)

    # ----------------------------------------------------
    # Room helper
    # ----------------------------------------------------
    def _get_room_name(self, room_id, token):
        Room ka naam nikaalne ke liye helper.
        https://konstruct.world/projects/rooms/<id>/
        Response example:
        {"id":195,"rooms":"Living-Dining","Project":103}
        if not room_id:
            # Jis checklist ka room assign nahi hai -> overall flat
            return "Flat"

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            resp.raise_for_status()
            body = resp.json()

            # 🔹 API ka "rooms" field use karega
            return (
                body.get("rooms")          # <- Living-Dining, Bedroom, etc.
                or body.get("name")
                or body.get("room_name")
                or body.get("title")
                or f"Room {room_id}"
            )
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")

        return f"Room {room_id}"

    # ----------------------------------------------------
    # Matrix builder: questions x rooms
    # ----------------------------------------------------
    def _build_room_question_matrix(self, checklists, filters, token):
        Output structure:

        {
          "rooms": [
            {"id": 10, "name": "LIVING DINNING"},
            {"id": 11, "name": "KITCHEN"},
            ...
          ],
          "questions": [
            {
              "title": "Water Lines Height and Place",
              "total_count": 8,
              "pending": 2,
              "completed": 6,
              "rejected": 0,
              "cells": [
                 {
                   "room_id": 10,
                   "total": 1,
                   "pending": 1,
                   "completed": 0,
                   "rejected": 0,
                   "status": "pending"   # pending / completed / rejected / empty
                 },
                 ...
              ]
            },
            ...
          ],
          "summary": { total_checkpoints, pending, completed, rejected }
        }
        filters = filters or {}

        # Category filter (agar FE se bheja ho)
        category = (filters.get("category") or "").strip() or None

        # Submission-level filters (date, role, outcome, photos) lagi hain ya nahi
        has_sub_filters = any(
            [
                filters.get("from_date_obj"),
                filters.get("to_date_obj"),
                filters.get("decision_role"),
                filters.get("outcome"),
                filters.get("with_photos"),
            ]
        )

        # item.status ko pending/completed/rejected me group karne ke liye
        PENDING_STATUSES = {
            "not_started",
            "pending_for_inspector",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "pending_for_maker",
            "pending_for_supervisor",
        }

        total = pending = completed = rejected = 0

        room_ids = set()
        room_name_cache = {}
        question_map = {}  # key = item.title, value = row

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None) or 0
            room_ids.add(room_id)

            for item in checklist.items.all():
                # --- Category filter (agar item/category info hai) ---
                if category:
                    item_cat = (
                        getattr(item, "category", None)
                        or getattr(item, "category_name", None)
                        or getattr(item, "category_label", None)
                    )
                    if not item_cat or str(item_cat).strip() != category:
                        continue

                # --- Submission-level filters (date, role, outcome, photos) ---
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = question_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "cells_by_room": {},  # room_id -> cell
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                    }
                    question_map[title] = row

                status = (item.status or "").lower()

                row["total_count"] += 1
                total += 1

                if status in PENDING_STATUSES:
                    row["pending"] += 1
                    pending += 1
                elif status == "completed":
                    row["completed"] += 1
                    completed += 1
                elif "reject" in status:
                    row["rejected"] += 1
                    rejected += 1

                # ---- Cell (room-wise) ----
                cell = row["cells_by_room"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells_by_room"][room_id] = cell

                cell["total"] += 1
                if status in PENDING_STATUSES:
                    cell["pending"] += 1
                elif status == "completed":
                    cell["completed"] += 1
                elif "reject" in status:
                    cell["rejected"] += 1

        # -------- Rooms list (columns) --------
        room_ids_sorted = sorted(room_ids)
        rooms = []
        for rid in room_ids_sorted:
            if rid not in room_name_cache:
                room_name_cache[rid] = self._get_room_name(rid, token)
            rooms.append(
                {
                    "id": rid,
                    "name": room_name_cache.get(rid),
                }
            )

        # -------- Questions list (rows + per-room cells) --------
        questions = []
        for row in question_map.values():
            cells_list = []
            for rid in room_ids_sorted:
                cell = row["cells_by_room"].get(rid)
                if not cell:
                    # Jis room me koi question nahi tha – empty cell
                    cell = {
                        "room_id": rid,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                else:
                    # derived cell status -> circle ka colour
                    if cell["rejected"] > 0:
                        cell["status"] = "rejected"
                    elif cell["pending"] > 0:
                        cell["status"] = "pending"
                    elif cell["completed"] == cell["total"] and cell["total"] > 0:
                        cell["status"] = "completed"
                    else:
                        cell["status"] = "pending"
                cells_list.append(cell)

            questions.append(
                {
                    "title": row["title"],
                    "total_count": row["total_count"],
                    "pending": row["pending"],
                    "completed": row["completed"],
                    "rejected": row["rejected"],
                    "cells": cells_list,
                }
            )

        # Questions ko alphabetically sort kar diya
        questions.sort(key=lambda r: r["title"].lower())

        summary = {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

        return {
            "rooms": rooms,
            "questions": questions,
            "summary": summary,
        }

    # ----------------------------------------------------
    # PDF generator for overview (different template)
    # ----------------------------------------------------
    def _generate_overview_pdf(self, flat_id, data):
        'reports/flat_overview.html' template ko render karke
        ek naya PDF banayega.
        html = render_to_string("reports/flat_overview.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT,
            f"reports/flat_{flat_id}_overview.pdf",
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)

        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)

        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_overview.pdf"

"""


class FlatOverviewAPIView(FlatReportAPIView):
    """
    Flat ka OVERVIEW matrix:

    - Left side rows  = questions (ChecklistItem.title)
    - Columns         = rooms (Living, Kitchen, Bedroom, ...)
    - Har cell mein   = total / pending / completed / rejected counts
                        + derived "status" (pending/completed/rejected/empty)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, flat_id):
        token = self._get_token(request)
        filters = self._extract_filters(request)

        # ---- Flat details (for top header) ----
        flat_data = self._get_flat_details(flat_id, token)
        if not flat_data:
            return Response(
                {"error": "Flat not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ---- Checklist base queryset (flat-wise) ----
        checklists = Checklist.objects.filter(flat_id=flat_id).prefetch_related(
            "items__submissions"
        )

        # Stage filter (same as report)
        stage_id = filters.get("stage_id")
        if stage_id:
            checklists = checklists.filter(stage_id=stage_id)

        # 🔹 Category filter at CHECKLIST level (same as report)
        category_id = filters.get("category_id")
        if category_id:
            checklists = checklists.filter(category=category_id)

        project_id = flat_data.get("project")

        # Completion banner (StageHistory)
        sh_rows = self._get_flat_stagehistory(project_id, flat_id)
        completion = self._compute_completion_banner(sh_rows, token)

        # Stage name (table top ke upar dikhane ke liye)
        stage_name = None
        if stage_id:
            stage_name = self._get_stage_name(stage_id, token)

        # ---- MAIN: room x question matrix ----
        matrix = self._build_room_question_matrix(checklists, filters, token)

        data = {
            "flat": flat_data,  # flat ke details (project, building, level, etc.)
            "stage": {
                "id": stage_id,
                "name": stage_name,
            },
            "rooms": matrix["rooms"],  # [{id, name}, ...]  -> columns
            "questions": matrix["questions"],  # rows + cells
            "summary": matrix["summary"],  # overall counts
            "completion": completion,
            "report_date": self._current_date(),
            "filters": filters,  # includes category + category_id as returned by _extract_filters
        }

        # PDF generate karega (flat_overview.html se)
        pdf_url = self._generate_overview_pdf(flat_id, data)
        data["pdf_url"] = pdf_url

        return Response(data, status=status.HTTP_200_OK)

    # ----------------------------------------------------
    # Room helper
    # ----------------------------------------------------
    def _get_room_name(self, room_id, token):
        """
        Room ka naam nikaalne ke liye helper.
        https://konstruct.world/projects/rooms/<id>/
        Response example:
        {"id":195,"rooms":"Living-Dining","Project":103}
        """
        if not room_id:
            # Jis checklist ka room assign nahi hai -> overall flat
            return "Flat"

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            resp = requests.get(
                f"{self.BASE_PROJECT_API}/rooms/{room_id}/",
                headers=headers,
                timeout=5,
            )
            resp.raise_for_status()
            body = resp.json()

            # 🔹 API ka "rooms" field use karega
            return (
                body.get("rooms")  # <- Living-Dining, Bedroom, etc.
                or body.get("name")
                or body.get("room_name")
                or body.get("title")
                or f"Room {room_id}"
            )
        except Exception as e:
            print(f"[ERROR] Could not fetch room name for {room_id}: {e}")

        return f"Room {room_id}"

    # ----------------------------------------------------
    # Matrix builder: questions x rooms
    # ----------------------------------------------------
    def _build_room_question_matrix(self, checklists, filters, token):
        """
        Output structure:

        {
          "rooms": [
            {"id": 10, "name": "LIVING DINNING"},
            {"id": 11, "name": "KITCHEN"},
            ...
          ],
          "questions": [
            {
              "title": "Water Lines Height and Place",
              "total_count": 8,
              "pending": 2,
              "completed": 6,
              "rejected": 0,
              "cells": [
                 {
                   "room_id": 10,
                   "total": 1,
                   "pending": 1,
                   "completed": 0,
                   "rejected": 0,
                   "status": "pending"   # pending / completed / rejected / empty
                 },
                 ...
              ]
            },
            ...
          ],
          "summary": { total_checkpoints, pending, completed, rejected }
        }
        """
        filters = filters or {}

        # Sirf submission-level filters (date, role, outcome, photos)
        has_sub_filters = any(
            [
                filters.get("from_date_obj"),
                filters.get("to_date_obj"),
                filters.get("decision_role"),
                filters.get("outcome"),
                filters.get("with_photos"),
            ]
        )

        # item.status ko pending/completed/rejected me group karne ke liye
        PENDING_STATUSES = {
            "not_started",
            "pending_for_inspector",
            "tetmpory_inspctor",
            "tetmpory_Maker",
            "pending_for_maker",
            "pending_for_supervisor",
        }

        total = pending = completed = rejected = 0

        room_ids = set()
        room_name_cache = {}
        question_map = {}  # key = item.title, value = row

        for checklist in checklists:
            room_id = getattr(checklist, "room_id", None) or 0
            room_ids.add(room_id)

            for item in checklist.items.all():
                # --- Submission-level filters (date, role, outcome, photos) ---
                if has_sub_filters:
                    any_sub_ok = False
                    for sub in item.submissions.all():
                        if self._submission_matches_filters(sub, filters):
                            any_sub_ok = True
                            break
                    if not any_sub_ok:
                        continue

                title = (item.title or "").strip()
                if not title:
                    continue

                row = question_map.get(title)
                if not row:
                    row = {
                        "title": title,
                        "cells_by_room": {},  # room_id -> cell
                        "total_count": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                    }
                    question_map[title] = row

                status = (item.status or "").lower()

                row["total_count"] += 1
                total += 1

                if status in PENDING_STATUSES:
                    row["pending"] += 1
                    pending += 1
                elif status == "completed":
                    row["completed"] += 1
                    completed += 1
                elif "reject" in status:
                    row["rejected"] += 1
                    rejected += 1

                # ---- Cell (room-wise) ----
                cell = row["cells_by_room"].get(room_id)
                if not cell:
                    cell = {
                        "room_id": room_id,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                    row["cells_by_room"][room_id] = cell

                cell["total"] += 1
                if status in PENDING_STATUSES:
                    cell["pending"] += 1
                elif status == "completed":
                    cell["completed"] += 1
                elif "reject" in status:
                    cell["rejected"] += 1

        # -------- Rooms list (columns) --------
        room_ids_sorted = sorted(room_ids)
        rooms = []
        for rid in room_ids_sorted:
            if rid not in room_name_cache:
                room_name_cache[rid] = self._get_room_name(rid, token)
            rooms.append(
                {
                    "id": rid,
                    "name": room_name_cache.get(rid),
                }
            )

        # -------- Questions list (rows + per-room cells) --------
        questions = []
        for row in question_map.values():
            cells_list = []
            for rid in room_ids_sorted:
                cell = row["cells_by_room"].get(rid)
                if not cell:
                    # Jis room me koi question nahi tha – empty cell
                    cell = {
                        "room_id": rid,
                        "total": 0,
                        "pending": 0,
                        "completed": 0,
                        "rejected": 0,
                        "status": "empty",
                    }
                else:
                    # derived cell status -> circle ka colour
                    if cell["rejected"] > 0:
                        cell["status"] = "rejected"
                    elif cell["pending"] > 0:
                        cell["status"] = "pending"
                    elif cell["completed"] == cell["total"] and cell["total"] > 0:
                        cell["status"] = "completed"
                    else:
                        cell["status"] = "pending"
                cells_list.append(cell)

            questions.append(
                {
                    "title": row["title"],
                    "total_count": row["total_count"],
                    "pending": row["pending"],
                    "completed": row["completed"],
                    "rejected": row["rejected"],
                    "cells": cells_list,
                }
            )

        # Questions ko alphabetically sort kar diya
        questions.sort(key=lambda r: r["title"].lower())

        summary = {
            "total_checkpoints": total,
            "pending": pending,
            "completed": completed,
            "rejected": rejected,
        }

        return {
            "rooms": rooms,
            "questions": questions,
            "summary": summary,
        }

    # ----------------------------------------------------
    # PDF generator for overview (different template)
    # ----------------------------------------------------
    def _generate_overview_pdf(self, flat_id, data):
        """
        'reports/flat_overview.html' template ko render karke
        ek naya PDF banayega.
        """
        html = render_to_string("reports/flat_overview.html", data)
        report_path = os.path.join(
            settings.MEDIA_ROOT,
            f"reports/flat_{flat_id}_overview.pdf",
        )
        os.makedirs(os.path.dirname(report_path), exist_ok=True)

        weasyprint.HTML(string=html, base_url=settings.BASE_DIR).write_pdf(report_path)

        return f"https://konstruct.world/checklists/media/reports/flat_{flat_id}_overview.pdf"


# =============================================================================
# PERMIT TO WORK (PTW) — dynamic template/flow API (implementation: permit_views)
# =============================================================================
from .permit_views import (
    PTWApprovalFlowViewSet,
    PTWFormTemplateViewSet,
    PermitViewSet,
)

PermitDynamicViewSet = PermitViewSet
PermitToWorkViewSet = PermitViewSet
