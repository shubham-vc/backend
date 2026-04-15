# mir/views.py

from django.contrib.auth import get_user_model
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser,JSONParser  # 👈 NEW
from django.db.models import Q
from .models import MaterialInspectionRequest, MIRWorkflowAction, MIRMaterialImage,MIRAttachment  # 👈 NEW
from .serializers import (
    MaterialInspectionRequestSerializer,
    MIRWorkflowActionSerializer,
    MIRMaterialImageSerializer,  # 👈 NEW
    MIRAttachmentSerializer,
)

User = get_user_model()

"""
class MaterialInspectionRequestViewSet(viewsets.ModelViewSet):
    MIR main ViewSet:
    - GET /mir/                -> list
    - POST /mir/               -> create
    - GET /mir/{id}/           -> detail
    - PATCH /mir/{id}/         -> update (some fields)
    - POST /mir/{id}/forward/  -> kisi user ko forward
    - POST /mir/{id}/accept/   -> accept + history
    - POST /mir/{id}/reject/   -> reject + history
    - POST /mir/{id}/sign_store/
    - POST /mir/{id}/sign_qc/
    - POST /mir/{id}/sign_project_incharge/
    - POST /mir/{id}/material-images/   -> material photos upload (multi)

    queryset = (
        MaterialInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "material_images")  # 👈 NEW prefetch
    )
    serializer_class = MaterialInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser,JSONParser]  # 👈 signatures + images ke liye

    def get_queryset(self):
        qs = super().get_queryset()
        # optional filter by project_id
        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)
        # optional filter: only my assigned
        only_assigned = self.request.query_params.get("only_assigned")
        if only_assigned == "1":
            qs = qs.filter(current_assignee=self.request.user)
        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        # created_by already serializer.create me set ho raha, but safe to set again
        serializer.save(created_by=self.request.user)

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
        Last FORWARDED action jaha to_user = current_user.
        isse pata chalega kisne bheja tha (from_user).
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
        Body:
        {
          "to_user_id": 123,
          "comment": "please verify"
        }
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

        # status change logic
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
        Current assignee MIR ko accept karega.
        Flow:
        - status -> APPROVED (ya CLOSED baad me decide kar sakte ho)
        - current_assignee -> jisne last baar forward kia tha (from_user)
          agar action na mile to creator ke paas wapas
        mir = self.get_object()

        if mir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this MIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        prev_status = mir.status

        # last forward action jisme to_user = current_user
        last_forward = self._get_last_forward_from(mir, request.user)

        # jisne bheja tha uske paas wapas bhejo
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
        Current assignee MIR ko reject karega.
        - status -> REJECTED
        - current_assignee -> jisne bheja tha (last FORWARDED.from_user)
                              ya creator, fallback.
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
    # NOTE:
    # - Content-Type: multipart/form-data
    # - Body me:
    #     name (optional override)
    #     sign_date (optional, ISO format string)
    #     signature (file: png/jpg)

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
        sign_date = request.data.get("sign_date")  # optional string

        mir.store_team_name = name
        mir.store_team_sign = sig_file

        from django.utils import timezone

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

        from django.utils import timezone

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

        from django.utils import timezone

        mir.project_incharge_name = name
        mir.project_incharge_sign = sig_file

        if sign_date:
            try:
                mir.project_incharge_sign_date = timezone.datetime.fromisoformat(
                    sign_date
                )
            except Exception:
                mir.project_incharge_sign_date = timezone.now()
        else:
            mir.project_incharge_sign_date = timezone.now()

        mir.save()

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- MATERIAL IMAGES (MULTI UPLOAD) -----------------
    @action(detail=True, methods=["post"], url_path="material-images")
    def material_images(self, request, pk=None):
        POST /mir/{id}/material-images/
        Content-Type: multipart/form-data
        Body:
          - images: multiple files (image/*)
          - caption: optional (same caption for all)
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

        serializer = MIRMaterialImageSerializer(
            objs, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

"""


"""


class MaterialInspectionRequestViewSet(viewsets.ModelViewSet):
    MIR main ViewSet:
    - GET /mir/                -> list
    - POST /mir/               -> create
    - GET /mir/{id}/           -> detail
    - PATCH /mir/{id}/         -> update (some fields)
    - POST /mir/{id}/forward/  -> kisi user ko forward
    - POST /mir/{id}/accept/   -> accept + history
    - POST /mir/{id}/reject/   -> reject + history
    - POST /mir/{id}/sign_store/
    - POST /mir/{id}/sign_qc/
    - POST /mir/{id}/sign_project_incharge/
    - POST /mir/{id}/material-images/   -> material photos upload (multi)

    queryset = (
        MaterialInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "material_images")  # 👈 history + photos
    )
    serializer_class = MaterialInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    # JSON -> normal create/update, multipart -> signatures + images
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        request = self.request
        user = request.user

        # 🔹 optional: project filter
        project_id = request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        # 🔹 optional: status filter (PENDING / APPROVED / REJECTED ...)
        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        # 🔹 optional: only_assigned=1 -> "jaha main kahin bhi involved hoon"
        # - created_by = main
        # - current_assignee = main
        # - actions.from_user = main
        # - actions.to_user = main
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
        # created_by already serializer.create me set ho raha, but safe to set again
        serializer.save(created_by=self.request.user)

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
        Last FORWARDED action jaha to_user = current_user.
        isse pata chalega kisne bheja tha (from_user).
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
        Body:
        {
          "to_user_id": 123,
          "comment": "please verify"
        }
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

        # status change logic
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
        Current assignee MIR ko accept karega.
        Flow:
        - status -> APPROVED
        - current_assignee -> jisne last baar forward kia tha (from_user)
          agar action na mile to creator ke paas wapas
        mir = self.get_object()

        if mir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this MIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        prev_status = mir.status

        # last forward action jisme to_user = current_user
        last_forward = self._get_last_forward_from(mir, request.user)

        # jisne bheja tha uske paas wapas bhejo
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
        Current assignee MIR ko reject karega.
        - status -> REJECTED
        - current_assignee -> jisne bheja tha (last FORWARDED.from_user)
                              ya creator, fallback.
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
    # - Content-Type: multipart/form-data
    # - Body:
    #     name (optional override)
    #     sign_date (optional, ISO string)
    #     signature (file: png/jpg)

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
        sign_date = request.data.get("sign_date")  # optional string

        mir.store_team_name = name
        mir.store_team_sign = sig_file

        from django.utils import timezone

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

        from django.utils import timezone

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

        from django.utils import timezone

        mir.project_incharge_name = name
        mir.project_incharge_sign = sig_file

        if sign_date:
            try:
                mir.project_incharge_sign_date = timezone.datetime.fromisoformat(
                    sign_date
                )
            except Exception:
                mir.project_incharge_sign_date = timezone.now()
        else:
            mir.project_incharge_sign_date = timezone.now()

        mir.save()

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- MATERIAL IMAGES (MULTI UPLOAD) -----------------
    @action(detail=True, methods=["post"], url_path="material-images")
    def material_images(self, request, pk=None):
        POST /mir/{id}/material-images/
        Content-Type: multipart/form-data
        Body:
          - images: multiple files (image/*)
          - caption: optional (same caption for all)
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

        serializer = MIRMaterialImageSerializer(
            objs, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

"""





class MaterialInspectionRequestViewSet(viewsets.ModelViewSet):
    """
    MIR main ViewSet:
    - GET /mir/                -> list
    - POST /mir/               -> create
    - GET /mir/{id}/           -> detail
    - PATCH /mir/{id}/         -> update (some fields)
    - POST /mir/{id}/forward/  -> kisi user ko forward
    - POST /mir/{id}/accept/   -> accept + history
    - POST /mir/{id}/reject/   -> reject + history
    - POST /mir/{id}/sign_store/
    - POST /mir/{id}/sign_qc/
    - POST /mir/{id}/sign_project_incharge/
    - POST /mir/{id}/material-images/   -> material photos upload (multi)
    - POST /mir/{id}/attachments/       -> docs/files upload (multi)
    """

    queryset = (
        MaterialInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "material_images", "attachments")  # 👈 history + photos + docs
    )
    serializer_class = MaterialInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    # JSON -> normal create/update, multipart -> signatures + images/docs
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        request = self.request
        user = request.user

        # 🔹 optional: project filter
        project_id = request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        # 🔹 optional: status filter (PENDING / APPROVED / REJECTED ...)
        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        # 🔹 optional: only_assigned=1 -> "jaha main kahin bhi involved hoon"
        # - created_by = main
        # - current_assignee = main
        # - actions.from_user = main
        # - actions.to_user = main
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
        # created_by already serializer.create me set ho raha, but safe to set again
        serializer.save(created_by=self.request.user)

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
        """
        Last FORWARDED action jaha to_user = current_user.
        isse pata chalega kisne bheja tha (from_user).
        """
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
        """
        Body:
        {
          "to_user_id": 123,
          "comment": "please verify"
        }
        """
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

        # status change logic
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
        """
        Current assignee MIR ko accept karega.
        Flow:
        - status -> APPROVED
        - current_assignee -> jisne last baar forward kia tha (from_user)
          agar action na mile to creator ke paas wapas
        """
        mir = self.get_object()

        if mir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this MIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        prev_status = mir.status

        # last forward action jisme to_user = current_user
        last_forward = self._get_last_forward_from(mir, request.user)

        # jisne bheja tha uske paas wapas bhejo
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
        """
        Current assignee MIR ko reject karega.
        - status -> REJECTED
        - current_assignee -> jisne bheja tha (last FORWARDED.from_user)
                              ya creator, fallback.
        """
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
    # - Content-Type: multipart/form-data
    # - Body:
    #     name (optional override)
    #     sign_date (optional, ISO string)
    #     signature (file: png/jpg)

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
        sign_date = request.data.get("sign_date")  # optional string

        mir.store_team_name = name
        mir.store_team_sign = sig_file

        from django.utils import timezone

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

        from django.utils import timezone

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

        from django.utils import timezone

        mir.project_incharge_name = name
        mir.project_incharge_sign = sig_file

        if sign_date:
            try:
                mir.project_incharge_sign_date = timezone.datetime.fromisoformat(
                    sign_date
                )
            except Exception:
                mir.project_incharge_sign_date = timezone.now()
        else:
            mir.project_incharge_sign_date = timezone.now()

        mir.save()

        serializer = self.get_serializer(mir)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # ----------------- MATERIAL IMAGES (MULTI UPLOAD) -----------------
    @action(detail=True, methods=["post"], url_path="material-images")
    def material_images(self, request, pk=None):
        """
        POST /mir/{id}/material-images/
        Content-Type: multipart/form-data
        Body:
          - images: multiple files (image/*)
          - caption: optional (same caption for all)
        """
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

        serializer = MIRMaterialImageSerializer(
            objs, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    # ----------------- ATTACHMENTS (DOCS / FILES) -----------------
    @action(detail=True, methods=["post"], url_path="attachments")
    def attachments(self, request, pk=None):
        """
        POST /mir/{id}/attachments/
        Content-Type: multipart/form-data
        Body:
          - files: multiple files (pdf/doc/xls/image/etc.)
          - name: optional (same display name for all)
          - description: optional (same note for all)
        """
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

        serializer = MIRAttachmentSerializer(
            objs, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)







class MIRWorkflowActionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Sirf history dekhne ke liye:
    - GET /mir-actions/?mir_id=123
    """

    queryset = MIRWorkflowAction.objects.all().select_related("from_user", "to_user", "mir")
    serializer_class = MIRWorkflowActionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        mir_id = self.request.query_params.get("mir_id")
        if mir_id:
            qs = qs.filter(mir_id=mir_id)
        return qs.order_by("-created_at")
