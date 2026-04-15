# mir/serializers.py

from rest_framework import serializers
from django.contrib.auth import get_user_model

from .models import (
    MaterialInspectionRequest,
    MIRWorkflowAction,
    MIRMaterialImage,   # 👈 NEW
      MIRAttachment,
)

User = get_user_model()


class MIRWorkflowActionSerializer(serializers.ModelSerializer):
    from_user_name = serializers.SerializerMethodField()
    to_user_name = serializers.SerializerMethodField()

    class Meta:
        model = MIRWorkflowAction
        fields = [
            "id",
            "action",
            "from_user",
            "from_user_name",
            "to_user",
            "to_user_name",
            "previous_status",
            "new_status",
            "comment",
            "created_at",
        ]

    def get_from_user_name(self, obj):
        if obj.from_user:
            return getattr(obj.from_user, "full_name", None) or obj.from_user.get_username()
        return None

    def get_to_user_name(self, obj):
        if obj.to_user:
            return getattr(obj.to_user, "full_name", None) or obj.to_user.get_username()
        return None


# 👇 NEW: material images ke liye serializer
class MIRMaterialImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = MIRMaterialImage
        fields = ["id", "image", "caption", "created_at"]





class MIRAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = MIRAttachment
        fields = ["id", "file", "name", "description", "created_at"]





class MIRLogoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaterialInspectionRequest
        fields = ["id", "logo"]




class MaterialInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    actions = MIRWorkflowActionSerializer(many=True, read_only=True)

    # 👇 NEW: nested material images (read-only list)
    material_images = MIRMaterialImageSerializer(many=True, read_only=True)
    attachments = MIRAttachmentSerializer(many=True, read_only=True)
    class Meta:
        model = MaterialInspectionRequest
        # "__all__" + explicitly declared fields (created_by_name, current_assignee_name, actions, material_images)
        fields = "__all__"
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
            "created_by",
            "status",
            "current_assignee",
            "store_team_sign",
            "store_team_sign_date",
            "qc_team_sign",
            "qc_team_sign_date",
            "project_incharge_sign",
            "project_incharge_sign_date",
        )

    def get_created_by_name(self, obj):
        if obj.created_by:
            return getattr(obj.created_by, "full_name", None) or obj.created_by.get_username()
        return None

    def get_current_assignee_name(self, obj):
        if obj.current_assignee:
            return getattr(obj.current_assignee, "full_name", None) or obj.current_assignee.get_username()
        return None

    def create(self, validated_data):
        """
        MIR create:
        - created_by = current user
        - status      = DRAFT (default)
        """
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        # status already default model pe DRAFT hai, but just in case:
        validated_data.setdefault("status", MaterialInspectionRequest.Status.DRAFT)
        return super().create(validated_data)




