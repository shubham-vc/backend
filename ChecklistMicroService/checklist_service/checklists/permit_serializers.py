from rest_framework import serializers

from . import permit_services
from .permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFieldDefinition,
    PTWFormTemplate,
    PTWFormTemplateField,
    PTWFormTemplateFlow,
    PermitSignature,
    PermitToWork,
    PermitWorkflowLog,
    PermitStageAssignment,
)


from django.db import transaction



class PTWFieldDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PTWFieldDefinition
        fields = (
            "id",
            "key",
            "label",
            "field_type",
            "required_default",
            "default_value",
            "validation_rules",
            "help_text",
            "is_active",
            "created_at",
            "updated_at",
        )


class PTWChecklistQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PTWChecklistQuestion
        fields = (
            "id",
            "key",
            "question",
            "options",
            "photo_required",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        )


class PTWChecklistQuestionWriteSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)

    class Meta:
        model = PTWChecklistQuestion
        fields = (
            "id",
            "key",
            "question",
            "options",
            "photo_required",
            "sort_order",
            "is_active",
        )


class PTWChecklistTemplateWriteSerializer(serializers.ModelSerializer):
    questions = PTWChecklistQuestionWriteSerializer(many=True, required=False)

    class Meta:
        model = PTWChecklistTemplate
        fields = (
            "id",
            "name",
            "description",
            "is_active",
            "questions",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_questions(self, questions):
        active_questions = [q for q in questions if q.get("is_active", True)]

        keys = [q.get("key") for q in active_questions if q.get("key")]
        sort_orders = [
            q.get("sort_order")
            for q in active_questions
            if q.get("sort_order") is not None
        ]

        if len(keys) != len(set(keys)):
            raise serializers.ValidationError(
                "Duplicate question key found in checklist questions."
            )

        if len(sort_orders) != len(set(sort_orders)):
            raise serializers.ValidationError(
                "Duplicate sort_order found in checklist questions."
            )

        return questions

    @transaction.atomic
    def create(self, validated_data):
        questions_data = validated_data.pop("questions", [])

        template = PTWChecklistTemplate.objects.create(**validated_data)

        for question_data in questions_data:
            question_data.pop("id", None)
            PTWChecklistQuestion.objects.create(
                template=template,
                **question_data,
            )

        return template

    @transaction.atomic
    def update(self, instance, validated_data):
        questions_data = validated_data.pop("questions", None)

        instance.name = validated_data.get("name", instance.name)
        instance.description = validated_data.get("description", instance.description)
        instance.is_active = validated_data.get("is_active", instance.is_active)
        instance.save()

        if questions_data is not None:
            for question_data in questions_data:
                question_id = question_data.pop("id", None)

                if question_id:
                    question = instance.questions.get(id=question_id)

                    for attr, value in question_data.items():
                        setattr(question, attr, value)

                    question.save()
                else:
                    PTWChecklistQuestion.objects.create(
                        template=instance,
                        **question_data,
                    )

        return instance


class PTWChecklistTemplateSerializer(serializers.ModelSerializer):
    questions = serializers.SerializerMethodField()

    class Meta:
        model = PTWChecklistTemplate
        fields = (
            "id",
            "name",
            "description",
            "is_active",
            "questions",
            "created_at",
            "updated_at",
        )

    def get_questions(self, obj):
        qs = obj.questions.filter(is_active=True).order_by("sort_order", "id")
        return PTWChecklistQuestionSerializer(qs, many=True).data


class PTWApprovalFlowStageSerializer(serializers.ModelSerializer):
    class Meta:
        model = PTWApprovalFlowStage
        fields = (
            "id",
            "stage_key",
            "stage_label",
            "role_name",
            "sort_order",
            "requires_signature",
            "is_final_stage",
            "is_active",
            "created_at",
            "updated_at",
        )


class PermitStageAssignmentSerializer(serializers.ModelSerializer):
    flow_stage = PTWApprovalFlowStageSerializer(read_only=True)
    flow_stage_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = PermitStageAssignment
        fields = (
            "id",
            "flow_stage",
            "flow_stage_id",
            "assigned_user_id",
            "assigned_user_name",
            "assigned_role_name",
            "is_current",
            "acted_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class PTWApprovalFlowSerializer(serializers.ModelSerializer):
    stages = PTWApprovalFlowStageSerializer(many=True, read_only=True)

    class Meta:
        model = PTWApprovalFlow
        fields = (
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "stages",
            "created_at",
            "updated_at",
        )


class PTWFormTemplateFieldSerializer(serializers.ModelSerializer):
    field_definition = PTWFieldDefinitionSerializer(read_only=True)

    class Meta:
        model = PTWFormTemplateField
        fields = (
            "id",
            "field_definition",
            "required_override",
            "sort_order",
            "visibility_rules",
            "created_at",
            "updated_at",
        )


class PTWFormTemplateFlowSerializer(serializers.ModelSerializer):
    approval_flow = PTWApprovalFlowSerializer(read_only=True)

    class Meta:
        model = PTWFormTemplateFlow
        fields = (
            "id",
            "approval_flow",
            "is_default",
            "created_at",
            "updated_at",
        )


class PTWFormTemplateListSerializer(serializers.ModelSerializer):
    flow_options = serializers.SerializerMethodField()

    class Meta:
        model = PTWFormTemplate
        fields = (
            "id",
            "code",
            "name",
            "version",
            "description",
            "is_active",
            "checklist_template",
            "report_template",
            "flow_options",
            "created_at",
            "updated_at",
        )

    def get_flow_options(self, obj):
        qs = (
            obj.flow_links.select_related("approval_flow")
            .filter(approval_flow__is_active=True)
            .order_by("-is_default", "id")
        )
        return PTWFormTemplateFlowSerializer(qs, many=True).data


class PTWFormTemplateDetailSerializer(serializers.ModelSerializer):
    fields_config = serializers.SerializerMethodField()
    flow_options = serializers.SerializerMethodField()
    checklist_template = PTWChecklistTemplateSerializer(read_only=True)

    class Meta:
        model = PTWFormTemplate
        fields = (
            "id",
            "code",
            "name",
            "version",
            "description",
            "is_active",
            "checklist_template",
            "report_template",
            "flow_options",
            "fields_config",
            "created_at",
            "updated_at",
        )

    def get_flow_options(self, obj):
        qs = (
            obj.flow_links.select_related("approval_flow")
            .filter(approval_flow__is_active=True)
            .order_by("-is_default", "id")
        )
        return PTWFormTemplateFlowSerializer(qs, many=True).data

    def get_fields_config(self, obj):
        qs = (
            obj.fields.select_related("field_definition")
            .filter(field_definition__is_active=True)
            .order_by("sort_order", "id")
        )
        return PTWFormTemplateFieldSerializer(qs, many=True).data


class PermitSignatureReadSerializer(serializers.ModelSerializer):
    flow_stage = PTWApprovalFlowStageSerializer(read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PermitSignature
        fields = (
            "id",
            "flow_stage",
            "image",
            "image_url",
            "signed_date",
            "signed_by_id",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_image_url(self, obj):
        if not obj.image:
            return None
        request = self.context.get("request")
        if request is not None:
            return request.build_absolute_uri(obj.image.url)
        return obj.image.url


class PermitWorkflowLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = PermitWorkflowLog
        fields = (
            "id",
            "from_stage",
            "to_stage",
            "action",
            "remarks",
            "performed_by_id",
            "performed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class PermitCreateSerializer(serializers.ModelSerializer):
    template_id = serializers.IntegerField(write_only=True)
    selected_flow_id = serializers.IntegerField(write_only=True)
    submit_now = serializers.BooleanField(
        write_only=True,
        required=False,
        default=False,
    )
    form_data = serializers.JSONField()
    checklist_response = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        allow_empty=True,
    )
    stage_assignments = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
    )

    class Meta:
        model = PermitToWork
        fields = (
            "template_id",
            "selected_flow_id",
            "submit_now",
            "form_data",
            "checklist_response",
            "stage_assignments",
            "project_id",
            "organization_id",
        )

    def validate(self, attrs):
        if not isinstance(attrs.get("form_data"), dict):
            raise serializers.ValidationError(
                {"form_data": "form_data must be a JSON object."}
            )
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        user_id = getattr(getattr(request, "user", None), "id", None)

        validated_data.pop("submit_now", None)

        payload = permit_services.PermitCreatePayload(
            template_id=validated_data["template_id"],
            selected_flow_id=validated_data["selected_flow_id"],
            form_data=validated_data.get("form_data") or {},
            checklist_response=validated_data.get("checklist_response") or [],
            stage_assignments=validated_data.get("stage_assignments") or [],
            project_id=validated_data.get("project_id"),
            organization_id=validated_data.get("organization_id"),
        )
        return permit_services.create_permit(payload=payload, user_id=user_id)


class PermitDraftUpdateSerializer(serializers.ModelSerializer):
    template_id = serializers.IntegerField(write_only=True, required=False)
    selected_flow_id = serializers.IntegerField(write_only=True, required=False)
    form_data = serializers.JSONField(required=False)
    checklist_response = serializers.ListField(
        child=serializers.DictField(),
        required=False,
    )
    stage_assignments = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = PermitToWork
        fields = (
            "template_id",
            "selected_flow_id",
            "form_data",
            "checklist_response",
            "stage_assignments",
            "project_id",
            "organization_id",
        )

    def validate(self, attrs):
        if "form_data" in attrs and not isinstance(attrs.get("form_data"), dict):
            raise serializers.ValidationError(
                {"form_data": "form_data must be a JSON object."}
            )
        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")
        user_id = getattr(getattr(request, "user", None), "id", None)
        payload = permit_services.PermitDraftUpdatePayload(
            template_id=validated_data.get("template_id"),
            selected_flow_id=validated_data.get("selected_flow_id"),
            form_data=validated_data.get("form_data"),
            checklist_response=validated_data.get("checklist_response"),
            stage_assignments=validated_data.get("stage_assignments"),
            project_id=validated_data.get("project_id"),
            organization_id=validated_data.get("organization_id"),
        )
        return permit_services.update_permit_draft(
            permit=instance,
            payload=payload,
            user_id=user_id,
        )


class PermitComputedFieldsMixin(serializers.Serializer):
    current_assignee_id = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    current_assignee_role = serializers.SerializerMethodField()
    next_stage_config = serializers.SerializerMethodField()
    last_rejection_remarks = serializers.SerializerMethodField()
    last_rejected_by_id = serializers.SerializerMethodField()
    last_rejected_at = serializers.SerializerMethodField()

    def _current_assignment(self, obj):
        assignments = list(obj.stage_assignments.all())
        return next((a for a in assignments if a.is_current), None)

    def _last_reject_log(self, obj):
        logs = list(obj.workflow_logs.all())
        reject_logs = [log for log in logs if str(log.action).lower() == "reject"]
        return reject_logs[-1] if reject_logs else None

    def get_current_assignee_id(self, obj):
        assignment = self._current_assignment(obj)
        return assignment.assigned_user_id if assignment else None

    def get_current_assignee_name(self, obj):
        assignment = self._current_assignment(obj)
        return assignment.assigned_user_name if assignment else ""

    def get_current_assignee_role(self, obj):
        assignment = self._current_assignment(obj)
        return assignment.assigned_role_name if assignment else ""

    def get_next_stage_config(self, obj):
        if not obj.current_stage_config_id:
            return None

        next_stage = (
            PTWApprovalFlowStage.objects.filter(
                flow_id=obj.selected_flow_id,
                is_active=True,
                sort_order__gt=obj.current_stage_config.sort_order,
            )
            .order_by("sort_order", "id")
            .first()
        )

        if not next_stage:
            return None

        return PTWApprovalFlowStageSerializer(next_stage).data

    def get_last_rejection_remarks(self, obj):
        log = self._last_reject_log(obj)
        return log.remarks if log else ""

    def get_last_rejected_by_id(self, obj):
        log = self._last_reject_log(obj)
        return log.performed_by_id if log else None

    def get_last_rejected_at(self, obj):
        log = self._last_reject_log(obj)
        return log.performed_at if log else None


class PermitListSerializer(PermitComputedFieldsMixin, serializers.ModelSerializer):
    """Compact row for collection endpoints (no nested snapshot or logs)."""
    template = PTWFormTemplateListSerializer(read_only=True)

    class Meta:
        model = PermitToWork
        fields = (
            "id",
            "template_id",
            "template",
            "selected_flow_id",
            "template_version",
            "form_data",
            "current_status",
            "current_stage",
            "current_stage_config_id",
            "current_assignee_id",
            "current_assignee_name",
            "current_assignee_role",
            "next_stage_config",
            "last_rejection_remarks",
            "last_rejected_by_id",
            "last_rejected_at",
            "project_id",
            "organization_id",
            "created_by_id",
            "submitted_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class PermitDetailSerializer(PermitComputedFieldsMixin, serializers.ModelSerializer):
    template = PTWFormTemplateListSerializer(read_only=True)
    selected_flow = PTWApprovalFlowSerializer(read_only=True)
    current_stage_config = PTWApprovalFlowStageSerializer(read_only=True)
    signatures = PermitSignatureReadSerializer(many=True, read_only=True)
    workflow_logs = PermitWorkflowLogSerializer(many=True, read_only=True)
    stage_assignments = PermitStageAssignmentSerializer(many=True, read_only=True)

    class Meta:
        model = PermitToWork
        fields = (
            "id",
            "template",
            "selected_flow",
            "template_version",
            "template_snapshot",
            "form_data",
            "checklist_response",
            "current_status",
            "current_stage",
            "current_stage_config",
            "current_assignee_id",
            "current_assignee_name",
            "current_assignee_role",
            "next_stage_config",
            "last_rejection_remarks",
            "last_rejected_by_id",
            "last_rejected_at",
            "submitted_at",
            "stage_assignments",
            "project_id",
            "organization_id",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
            "signatures",
            "workflow_logs",
        )
        read_only_fields = fields
