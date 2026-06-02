"""
DRF viewsets for the dynamic Permit To Work (PTW) API.

Business rules live in permit_services; serializers in permit_serializers.
"""

from django.db.models import Prefetch
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.decorators import action

from . import permit_services
from .permit_models import (
    PermitSignature,
    PermitStageAssignment,
    PermitStatus,
    PermitToWork,
    PermitWorkflowLog,
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFormTemplate,
    PTWFormTemplateField,
    PTWFormTemplateFlow,
)

from .permit_serializers import (
    PTWApprovalFlowSerializer,
    PTWChecklistTemplateSerializer,
    PTWChecklistTemplateWriteSerializer,
    PTWFormTemplateDetailSerializer,
    PTWFormTemplateListSerializer,
    PermitCreateSerializer,
    PermitDetailSerializer,
    PermitDraftUpdateSerializer,
    PermitListSerializer,
    PermitWorkflowLogSerializer,
)


class PTWChecklistTemplateViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    queryset = PTWChecklistTemplate.objects.filter(is_active=True).order_by("name")

    def get_serializer_class(self):
        if self.action in ("create", "partial_update", "update"):
            return PTWChecklistTemplateWriteSerializer
        return PTWChecklistTemplateSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    "questions",
                    queryset=PTWChecklistQuestion.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            )
        )

    def perform_destroy(self, instance):
        instance.delete()


class PTWFormTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = PTWFormTemplate.objects.filter(is_active=True).order_by(
        "code", "-version"
    )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return PTWFormTemplateDetailSerializer
        return PTWFormTemplateListSerializer

    def get_queryset(self):
        flow_links = Prefetch(
            "flow_links",
            queryset=PTWFormTemplateFlow.objects.select_related(
                "approval_flow"
            ).prefetch_related(
                Prefetch(
                    "approval_flow__stages",
                    queryset=PTWApprovalFlowStage.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            ),
        )
        qs = (
            super()
            .get_queryset()
            .select_related("checklist_template", "report_template")
            .prefetch_related(flow_links)
        )
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                Prefetch(
                    "fields",
                    queryset=PTWFormTemplateField.objects.select_related(
                        "field_definition"
                    )
                    .filter(field_definition__is_active=True)
                    .order_by("sort_order", "id"),
                ),
                Prefetch(
                    "checklist_template__questions",
                    queryset=PTWChecklistQuestion.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                ),
            )
        code = self.request.query_params.get("code")
        if code:
            qs = qs.filter(code=code)
        return qs


class PTWApprovalFlowViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = PTWApprovalFlowSerializer
    queryset = PTWApprovalFlow.objects.filter(is_active=True)

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    "stages",
                    queryset=PTWApprovalFlowStage.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            )
        )


class PermitViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return PermitCreateSerializer
        if self.action == "partial_update":
            return PermitDraftUpdateSerializer
        if self.action == "retrieve":
            return PermitDetailSerializer
        return PermitListSerializer

    def get_queryset(self):
        qs = (
            PermitToWork.objects.select_related(
                "template",
                "selected_flow",
                "current_stage_config",
            )
            .prefetch_related(
                Prefetch(
                    "stage_assignments",
                    queryset=PermitStageAssignment.objects.select_related("flow_stage"),
                ),
                Prefetch(
                    "workflow_logs",
                    queryset=PermitWorkflowLog.objects.order_by("id"),
                ),
            )
            .order_by("-created_at")
        )

        if self.action == "workflow_logs":
            qs = qs.prefetch_related(
                Prefetch(
                    "workflow_logs",
                    queryset=PermitWorkflowLog.objects.order_by("id"),
                )
            )
        elif self.action in (
            "retrieve",
            "partial_update",
            "submit",
            "workflow_action",
        ):
            qs = qs.prefetch_related(
                Prefetch(
                    "stage_assignments",
                    queryset=PermitStageAssignment.objects.select_related("flow_stage"),
                ),
                Prefetch(
                    "signatures",
                    queryset=PermitSignature.objects.select_related("flow_stage"),
                ),
                Prefetch(
                    "workflow_logs",
                    queryset=PermitWorkflowLog.objects.order_by("id"),
                ),
            )

        p = self.request.query_params
        tid = p.get("template_id") or p.get("template")
        if tid:
            qs = qs.filter(template_id=tid)
        fid = p.get("selected_flow_id") or p.get("selected_flow")
        if fid:
            qs = qs.filter(selected_flow_id=fid)
        st = p.get("current_status")
        if st:
            qs = qs.filter(current_status=st)
        stage = p.get("current_stage")
        if stage:
            qs = qs.filter(current_stage=stage)
        pid = p.get("project_id")
        if pid is not None and pid != "":
            qs = qs.filter(project_id=pid)
        oid = p.get("organization_id")
        if oid is not None and oid != "":
            qs = qs.filter(organization_id=oid)
        cid = p.get("created_by_id")
        if cid is not None and cid != "":
            qs = qs.filter(created_by_id=cid)

        assigned_to_me = p.get("assigned_to_me")
        if assigned_to_me in ("1", "true", "True", "yes"):
            qs = qs.filter(
                stage_assignments__assigned_user_id=getattr(
                    self.request.user, "id", None
                ),
                stage_assignments__is_current=True,
            ).distinct()

        created_by_me = p.get("created_by_me")
        if created_by_me in ("1", "true", "True", "yes"):
            qs = qs.filter(created_by_id=getattr(self.request.user, "id", None))

        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        submit_now = bool(serializer.validated_data.get("submit_now", False))
        permit = serializer.save()

        if submit_now:
            permit = permit_services.submit_permit(
                permit=permit,
                user_id=getattr(request.user, "id", None),
            )

        permit.refresh_from_db()

        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data,
            status=201,
        )

    def partial_update(self, request, *args, **kwargs):
        permit = self.get_object()
        if permit.current_status not in (PermitStatus.DRAFT, PermitStatus.REJECTED):
            raise PermissionDenied("Only draft/rejected permits can be updated.")

        if permit.created_by_id and int(permit.created_by_id) != int(request.user.id):
            raise PermissionDenied("Only permit creator can update this permit.")

        serializer = self.get_serializer(
            permit,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        permit = serializer.save()
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        permit = self.get_object()
        permit = permit_services.submit_permit(
            permit=permit,
            user_id=getattr(request.user, "id", None),
        )
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="action")
    def workflow_action(self, request, pk=None):
        permit = self.get_object()
        action_name = (request.data.get("action") or "").lower()
        remarks = request.data.get("remarks") or ""
        permit = permit_services.act_on_permit(
            permit=permit,
            action=action_name,
            remarks=remarks,
            next_assignee=request.data.get("next_assignee") or None,
            # question_reviews=request.data.get("question_reviews") or [],
            user_id=getattr(request.user, "id", None),
        )
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["get"], url_path="workflow-logs")
    def workflow_logs(self, request, pk=None):
        permit = self.get_object()
        logs = permit.workflow_logs.all().order_by("id")
        return Response(PermitWorkflowLogSerializer(logs, many=True).data)
