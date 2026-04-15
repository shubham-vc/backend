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

)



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


class FormResponseSerializer(serializers.ModelSerializer):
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
            "status",
            "answers",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "submitted_by", "created_at", "updated_at"]

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data.setdefault("submitted_by", request.user)
        return super().create(validated_data)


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











class FormPackItemSerializer(serializers.ModelSerializer):
    template_detail = FormTemplateSerializer(
        source="template", read_only=True
    )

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



