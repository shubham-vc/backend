# wir/views.py

import json

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.contrib.auth import get_user_model

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response

from .models import (
    WorkInspectionRequest,
    WIRWorkflowAction,
    WIRAttachment,
    WIRStatus,
    WIRDecision,
    WIRAttachmentCategory,
)
from .serializers import (
    WorkInspectionRequestSerializer,
    WIRWorkflowActionSerializer,
    WIRAttachmentSerializer,
    WIRContractorSignSerializer,
    WIRInspectorSignSerializer,
)

User = get_user_model()


class WorkInspectionRequestViewSet(viewsets.ModelViewSet):
    queryset = (
        WorkInspectionRequest.objects.all()
        .select_related("created_by", "current_assignee")
        .prefetch_related("actions", "attachments")
    )
    serializer_class = WorkInspectionRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        only_assigned = self.request.query_params.get("only_assigned")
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

    def _create_action(
        self,
        wir,
        action,
        from_user,
        to_user=None,
        previous_status="",
        new_status="",
        previous_decision="",
        new_decision="",
        comment="",
    ):
        return WIRWorkflowAction.objects.create(
            wir=wir,
            action=action,
            from_user=from_user,
            to_user=to_user,
            previous_status=previous_status or "",
            new_status=new_status or "",
            previous_decision=previous_decision or "",
            new_decision=new_decision or "",
            comment=comment or "",
        )

    def _get_last_forward_from(self, wir, current_user):
        return (
            wir.actions.filter(
                action=WIRWorkflowAction.ActionType.FORWARDED,
                to_user=current_user,
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def _parse_dt(value):
        """
        Accepts 'YYYY-MM-DD' or ISO datetime.
        """
        if not value:
            return None
        try:
            dt = timezone.datetime.fromisoformat(str(value))
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            return dt
        except Exception:
            # fallback: if it was date-only
            try:
                d = timezone.datetime.strptime(str(value), "%Y-%m-%d")
                d = timezone.make_aware(d, timezone.get_current_timezone())
                return d
            except Exception:
                return None

    # ✅ NEW: upload/update header logos (works with your WIRDetailPage uploadWIRLogos)
    @action(detail=True, methods=["post"], url_path="logos")
    def upload_logos(self, request, pk=None):
        """
        POST /wir/{id}/logos/
        multipart/form-data:
          - client_logo (optional)
          - pmc_logo (optional)
          - contractor_logo (optional)
        """
        wir = self.get_object()

        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        if not any([client_logo, pmc_logo, contractor_logo]):
            return Response(
                {"detail": "Send at least one of: client_logo, pmc_logo, contractor_logo"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if client_logo:
            wir.client_logo = client_logo
        if pmc_logo:
            wir.pmc_logo = pmc_logo
        if contractor_logo:
            wir.contractor_logo = contractor_logo

        wir.save()
        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def forward(self, request, pk=None):
        """
        Body:
        {
          "to_user_id": 123,
          "comment": "please inspect"
        }
        """
        wir = self.get_object()
        to_user_id = request.data.get("to_user_id")
        if not to_user_id:
            return Response({"detail": "to_user_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            to_user = User.objects.get(id=to_user_id)
        except User.DoesNotExist:
            return Response({"detail": "Target user not found"}, status=status.HTTP_404_NOT_FOUND)

        prev_status = wir.status
        prev_decision = wir.decision

        if wir.status in [WIRStatus.DRAFT, WIRStatus.COMPLETED, WIRStatus.CLOSED]:
            wir.status = WIRStatus.PENDING
        else:
            wir.status = WIRStatus.UNDER_REVIEW

        wir.current_assignee = to_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.FORWARDED,
            from_user=request.user,
            to_user=to_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", ""),
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        """
        Inspector/assignee submits decision + comments.
        Body:
        {
          "decision": "A|B|C|D",
          "consultant_comments": "....",
          "comment": "workflow note (optional)"
        }
        """
        wir = self.get_object()

        if wir.current_assignee != request.user:
            return Response(
                {"detail": "You are not the current assignee of this WIR."},
                status=status.HTTP_403_FORBIDDEN,
            )

        decision = (request.data.get("decision") or "").strip().upper()
        if decision not in dict(WIRDecision.choices):
            return Response(
                {"detail": "decision must be one of: A, B, C, D"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prev_status = wir.status
        prev_decision = wir.decision

        wir.decision = decision
        wir.consultant_comments = request.data.get("consultant_comments", "") or wir.consultant_comments
        wir.status = WIRStatus.COMPLETED

        last_forward = self._get_last_forward_from(wir, request.user)
        back_user = last_forward.from_user if last_forward and last_forward.from_user else wir.created_by
        wir.current_assignee = back_user
        wir.save()

        self._create_action(
            wir=wir,
            action=WIRWorkflowAction.ActionType.DECIDED,
            from_user=request.user,
            to_user=back_user,
            previous_status=prev_status,
            new_status=wir.status,
            previous_decision=prev_decision,
            new_decision=wir.decision,
            comment=request.data.get("comment", "") or "",
        )

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-contractor")
    def sign_contractor(self, request, pk=None):
        """
        POST /wir/{id}/sign-contractor/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        """
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.contractor_rep_name = name
        wir.contractor_rep_sign = sig_file
        wir.contractor_rep_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="sign-inspector")
    def sign_inspector(self, request, pk=None):
        """
        POST /wir/{id}/sign-inspector/
        multipart/form-data:
          - signature: file (required)
          - name: str (optional)
          - sign_date: ISO datetime or YYYY-MM-DD (optional)
        """
        wir = self.get_object()

        sig_file = request.FILES.get("signature")
        if not sig_file:
            return Response({"detail": "signature file is required"}, status=status.HTTP_400_BAD_REQUEST)

        name = request.data.get("name") or request.user.get_username()
        sign_date = request.data.get("sign_date")

        wir.inspector_name = name
        wir.inspector_sign = sig_file
        wir.inspector_sign_date = self._parse_dt(sign_date) or timezone.now()
        wir.save()

        return Response(self.get_serializer(wir).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="attachments")
    def upload_attachments(self, request, pk=None):
        """
        POST /wir/{id}/attachments/
        multipart/form-data:
          - category: KEY_PLAN|CHECKLIST|CLEARANCE|DRAWING|OTHER
          - files: multiple files
          - name, description optional (applies to all)
        """
        wir = self.get_object()

        category = (request.data.get("category") or "").strip().upper()
        if category not in dict(WIRAttachmentCategory.choices):
            return Response(
                {"detail": "category must be one of KEY_PLAN, CHECKLIST, CLEARANCE, DRAWING, OTHER"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        files = request.FILES.getlist("files")
        if not files:
            return Response({"detail": "At least one file (files) is required."}, status=status.HTTP_400_BAD_REQUEST)

        base_name = (request.data.get("name") or "").strip()
        base_desc = (request.data.get("description") or "").strip()

        objs = []
        for f in files:
            objs.append(
                WIRAttachment.objects.create(
                    wir=wir,
                    category=category,
                    file=f,
                    name=base_name or getattr(f, "name", "") or "",
                    description=base_desc,
                )
            )

        return Response(
            WIRAttachmentSerializer(objs, many=True, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"], url_path="full-create")
    def full_create(self, request):
        """
        Single-shot create:
        multipart/form-data:
          - data: JSON string (all WIR fields + forward_to_user_id optional)

          - client_logo / pmc_logo / contractor_logo (optional)

          - contractor_signature (optional)
          - inspector_signature (optional)

          - key_plan_files / checklist_files / clearance_files / drawing_files / other_files (optional multi)
        """
        raw_data = request.data.get("data")
        if not raw_data:
            return Response({"detail": "`data` JSON is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(raw_data)
        except json.JSONDecodeError:
            return Response({"detail": "`data` must be valid JSON."}, status=status.HTTP_400_BAD_REQUEST)

        forward_to_user_id = payload.pop("forward_to_user_id", None)
        forward_comment = (payload.pop("forward_comment", "") or "").strip()

        contractor_sign_date_str = payload.pop("contractor_rep_sign_date", None)
        inspector_sign_date_str = payload.pop("inspector_sign_date", None)

        # ✅ new: logos
        client_logo = request.FILES.get("client_logo")
        pmc_logo = request.FILES.get("pmc_logo")
        contractor_logo = request.FILES.get("contractor_logo")

        # signatures
        contractor_signature = request.FILES.get("contractor_signature")
        inspector_signature = request.FILES.get("inspector_signature")

        # attachments
        key_plan_files = request.FILES.getlist("key_plan_files")
        checklist_files = request.FILES.getlist("checklist_files")
        clearance_files = request.FILES.getlist("clearance_files")
        drawing_files = request.FILES.getlist("drawing_files")
        other_files = request.FILES.getlist("other_files")

        with transaction.atomic():
            ser = self.get_serializer(data=payload)
            ser.is_valid(raise_exception=True)
            wir = ser.save(created_by=request.user)

            # ✅ logos (optional)
            if client_logo:
                wir.client_logo = client_logo
            if pmc_logo:
                wir.pmc_logo = pmc_logo
            if contractor_logo:
                wir.contractor_logo = contractor_logo

            # signatures (optional)
            if contractor_signature:
                wir.contractor_rep_sign = contractor_signature
                wir.contractor_rep_sign_date = self._parse_dt(contractor_sign_date_str) or timezone.now()
            if inspector_signature:
                wir.inspector_sign = inspector_signature
                wir.inspector_sign_date = self._parse_dt(inspector_sign_date_str) or timezone.now()

            wir.save()

            # attachments (optional, per category)
            def add_files(files, category):
                for f in files or []:
                    WIRAttachment.objects.create(
                        wir=wir,
                        category=category,
                        file=f,
                        name=getattr(f, "name", "") or "",
                    )

            add_files(key_plan_files, WIRAttachmentCategory.KEY_PLAN)
            add_files(checklist_files, WIRAttachmentCategory.CHECKLIST)
            add_files(clearance_files, WIRAttachmentCategory.CLEARANCE)
            add_files(drawing_files, WIRAttachmentCategory.DRAWING)
            add_files(other_files, WIRAttachmentCategory.OTHER)

            # optional forward
            if forward_to_user_id:
                try:
                    to_user = User.objects.get(id=forward_to_user_id)
                except User.DoesNotExist:
                    return Response({"detail": "forward_to_user_id not found."}, status=status.HTTP_400_BAD_REQUEST)

                prev_status = wir.status
                prev_decision = wir.decision

                wir.status = WIRStatus.PENDING if wir.status == WIRStatus.DRAFT else WIRStatus.UNDER_REVIEW
                wir.current_assignee = to_user
                wir.save()

                self._create_action(
                    wir=wir,
                    action=WIRWorkflowAction.ActionType.FORWARDED,
                    from_user=request.user,
                    to_user=to_user,
                    previous_status=prev_status,
                    new_status=wir.status,
                    previous_decision=prev_decision,
                    new_decision=wir.decision,
                    comment=forward_comment,
                )

            return Response(self.get_serializer(wir).data, status=status.HTTP_201_CREATED)


class WIRWorkflowActionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = WIRWorkflowAction.objects.all().select_related("from_user", "to_user", "wir")
    serializer_class = WIRWorkflowActionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        wir_id = self.request.query_params.get("wir_id")
        if wir_id:
            qs = qs.filter(wir_id=wir_id)
        return qs.order_by("-created_at")
