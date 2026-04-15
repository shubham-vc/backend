# accounts/views_attendance.py
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.utils import timezone
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from django.contrib.auth import get_user_model
from .models import Attendance
from .serializers import (
    StaffOnboardSerializer,
    AttendanceMarkSerializer,
    AttendanceListQuerySerializer,
    AttendanceSerializer,
AttendanceProjectQuerySerializer,
)
from .face_engine import extract_single_embedding, min_distance_to_templates

User = get_user_model()

# Tunable threshold for ArcFace cosine distance (lower = more similar)
FACE_MATCH_THRESHOLD = 0.35








# accounts/views_attendance.py  (append below current code)


# accounts/views_staff.py (or append to your views_attendance.py)
from django.db.models import Q, Prefetch
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.contrib.auth import get_user_model

from .models import UserAccess, UserAccessRole
from .serializers import StaffListQuerySerializer, StaffUserSerializer

User = get_user_model()

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .serializers import FaceTemplateEnrollSerializer



# accounts/views_attendance.py  (add this class)
from django.db.models import Q, Prefetch
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import Attendance, UserAccess, UserAccessRole
from .serializers import (
    AttendanceProjectQuerySerializer,
    AttendanceSerializer,
)
import os, requests
from django.conf import settings

# PROJECTS_BASE_URL = os.environ.get("PROJECTS_BASE_URL", "https://konstruct.world/projects")
PROJECTS_BASE_URL = os.environ.get("PROJECTS_BASE_URL", "http://localhost:8002/api")
INTERNAL_SERVICE_TOKEN = getattr(settings, "INTERNAL_SERVICE_TOKEN", "")

def fetch_projects_by_ownership(*, org_id=None, company_id=None, entity_id=None):
    """
    Calls:  GET {BASE}/projects/by_ownership/?organization_id=..&company_id=..&entity_id=..
    Returns: set of project IDs.
    """
    url = f"{PROJECTS_BASE_URL}/projects/by_ownership/"
    params = {}
    if org_id: params["organization_id"] = org_id
    if company_id: params["company_id"] = company_id
    if entity_id: params["entity_id"] = entity_id

    headers = {}
    if INTERNAL_SERVICE_TOKEN:
        headers["Authorization"] = f"Bearer {INTERNAL_SERVICE_TOKEN}"

    try:
        r = requests.get(url, params=params, headers=headers, timeout=4)
        r.raise_for_status()
        data = r.json() or []
        return {int(p.get("id")) for p in data if p.get("id") is not None}
    except Exception:
        return set()


def is_manager_for_project(user, project_id: int):
    """
    Allow if:
      1) user is staff/superuser, OR
      2) user has MANAGER/ADMIN/SUPERVISOR on that project, OR
      3) user.is_manager or user.is_client and the project appears in
         by_ownership for user.org / user.company / user.entity.
    """
    # 1) global staff
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True, "staff"

    # 2) direct project manager-ish role
    if UserAccess.objects.filter(
        user_id=user.id, project_id=project_id, active=True,
        roles__role__in=["MANAGER", "ADMIN", "SUPERVISOR"]
    ).exists():
        return True, "project-role"

    # 3) org/company/entity scope via by_ownership
    if getattr(user, "is_manager", False) or getattr(user, "is_client", False):
        org_id     = getattr(user, "org", None)
        company_id = getattr(user, "company", None)
        entity_id  = getattr(user, "entity", None)

        allowed_ids = set()
        if org_id:     allowed_ids |= fetch_projects_by_ownership(org_id=str(org_id))
        if company_id: allowed_ids |= fetch_projects_by_ownership(company_id=str(company_id))
        if entity_id:  allowed_ids |= fetch_projects_by_ownership(entity_id=str(entity_id))

        if project_id in allowed_ids:
            return True, "org-scope(by_ownership)"

    return False, "no-permission"






User = get_user_model()



# accounts/views_attendance.py  (just this view class)

from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import Attendance, UserAccess, UserAccessRole
from .serializers import (
    AttendanceProjectQuerySerializer,
    AttendanceSerializer,
)

User = get_user_model()

# accounts/views_attendance.py (replace the whole class)
from datetime import date
from zoneinfo import ZoneInfo
from django.db.models import Q, Prefetch
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from django.contrib.auth import get_user_model
from .models import Attendance, UserAccess, UserAccessRole
from .serializers import (
    AttendanceProjectQuerySerializer,
    AttendanceSerializer,
)
User = get_user_model()

# --- helpers ---
def _truthy(v) -> bool:
    return str(v).strip().lower() in {"1","true","yes","y","on"}

def _expand_role_synonyms(roles_in):
    """
    Add loose synonyms/typos so your stored DB roles still match.
    """
    base = {r.upper() for r in roles_in}
    out = set()
    for r in base:
        if r in {"INITIALIZER","INTIALIZER","INIT"}:
            out |= {"INITIALIZER","Intializer","INTIALIZER","INIT"}
        elif r in {"SECURITY","GUARD","SECURITY_GUARD"}:
            out |= {"SECURITY_GUARD","SECURITY","GUARD"}
        else:
            out.add(r)
    # Always include staff-y managerial set if asked
    if "MANAGER" in base or "ADMIN" in base or "SUPERVISOR" in base:
        out |= {"MANAGER","ADMIN","SUPERVISOR"}
    return list(out)



# accounts/views_attendance.py (or wherever the view lives)

from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import User, UserAccess, UserAccessRole, Attendance
from .serializers import AttendanceProjectQuerySerializer, AttendanceSerializer
# accounts/views_attendance.py  — complete block for the project list API

from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
from django.db.models import Q
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import Attendance, UserAccess, UserAccessRole
from .serializers import (
    AttendanceProjectQuerySerializer,
    AttendanceSerializer,
)

User = get_user_model()

# --- timezone helpers -------------------------------------------------------

IST = pytz.timezone("Asia/Kolkata")

def _day_bounds_ist(d):
    """Return [start,end) datetimes for a date in Asia/Kolkata."""
    start = IST.localize(datetime.combine(d, time.min))
    end = start + timedelta(days=1)
    return start, end

# --- API --------------------------------------------------------------------

class AttendanceListByProjectAPIView(APIView):
    """
    GET /users/v2/attendance/project/?project_id=86&roles=STAFF,CHECKER,...&date=YYYY-MM-DD
    Optional: q, page, page_size, include_atten_baby=true
    Notes:
      - No model changes. Role matching supports legacy 'Intializer' using the serializer's roles_list().
      - We filter roles case-insensitively but return roles as stored in DB for UI badges.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        s = AttendanceProjectQuerySerializer(data=request.query_params)
        s.is_valid(raise_exception=True)

        project_id = s.validated_data["project_id"]
        # roles_wanted may include synonyms/legacy spellings (e.g. 'Intializer')
        roles_wanted = s.roles_list()
        roles_wanted_upper = {str(r).upper() for r in roles_wanted}

        q = (s.validated_data.get("q") or "").strip()
        page = int(s.validated_data.get("page") or 1)
        page_size = int(s.validated_data.get("page_size") or 50)

        # choose single day (defaults to "today" IST) – still honors ?date
        if s.validated_data.get("date"):
            day = s.validated_data["date"]
        else:
            day = datetime.now(IST).date()
        day_start, day_end = _day_bounds_ist(day)

        include_today = str(request.query_params.get("include_atten_baby", "")).lower() in ("1","true","yes","y")

        # 1) Users with ACTIVE access for THIS project and one of requested roles
        ua_qs = UserAccess.objects.filter(project_id=project_id, active=True)

        user_ids = list(
            UserAccessRole.objects
            .filter(user_access__in=ua_qs, role__in=roles_wanted)
            .values_list("user_access__user_id", flat=True)
            .distinct()
        )

        users_qs = User.objects.filter(id__in=user_ids)
        if q:
            users_qs = users_qs.filter(
                Q(username__icontains=q) |
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(email__icontains=q) |
                Q(phone_number__icontains=q)
            )

        total_users = users_qs.count()
        start_i = (page - 1) * page_size
        users_page = list(users_qs.order_by("first_name", "id")[start_i:start_i + page_size])
        page_user_ids = [u.id for u in users_page]

        # 2) Roles per user (only for this project). Keep DB strings for UI display.
        roles_map = defaultdict(list)  # user_id -> [role strings as in DB]
        for r in (
            UserAccessRole.objects
            .filter(
                user_access__project_id=project_id,
                user_access__user_id__in=page_user_ids
            )
            .select_related("user_access")
        ):
            role_db = str(r.role)  # exact DB value (could be 'Intializer')
            if role_db not in roles_map[r.user_access.user_id]:
                roles_map[r.user_access.user_id].append(role_db)

        # 3) Attendance in the selected day window (IST)
        att_qs = (
            Attendance.objects
            .filter(
                project_id=project_id,
                user_id__in=page_user_ids,
                created_at__gte=day_start,
                created_at__lt=day_end,
            )
            .order_by("created_at")
        )

        att_by_user = defaultdict(list)
        for a in att_qs:
            att_by_user[a.user_id].append(a)

        # build response
        results = []
        for u in users_page:
            # roles as stored in DB for UI, but filter case-insensitively
            user_roles_db = roles_map.get(u.id, [])
            if roles_wanted_upper:
                user_roles_db = [r for r in user_roles_db if r.upper() in roles_wanted_upper]

            recs = att_by_user.get(u.id, [])
            today_present = any(bool(x.check_in_at) or bool(x.check_out_at) for x in recs)

            results.append({
                "user": {
                    "id": u.id,
                    "username": u.username,
                    "first_name": u.first_name,
                    "last_name": u.last_name,
                    "email": u.email,
                    "phone_number": u.phone_number,
                    "roles": user_roles_db,  # <-- DB strings (e.g., "Intializer") for frontend badges
                },
                "attendance": AttendanceSerializer(recs, many=True).data,
                "summary": {
                    "records": len(recs),
                    "present_days": 1 if today_present else 0,
                },
                "today": ({
                    "tz": "Asia/Kolkata",
                    "date": str(day),
                    "present": today_present,
                    "records": AttendanceSerializer(recs, many=True).data,
                } if include_today else None),
            })

        payload = {
            "project_id": project_id,
            "filters": {
                "roles": roles_wanted,  # echo back what we matched against (includes synonyms)
                "search": q,
                "date": str(day),
            },
            "page": page,
            "page_size": page_size,
            "total_users": total_users,
            "results": results,
        }
        return Response(payload, status=status.HTTP_200_OK)







class FaceTemplateEnrollAPIView(APIView):
    """
    POST /users/v2/face/enroll/
    multipart/form-data:
      - user_id: int
      - photo: file
      - replace: bool (optional, default false)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        #ser = FaceTemplateEnrollSerializer(data=request.data)
        ser = FaceTemplateEnrollSerializer(data=request.data, context={"request": request})  # <-- add context
        ser.is_valid(raise_exception=True)
        out = ser.save()
        return Response(out, status=status.HTTP_201_CREATED)









class StaffByProjectAPIView(APIView):
    """
    GET /users/v2/staff/?project_id=36[&q=search]
    Returns users who have role=STAFF for the given project_id using
    UserAccess -> UserAccessRole. SQLite/Postgres compatible.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qser = StaffListQuerySerializer(data=request.query_params)
        qser.is_valid(raise_exception=True)
        v = qser.validated_data

        project_id = v["project_id"]
        search = (v.get("q") or "").strip()

        # Prefetch only the accesses for this project, and their roles
        access_qs = UserAccess.objects.filter(project_id=project_id, active=True)
        access_qs = access_qs.prefetch_related(
            Prefetch("roles", queryset=UserAccessRole.objects.all(), to_attr="prefetched_roles")
        )

        # Users who have STAFF role for this project
        qs = (User.objects
              .filter(
                  accesses__project_id=project_id,
                  accesses__active=True,
                  accesses__roles__role="STAFF",
                  is_active=True,
                  has_access=True,
              )
              .prefetch_related(Prefetch("accesses", queryset=access_qs, to_attr="proj_accesses"))
              .distinct())

        if search:
            qs = qs.filter(
                Q(username__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(email__icontains=search) |
                Q(phone_number__icontains=search)
            )

        # Build roles list in Python (cross-DB safe)
        results = []
        for u in qs:
            roles = sorted({r.role for acc in getattr(u, "proj_accesses", [])
                                   for r in getattr(acc, "prefetched_roles", [])})
            setattr(u, "roles", roles)   # serializer reads this field
            results.append(u)

        data = StaffUserSerializer(results, many=True).data
        return Response({"count": len(data), "results": data}, status=200)



# ===============================
# Staff onboarding
# ===============================
class StaffOnboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = StaffOnboardSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        user = ser.save()
        return Response({
            "user_id": user.id,
            "username": user.username,
            "project_id": int(request.data.get("project_id")),
            "face_templates": len(user.face_templates or []),
        }, status=status.HTTP_201_CREATED)


# ===============================
# Attendance: mark (auto IN/OUT)
# ===============================
class AttendanceMarkAPIView(APIView):
    """
    POST /users/v2/attendance/mark/
    multipart/form-data with fields in AttendanceMarkSerializer.
    - If there's an OPEN record today (no check_out_at) -> do OUT
    - Else -> do IN
    - Override with force_action = IN/OUT if you want explicit action
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = AttendanceMarkSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        user = get_object_or_404(User, pk=data["user_id"])
        project_id = data["project_id"]
        photo = data["photo"]
        lat = data.get("lat")
        lon = data.get("lon")

        # --- Face verification
        try:
            live_vec = extract_single_embedding(photo)  # rewind-safe
        except Exception as e:
            return Response({"photo": f"Face extraction failed: {e}"}, status=400)

        templates = user.face_templates or []
        dist = min_distance_to_templates(live_vec, templates)
        if dist is None:
            return Response({"detail": "No reference face template found for this user."}, status=400)

        is_match = dist <= FACE_MATCH_THRESHOLD
        if not is_match:
            return Response(
                {"detail": "Face did not match.", "distance": round(dist, 4), "threshold": FACE_MATCH_THRESHOLD},
                status=403
            )

        now = timezone.now().astimezone(timezone.get_current_timezone())

        # determine action
        action = data.get("force_action")
        if not action:
            open_att = Attendance.objects.filter(
                user_id=user.id, project_id=project_id, check_out_at__isnull=True
            ).order_by("-check_in_at").first()
            action = "OUT" if open_att else "IN"

        # do action
        with transaction.atomic():
            if action == "IN":
                att = Attendance.objects.create(
                    user_id=user.id,
                    project_id=project_id,
                    check_in_at=now,
                    lat_in=lat, lon_in=lon,
                    face_distance_in=dist,
                    is_match_in=True,
                )
                out = {
                    "action": "IN",
                    "attendance_id": att.id,
                    "check_in_at": att.check_in_at,
                    "distance": round(dist, 4),
                }
            else:
                # close the latest open record
                att = Attendance.objects.filter(
                    user_id=user.id, project_id=project_id, check_out_at__isnull=True
                ).order_by("-check_in_at").first()
                if not att:
                    return Response(
                        {"detail": "No open attendance to check out."},
                        status=409
                    )
                att.check_out_at = now
                att.lat_out = lat
                att.lon_out = lon
                att.face_distance_out = dist
                att.is_match_out = True
                att.save(update_fields=["check_out_at", "lat_out", "lon_out", "face_distance_out", "is_match_out"])
                out = {
                    "action": "OUT",
                    "attendance_id": att.id,
                    "check_out_at": att.check_out_at,
                    "distance": round(dist, 4),
                }

        return Response(out, status=201)


# ===============================
# Attendance: list by user & date
# ===============================
class AttendanceListByUserAPIView(APIView):
    """
    GET /users/v2/attendance/list/?user_id=&project_id=&date=YYYY-MM-DD
    or
    GET /users/v2/attendance/list/?user_id=&project_id=&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        q = AttendanceListQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        v = q.validated_data

        user_id = v["user_id"]
        project_id = v["project_id"]

        qs = Attendance.objects.filter(user_id=user_id, project_id=project_id)

        if v.get("date"):
            d = v["date"]
            qs = qs.filter(check_in_at__date=d) | qs.filter(check_out_at__date=d)
        else:
            start = v["start_date"]
            end = v["end_date"]
            qs = qs.filter(
                Q(check_in_at__date__gte=start, check_in_at__date__lte=end) |
                Q(check_out_at__date__gte=start, check_out_at__date__lte=end)
            )

        qs = qs.order_by("-check_in_at")
        return Response(AttendanceSerializer(qs, many=True).data, status=200)
