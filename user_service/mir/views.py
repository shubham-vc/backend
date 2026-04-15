# mir/views.py

import json
from django.http import HttpResponse
from django.db import transaction
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.utils import timezone

from .pdf_export import build_mir_pdf  # ✅ pdf builder

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response

from .models import (
    MaterialInspectionRequest,
    MIRWorkflowAction,
    MIRMaterialImage,
    MIRAttachment,
)
from .serializers import (
    MaterialInspectionRequestSerializer,
    MIRWorkflowActionSerializer,
    MIRMaterialImageSerializer,
    MIRAttachmentSerializer,
    MIRLogoSerializer,
)

User = get_user_model()


class MaterialInspectionRequestViewSet(viewsets.ModelViewSet):
    """
    MIR main ViewSet:
    - GET   /mir/                  -> list
    - POST  /mir/                  -> create
    - GET   /mir/{id}/             -> detail
    - PATCH /mir/{id}/             -> update
    - POST  /mir/{id}/forward/
    - POST  /mir/{id}/accept/
    - POST  /mir/{id}/reject/
    - POST  /mir/{id}/sign_store/
    - POST  /mir/{id}/sign_qc/
    - POST  /mir/{id}/sign_project_incharge/
    - POST  /mir/{id}/material-images/
    - POST  /mir/{id}/attachments/
    - POST  /mir/{id}/logo/

    - POST  /mir/full-create/      -> single-shot create

    - GET   /mir/{id}/export-pdf/?include_attachments=1|0  -> ✅ server-generated PDF
    """

    queryset = (
        MaterialInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "material_images", "attachments")
    )
    serializer_class = MaterialInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        request = self.request
        user = request.user

        project_id = request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        only_assigned = request.query_params.get("only_assigned")
        if only_assigned == "1":
            qs = qs.filter(
                Q(created_by=user)
                | Q(current_assignee=user)
                | Q(actions__from_user=user)
                | Q(actions__to_user=user)
            ).distinct()

        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    # ----------------- SINGLE-SHOT CREATE -----------------

    @action(detail=False, methods=["post"], url_path="full-create")
    def full_create(self, request):
        raw_data = request.data.get("data")
        if not raw_data:
            return Response(
                {"detail": "`data` JSON is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payload = json.loads(raw_data)
        except json.JSONDecodeError:
            return Response(
                {"detail": "`data` must be valid JSON."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        material_caption = (payload.pop("material_images_caption", "") or "").strip()
        attachments_name = (payload.pop("attachments_name", "") or "").strip()
        attachments_description = (payload.pop("attachments_description", "") or "").strip()

        store_sign_date_str = payload.pop("store_team_sign_date", None)
        qc_sign_date_str = payload.pop("qc_team_sign_date", None)
        pi_sign_date_str = payload.pop("project_incharge_sign_date", None)

        forward_to_user_id = payload.pop("forward_to_user_id", None)
        forward_comment = (payload.pop("forward_comment", "") or "").strip()

        def parse_sign_dt(value):
            if not value:
                return timezone.now()
            try:
                dt = timezone.datetime.fromisoformat(value)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt, timezone.get_current_timezone())
                return dt
            except Exception:
                return timezone.now()

        logo_file = request.FILES.get("logo")
        store_signature = request.FILES.get("store_signature")
        qc_signature = request.FILES.get("qc_signature")
        pi_signature = request.FILES.get("project_incharge_signature")

        material_files = request.FILES.getlist("material_images")
        attachment_files = request.FILES.getlist("attachments")

        with transaction.atomic():
            serializer = self.get_serializer(data=payload)
            serializer.is_valid(raise_exception=True)
            mir = serializer.save()

            if logo_file:
                mir.logo = logo_file

            if store_signature:
                mir.store_team_sign = store_signature
                if "store_team_name" in payload:
                    mir.store_team_name = payload.get("store_team_name") or mir.store_team_name
                mir.store_team_sign_date = parse_sign_dt(store_sign_date_str)

            if qc_signature:
                mir.qc_team_sign = qc_signature
                if "qc_team_name" in payload:
                    mir.qc_team_name = payload.get("qc_team_name") or mir.qc_team_name
                mir.qc_team_sign_date = parse_sign_dt(qc_sign_date_str)

            if pi_signature:
                mir.project_incharge_sign = pi_signature
                if "project_incharge_name" in payload:
                    mir.project_incharge_name = payload.get("project_incharge_name") or mir.project_incharge_name
                mir.project_incharge_sign_date = parse_sign_dt(pi_sign_date_str)

            if material_files:
                for f in material_files:
                    MIRMaterialImage.objects.create(
                        mir=mir,
                        image=f,
                        caption=material_caption,
                    )

            if attachment_files:
                for f in attachment_files:
                    MIRAttachment.objects.create(
                        mir=mir,
                        file=f,
                        name=attachments_name or getattr(f, "name", "") or "",
                        description=attachments_description,
                    )

            if forward_to_user_id:
                try:
                    to_user = User.objects.get(id=forward_to_user_id)
                except User.DoesNotExist:
                    return Response(
                        {"detail": "forward_to_user_id not found."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                prev_status = mir.status

                if mir.status in [
                    MaterialInspectionRequest.Status.DRAFT,
                    MaterialInspectionRequest.Status.REJECTED,
                ]:
                    mir.status = MaterialInspectionRequest.Status.PENDING
                else:
                    mir.status = MaterialInspectionRequest.Status.UNDER_REVIEW

                mir.current_assignee = to_user
                mir.save()

                MIRWorkflowAction.objects.create(
                    mir=mir,
                    action=MIRWorkflowAction.ActionType.FORWARDED,
                    from_user=request.user,
                    to_user=to_user,
                    previous_status=prev_status,
                    new_status=mir.status,
                    comment=forward_comment,
                )
            else:
                mir.save()

            out = self.get_serializer(mir)
            return Response(out.data, status=status.HTTP_201_CREATED)

    # ----------------- Workflow helpers -----------------

    def _create_action(
        self,
        mir,
        action,
        from_user,
        to_user=None,
        previous_status=None,
        new_status=None,
        comment="",
    ):
        return MIRWorkflowAction.objects.create(
            mir=mir,
            action=action,
            from_user=from_user,
            to_user=to_user,
            previous_status=previous_status or "",
            new_status=new_status or "",
            comment=comment or "",
        )

    def _get_last_forward_from(self, mir, current_user):
        return (
            mir.actions.filter(
                action=MIRWorkflowAction.ActionType.FORWARDED,
                to_user=current_user,
            )
            .order_by("-created_at")
            .first()
        )

    # ----------------- FORWARD -----------------

    @action(detail=True, methods=["post"])
    def forward(self, request, pk=None):
        mir = self.get_object()
        to_user_id = request.data.get("to_user_id")
        if not to_user_id:
            return Response(
                {"detail": "to_user_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            to_user = User.objects.get(id=to_user_id)
        except User.DoesNotExist:
            return Response(
                {"detail": "Target user not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        prev_status = mir.status

        if mir.status in [
            MaterialInspectionRequest.Status.DRAFT,
            MaterialInspectionRequest.Status.REJECTED,
        ]:
            mir.status = MaterialInspectionRequest.Status.PENDING
        else:
            mir.status = MaterialInspectionRequest.Status.UNDER_REVIEW

        mir.current_assignee = to_user
        mir.save()

        self._create_action(
            mir=mir,
            action=MIRWorkflowAction.ActionType.FORWARDED,
            from_user=request.user,
            to_user=to_user,
            previous_status=prev_status,
            new_status=mir.status,
            comment=request.data.get("comment", ""),
        )

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- ACCEPT -----------------

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        mir = self.get_object()

        if mir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this MIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        prev_status = mir.status
        last_forward = self._get_last_forward_from(mir, request.user)

        back_user = (
            last_forward.from_user
            if last_forward and last_forward.from_user
            else mir.created_by
        )

        mir.status = MaterialInspectionRequest.Status.APPROVED
        mir.current_assignee = back_user
        mir.save()

        self._create_action(
            mir=mir,
            action=MIRWorkflowAction.ActionType.ACCEPTED,
            from_user=request.user,
            to_user=back_user,
            previous_status=prev_status,
            new_status=mir.status,
            comment=request.data.get("comment", ""),
        )

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- REJECT -----------------

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        mir = self.get_object()

        if mir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this MIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        prev_status = mir.status
        last_forward = self._get_last_forward_from(mir, request.user)

        back_user = (
            last_forward.from_user
            if last_forward and last_forward.from_user
            else mir.created_by
        )

        mir.status = MaterialInspectionRequest.Status.REJECTED
        mir.current_assignee = back_user
        mir.save()

        self._create_action(
            mir=mir,
            action=MIRWorkflowAction.ActionType.REJECTED,
            from_user=request.user,
            to_user=back_user,
            previous_status=prev_status,
            new_status=mir.status,
            comment=request.data.get("comment", ""),
        )

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- DIGITAL SIGNATURES -----------------

    @action(detail=True, methods=["post"])
    def sign_store(self, request, pk=None):
        mir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response(
                {"detail": "signature file is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        mir.store_team_name = name
        mir.store_team_sign = sig_file

        if sign_date:
            try:
                mir.store_team_sign_date = timezone.datetime.fromisoformat(sign_date)
            except Exception:
                mir.store_team_sign_date = timezone.now()
        else:
            mir.store_team_sign_date = timezone.now()

        mir.save()
        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def sign_qc(self, request, pk=None):
        mir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response(
                {"detail": "signature file is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        mir.qc_team_name = name
        mir.qc_team_sign = sig_file

        if sign_date:
            try:
                mir.qc_team_sign_date = timezone.datetime.fromisoformat(sign_date)
            except Exception:
                mir.qc_team_sign_date = timezone.now()
        else:
            mir.qc_team_sign_date = timezone.now()

        mir.save()
        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def sign_project_incharge(self, request, pk=None):
        mir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response(
                {"detail": "signature file is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        mir.project_incharge_name = name
        mir.project_incharge_sign = sig_file

        if sign_date:
            try:
                mir.project_incharge_sign_date = timezone.datetime.fromisoformat(sign_date)
            except Exception:
                mir.project_incharge_sign_date = timezone.now()
        else:
            mir.project_incharge_sign_date = timezone.now()

        mir.save()
        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- MATERIAL IMAGES -----------------

    @action(detail=True, methods=["post"], url_path="material-images")
    def material_images(self, request, pk=None):
        mir = self.get_object()

        files = request.FILES.getlist("images")
        if not files:
            return Response(
                {"detail": "At least one image file (images) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        caption = (request.data.get("caption") or "").strip()
        objs = []
        for f in files:
            obj = MIRMaterialImage.objects.create(
                mir=mir,
                image=f,
                caption=caption,
            )
            objs.append(obj)

        serializer = MIRMaterialImageSerializer(objs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    # ----------------- ATTACHMENTS -----------------

    @action(detail=True, methods=["post"], url_path="attachments")
    def attachments(self, request, pk=None):
        mir = self.get_object()

        files = request.FILES.getlist("files")
        if not files:
            return Response(
                {"detail": "At least one file (files) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        base_name = (request.data.get("name") or "").strip()
        base_desc = (request.data.get("description") or "").strip()

        objs = []
        for f in files:
            obj = MIRAttachment.objects.create(
                mir=mir,
                file=f,
                name=base_name or getattr(f, "name", "") or "",
                description=base_desc,
            )
            objs.append(obj)

        serializer = MIRAttachmentSerializer(objs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    # ----------------- EXPORT PDF -----------------

    @action(detail=True, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request, pk=None):
        # ✅ reload with prefetch to avoid stale/partial related data
        mir = (
            MaterialInspectionRequest.objects
            .select_related("created_by", "current_assignee")
            .prefetch_related("actions", "material_images", "attachments")
            .get(pk=pk)
        )

        raw = request.query_params.get("include_attachments", "1")
        include_attachments = str(raw).strip().lower() not in ("0", "false", "no", "off")

        pdf_bytes = build_mir_pdf(mir, request=request, include_attachments=include_attachments)

        filename = f"MIR-{mir.mir_number or mir.id}.pdf"
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'

        # ✅ debug headers (very helpful to confirm attachments exist)
        resp["X-MIR-Export-From"] = "user_service"
        resp["X-MIR-Attachments-Count"] = str(mir.attachments.count())
        resp["X-MIR-MaterialImages-Count"] = str(mir.material_images.count())

        resp["Access-Control-Expose-Headers"] = (
            "Content-Disposition,"
            "X-MIR-Export-From,"
            "X-MIR-Attachments-Count,"
            "X-MIR-MaterialImages-Count"
        )
        return resp

    # ----------------- LOGO UPLOAD -----------------

    @action(detail=True, methods=["post"], url_path="logo")
    def upload_logo(self, request, pk=None):
        mir = self.get_object()

        logo_file = request.FILES.get("logo")
        if not logo_file:
            return Response(
                {"detail": "logo file is required (field name: 'logo')."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MIRLogoSerializer(
            mir,
            data={"logo": logo_file},
            partial=True,
            context={"request": request},
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MIRWorkflowActionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    - GET /mir-actions/?mir_id=123
    """

    queryset = (
        MIRWorkflowAction.objects.all()
        .select_related("from_user", "to_user", "mir")
    )
    serializer_class = MIRWorkflowActionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        mir_id = self.request.query_params.get("mir_id")
        if mir_id:
            qs = qs.filter(mir_id=mir_id)
        return qs.order_by("-created_at")
