from rest_framework import serializers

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


# ---------- Small helper for user details (no dependency on User model shape) ----------


class UserMiniSerializer(serializers.Serializer):
    """
    Lightweight user representation:
    { id, name, email }
    'name' ko full_name / name / username se pick karega jo available hoga.
    """

    id = serializers.IntegerField()
    name = serializers.CharField()
    email = serializers.EmailField(allow_null=True, required=False)

    def to_representation(self, instance):
        return {
            "id": instance.id,
            "name": getattr(instance, "full_name", None)
            or getattr(instance, "name", None)
            or getattr(instance, "username", ""),
            "email": getattr(instance, "email", None),
        }


# ---------- Template / Version ----------


class FormTemplateLiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormTemplate
        fields = ["id", "name", "code", "description"]


class FormTemplateVersionSerializer(serializers.ModelSerializer):
    template_detail = FormTemplateLiteSerializer(source="template", read_only=True)

    class Meta:
        model = FormTemplateVersion
        fields = [
            "id",
            "template",
            "template_detail",
            "version",
            "schema",
            "title",
            "is_published",
            "is_default_for_new_responses",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["id", "version", "created_by", "created_at"]


class FormTemplateSerializer(serializers.ModelSerializer):
    versions = FormTemplateVersionSerializer(many=True, read_only=True)

    class Meta:
        model = FormTemplate
        fields = [
            "id",
            "name",
            "code",
            "description",
            "is_active",
            "owner_org_id",
            "current_version",
            "created_by",
            "created_at",
            "updated_at",
            "versions",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


# ---------- Packs ----------


class FormPackItemSerializer(serializers.ModelSerializer):
    template_detail = FormTemplateSerializer(source="template", read_only=True)

    class Meta:
        model = FormPackItem
        fields = [
            "id",
            "pack",
            "template",
            "template_detail",
            "usage_type",
            "visible_to_roles",
            "is_required",
            "sort_order",
        ]
        read_only_fields = ["id"]


class FormPackSerializer(serializers.ModelSerializer):
    items = FormPackItemSerializer(many=True, read_only=True)

    class Meta:
        model = FormPack
        fields = [
            "id",
            "name",
            "code",
            "description",
            "owner_org_id",
            "client_id",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
            "items",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


# ---------- Assignment ----------


class FormAssignmentSerializer(serializers.ModelSerializer):
    template_version_detail = FormTemplateVersionSerializer(
        source="template_version", read_only=True
    )

    class Meta:
        model = FormAssignment
        fields = [
            "id",
            "template_version",
            "template_version_detail",
            "source_pack",
            "client_id",
            "project_id",
            "usage_type",
            "visible_to_roles",
            "is_required",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


# ---------- Workflow (steps + history) ----------


class FormWorkflowStepSerializer(serializers.ModelSerializer):
    user_detail = UserMiniSerializer(source="user", read_only=True)

    class Meta:
        model = FormWorkflowStep
        fields = [
            "id",
            "response",
            "order",
            "user",
            "user_detail",
            "is_completed",
            "completed_at",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class FormWorkflowActionSerializer(serializers.ModelSerializer):
    from_user_detail = UserMiniSerializer(source="from_user", read_only=True)
    to_user_detail = UserMiniSerializer(source="to_user", read_only=True)

    class Meta:
        model = FormWorkflowAction
        fields = [
            "id",
            "response",
            "from_user",
            "from_user_detail",
            "to_user",
            "to_user_detail",
            "action",
            "decision",
            "remark",
            "signature_url",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


# ---------- Response (main form instance) ----------


class FormResponseSerializer(serializers.ModelSerializer):
    current_owner_detail = UserMiniSerializer(source="current_owner", read_only=True)
    participants_detail = UserMiniSerializer(
        source="participants", many=True, read_only=True
    )

    workflow_steps = FormWorkflowStepSerializer(many=True, read_only=True)
    workflow_actions = FormWorkflowActionSerializer(many=True, read_only=True)

    class Meta:
        model = FormResponse
        fields = [
            "id",
            "template_version",
            "assignment",
            "client_id",
            "project_id",
            "related_object_type",
            "related_object_id",
            "submitted_by",
            # workflow fields
            "current_owner",
            "current_owner_detail",
            "flow_mode",
            "participants",
            "participants_detail",
            # business status + answers
            "status",
            "answers",
            # history / planned steps
            "workflow_steps",
            "workflow_actions",
            # timestamps
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "submitted_by",
            "created_at",
            "updated_at",
            "current_owner",
            "participants",
            "current_owner_detail",
            "participants_detail",
            "workflow_steps",
            "workflow_actions",
        ]

    def create(self, validated_data):
        """
        Naya response create:
        - submitted_by = request.user (agar login hai)
        - current_owner = same user (start me jiske paas form hai)
        """
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data.setdefault("submitted_by", request.user)
            validated_data.setdefault("current_owner", request.user)
        return super().create(validated_data)


# ---------- Field library ----------


class FieldDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = FieldDefinition
        fields = [
            "id",
            "key",
            "label",
            "field_type",
            "config",
            "source",
            "client_id",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["id", "created_by", "created_at"]


# ---------- Assets (logos etc.) ----------


class FormAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormAsset
        fields = [
            "id",
            "asset_type",
            "owner_org_id",
            "client_id",
            "project_id",
            "label",
            "file",
            "is_default_org_logo",
            "is_default_client_logo",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]
