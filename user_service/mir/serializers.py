# mir/serializers.py

from rest_framework import serializers
from django.contrib.auth import get_user_model

from .models import (
    MaterialInspectionRequest,
    MIRWorkflowAction,
    MIRMaterialImage,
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


class MIRMaterialImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = MIRMaterialImage
        fields = ["id", "image", "caption", "created_at"]


class MIRAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = MIRAttachment
        fields = ["id", "file", "name", "description", "created_at"]


class MIRLogoSerializer(serializers.ModelSerializer):
    """Separate serializer for logo-only update."""
    class Meta:
        model = MaterialInspectionRequest
        fields = ["id", "logo"]

"""

class MaterialInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    actions = MIRWorkflowActionSerializer(many=True, read_only=True)
    material_images = MIRMaterialImageSerializer(many=True, read_only=True)
    attachments = MIRAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = MaterialInspectionRequest
        fields = [
            # core ids & timestamps
            "id",
            "project_id",
            "created_at",
            "updated_at",

            # header / top fields
            "mir_number",
            "date",
            "location",
            "logo",

            # 🔹 NEW: editable PDF headings
            "ims_title",      # INTEGRATED MANAGEMENT SYSTEM
            "report_title",   # MATERIAL INSPECTION REPORT
            "company_name",   # ARKADE DEVELOPERS LTD

            # source + ownership
            "source_type",
            "created_by",
            "created_by_name",
            "current_assignee",
            "current_assignee_name",
            "status",

            # material details
            "manufacturer_name",
            "certificate_no",
            "certificate_date",
            "material_id",
            "material_name",
            "material_specification",
            "material_description",
            "material_unique_id",

            # supplier QC + inspection
            "supplier_qc_report_no",
            "supplier_qc_report_date",
            "details_of_inspection",

            # qty + results
            "total_qty",
            "accepted_qty",
            "rejected_qty",
            "rejection_reason",
            "visual_test_result",
            "criteria_test_result",

            # extra JSON
            "extra_data",

            # signatures
            "store_team_name",
            "store_team_sign",
            "store_team_sign_date",
            "qc_team_name",
            "qc_team_sign",
            "qc_team_sign_date",
            "project_incharge_name",
            "project_incharge_sign",
            "project_incharge_sign_date",

            # nested / related
            "material_images",
            "attachments",
            "actions",
        ]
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
        MIR create:
        - created_by = current user
        - status     = DRAFT (default)
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user

        validated_data.setdefault(
            "status",
            MaterialInspectionRequest.Status.DRAFT,
        )
        return super().create(validated_data)


"""


class MaterialInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    actions = MIRWorkflowActionSerializer(many=True, read_only=True)
    material_images = MIRMaterialImageSerializer(many=True, read_only=True)
    attachments = MIRAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = MaterialInspectionRequest
        fields = [
            # core ids & timestamps
            "id",
            "project_id",
            "created_at",
            "updated_at",

            # header / top fields
            "mir_number",
            "date",
            "location",
            "logo",

            # editable PDF headings
            "ims_title",      # INTEGRATED MANAGEMENT SYSTEM
            "report_title",   # MATERIAL INSPECTION REPORT
            "company_name",   # ARKADE DEVELOPERS LTD

            # source + ownership
            "source_type",
            "created_by",
            "created_by_name",
            "current_assignee",
            "current_assignee_name",
            "status",

            # material details
            "manufacturer_name",
            "certificate_no",
            "certificate_date",
            "material_id",
            "material_name",
            "material_specification",
            "material_description",
            "material_unique_id",

            # supplier QC + inspection (general text)
            "supplier_qc_report_no",
            "supplier_qc_report_date",
            "details_of_inspection",

            # qty + results
            "total_qty",
            "min_qty",
            "max_qty",
            "accepted_qty",
            "rejected_qty",
            "rejection_reason",
            "visual_test_result",
            "criteria_test_result",

            # limits & doc refs (Supplier TC vs Actual Inspection)
            "stc_min_limit",
            "stc_max_limit",
            "stc_doc_reference",
            "inspection_min_limit",
            "inspection_max_limit",
            "inspection_actual_value",
            "inspection_doc_reference",
            "stc_parameter_name",
            # extra JSON
            "extra_data",

            # signatures
            "store_team_name",
            "store_team_sign",
            "store_team_sign_date",
            "qc_team_name",
            "qc_team_sign",
            "qc_team_sign_date",
            "project_incharge_name",
            "project_incharge_sign",
            "project_incharge_sign_date",
            "process_compatibility_test",
            "other_required_tests",

            # nested / related
            "material_images",
            "attachments",
            "actions",
        ]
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
        - status     = DRAFT (default)
        """
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user

        validated_data.setdefault(
            "status",
            MaterialInspectionRequest.Status.DRAFT,
        )
        return super().create(validated_data)


