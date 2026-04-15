from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    WorkInspectionRequest,
    WIRWorkflowAction,
    WIRAttachment,
    WIRDecision,
)

User = get_user_model()


class WIRWorkflowActionSerializer(serializers.ModelSerializer):
    from_user_name = serializers.SerializerMethodField()
    to_user_name = serializers.SerializerMethodField()


    previous_decision_label = serializers.SerializerMethodField(read_only=True)
    new_decision_label = serializers.SerializerMethodField(read_only=True)


    previous_decision_display = serializers.SerializerMethodField(read_only=True)
    new_decision_display = serializers.SerializerMethodField(read_only=True)



    class Meta:
        model = WIRWorkflowAction
        fields = [
            "id",
            "action",
            "from_user",
            "from_user_name",
            "to_user",
            "to_user_name",
            "previous_status",
            "new_status",
            "previous_decision",
            "new_decision",




            "previous_decision_label",
            "new_decision_label",
            "previous_decision_display",
            "new_decision_display",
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


    def get_previous_decision_label(self, obj):
        code = (obj.previous_decision or "").strip().upper()
        return dict(WIRDecision.choices).get(code, "")


    def get_new_decision_label(self, obj):
        code = (obj.new_decision or "").strip().upper()
        return dict(WIRDecision.choices).get(code, "")



    def get_previous_decision_display(self, obj):
        code = (obj.previous_decision or "").strip().upper()
        label = dict(WIRDecision.choices).get(code, "")
        return f"{code} - {label}" if label else code



    def get_new_decision_display(self, obj):
        code = (obj.new_decision or "").strip().upper()
        label = dict(WIRDecision.choices).get(code, "")
        return f"{code} - {label}" if label else code








class WIRAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = WIRAttachment
        fields = ["id", "category", "file", "name", "description", "created_at"]


class WIRContractorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "contractor_rep_name", "contractor_rep_sign", "contractor_rep_sign_date"]


class WIRInspectorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "inspector_name", "inspector_sign", "inspector_sign_date"]


class WorkInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()

    decision_label = serializers.SerializerMethodField(read_only=True)
    decision_display = serializers.SerializerMethodField(read_only=True)

    actions = WIRWorkflowActionSerializer(many=True, read_only=True)
    attachments = WIRAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = WorkInspectionRequest
        fields = [
            "id",
            "project_id",
            "client_id",
            "created_at",
            "updated_at",

            "date_of_submission",
            "inspection_request_no",
            "date_of_inspection",
            "time_of_inspection",

            "description_of_work",
            "work_types",

            "location_gridlines",
            "zone_area",
            "approved_wms_ref_no",
            "element",

            "att_key_plan",
            "att_checklist",
            "att_clearance",
            "att_drawing",
            "att_other",
            "att_other_text",

            "created_by",
            "created_by_name",
            "current_assignee",
            "current_assignee_name",

            "status",
            "decision",

            "decision_label",
            "decision_display",

            "consultant_comments",

            "contractor_rep_name",
            "contractor_rep_sign",
            "contractor_rep_sign_date",

            "inspector_name",
            "inspector_sign",
            "inspector_sign_date",


            "project_display_name",
            "wir_title",

            "client_logo",
            "pmc_logo",
            "contractor_logo",

            "client_name",
            "client_subtitle",





            "extra_data",

            "attachments",
            "actions",
        ]
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
            "created_by",
        )

    def get_created_by_name(self, obj):
        if obj.created_by:
            return getattr(obj.created_by, "full_name", None) or obj.created_by.get_username()
        return None

    def get_current_assignee_name(self, obj):
        if obj.current_assignee:
            return getattr(obj.current_assignee, "full_name", None) or obj.current_assignee.get_username()
        return None


    def get_decision_label(self, obj):
        code = (obj.decision or "").strip().upper()
        return dict(WIRDecision.choices).get(code, "")



    def get_decision_display(self, obj):
        code = (obj.decision or "").strip().upper()
        label = dict(WIRDecision.choices).get(code, "")
        return f"{code} - {label}" if label else code




    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)


"""

1~from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    WorkInspectionRequest,
    WIRWorkflowAction,
    WIRAttachment,
)

User = get_user_model()


class WIRWorkflowActionSerializer(serializers.ModelSerializer):
    from_user_name = serializers.SerializerMethodField()
    to_user_name = serializers.SerializerMethodField()

    class Meta:
        model = WIRWorkflowAction
        fields = [
            "id",
            "action",
            "from_user",
            "from_user_name",
            "to_user",
            "to_user_name",
            "previous_status",
            "new_status",
            "previous_decision",
            "new_decision",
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


class WIRAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = WIRAttachment
        fields = ["id", "category", "file", "name", "description", "created_at"]


class WIRContractorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "contractor_rep_name", "contractor_rep_sign", "contractor_rep_sign_date"]


class WIRInspectorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "inspector_name", "inspector_sign", "inspector_sign_date"]


class WorkInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()

    actions = WIRWorkflowActionSerializer(many=True, read_only=True)
    attachments = WIRAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = WorkInspectionRequest
        fields = [
            "id",
            "project_id",
            "client_id",
            "created_at",
            "updated_at",

            "date_of_submission",
            "inspection_request_no",
            "date_of_inspection",
            "time_of_inspection",

            "description_of_work",
            "work_types",

            "location_gridlines",
            "zone_area",
            "approved_wms_ref_no",
            "element",

            "att_key_plan",
            "att_checklist",
            "att_clearance",
            "att_drawing",
            "att_other",
            "att_other_text",

            "created_by",
            "created_by_name",
            "current_assignee",
            "current_assignee_name",

            "status",
            "decision",
            "consultant_comments",

            "contractor_rep_name",
            "contractor_rep_sign",
            "contractor_rep_sign_date",

            "inspector_name",
            "inspector_sign",
            "inspector_sign_date",

            "extra_data",

            "attachments",
            "actions",
        ]
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
            "created_by",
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
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)
1~from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    WorkInspectionRequest,
    WIRWorkflowAction,
    WIRAttachment,
)

User = get_user_model()


class WIRWorkflowActionSerializer(serializers.ModelSerializer):
    from_user_name = serializers.SerializerMethodField()
    to_user_name = serializers.SerializerMethodField()

    class Meta:
        model = WIRWorkflowAction
        fields = [
            "id",
            "action",
            "from_user",
            "from_user_name",
            "to_user",
            "to_user_name",
            "previous_status",
            "new_status",
            "previous_decision",
            "new_decision",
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


class WIRAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = WIRAttachment
        fields = ["id", "category", "file", "name", "description", "created_at"]


class WIRContractorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "contractor_rep_name", "contractor_rep_sign", "contractor_rep_sign_date"]


class WIRInspectorSignSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkInspectionRequest
        fields = ["id", "inspector_name", "inspector_sign", "inspector_sign_date"]


class WorkInspectionRequestSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()

    actions = WIRWorkflowActionSerializer(many=True, read_only=True)
    attachments = WIRAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = WorkInspectionRequest
        fields = [
            "id",
            "project_id",
            "client_id",
            "created_at",
            "updated_at",

            "date_of_submission",
            "inspection_request_no",
            "date_of_inspection",
            "time_of_inspection",

            "description_of_work",
            "work_types",

            "location_gridlines",
            "zone_area",
            "approved_wms_ref_no",
            "element",

            "att_key_plan",
            "att_checklist",
            "att_clearance",
            "att_drawing",
            "att_other",
            "att_other_text",

            "created_by",
            "created_by_name",
            "current_assignee",
            "current_assignee_name",

            "status",
            "decision",
            "consultant_comments",

            "contractor_rep_name",
            "contractor_rep_sign",
            "contractor_rep_sign_date",

            "inspector_name",
            "inspector_sign",
            "inspector_sign_date",

            "extra_data",

            "attachments",
            "actions",
        ]
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
            "created_by",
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
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)


"""
