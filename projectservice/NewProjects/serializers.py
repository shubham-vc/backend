from rest_framework import serializers

from .models import Project


class ProjectSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "organization_id",
            "company_id",
            "entity_id",
            "project_category",
            "image",
            "image_url",
            "description",
            "skip_supervisory",
            "checklist_repository",
            "maker_to_checker",
            "status",
            "is_active",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
            "image_url",
        ]

    def get_image_url(self, obj):
        request = self.context.get("request")
        if not obj.image:
            return None
        try:
            url = obj.image.url
        except ValueError:
            return None
        return request.build_absolute_uri(url) if request else url

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        organization_id = attrs.get(
            "organization_id",
            getattr(instance, "organization_id", None),
        )
        company_id = attrs.get(
            "company_id",
            getattr(instance, "company_id", None),
        )
        entity_id = attrs.get(
            "entity_id",
            getattr(instance, "entity_id", None),
        )

        if not any([organization_id, company_id, entity_id]):
            raise serializers.ValidationError(
                "At least one of organization_id, company_id, or entity_id must be set."
            )

        return attrs


class ProjectListSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "organization_id",
            "company_id",
            "entity_id",
            "project_category",
            "status",
            "is_active",
            "image_url",
            "created_at",
        ]

    def get_image_url(self, obj):
        request = self.context.get("request")
        if not obj.image:
            return None
        try:
            url = obj.image.url
        except ValueError:
            return None
        return request.build_absolute_uri(url) if request else url