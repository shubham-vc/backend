from django.shortcuts import render

# Create your views here.
# mir/views.py

from django.contrib.auth import get_user_model
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import MaterialInspectionRequest, MIRWorkflowAction
from .serializers import (
    MaterialInspectionRequestSerializer,
    MIRWorkflowActionSerializer,
)

User = get_user_model()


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
    """

    queryset = (
        MaterialInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions")
    )
    serializer_class = MaterialInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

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
        - status -> APPROVED (ya CLOSED baad me decide kar sakte ho)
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
        back_user = last_forward.from_user if last_forward and last_forward.from_user else mir.created_by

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
        back_user = last_forward.from_user if last_forward and last_forward.from_user else mir.created_by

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

        # agar frontend date nahi bheje to auto now
        from django.utils import timezone

        if sign_date:
            # simple parse, ya custom parse later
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
