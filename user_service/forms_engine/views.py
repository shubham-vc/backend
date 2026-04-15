from django.shortcuts import render
# views.py (add these imports at top)
from io import BytesIO
from django.http import FileResponse
from rest_framework.decorators import action
from rest_framework import status
from rest_framework.response import Response

from .pdf_exporter import render_form_response_pdf

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from rest_framework import viewsets, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import action

from .models import (
    FormTemplate,
    FormTemplateVersion,
    FormAssignment,
    FormResponse,
    FieldDefinition,
    FormAsset,
    FormPack,
    FormPackItem,
    FormWorkflowStep,
    FormWorkflowAction,
)

from .serializers import (
    FormTemplateSerializer,
    FormTemplateVersionSerializer,
    FormAssignmentSerializer,
    FormResponseSerializer,
    FieldDefinitionSerializer,
    FormAssetSerializer,
    FormPackSerializer,
    FormPackItemSerializer,
)

User = get_user_model()

def get_user_role_codes(user):
    """
    Current user ke role codes list me (UPPERCASE) return karo.

    Supports:
    - user.roles = ["CHECKER", "MAKER"]   (JSON / ArrayField / list)
    - user.role = "CHECKER"              (single CharField)
    - user.role.code / user.roles M2M
    - user.groups as fallback
    """
    if not user or not getattr(user, "is_authenticated", False):
        return []

    codes = set()

    # 1) JSON / ArrayField / normal Python list: user.roles = ["CHECKER", "MAKER"]
    roles_attr = getattr(user, "roles", None)
    if isinstance(roles_attr, (list, tuple, set)):
        for r in roles_attr:
            if r:
                codes.add(str(r).upper())

    # 2) Single CharField: user.role = "CHECKER"
    single_role = getattr(user, "role", None)
    if isinstance(single_role, str) and single_role:
        codes.add(single_role.upper())
    elif getattr(single_role, "code", None):
        codes.add(str(single_role.code).upper())

    # 3) ManyToMany 'roles' (agar manager hai)
    try:
        manager = getattr(user, "roles", None)
        if hasattr(manager, "all") and callable(manager.all):
            for r in manager.all():
                code = getattr(r, "code", None) or getattr(r, "name", None)
                if code:
                    codes.add(str(code).upper())
    except Exception:
        pass

    # 4) Django groups fallback
    try:
        for g in getattr(user, "groups", []).all():
            name = getattr(g, "name", None)
            if name:
                codes.add(str(name).upper())
    except Exception:
        pass

    return list(codes)



class IsSuperAdmin(permissions.BasePermission):
    """
    TODO: Replace with your real superadmin check.
    For now, treat is_staff as superadmin.
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_staff)


# ---------- Superadmin side ----------


class FormTemplateViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for form templates.
    """

    queryset = FormTemplate.objects.all()
    serializer_class = FormTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormTemplateVersionViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for specific form versions.
    """

    queryset = FormTemplateVersion.objects.select_related("template").all()
    serializer_class = FormTemplateVersionSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        template = serializer.validated_data["template"]
        # auto-increment version based on existing max
        last_version = (
            FormTemplateVersion.objects.filter(template=template)
            .order_by("-version")
            .first()
        )
        next_version = (last_version.version + 1) if last_version else 1
        serializer.save(version=next_version, created_by=self.request.user)


class FormAssignmentViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for assigning forms to clients/projects.
    """

    queryset = FormAssignment.objects.select_related("template_version").all()
    serializer_class = FormAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]


class FieldDefinitionViewSet(viewsets.ModelViewSet):
    """
    Manage reusable field definitions (Field Library).
    """

    queryset = FieldDefinition.objects.all()
    serializer_class = FieldDefinitionSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormAssetViewSet(viewsets.ModelViewSet):
    """
    Manage logos / images used in forms.
    """

    queryset = FormAsset.objects.all()
    serializer_class = FormAssetSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]


# ---------- Client / project side ----------

"""

class AssignedFormsForProjectAPIView(APIView):
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        serializer = FormAssignmentSerializer(qs, many=True)
        return Response(serializer.data)
"""
"""


class AssignedFormsForProjectAPIView(APIView):
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        # ---------- 🔥 ROLE-BASED VISIBILITY FILTER YAHAN ----------

        # Superadmin / staff ko sab dikhega
        if request.user.is_staff:
            assignments = list(qs)
        else:
            user_roles = get_user_role_codes(request.user)  # ["CHECKER", "MAKER", ...]

            def is_visible_to_user(assignment) -> bool:
                allowed = assignment.visible_to_roles or []
                # Agar koi role set nahi hai → sabko visible
                if not allowed:
                    return True

                allowed_upper = [str(r).upper() for r in allowed]
                # Agar user ke roles me se koi bhi match ho gaya → visible
                return any(r in allowed_upper for r in user_roles)

            assignments = [a for a in qs if is_visible_to_user(a)]

        serializer = FormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

"""
"""

class AssignedFormsForProjectAPIView(APIView):
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.

    Role-based visibility:
    - Superadmin (is_staff=True) ko sab dikhega
    - Normal user ko sirf woh assignments jinke visible_to_roles me
      uska role code match hota hai
    - Agar visible_to_roles khaali [] hai → form sabko visible (public for project)

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        # 🔥 ROLE-BASED FILTERING
        user = request.user

        # Superadmin / staff ko sab dikhega as-is
        if user.is_staff:
            assignments = list(qs)
        else:
            user_roles = [r.upper() for r in get_user_role_codes(user)]

            def is_visible_to_user(assignment: FormAssignment) -> bool:
                allowed = assignment.visible_to_roles or []

                # Agar koi role configured nahi hai → sabko dikhao
                if not allowed:
                    return True

                allowed_upper = {str(r).upper() for r in allowed}
                # intersection check
                return any(r in allowed_upper for r in user_roles)

            # Python-level filter (assignments usually zyada nahi honge)
            assignments = [a for a in qs if is_visible_to_user(a)]

        serializer = FormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

"""
"""


class AssignedFormsForProjectAPIView(APIView):
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.

    Role-based visibility:
    - Superadmin (is_staff=True) ko sab dikhega
    - Normal user ko sirf woh assignments jinke visible_to_roles me
      uska role code match hota hai
    - Agar visible_to_roles khaali [] hai → form sabko visible (public for project)

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        # 🔥 ROLE-BASED FILTERING
        user = request.user

        # 1) Superadmin / staff ko sab dikhega
        if user.is_staff:
            assignments = list(qs)
        else:
            # 2) Roles token se nikalo (SimpleJWT payload me "roles": ["CHECKER", ...])
            token_roles = []
            raw_auth = getattr(request, "auth", None)

            try:
                # SimpleJWT AccessToken usually dict-like hota hai
                if hasattr(raw_auth, "get"):
                    token_roles = raw_auth.get("roles", []) or []
                else:
                    # kabhi-kabhi .payload me hota hai
                    payload = getattr(raw_auth, "payload", {}) or {}
                    token_roles = payload.get("roles", []) or []
            except Exception:
                token_roles = []

            # 3) DB / groups se bhi roles nikal lo (fallback)
            obj_roles = get_user_role_codes(user)  # ye abhi [] aa raha hai, but future proof

            # 4) Dono sources merge karo
            user_roles = set()
            for r in token_roles or []:
                if r:
                    user_roles.add(str(r).upper())
            for r in obj_roles or []:
                if r:
                    user_roles.add(str(r).upper())

            # Safety: agar kuch bhi nahi mila, role-based filtering OFF kar do
            if not user_roles:
                # ⚠️ Agar tum chaho to yaha [] return bhi kar sakte ho,
                # but abhi ke liye hum sab forms dikha dete hain
                assignments = list(qs)
            else:
                def is_visible_to_user(assignment: FormAssignment) -> bool:
                    allowed = assignment.visible_to_roles or []

                    # Agar koi role configured nahi hai → sabko dikhao
                    if not allowed:
                        return True

                    allowed_upper = {str(r).upper() for r in allowed}
                    # intersection check
                    return any(r in allowed_upper for r in user_roles)

                assignments = [a for a in qs if is_visible_to_user(a)]

        serializer = FormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

"""


class AssignedFormsForProjectAPIView(APIView):
    """
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.

    Role-based visibility:
    - Superadmin (is_staff=True) ko sab dikhega
    - Normal user ko sirf woh assignments jinke visible_to_roles me
      uska role code match hota hai
    - Agar visible_to_roles khaali [] hai → form sabko visible (public for project)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        # project_id int banana easy compare ke liye
        try:
            project_id_int = int(project_id)
        except (TypeError, ValueError):
            project_id_int = None

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        # 🔥 ROLE-BASED FILTERING
        user = request.user

        # 1) Superadmin / staff ko sab dikhega
        if user.is_staff:
            assignments = list(qs)
        else:
            # ---- 2) JWT payload nikalo (top-level roles + accesses[*].roles) ----
            raw_auth = getattr(request, "auth", None)
            payload = {}

            try:
                if isinstance(raw_auth, dict):
                    payload = raw_auth or {}
                else:
                    payload = getattr(raw_auth, "payload", {}) or {}
            except Exception:
                payload = {}

            # Top-level roles: "roles": ["CHECKER", "MAKER", ...]
            token_roles = set(
                str(r).upper() for r in (payload.get("roles") or []) if r
            )

            # Access-based roles: "accesses": [ { "project_id": 105, "roles": [...] }, ... ]
            access_roles = set()
            for acc in payload.get("accesses") or []:
                try:
                    acc_project_id = acc.get("project_id")
                    acc_roles = acc.get("roles") or []
                except AttributeError:
                    continue

                # Global accesses (project_id=None) + current project ke accesses
                if acc_project_id is None or (
                    project_id_int is not None
                    and acc_project_id == project_id_int
                ):
                    for r in acc_roles:
                        if r:
                            access_roles.add(str(r).upper())

            # DB / groups se bhi roles nikal lo (currently probably empty, but future-safe)
            from_db_roles = set(
                str(r).upper() for r in (get_user_role_codes(user) or []) if r
            )

            # FINAL user roles = top-level + access-based + DB
            user_roles = token_roles | access_roles | from_db_roles

            # ---- 3) Agar koi role hi nahi mila → treat as "no roles" ----
            # Is case me sirf woh forms dikho jinke visible_to_roles [] hai
            if not user_roles:
                assignments = [
                    a for a in qs if not (a.visible_to_roles or [])
                ]
            else:
                # ---- 4) Normal case: intersection check karo ----
                def is_visible_to_user(assignment: FormAssignment) -> bool:
                    allowed = assignment.visible_to_roles or []

                    # Agar koi role configured nahi hai → sabko dikhao
                    if not allowed:
                        return True

                    allowed_upper = {str(r).upper() for r in allowed}
                    # intersection check: user ke roles me se koi 1 bhi match ho to visible
                    return any(r in allowed_upper for r in user_roles)

                assignments = [a for a in qs if is_visible_to_user(a)]

        serializer = FormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)







# ✅ views.py (paste-ready) — ONLY PDF export upgraded (WeasyPrint)
#    बाकी create/update/forward/plan_flow logic SAME (no business logic change)

import re
import json
from io import BytesIO

from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from django.utils.html import escape

from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from weasyprint import HTML, CSS

# ---- ✅ your real imports (uncomment & adjust path) ----
from .models import FormResponse, FormWorkflowStep, FormWorkflowAction
from .serializers import FormResponseSerializer

User = get_user_model()

FILE_LABEL_RE = re.compile(r"(logo|signature|stamp|photo|photograph|image)", re.I)


def _as_dict(v):
    """schema/answers can be dict OR JSON string"""
    if not v:
        return {}
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            j = json.loads(v)
            return j if isinstance(j, dict) else {}
        except Exception:
            return {}
    return {}


def _is_data_image(v: str) -> bool:
    return isinstance(v, str) and v.strip().lower().startswith("data:image/")


def _abs_url(request, url: str) -> str:
    """
    WeasyPrint needs absolute URL if src is /media/.. etc.
    data:image/... stays same.
    """
    if not url:
        return ""
    url = str(url).strip()
    if _is_data_image(url):
        return url
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return request.build_absolute_uri(url)


def _normalize_value(v):
    """
    answers/data values can be:
    - string / number / bool
    - dict {data_url/url/value/text/label/...} (nested possible)
    - list (strings OR dicts)
    """
    if v is None:
        return ""

    # primitive
    if isinstance(v, (int, float, bool)):
        return v

    # dict (recursive)
    if isinstance(v, dict):
        # common keys
        for k in ("data_url", "url", "value", "text", "label", "name", "file", "path"):
            if k in v and v.get(k) not in (None, "", {}, []):
                return _normalize_value(v.get(k))

        # sometimes nested like {"value": {"text": "..."}}
        # otherwise keep readable json
        try:
            return json.dumps(v, ensure_ascii=False)
        except Exception:
            return str(v)

    # list/tuple
    if isinstance(v, (list, tuple)):
        parts = []
        for item in v:
            norm = _normalize_value(item)
            if norm in (None, "", {}, []):
                continue
            parts.append(str(norm))
        return ", ".join(parts)

    # string fallback
    return str(v)


def _merge_answers_data(response_obj):
    """
    ✅ Merge both fields:
    - response_obj.data
    - response_obj.answers
    answers overrides data
    """
    data = _as_dict(getattr(response_obj, "data", None))
    answers = _as_dict(getattr(response_obj, "answers", None))
    merged = {**data, **answers}
    return merged


def _extract_field_key_from_col(col: dict):
    """
    schema cell me field key:
    - col.fields[0].key
    - col.field.key
    - col.blocks[].field.key
    """
    if not isinstance(col, dict):
        return None

    # direct col.field
    fld = col.get("field") or {}
    if isinstance(fld, dict) and fld.get("key"):
        return fld["key"]

    # col.fields[]
    fields = col.get("fields") or []
    for f in fields:
        if isinstance(f, dict) and f.get("key"):
            return f["key"]

    # blocks.field.key
    blocks = col.get("blocks") or []
    for b in blocks:
        if isinstance(b, dict):
            fld = b.get("field") or {}
            if isinstance(fld, dict) and fld.get("key"):
                return fld["key"]

    return None


def _extract_text_from_col(col: dict):
    """
    static labels inside cell, used for display + file detection
    """
    blocks = (col or {}).get("blocks") or []
    texts = []
    for b in blocks:
        bt = str(b.get("block_type") or b.get("blockType") or "").upper()
        if bt in ("TEXT_STATIC", "TEXT"):
            t = (b.get("text") or b.get("label") or "").strip()
            if t:
                texts.append(t)
    return "\n".join(texts).strip()


def _schema_key_label_map(schema: dict):
    """
    (optional) list-mode me key -> label map (if schema.fields present)
    """
    m = {}
    fields = (schema or {}).get("fields") or []
    for f in fields:
        if not isinstance(f, dict):
            continue
        k = f.get("key")
        if not k:
            continue
        lbl = f.get("label") or f.get("title") or f.get("name") or k
        m[str(k)] = str(lbl)
    return m


def render_form_response_pdf(request, response_obj, mode="grid"):
    """
    ✅ WeasyPrint PDF renderer
    - mode="grid" : excel-like layout from schema.sections + excel_meta
    - mode="list" : always-safe (shows EVERYTHING that is filled)
    """
    mode = (mode or "grid").strip().lower()
    if mode not in ("grid", "list"):
        mode = "grid"

    merged = _merge_answers_data(response_obj)

    tv = getattr(response_obj, "template_version", None)
    schema = _as_dict(getattr(tv, "schema", None)) if tv else {}
    label_map = _schema_key_label_map(schema)

    exported_at = timezone.now().strftime("%Y-%m-%d %H:%M")

    # ---------------- LIST MODE (never misses fields) ----------------
    if mode == "list":
        items = []
        for k in sorted(merged.keys(), key=lambda x: str(x)):
            raw = merged.get(k)
            val = _normalize_value(raw)
            if val in (None, "", {}, []):
                continue

            # url normalize for images
            if isinstance(val, str):
                val = _abs_url(request, val)

            k_str = str(k)
            label = label_map.get(k_str) or k_str
            items.append((label, k_str, val))

        rows_html = []
        for label, key, v in items:
            if isinstance(v, str) and _is_data_image(v):
                cell = f'<img src="{escape(v)}" class="img" />'
            elif isinstance(v, str) and (v.startswith("http://") or v.startswith("https://")) and FILE_LABEL_RE.search(
                label
            ):
                # likely image url
                cell = f'<img src="{escape(v)}" class="img" />'
            else:
                cell = escape(str(v)).replace("\n", "<br/>")

            rows_html.append(
                f"""
                <tr>
                  <td class="k">
                    <div class="lbl">{escape(label)}</div>
                    <div class="key">{escape(key)}</div>
                  </td>
                  <td class="v">{cell}</td>
                </tr>
                """
            )

        html = f"""
        <html>
          <head><meta charset="utf-8"></head>
          <body>
            <div class="title">Form Response #{response_obj.id}</div>
            <div class="meta">Exported: {escape(exported_at)}</div>

            <table class="list">
              <tbody>
                {''.join(rows_html) or '<tr><td class="v">No filled answers</td></tr>'}
              </tbody>
            </table>
          </body>
        </html>
        """

        css = """
          @page { size: A4; margin: 10mm; }
          body { font-family: DejaVu Sans, sans-serif; color:#111; font-size: 12px; }
          .title { font-size: 16px; font-weight: 700; margin: 0 0 4px 0; }
          .meta { font-size: 11px; color:#666; margin-bottom: 10px; }

          table.list { width: 100%; border-collapse: collapse; table-layout: fixed; }
          td { border: 1px solid #ddd; padding: 8px; vertical-align: top; word-wrap: break-word; }
          td.k { width: 38%; background: #fafafa; }
          .lbl { font-weight: 700; margin-bottom: 2px; }
          .key { font-size: 10px; color:#888; }
          .img { max-height: 160px; max-width: 100%; object-fit: contain; display:block; border: 1px solid #eee; padding: 2px; }
        """

        return HTML(string=html, base_url=request.build_absolute_uri("/")).write_pdf(
            stylesheets=[CSS(string=css)]
        )

    # ---------------- GRID MODE (excel-like) ----------------
    sections = (schema or {}).get("sections") or []
    excel_meta = (schema or {}).get("excel_meta") or {}
    col_widths = excel_meta.get("col_widths") or []

    # colgroup widths (best effort)
    colgroup_html = ""
    if col_widths:
        try:
            total = sum([(w or 1) for w in col_widths]) or 1
            colgroup_html = "".join(
                [f'<col style="width:{((w or 1)/total)*100:.4f}%;" />' for w in col_widths]
            )
        except Exception:
            colgroup_html = ""

    table_rows_html = []
    rendered_keys = set()

    def pick_value(field_key: str, coord_key: str):
        # ✅ try schema-defined key then cell_r_c
        v = _normalize_value(merged.get(field_key))
        used = field_key
        if v in (None, "", {}, []) and coord_key:
            v2 = _normalize_value(merged.get(coord_key))
            if v2 not in (None, "", {}, []):
                v = v2
                used = coord_key

        if isinstance(v, str):
            v = _abs_url(request, v)

        return used, (v or "")

    for sec in sections:
        rows = sec.get("rows") or []
        if not rows:
            continue

        title = (sec.get("title") or "").strip()
        if title:
            table_rows_html.append(
                f"""
                <tr>
                  <td colspan="999" class="sec">
                    {escape(title)}
                  </td>
                </tr>
                """
            )

        for r_idx, row in enumerate(rows):
            cols = (
                row.get("columns")
                or row.get("cells")   # ✅ extra fallback
                or row.get("blocks")
                or row.get("cols")
                or []
            )
            if not cols:
                continue

            tr_cells = []
            for c_idx, col in enumerate(cols):
                merge = col.get("merge") or {}
                is_merged = bool(merge.get("is_merged"))
                is_top_left = merge.get("is_top_left", True)

                # skip non top-left merged cells
                if is_merged and not is_top_left:
                    continue

                row_span = int(merge.get("row_span") or 1)
                col_span = int(merge.get("col_span") or 1)

                excel_row = row.get("excel_row") or (r_idx + 1)
                excel_col = col.get("excel_col") or (c_idx + 1)
                coord_key = f"cell_{excel_row}_{excel_col}"

                field_key = _extract_field_key_from_col(col) or coord_key
                label_text = _extract_text_from_col(col)

                used_key, val = pick_value(field_key, coord_key)
                if val not in (None, "", {}, []):
                    rendered_keys.add(str(used_key))

                # ✅ if file-like key/label OR data:image -> render image
                file_like = (
                    isinstance(val, str)
                    and (
                        _is_data_image(val)
                        or bool(FILE_LABEL_RE.search(str(field_key or "")))
                        or bool(FILE_LABEL_RE.search(label_text or ""))
                    )
                )

                if file_like and val:
                    cell_html = f'<img src="{escape(str(val))}" class="img" />'
                else:
                    safe_label = escape(label_text).replace("\n", "<br/>") if label_text else ""
                    safe_val = escape(str(val)).replace("\n", "<br/>") if val else ""

                    if safe_label and safe_val:
                        cell_html = (
                            f'<div class="cell-label">{safe_label}</div>'
                            f'<div class="cell-value">{safe_val}</div>'
                        )
                    elif safe_label and not safe_val:
                        cell_html = f'<div class="cell-label">{safe_label}</div>'
                    else:
                        cell_html = f'<div class="cell-value">{safe_val}</div>'

                attrs = []
                if row_span > 1:
                    attrs.append(f'rowspan="{row_span}"')
                if col_span > 1:
                    attrs.append(f'colspan="{col_span}"')

                tr_cells.append(
                    f"""
                    <td {" ".join(attrs)} class="cell">
                      {cell_html}
                    </td>
                    """
                )

            table_rows_html.append("<tr>" + "".join(tr_cells) + "</tr>")

    # ✅ EXTRA: grid me jo keys render nahi hue (but filled hai) unko bottom me show karo
    extras = []
    for k, raw in merged.items():
        k_str = str(k)
        if k_str in rendered_keys:
            continue
        v = _normalize_value(raw)
        if v in (None, "", {}, []):
            continue
        if isinstance(v, str):
            v = _abs_url(request, v)
        extras.append((k_str, v))

    extras_html = ""
    if extras:
        extra_rows = []
        for k, v in sorted(extras, key=lambda x: x[0]):
            label = label_map.get(k) or k
            if isinstance(v, str) and _is_data_image(v):
                cell = f'<img src="{escape(v)}" class="img" />'
            else:
                cell = escape(str(v)).replace("\n", "<br/>")

            extra_rows.append(
                f"""
                <tr>
                  <td class="k">
                    <div class="lbl">{escape(label)}</div>
                    <div class="key">{escape(k)}</div>
                  </td>
                  <td class="v">{cell}</td>
                </tr>
                """
            )

        extras_html = f"""
        <div class="other-title">Other Answers</div>
        <table class="list">
          <tbody>
            {''.join(extra_rows)}
          </tbody>
        </table>
        """

    html = f"""
    <html>
      <head><meta charset="utf-8"></head>
      <body>
        <div class="title">Form Response #{response_obj.id}</div>
        <div class="meta">Exported: {escape(exported_at)} • Mode: GRID</div>

        <table class="grid">
          <colgroup>{colgroup_html}</colgroup>
          <tbody>
            {''.join(table_rows_html) or '<tr><td class="cell">No schema rows</td></tr>'}
          </tbody>
        </table>

        {extras_html}
      </body>
    </html>
    """

    css = """
      @page { size: A4 landscape; margin: 8mm; }
      body { font-family: DejaVu Sans, sans-serif; color:#111; font-size: 12px; }

      .title { font-size: 16px; font-weight: 700; margin: 0 0 4px 0; }
      .meta { font-size: 11px; color:#666; margin-bottom: 10px; }

      table.grid { width: 100%; border-collapse: collapse; table-layout: fixed; }
      td.cell { border: 1px solid #ddd; padding: 5px; vertical-align: top; overflow: hidden; word-wrap: break-word; }

      td.sec { padding: 6px 4px; font-weight: 700; background: #f6f6f6; border: 1px solid #ddd; }

      .cell-label { font-size: 10px; font-weight: 600; color:#333; margin-bottom: 2px; white-space: pre-wrap; }
      .cell-value { font-size: 12px; white-space: pre-wrap; word-break: break-word; }

      .img { max-height: 140px; max-width: 100%; object-fit: contain; display:block; border: 1px solid #eee; padding: 2px; }

      .other-title { margin-top: 14px; margin-bottom: 6px; font-size: 13px; font-weight: 700; }

      table.list { width: 100%; border-collapse: collapse; table-layout: fixed; }
      table.list td { border: 1px solid #ddd; padding: 8px; vertical-align: top; word-wrap: break-word; }
      table.list td.k { width: 38%; background: #fafafa; }
      table.list td.v { width: 62%; }
      .lbl { font-weight: 700; margin-bottom: 2px; }
      .key { font-size: 10px; color:#888; }
    """

    return HTML(string=html, base_url=request.build_absolute_uri("/")).write_pdf(
        stylesheets=[CSS(string=css)]
    )


class FormResponseViewSet(viewsets.ModelViewSet):
    """
    Create/list/update form responses (filled forms) + workflow forwards.

    Important:
    - Normal listing: filter by ?project_id= / ?assignment_id=
    - Inbox for current user: ?inbox=1  (current_owner = request.user)
    - My submitted forms: ?my_submissions=1
    """

    queryset = FormResponse.objects.select_related("template_version", "assignment").all()
    serializer_class = FormResponseSerializer
    permission_classes = [permissions.IsAuthenticated]

    # --------- filters for list ---------
    def get_queryset(self):
        qs = super().get_queryset()
        request = self.request

        project_id = request.query_params.get("project_id")
        assignment_id = request.query_params.get("assignment_id")
        inbox = request.query_params.get("inbox")
        my_submissions = request.query_params.get("my_submissions")

        if project_id:
            qs = qs.filter(project_id=project_id)
        if assignment_id:
            qs = qs.filter(assignment_id=assignment_id)

        # Inbox → sirf woh jaha current_owner me aap ho
        if inbox:
            qs = qs.filter(current_owner=request.user)

        # My submissions → jaha submitted_by aap ho
        if my_submissions:
            qs = qs.filter(submitted_by=request.user)

        return qs

    # --------- ✅ PDF EXPORT (UPDATED) ---------
    @action(detail=True, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request, pk=None):
        """
        GET /api/forms/responses/{id}/export-pdf/?mode=grid|list

        - mode=grid (default): schema excel-like layout + bottom "Other Answers"
        - mode=list: always-safe key/value export (recommended if grid misses anything)
        """
        response_obj: FormResponse = self.get_object()

        mode = (request.query_params.get("mode") or "grid").strip().lower()
        if mode not in ("grid", "list"):
            mode = "grid"

        try:
            pdf_bytes = render_form_response_pdf(request, response_obj, mode=mode)
        except Exception as exc:
            return Response(
                {"detail": "Failed to generate PDF", "error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        template = getattr(response_obj.template_version, "template", None)
        code = getattr(template, "code", None) or "FORM"
        filename = f"{code}_response_{response_obj.id}.pdf"

        bio = BytesIO(pdf_bytes)
        bio.seek(0)

        resp = FileResponse(
            bio,
            as_attachment=True,
            filename=filename,
            content_type="application/pdf",
        )
        resp["Cache-Control"] = "no-store"
        resp["Access-Control-Expose-Headers"] = "Content-Disposition"
        return resp

    # --------- planned flow create/update by current owner ---------
    @action(detail=True, methods=["post"], url_path="plan-flow")
    def plan_flow(self, request, pk=None):
        """
        POST /api/forms/responses/{id}/plan-flow/
        (logic unchanged)
        """
        response_obj: FormResponse = self.get_object()

        if response_obj.current_owner_id != request.user.id:
            return Response(
                {"detail": "Only current owner can define planned flow."},
                status=status.HTTP_403_FORBIDDEN,
            )

        participant_ids = request.data.get("participant_ids") or []
        if not isinstance(participant_ids, list) or not participant_ids:
            raise ValidationError(
                {"participant_ids": "Non-empty list of user IDs is required."}
            )

        users = list(User.objects.filter(id__in=participant_ids))
        user_by_id = {u.id: u for u in users}
        missing_ids = [uid for uid in participant_ids if uid not in user_by_id]
        if missing_ids:
            raise ValidationError({"participant_ids": f"Invalid user ids: {missing_ids}"})

        remark = request.data.get("remark", "") or ""
        decision = request.data.get("decision", "NONE") or "NONE"
        signature_url = request.data.get("signature_url", "") or ""

        with transaction.atomic():
            response_obj.workflow_steps.all().delete()

            order = 1
            for uid in participant_ids:
                FormWorkflowStep.objects.create(
                    response=response_obj,
                    order=order,
                    user=user_by_id[uid],
                )
                order += 1

            response_obj.participants.set(users)

            first_user = user_by_id[participant_ids[0]]
            response_obj.flow_mode = "PLANNED"
            response_obj.current_owner = first_user
            response_obj.save(update_fields=["flow_mode", "current_owner"])

            FormWorkflowAction.objects.create(
                response=response_obj,
                from_user=request.user,
                to_user=first_user,
                action="FORWARD",
                decision=decision,
                remark=remark,
                signature_url=signature_url,
            )

        serializer = self.get_serializer(response_obj)
        return Response(serializer.data)

    # --------- forward (planned + adhoc) ---------
    @action(detail=True, methods=["post"], url_path="forward")
    def forward(self, request, pk=None):
        """
        POST /api/forms/responses/{id}/forward/
        (logic unchanged)
        """
        response_obj: FormResponse = self.get_object()

        if response_obj.current_owner_id != request.user.id:
            return Response(
                {"detail": "Only current owner can forward this form."},
                status=status.HTTP_403_FORBIDDEN,
            )

        remark = request.data.get("remark", "") or ""
        decision = request.data.get("decision", "NONE") or "NONE"
        signature_url = request.data.get("signature_url", "") or ""

        next_user = None

        with transaction.atomic():
            if response_obj.flow_mode == "PLANNED":
                current_step = (
                    response_obj.workflow_steps.filter(
                        user=request.user, is_completed=False
                    )
                    .order_by("order")
                    .first()
                )

                if not current_step:
                    current_step = (
                        response_obj.workflow_steps.filter(user=request.user)
                        .order_by("-order")
                        .first()
                    )

                if current_step and not current_step.is_completed:
                    current_step.is_completed = True
                    current_step.completed_at = timezone.now()
                    current_step.save(update_fields=["is_completed", "completed_at"])

                next_step = None
                if current_step:
                    next_step = (
                        response_obj.workflow_steps.filter(
                            order__gt=current_step.order, is_completed=False
                        )
                        .order_by("order")
                        .first()
                    )
                else:
                    next_step = (
                        response_obj.workflow_steps.filter(is_completed=False)
                        .order_by("order")
                        .first()
                    )

                next_user = next_step.user if next_step else None

            else:
                to_user_id = request.data.get("to_user_id")
                if not to_user_id:
                    raise ValidationError(
                        {
                            "to_user_id": "This field is required for ad-hoc (non-planable) forward."
                        }
                    )
                try:
                    next_user = User.objects.get(id=to_user_id)
                except User.DoesNotExist:
                    raise ValidationError({"to_user_id": f"Invalid user id {to_user_id}."})

                if not response_obj.flow_mode:
                    response_obj.flow_mode = "ADHOC"

                response_obj.participants.add(next_user)
                response_obj.participants.add(request.user)

            FormWorkflowAction.objects.create(
                response=response_obj,
                from_user=request.user,
                to_user=next_user,
                action="FORWARD",
                decision=decision,
                remark=remark,
                signature_url=signature_url,
            )

            response_obj.current_owner = next_user
            response_obj.save(update_fields=["current_owner", "flow_mode"])

        serializer = self.get_serializer(response_obj)
        return Response(serializer.data)







"""


class FormResponseViewSet(viewsets.ModelViewSet):
    Create/list/update form responses (filled forms) + workflow forwards.

    Important:
    - Normal listing: filter by ?project_id= / ?assignment_id=
    - Inbox for current user: ?inbox=1  (current_owner = request.user)
    - My submitted forms: ?my_submissions=1

    queryset = FormResponse.objects.select_related(
        "template_version", "assignment"
    ).all()
    serializer_class = FormResponseSerializer
    permission_classes = [permissions.IsAuthenticated]

    # --------- filters for list ---------

    def get_queryset(self):
        qs = super().get_queryset()
        request = self.request

        project_id = request.query_params.get("project_id")
        assignment_id = request.query_params.get("assignment_id")
        inbox = request.query_params.get("inbox")
        my_submissions = request.query_params.get("my_submissions")

        if project_id:
            qs = qs.filter(project_id=project_id)
        if assignment_id:
            qs = qs.filter(assignment_id=assignment_id)

        # Inbox → sirf woh jaha current_owner me aap ho
        if inbox:
            qs = qs.filter(current_owner=request.user)

        # My submissions → jaha submitted_by aap ho
        if my_submissions:
            qs = qs.filter(submitted_by=request.user)

        return qs

    # --------- planned flow create/update by current owner (checker / current holder) ---------

    @action(detail=True, methods=["post"], url_path="plan-flow")
    def plan_flow(self, request, pk=None):
        POST /api/forms/responses/{id}/plan-flow/

        Body:
        {
          "participant_ids": [7, 8, 9],   # order = 1,2,3
          "remark": "Forwarding as per flow",   # optional
          "decision": "NONE" | "APPROVED" | "REJECTED",  # optional, default "NONE"
          "signature_url": "https://..."      # optional
        }

        - Sirf current_owner hi planned flow define / change kar sakta hai.
        - flow_mode = "PLANNED"
        - FormWorkflowStep rows reset karke naya 1..N create
        - participants M2M set
        - current_owner ko first participant banaya jata hai
        - ek FormWorkflowAction create (from current_owner -> first_user)
        response_obj: FormResponse = self.get_object()

        # Only current owner can define / change this flow
        if response_obj.current_owner_id != request.user.id:
            return Response(
                {"detail": "Only current owner can define planned flow."},
                status=status.HTTP_403_FORBIDDEN,
            )

        participant_ids = request.data.get("participant_ids") or []
        if not isinstance(participant_ids, list) or not participant_ids:
            raise ValidationError(
                {"participant_ids": "Non-empty list of user IDs is required."}
            )

        # Load users in same order as ids; validate missing
        users = list(User.objects.filter(id__in=participant_ids))
        user_by_id = {u.id: u for u in users}
        missing_ids = [uid for uid in participant_ids if uid not in user_by_id]
        if missing_ids:
            raise ValidationError({"participant_ids": f"Invalid user ids: {missing_ids}"})

        remark = request.data.get("remark", "") or ""
        decision = request.data.get("decision", "NONE") or "NONE"
        signature_url = request.data.get("signature_url", "") or ""

        with transaction.atomic():
            # Purane planned steps hata do
            response_obj.workflow_steps.all().delete()

            # Naye steps 1..N
            order = 1
            for uid in participant_ids:
                FormWorkflowStep.objects.create(
                    response=response_obj,
                    order=order,
                    user=user_by_id[uid],
                )
                order += 1

            # participants M2M set
            response_obj.participants.set(users)

            # flow_mode + current_owner = first participant
            first_user = user_by_id[participant_ids[0]]
            response_obj.flow_mode = "PLANNED"
            response_obj.current_owner = first_user
            response_obj.save(update_fields=["flow_mode", "current_owner"])

            # History entry: from current owner (pehle checker) -> first user
            FormWorkflowAction.objects.create(
                response=response_obj,
                from_user=request.user,
                to_user=first_user,
                action="FORWARD",
                decision=decision,
                remark=remark,
                signature_url=signature_url,
            )

        serializer = self.get_serializer(response_obj)
        return Response(serializer.data)

    # --------- forward (planned + non-planable / adhoc) ---------

    @action(detail=True, methods=["post"], url_path="forward")
    def forward(self, request, pk=None):
        POST /api/forms/responses/{id}/forward/

        Common body:
        {
          "remark": "ok",                        # optional
          "decision": "NONE" | "APPROVED" | "REJECTED",  # optional, default "NONE"
          "signature_url": "https://..."        # optional
        }

        Ad-hoc (non-planable) extra:
        {
          "to_user_id": 10                      # required if flow_mode != PLANNED
        }

        Logic:
        - Sirf current_owner hi forward kar sakta hai.
        - PLANNED: current step complete -> next step user owner banega (agar hai)
        - ADHOC: to_user_id se naya owner, flow_mode "ADHOC" set (agar blank ho)
        - Har forward pe FormWorkflowAction entry + history.
        - Reject decision ke baad bhi flow rukta nahi; decision sirf history me dikhta hai.
        response_obj: FormResponse = self.get_object()

        # Only current owner can forward
        if response_obj.current_owner_id != request.user.id:
            return Response(
                {"detail": "Only current owner can forward this form."},
                status=status.HTTP_403_FORBIDDEN,
            )

        remark = request.data.get("remark", "") or ""
        decision = request.data.get("decision", "NONE") or "NONE"
        signature_url = request.data.get("signature_url", "") or ""

        next_user = None

        with transaction.atomic():
            # ---------- PLANNED FLOW ----------
            if response_obj.flow_mode == "PLANNED":
                # current step doondho
                current_step = (
                    response_obj.workflow_steps.filter(
                        user=request.user, is_completed=False
                    )
                    .order_by("order")
                    .first()
                )

                # Agar koi incomplete step nahi mila, phir bhi last step ko complete maan lo
                if not current_step:
                    current_step = (
                        response_obj.workflow_steps.filter(user=request.user)
                        .order_by("-order")
                        .first()
                    )

                # mark completed
                if current_step and not current_step.is_completed:
                    current_step.is_completed = True
                    current_step.completed_at = timezone.now()
                    current_step.save(update_fields=["is_completed", "completed_at"])

                # next step user
                next_step = None
                if current_step:
                    next_step = (
                        response_obj.workflow_steps.filter(
                            order__gt=current_step.order, is_completed=False
                        )
                        .order_by("order")
                        .first()
                    )
                else:
                    next_step = (
                        response_obj.workflow_steps.filter(is_completed=False)
                        .order_by("order")
                        .first()
                    )

                if next_step:
                    next_user = next_step.user
                else:
                    # no more planned steps → flow finish; owner null ho sakta hai
                    next_user = None

            # ---------- AD-HOC / NON-PLANABLE FLOW ----------
            else:
                to_user_id = request.data.get("to_user_id")
                if not to_user_id:
                    raise ValidationError(
                        {
                            "to_user_id": "This field is required for ad-hoc (non-planable) forward."
                        }
                    )
                try:
                    next_user = User.objects.get(id=to_user_id)
                except User.DoesNotExist:
                    raise ValidationError({"to_user_id": f"Invalid user id {to_user_id}."})

                # first time ad-hoc forward → flow_mode ADHOC set karo
                if not response_obj.flow_mode:
                    response_obj.flow_mode = "ADHOC"

                # participants update (current + next)
                response_obj.participants.add(next_user)
                if request.user not in response_obj.participants.all():
                    response_obj.participants.add(request.user)

            # History entry
            FormWorkflowAction.objects.create(
                response=response_obj,
                from_user=request.user,
                to_user=next_user,
                action="FORWARD",
                decision=decision,
                remark=remark,
                signature_url=signature_url,
            )

            # owner update
            response_obj.current_owner = next_user
            response_obj.save(update_fields=["current_owner", "flow_mode"])

        serializer = self.get_serializer(response_obj)
        return Response(serializer.data)

"""

# ---------- Packs ----------


class FormPackViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for form packs (bundles).
    """

    queryset = FormPack.objects.all()
    serializer_class = FormPackSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormPackItemViewSet(viewsets.ModelViewSet):
    """
    Manage membership of forms inside a pack.
    """

    queryset = FormPackItem.objects.select_related("pack", "template").all()
    serializer_class = FormPackItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

"""

class ApplyFormPacksToProjectAPIView(APIView):
    POST /users/forms/packs/apply-to-project/
    body:
    {
      "project_id": 123,
      "client_id": 45,          # optional
      "pack_ids": [1, 2, 3],
      "replace": true           # optional, default true
    }

    For each (pack, item, template):
      - find latest published/default FormTemplateVersion
      - create/update FormAssignment(project_id, template_version, source_pack=pack)

    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def post(self, request, *args, **kwargs):
        project_id = request.data.get("project_id")
        client_id = request.data.get("client_id")
        pack_ids = request.data.get("pack_ids") or []
        replace = request.data.get("replace", True)

        if not project_id:
            raise ValidationError({"project_id": "This field is required."})

        if not isinstance(pack_ids, list) or not pack_ids:
            raise ValidationError({"pack_ids": "Non-empty list of IDs required."})

        # Optional: clean previous assignments from these packs for this project
        if replace:
            FormAssignment.objects.filter(
                project_id=project_id,
                source_pack_id__in=pack_ids,
            ).delete()

        packs = FormPack.objects.filter(id__in=pack_ids, is_active=True)
        created_count = 0
        updated_count = 0
        skipped_no_version = 0

        for pack in packs:
            items = pack.items.select_related("template").all()
            for item in items:
                template = item.template

                # Decide which version to use:
                # 1) default_for_new_responses & published
                # 2) fallback: latest published
                tv_qs = FormTemplateVersion.objects.filter(
                    template=template,
                    is_published=True,
                ).order_by("-is_default_for_new_responses", "-version")

                tv = tv_qs.first()
                if not tv:
                    skipped_no_version += 1
                    continue

                assignment, created = FormAssignment.objects.update_or_create(
                    project_id=project_id,
                    template_version=tv,
                    source_pack=pack,
                    defaults={
                        "client_id": client_id,
                        "usage_type": item.usage_type or "",
                        "visible_to_roles": item.visible_to_roles or [],
                        "is_required": item.is_required,
                        "is_active": True,
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1

        return Response(
            {
                "project_id": project_id,
                "pack_ids": list(packs.values_list("id", flat=True)),
                "created": created_count,
                "updated": updated_count,
                "skipped_no_published_version": skipped_no_version,
            }
        )
"""

"""

class ApplyFormPacksToProjectAPIView(APIView):
    POST /users/forms/packs/apply-to-project/
    body:
    {
      "project_id": 123,
      "client_id": 45,          # optional
      "pack_ids": [1, 2, 3],
      "replace": true           # optional, default true
    }

    For each (pack, item, template):
      - find latest published/default FormTemplateVersion
      - create/update FormAssignment(project_id, template_version, source_pack=pack)

    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def post(self, request, *args, **kwargs):
        project_id = request.data.get("project_id")
        client_id = request.data.get("client_id")
        pack_ids = request.data.get("pack_ids") or []
        replace = request.data.get("replace", True)

        if not project_id:
            raise ValidationError({"project_id": "This field is required."})

        if not isinstance(pack_ids, list) or not pack_ids:
            raise ValidationError({"pack_ids": "Non-empty list of IDs required."})

        # Optional: clean previous assignments from these packs for this project
        if replace:
            FormAssignment.objects.filter(
                project_id=project_id,
                source_pack_id__in=pack_ids,
            ).delete()

        packs = FormPack.objects.filter(id__in=pack_ids, is_active=True)
        created_count = 0
        updated_count = 0
        skipped_no_version = 0

        for pack in packs:
            items = pack.items.select_related("template").all()
            for item in items:
                template = item.template

                # Decide which version to use:
                # 1) default_for_new_responses & published
                # 2) fallback: latest published
                tv_qs = FormTemplateVersion.objects.filter(
                    template=template,
                    is_published=True,
                ).order_by("-is_default_for_new_responses", "-version")

                tv = tv_qs.first()
                if not tv:
                    skipped_no_version += 1
                    continue

                # 🔥 visible_to_roles + is_required ko item se hard copy karo
                assignment, created = FormAssignment.objects.update_or_create(
                    project_id=project_id,
                    template_version=tv,
                    source_pack=pack,
                    defaults={
                        "client_id": client_id,
                        "usage_type": item.usage_type or "",
                        "visible_to_roles": item.visible_to_roles or [],
                        "is_required": item.is_required,
                        "is_active": True,
                    },
                )

                # extra safety: agar kisi reason se defaults apply nahi hua toh bhi
                assignment.visible_to_roles = item.visible_to_roles or []
                assignment.is_required = item.is_required
                assignment.usage_type = item.usage_type or ""
                assignment.client_id = client_id
                assignment.is_active = True
                assignment.save(
                    update_fields=[
                        "visible_to_roles",
                        "is_required",
                        "usage_type",
                        "client_id",
                        "is_active",
                    ]
                )

                if created:
                    created_count += 1
                else:
                    updated_count += 1

        return Response(
            {
                "project_id": project_id,
                "pack_ids": list(packs.values_list("id", flat=True)),
                "created": created_count,
                "updated": updated_count,
                "skipped_no_published_version": skipped_no_version,
            }
        )

"""
"""

class ApplyFormPacksToProjectAPIView(APIView):
    POST /users/forms/packs/apply-to-project/
    body:
    {
      "project_id": 123,
      "client_id": 45,          # optional
      "pack_ids": [1, 2, 3],
      "replace": true           # optional, default true
    }

    For each (pack, item, template):
      - find latest published/default FormTemplateVersion
      - create/update FormAssignment(project_id, template_version)
      - visible_to_roles ko MERGE karna hai (union of roles)

    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def post(self, request, *args, **kwargs):
        project_id = request.data.get("project_id")
        client_id = request.data.get("client_id")
        pack_ids = request.data.get("pack_ids") or []
        replace = request.data.get("replace", True)

        if not project_id:
            raise ValidationError({"project_id": "This field is required."})

        if not isinstance(pack_ids, list) or not pack_ids:
            raise ValidationError({"pack_ids": "Non-empty list of IDs required."})

        # 🔁 Agar replace = true hai → is project ke PURANE assignments clear kar do
        # (simple rakho: saare form assignments reset, phir packs se dubara banao)
        if replace:
            FormAssignment.objects.filter(project_id=project_id).delete()

        packs = FormPack.objects.filter(id__in=pack_ids, is_active=True)
        created_count = 0
        updated_count = 0
        skipped_no_version = 0

        for pack in packs:
            items = pack.items.select_related("template").all()

            for item in items:
                template = item.template

                # Decide which version to use:
                # 1) default_for_new_responses & published
                # 2) fallback: latest published
                tv_qs = FormTemplateVersion.objects.filter(
                    template=template,
                    is_published=True,
                ).order_by("-is_default_for_new_responses", "-version")

                tv = tv_qs.first()
                if not tv:
                    skipped_no_version += 1
                    continue

                # 🔑 IMPORTANT:
                # Ek hi unique row per (project_id, template_version)
                # source_pack sirf info ke liye hai, key ka part nahi.
                assignment, created = FormAssignment.objects.get_or_create(
                    project_id=project_id,
                    template_version=tv,
                    defaults={
                        "client_id": client_id,
                        "source_pack": pack,
                        "usage_type": item.usage_type or "",
                        "visible_to_roles": item.visible_to_roles or [],
                        "is_required": item.is_required,
                        "is_active": True,
                    },
                )

                if created:
                    created_count += 1
                else:
                    updated_count += 1

                # 🔥 YAHAN MAGIC: roles ko MERGE karna hai, overwrite nahi
                existing_roles = set(assignment.visible_to_roles or [])
                incoming_roles = set(item.visible_to_roles or [])

                merged_roles = sorted({
                    r.upper() for r in (existing_roles | incoming_roles) if r
                })

                assignment.visible_to_roles = merged_roles

                # usage_type:
                # - agar pehle empty hai aur ab kuch aaya hai → set kar do
                # - agar dono different hain → tu chahe to "MIXED" ya "" rakh sakta hai
                if not assignment.usage_type and item.usage_type:
                    assignment.usage_type = item.usage_type or ""

                # required: agar koi bhi pack is form ko required banata hai → required hi rehna chahiye
                assignment.is_required = bool(assignment.is_required or item.is_required)

                # misc fields
                assignment.source_pack = pack
                assignment.client_id = client_id
                assignment.is_active = True

                assignment.save(
                    update_fields=[
                        "visible_to_roles",
                        "usage_type",
                        "is_required",
                        "source_pack",
                        "client_id",
                        "is_active",
                    ]
                )

        return Response(
            {
                "project_id": project_id,
                "pack_ids": list(packs.values_list("id", flat=True)),
                "created": created_count,
                "updated": updated_count,
                "skipped_no_published_version": skipped_no_version,
            }
        )

"""







class ApplyFormPacksToProjectAPIView(APIView):
    """
    POST /users/forms/packs/apply-to-project/
    body:
    {
      "project_id": 123,
      "client_id": 45,          # optional
      "pack_ids": [1, 2, 3],
      "replace": true           # optional, default true
    }

    For each (pack, item, template):
      - find latest published/default FormTemplateVersion
      - create/update *separate* FormAssignment per (project, template_version, usage_type)
      - visible_to_roles is taken from FormPackItem (no merging between items)
    """

    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def post(self, request, *args, **kwargs):
        project_id = request.data.get("project_id")
        client_id = request.data.get("client_id")
        pack_ids = request.data.get("pack_ids") or []
        replace = request.data.get("replace", True)

        if not project_id:
            raise ValidationError({"project_id": "This field is required."})

        if not isinstance(pack_ids, list) or not pack_ids:
            raise ValidationError({"pack_ids": "Non-empty list of IDs required."})

        # 🔁 Simple: agar replace=True → is project ke saare assignments clear
        if replace:
            FormAssignment.objects.filter(project_id=project_id).delete()

        packs = FormPack.objects.filter(id__in=pack_ids, is_active=True)
        created_count = 0
        updated_count = 0
        skipped_no_version = 0

        for pack in packs:
            items = pack.items.select_related("template").all()

            for item in items:
                template = item.template

                # Decide which version to use:
                # 1) default_for_new_responses & published
                # 2) fallback: latest published
                tv_qs = FormTemplateVersion.objects.filter(
                    template=template,
                    is_published=True,
                ).order_by("-is_default_for_new_responses", "-version")

                tv = tv_qs.first()
                if not tv:
                    skipped_no_version += 1
                    continue

                usage_type = (item.usage_type or "").strip()

                # 🔑 IMPORTANT:
                # Alag row per (project_id, template_version, usage_type)
                assignment, created = FormAssignment.objects.update_or_create(
                    project_id=project_id,
                    template_version=tv,
                    usage_type=usage_type,
                    defaults={
                        "client_id": client_id,
                        "source_pack": pack,
                        "visible_to_roles": item.visible_to_roles or [],
                        "is_required": bool(item.is_required),
                        "is_active": True,
                    },
                )

                if created:
                    created_count += 1
                else:
                    updated_count += 1

        return Response(
            {
                "project_id": project_id,
                "pack_ids": list(packs.values_list("id", flat=True)),
                "created": created_count,
                "updated": updated_count,
                "skipped_no_published_version": skipped_no_version,
            }
        )
