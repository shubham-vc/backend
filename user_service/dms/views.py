import uuid
from datetime import timedelta
from typing import Optional

from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Q, F, Value, IntegerField
from django.db.models.functions import Coalesce
from django.http import QueryDict
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError

# from django.db import transaction
from django.shortcuts import get_object_or_404

# SERVICES
from .services.spreadsheet_conversion_service import (
    enqueue_spreadsheet_conversion,
    is_spreadsheet_document_file,
    prepare_document_file_conversion_metadata,
)

from .models import Folder, Document, DocumentFile, Draft
from .box_file_models import BoxFileRegisterRow, folder_accepts_box_file_register
from .box_file_services import (
    build_box_file_register_payload,
    sync_box_file_register_rows,
)
from .construction_programs_models import MinutesOfMeeting
from .manpower_models import MinimumManpowerTemplate
from .qc_asset_models import QCAssetTemplate
from .permissions import IsOwner
from .resource_register_services import (
    build_minimum_manpower_register_payload,
    build_qc_assets_register_payload,
    build_resource_register_payload,
    save_minimum_manpower_entries,
    save_qc_assets_entries,
    save_resource_register_entries,
)
from .serializers import (
    FolderCreateSerializer,
    FolderNestedSerializer,
    DocumentSerializer,
    DocumentFileUploadSerializer,
    DocumentFileSerializer,
    DraftSerializer,
    MinimumManpowerTemplateSerializer,
    QCAssetTemplateSerializer,
    ResourceRegisterSaveSerializer,
    MinimumManpowerRegisterSaveSerializer,
    QCAssetsRegisterSaveSerializer,
    CommunicationMatrixRowSerializer,
    EscalationMatrixRowSerializer,
    MinutesOfMeetingSerializer,
    MinutesOfMeetingAttachmentSerializer,
    MinutesOfMeetingAttachmentCreateSerializer,
    BoxFileRegisterPutSerializer,
    BoxFileRowAttachmentSerializer,
    BoxFileRowAttachmentCreateSerializer,
)
from .utils import get_user_folder_descendants, build_folder_tree
from vendors.models import Vendor, VendorCommunicationContact, VendorStatus
from vendors.services import get_vendor_directory, fetch_project_names_bulk


def _resolve_org_filter(query_params, user):
    """
    Determine org_id scope for list/detail querysets.

    Non-superusers are restricted to ``user.org``. Passing a different ``org_id``
    returns a sentinel that maps to an empty queryset.
    """
    raw = query_params.get("org_id")
    if getattr(user, "is_superuser", False):
        return (str(raw).strip() if raw not in (None, "") else None), False
    uo = getattr(user, "org", None)
    if uo is None:
        return None, False
    uo_str = str(uo).strip()
    if raw is not None and str(raw).strip() != uo_str:
        return None, True
    return uo_str, False


class FolderViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = Folder.objects.select_related("parent")

        org_id = (self.request.query_params.get("org_id") or "").strip()
        project_id = (self.request.query_params.get("project_id") or "").strip()
        project_category = (
            (self.request.query_params.get("project_category") or "").strip().lower()
        )

        if org_id:
            qs = qs.filter(org_id=org_id)
        else:
            qs = qs.filter(created_by=self.request.user)

        if project_id:
            qs = qs.filter(
                Q(project_id="") | Q(project_id__isnull=True) | Q(project_id=project_id)
            )
        else:
            qs = qs.filter(Q(project_id="") | Q(project_id__isnull=True))

        if project_category in ("greenfield", "brownfield"):
            qs = qs.filter(
                Q(project_category=project_category)
                | Q(project_category=Folder.ProjectCategory.BOTH)
            )

        if project_category == "greenfield":
            qs = qs.annotate(
                effective_sequence_no=Coalesce(
                    "greenfield_sequence_no",
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )
        elif project_category == "brownfield":
            qs = qs.annotate(
                effective_sequence_no=Coalesce(
                    "brownfield_sequence_no",
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )
        else:
            qs = qs.annotate(
                effective_sequence_no=Coalesce(
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )

        return qs.order_by("effective_sequence_no", "name")

    def get_serializer_class(self):
        if self.action in ["retrieve"]:
            return FolderNestedSerializer
        return FolderCreateSerializer

    def perform_create(self, serializer):
        org_id = str(serializer.validated_data.get("org_id") or "").strip()
        project_id = str(serializer.validated_data.get("project_id") or "").strip()
        parent = serializer.validated_data.get("parent")

        if not org_id:
            raise ValidationError(
                {"detail": "org_id is required for DMS folder creation."}
            )

        if parent:
            if str(parent.org_id) != org_id:
                raise ValidationError(
                    {"parent": "Parent folder must belong to the same organization."}
                )

            parent_project_id = str(parent.project_id or "").strip()

            # If parent is project-specific, child must stay inside same project.
            if parent_project_id and project_id != parent_project_id:
                raise ValidationError(
                    {
                        "project_id": "Child folder must use same project_id as project-specific parent."
                    }
                )

        serializer.save(
            created_by=self.request.user,
            org_id=org_id,
            project_id=project_id,
        )

    def perform_update(self, serializer):
        instance = self.get_object()

        serializer.save(
            org_id=instance.org_id,
            project_id=instance.project_id,
        )

    def list(self, request, *args, **kwargs):
        # GET /folders/ -> root folders
        roots = self.get_queryset().filter(parent__isnull=True)
        data = FolderCreateSerializer(
            roots, many=True, context={"request": request}
        ).data
        return Response(data)

    def retrieve(self, request, *args, **kwargs):
        # GET /folders/{id}/ -> folder with children + files + documents
        folder = self.get_object()
        serializer = FolderNestedSerializer(folder, context={"request": request})
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        # recursive delete for folder + descendants + related docs/files
        folder = self.get_object()
        descendants = get_user_folder_descendants(request.user, folder)
        descendants.delete()  # cascades to files; docs are SET_NULL by model config
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="tree")
    def tree(self, request):
        qs = self.get_queryset()
        tree = build_folder_tree(qs)
        return Response(tree)


class DocumentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DocumentSerializer
    permission_classes = [IsAuthenticated, IsOwner]

    def get_queryset(self):
        qs = Document.objects.select_related("folder")

        org_id = (self.request.query_params.get("org_id") or "").strip()
        project_id = (self.request.query_params.get("project_id") or "").strip()

        if org_id and project_id:
            qs = qs.filter(org_id=org_id, project_id=project_id)
        else:
            qs = qs.filter(created_by=self.request.user)

        return qs

    def perform_create(self, serializer):
        org_id = str(serializer.validated_data.get("org_id") or "").strip()
        project_id = str(serializer.validated_data.get("project_id") or "").strip()
        folder = serializer.validated_data.get("folder")

        if not org_id or not project_id:
            raise ValidationError({"detail": "org_id and project_id are required."})

        if folder and str(folder.org_id) != org_id:
            raise ValidationError({"folder": "Invalid folder for this organization."})

        serializer.save(created_by=self.request.user)


def _get_scoped_document_file_queryset(request):
    qs = DocumentFile.objects.select_related("folder", "created_by")

    org_id = (request.query_params.get("org_id") or "").strip()
    project_id = (request.query_params.get("project_id") or "").strip()

    if org_id and project_id:
        qs = qs.filter(org_id=org_id, project_id=project_id)
    else:
        qs = qs.filter(created_by=request.user)

    return qs


def _build_document_file_url(request, obj):
    if not obj.file:
        return ""

    url = obj.file.url
    return request.build_absolute_uri(url) if request else url


class FileUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = DocumentFileUploadSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        folder = serializer.validated_data["folder"]
        org_id = str(serializer.validated_data.get("org_id") or "").strip()
        project_id = str(serializer.validated_data.get("project_id") or "").strip()

        if str(folder.org_id) != org_id:
            return Response(
                {"detail": "Invalid folder organization."},
                status=status.HTTP_403_FORBIDDEN,
            )

        folder_project_id = str(folder.project_id or "").strip()
        if folder_project_id and folder_project_id != project_id:
            return Response(
                {"detail": "Invalid project for this folder."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance = serializer.save(created_by=request.user)

        should_convert = prepare_document_file_conversion_metadata(instance)

        if should_convert:
            transaction.on_commit(
                lambda: enqueue_spreadsheet_conversion(str(instance.id))
            )

        instance.refresh_from_db()

        return Response(
            DocumentFileSerializer(instance, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class FileDetailView(APIView):
    permission_classes = [IsAuthenticated]

    # def get_object(self, request, pk):
    #     qs = DocumentFile.objects.all()

    #     org_id = (request.query_params.get("org_id") or "").strip()
    #     project_id = (request.query_params.get("project_id") or "").strip()

    #     if org_id and project_id:
    #         qs = qs.filter(org_id=org_id, project_id=project_id)
    #     else:
    #         qs = qs.filter(created_by=request.user)

    #     return qs.get(pk=pk)

    def get_object(self, request, pk):
        qs = _get_scoped_document_file_queryset(request)
        return get_object_or_404(qs, pk=pk)

    def get(self, request, pk):
        obj = self.get_object(request, pk)
        return Response(DocumentFileSerializer(obj, context={"request": request}).data)

    def delete(self, request, pk):
        obj = self.get_object(request, pk)
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FileOpenView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, pk):
        qs = _get_scoped_document_file_queryset(request)
        return get_object_or_404(qs, pk=pk)

    def get(self, request, pk):
        obj = self.get_object(request, pk)
        original_url = _build_document_file_url(request, obj)

        # Non Excel/CSV files: open original file directly.
        if not is_spreadsheet_document_file(obj):
            return Response(
                {
                    "open_type": "file",
                    "url": original_url,
                },
                status=status.HTTP_200_OK,
            )

        # Converted Excel/CSV: open Google Sheet.
        if (
            obj.conversion_status == DocumentFile.ConversionStatus.COMPLETED
            and obj.google_sheet_url
        ):
            return Response(
                {
                    "open_type": "google_sheet",
                    "url": obj.google_sheet_url,
                    "conversion_status": obj.conversion_status,
                },
                status=status.HTTP_200_OK,
            )

        # Pending / processing: frontend shows toast.
        if obj.conversion_status in (
            DocumentFile.ConversionStatus.PENDING,
            DocumentFile.ConversionStatus.PROCESSING,
        ):
            return Response(
                {
                    "open_type": "conversion_pending",
                    "conversion_status": obj.conversion_status,
                    "message": "Spreadsheet is being prepared.",
                },
                status=status.HTTP_202_ACCEPTED,
            )

        # Failed conversion: frontend can show error + optional fallback.
        if obj.conversion_status == DocumentFile.ConversionStatus.FAILED:
            return Response(
                {
                    "open_type": "conversion_failed",
                    "conversion_status": obj.conversion_status,
                    "message": (
                        obj.conversion_error or "Spreadsheet conversion failed."
                    ),
                    "fallback_url": original_url,
                },
                status=status.HTTP_200_OK,
            )

        # Safety fallback for old Excel records where status was not set.
        return Response(
            {
                "open_type": "conversion_pending",
                "conversion_status": obj.conversion_status,
                "message": "Spreadsheet is being prepared.",
            },
            status=status.HTTP_202_ACCEPTED,
        )


class DraftViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DraftSerializer
    permission_classes = [IsAuthenticated, IsOwner]

    def get_queryset(self):
        cutoff = timezone.now() - timedelta(hours=24)
        return Draft.objects.filter(
            created_by=self.request.user, created_at__gte=cutoff
        ).select_related("folder")

    def perform_create(self, serializer):
        folder = serializer.validated_data.get("folder")
        if folder and folder.created_by_id != self.request.user.id:
            raise PermissionError("Invalid folder.")
        serializer.save(created_by=self.request.user)


# ============================================================================
# Resource register (template + entry)
# ============================================================================


class MinimumManpowerTemplateViewSet(viewsets.ModelViewSet):
    serializer_class = MinimumManpowerTemplateSerializer
    permission_classes = [IsAuthenticated]
    queryset = MinimumManpowerTemplate.objects.all().order_by(
        "display_order", "serial_no", "id"
    )

    def get_queryset(self):
        qs = super().get_queryset()
        org_id, deny = _resolve_org_filter(self.request.query_params, self.request.user)
        if deny:
            return MinimumManpowerTemplate.objects.none()
        if org_id:
            qs = qs.filter(
                Q(is_global=True, org_id__isnull=True)
                | Q(is_global=False, org_id=org_id)
            )
        elif not self.request.user.is_superuser:
            qs = qs.filter(is_global=True, org_id__isnull=True)

        scope = (self.request.query_params.get("scope") or "").strip()
        if scope:
            qs = qs.filter(scope=scope)
        active_raw = self.request.query_params.get("is_active")
        if active_raw is not None:
            flag = str(active_raw).strip().lower() in ("1", "true", "yes")
            qs = qs.filter(is_active=flag)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


class QCAssetTemplateViewSet(viewsets.ModelViewSet):
    serializer_class = QCAssetTemplateSerializer
    permission_classes = [IsAuthenticated]
    queryset = QCAssetTemplate.objects.all().order_by(
        "display_order", "serial_no", "id"
    )

    def get_queryset(self):
        qs = super().get_queryset()
        org_id, deny = _resolve_org_filter(self.request.query_params, self.request.user)
        if deny:
            return QCAssetTemplate.objects.none()
        if org_id:
            qs = qs.filter(
                Q(is_global=True, org_id__isnull=True)
                | Q(is_global=False, org_id=org_id)
            )
        elif not self.request.user.is_superuser:
            qs = qs.filter(is_global=True, org_id__isnull=True)

        scope = (self.request.query_params.get("scope") or "").strip()
        if scope:
            qs = qs.filter(Q(scope=scope) | Q(scope__isnull=True) | Q(scope=""))
        active_raw = self.request.query_params.get("is_active")
        if active_raw is not None:
            flag = str(active_raw).strip().lower() in ("1", "true", "yes")
            qs = qs.filter(is_active=flag)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


def _resource_register_get_context(request):
    project_id = (request.query_params.get("project_id") or "").strip()
    scope = (request.query_params.get("scope") or "").strip()
    if not project_id or not scope:
        return None, Response(
            {"detail": "project_id and scope are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    org_id, deny = _resolve_org_filter(request.query_params, request.user)
    if deny:
        return None, Response(
            {"detail": "Invalid org_id access."}, status=status.HTTP_403_FORBIDDEN
        )
    if not org_id:
        return None, Response(
            {"detail": "org_id is required."}, status=status.HTTP_400_BAD_REQUEST
        )
    return (org_id, project_id, scope), None


def _resource_register_check_org_body(org_id_from_body, request):
    q = QueryDict(mutable=True)
    q["org_id"] = str(org_id_from_body)
    org_id, deny = _resolve_org_filter(q, request.user)
    if deny or not org_id:
        return None, Response(
            {"detail": "Invalid org_id access."}, status=status.HTTP_403_FORBIDDEN
        )
    if str(org_id) != str(org_id_from_body):
        return None, Response(
            {"detail": "org_id mismatch."}, status=status.HTTP_403_FORBIDDEN
        )
    return org_id, None


class ResourceRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ctx, err = _resource_register_get_context(request)
        if err:
            return err
        org_id, project_id, scope = ctx
        payload = build_resource_register_payload(
            org_id=org_id, project_id=project_id, scope=scope
        )
        return Response(payload, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = ResourceRegisterSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, err = _resource_register_check_org_body(data["org_id"], request)
        if err:
            return err
        body = getattr(request, "data", {}) or {}
        has_mm = "minimum_manpower" in body
        has_qc = "qc_assets" in body
        try:
            save_resource_register_entries(
                org_id=str(data["org_id"]),
                project_id=str(data["project_id"]),
                minimum_manpower=data.get("minimum_manpower", []),
                qc_assets=data.get("qc_assets", []),
                user=request.user,
                save_minimum_manpower=has_mm,
                save_qc_assets=has_qc,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = build_resource_register_payload(
            org_id=str(data["org_id"]),
            project_id=str(data["project_id"]),
            scope=str(data["scope"]),
        )
        return Response(payload, status=status.HTTP_200_OK)


class MinimumManpowerRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ctx, err = _resource_register_get_context(request)
        if err:
            return err
        org_id, project_id, scope = ctx
        payload = build_minimum_manpower_register_payload(
            org_id=org_id, project_id=project_id, scope=scope
        )
        return Response(payload, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = MinimumManpowerRegisterSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, err = _resource_register_check_org_body(data["org_id"], request)
        if err:
            return err
        try:
            save_minimum_manpower_entries(
                org_id=str(data["org_id"]),
                project_id=str(data["project_id"]),
                minimum_manpower=data["minimum_manpower"],
                user=request.user,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = build_minimum_manpower_register_payload(
            org_id=str(data["org_id"]),
            project_id=str(data["project_id"]),
            scope=str(data["scope"]),
        )
        return Response(payload, status=status.HTTP_200_OK)


class QCAssetsRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ctx, err = _resource_register_get_context(request)
        if err:
            return err
        org_id, project_id, scope = ctx
        payload = build_qc_assets_register_payload(
            org_id=org_id, project_id=project_id, scope=scope
        )
        return Response(payload, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = QCAssetsRegisterSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, err = _resource_register_check_org_body(data["org_id"], request)
        if err:
            return err
        try:
            save_qc_assets_entries(
                org_id=str(data["org_id"]),
                project_id=str(data["project_id"]),
                qc_assets=data["qc_assets"],
                user=request.user,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = build_qc_assets_register_payload(
            org_id=str(data["org_id"]),
            project_id=str(data["project_id"]),
            scope=str(data["scope"]),
        )
        return Response(payload, status=status.HTTP_200_OK)


class CommunicationMatrixView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = (request.query_params.get("project_id") or "").strip()
        if not project_id:
            return Response(
                {"detail": "project_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        auth_header = request.headers.get("Authorization")
        vendors, _names = get_vendor_directory(
            request.user,
            project_id=project_id,
            search=request.query_params.get("search"),
            authorization_header=auth_header,
        )
        vendor_ids = [v.id for v in vendors]
        contact_map = {}
        if vendor_ids:
            contacts = VendorCommunicationContact.objects.filter(
                vendor_id__in=vendor_ids
            ).order_by("sort_order", "id")
            for c in contacts:
                contact_map.setdefault(c.vendor_id, []).append(
                    {
                        "name": c.name,
                        "email": c.email or "",
                        "phone": c.phone or "",
                        "is_primary": bool(c.is_primary),
                    }
                )
        active_vendors = [
            v
            for v in vendors
            if bool(v.is_active) and str(v.status) == VendorStatus.ACTIVE
        ]
        project_names = fetch_project_names_bulk([project_id], auth_header)
        project_name = project_names.get(str(project_id), str(project_id))

        rows = []
        for idx, v in enumerate(active_vendors, start=1):
            rows.append(
                {
                    "sr_no": idx,
                    "project_activity": (v.department or "").strip()
                    or "Vendor registration",
                    "to": {
                        "name": v.full_name or "—",
                        "email": v.email or "",
                        "phone": v.phone or "",
                        "is_primary": True,
                    },
                    "cc": contact_map.get(v.id, []),
                }
            )
        serializer = CommunicationMatrixRowSerializer(rows, many=True)
        return Response(
            {
                "project_id": str(project_id),
                "project_name": project_name,
                "count": len(rows),
                "rows": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


def _escalation_level_to_index(level_str) -> Optional[int]:
    s = (level_str or "").strip().upper()
    if len(s) < 2 or s[0] != "E":
        return None
    try:
        n = int(s[1:])
    except ValueError:
        return None
    if 1 <= n <= 5:
        return n - 1
    return None


def _vendor_primary_display_name(v: Vendor) -> str:
    fn = (v.full_name or "").strip()
    role = (v.role or "").strip()
    if role and fn:
        return f"{role}: {fn}"
    return fn or role or (v.email or "—")


def _contact_display_name(c: VendorCommunicationContact) -> str:
    name = (c.name or "").strip()
    pos = (c.position or "").strip()
    if name and pos:
        return f"{name} ({pos})"
    return name or pos or "—"


def _build_escalation_levels_for_vendor(v: Vendor) -> list:
    """E1 = vendor record; E2–E5 from communication_contacts (first contact per slot wins)."""
    levels: list = [None] * 5
    levels[0] = {
        "who": {
            "name": _vendor_primary_display_name(v),
            "email": v.email or "",
            "phone": v.phone or "",
        },
        "trigger": (v.escalation_trigger or "").strip(),
    }
    for c in v.communication_contacts.all():
        idx = _escalation_level_to_index(c.escalation_level)
        if idx is None or idx == 0:
            continue
        if levels[idx] is not None:
            continue
        levels[idx] = {
            "who": {
                "name": _contact_display_name(c),
                "email": c.email or "",
                "phone": c.phone or "",
            },
            "trigger": (c.escalation_trigger or "").strip(),
        }
    return levels


class EscalationMatrixView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = (request.query_params.get("project_id") or "").strip()
        if not project_id:
            return Response(
                {"detail": "project_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        auth_header = request.headers.get("Authorization")
        vendors, _names = get_vendor_directory(
            request.user,
            project_id=project_id,
            search=request.query_params.get("search"),
            authorization_header=auth_header,
        )
        if vendors:
            vendor_ids = [v.id for v in vendors]
            enriched = {
                x.id: x
                for x in Vendor.objects.filter(pk__in=vendor_ids).prefetch_related(
                    "communication_contacts"
                )
            }
            vendors_ordered = [enriched[i] for i in vendor_ids if i in enriched]
        else:
            vendors_ordered = []

        active_vendors = [
            v
            for v in vendors_ordered
            if bool(v.is_active) and str(v.status) == VendorStatus.ACTIVE
        ]
        project_names = fetch_project_names_bulk([project_id], auth_header)
        project_name = project_names.get(str(project_id), str(project_id))

        rows = []
        for idx, v in enumerate(active_vendors, start=1):
            dept = (v.department or "").strip() or "Vendor registration"
            rows.append(
                {
                    "id": v.id,
                    "sr_no": idx,
                    "department": dept,
                    "levels": _build_escalation_levels_for_vendor(v),
                }
            )
        serializer = EscalationMatrixRowSerializer(rows, many=True)
        return Response(
            {
                "project_id": str(project_id),
                "project_name": project_name,
                "count": len(rows),
                "rows": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class MinutesOfMeetingViewSet(viewsets.ModelViewSet):
    """CRUD for MOM records + ``POST …/attachments/`` for multipart file uploads."""

    serializer_class = MinutesOfMeetingSerializer
    permission_classes = [IsAuthenticated, IsOwner]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def list(self, request, *args, **kwargs):
        folder_id = (request.query_params.get("folder") or "").strip()
        if not folder_id:
            return Response(
                {"detail": "Query parameter 'folder' (UUID) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            uuid.UUID(str(folder_id))
        except (ValueError, TypeError, AttributeError):
            return Response(
                {"detail": "Query parameter 'folder' must be a valid UUID."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        data = serializer.data
        return Response({"count": len(data), "results": data})

    def get_queryset(self):
        qs = (
            MinutesOfMeeting.objects.filter(created_by=self.request.user)
            .select_related("folder")
            .prefetch_related("attachments")
            .order_by("-meeting_on", "-created_at")
        )
        folder_id = (self.request.query_params.get("folder") or "").strip()
        if folder_id:
            qs = qs.filter(folder_id=folder_id)
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["request"] = self.request
        return ctx

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    @action(
        detail=True,
        methods=["post"],
        parser_classes=[MultiPartParser, FormParser],
        url_path="attachments",
    )
    def attachments(self, request, pk=None):
        mom = self.get_object()
        ser = MinutesOfMeetingAttachmentCreateSerializer(
            data=request.data,
            files=request.FILES,
            context={"request": request, "minutes_of_meeting": mom},
        )
        ser.is_valid(raise_exception=True)
        att = ser.save()
        return Response(
            MinutesOfMeetingAttachmentSerializer(
                att, context={"request": request}
            ).data,
            status=status.HTTP_201_CREATED,
        )


# =============================================================================
# Registers & Box Files
# =============================================================================


class BoxFileRegisterView(APIView):
    """GET/PUT snapshot for Quality + HSE rows (scoped by folder + project_id)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        folder_id = (request.query_params.get("folder") or "").strip()
        project_id = (request.query_params.get("project_id") or "").strip()
        if not folder_id or not project_id:
            return Response(
                {"detail": "Query parameters 'folder' and 'project_id' are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            folder = Folder.objects.get(pk=folder_id, created_by=request.user)
        except Folder.DoesNotExist:
            return Response(
                {"detail": "Folder not found."}, status=status.HTTP_404_NOT_FOUND
            )
        if not folder_accepts_box_file_register(folder):
            return Response(
                {"detail": "Folder is not a Registers & box files folder."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = build_box_file_register_payload(
            user=request.user,
            folder=folder,
            project_id=project_id,
            request=request,
        )
        return Response(data)

    def put(self, request):
        serializer = BoxFileRegisterPutSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        folder = v["folder"]
        try:
            sync_box_file_register_rows(
                user=request.user,
                folder=folder,
                project_id=v["project_id"],
                quality_rows=v["quality_rows"],
                hse_rows=v["hse_rows"],
            )
        except (DatabaseError, IntegrityError, ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        data = build_box_file_register_payload(
            user=request.user,
            folder=folder,
            project_id=v["project_id"],
            request=request,
        )
        return Response(data)


class BoxFileRegisterRowViewSet(viewsets.GenericViewSet):
    """Upload attachments to a register row: POST …/rows/{id}/attachments/"""

    permission_classes = [IsAuthenticated, IsOwner]
    lookup_field = "pk"

    def get_queryset(self):
        return BoxFileRegisterRow.objects.filter(
            created_by=self.request.user
        ).select_related("folder")

    @action(
        detail=True,
        methods=["post"],
        url_path="attachments",
        parser_classes=[MultiPartParser, FormParser],
    )
    def attachments(self, request, pk=None):
        row = self.get_object()
        if not folder_accepts_box_file_register(row.folder):
            return Response(
                {"detail": "Invalid register row."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ser = BoxFileRowAttachmentCreateSerializer(
            data=request.data,
            files=request.FILES,
            context={"request": request, "row": row},
        )
        ser.is_valid(raise_exception=True)
        att = ser.save()
        return Response(
            BoxFileRowAttachmentSerializer(att, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )
