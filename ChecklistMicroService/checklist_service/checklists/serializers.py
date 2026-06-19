from rest_framework import serializers
from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemSubmission,
    ChecklistItemOption,
)
from django.db.models import Q
from django.db import models
from django.db import transaction

import json

from .models import StageHistory
from .models import StageHistory


from rest_framework import serializers
from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemSubmission,
    ChecklistItemOption,
)
from django.db.models import Q
from django.db import models
from rest_framework import serializers
from .models import (
    Checklist,
    ChecklistItem,
    ChecklistItemOption,
    ChecklistItemSubmission,
    ChecklistItemSubmissionImage,
    StageHistory,
    SafetyCategory,
    SafetyChecklistTemplate,
    SafetyTemplateQuestion,
    SafetyTemplateQuestionImage,
    SafetyTemplateHeaderField,
    SafetyWorkflowTemplate,
    SafetyWorkflowStep,
    SafetyChecklistWorkflowAssignment,
    SafetyChecklistCurrentAssignee,
    SafetyChecklistReportRow,
    SafetyChecklistResponseLog,
    SafetyChecklistRuntimeState,
)
from .services.user_service import user_is_safety_officer

from .services.safety_report_headers import SafetyReportHeaderService


class ChecklistItemSubmissionImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistItemSubmissionImage
        fields = ("id", "who_did", "image", "uploaded_by_id", "remarks", "captured_at")
        read_only_fields = ("id", "captured_at")


class ChecklistItemSubmissionSerializer(serializers.ModelSerializer):
    images = ChecklistItemSubmissionImageSerializer(
        source="extra_images", many=True, read_only=True
    )
    all_media = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItemSubmission
        fields = (
            "id",
            "attempts",
            "checklist_item",
            "status",
            "maker_id",
            "maker_remarks",
            "maker_media",
            "maker_at",
            "supervisor_id",
            "supervisor_remarks",
            "reviewer_photo",
            "supervised_at",
            "inspector_photo",
            "checker_id",
            "checked_at",
            "checker_remarks",
            "remarks",
            "created_at",
            "images",
            "all_media",
        )
        read_only_fields = ("created_at",)

    def get_all_media(self, obj):
        return obj.all_media()


class StageHistoryCRMUpdateSerializer(serializers.Serializer):
    stagehistory_id = serializers.IntegerField()  # REQUIRED
    crm_hoto = serializers.BooleanField(
        required=False, default=True
    )  # default TRUE if not sent
    crm_date = serializers.DateField(
        required=False, allow_null=True
    )  # optional; backend will default to today


class StageHistorySerializer(serializers.ModelSerializer):
    checklist = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = StageHistory
        fields = [
            "id",
            "project",
            "zone",
            "flat",
            "room",
            "checklist",
            "phase_id",
            "stage",
            "started_at",
            "completed_at",
            "completed_by",
            "is_current",
            "status",
        ]


class ChecklistItemOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistItemOption
        fields = "__all__"


class ChecklistItemSubmissionPendingSerializer(serializers.ModelSerializer):
    checklist_item_options = serializers.SerializerMethodField()
    maker_name = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItemSubmission
        fields = [
            "id",
            "status",
            "user",
            "accepted_at",
            "maker_photo",
            "check_photo",
            "check_remark",
            "checked_by_id",
            "checked_at",
            "selected_option",
            "checklist_item_options",
            "maker_name",
            "maker_id",
        ]

    def get_checklist_item_options(self, obj):
        options = obj.checklist_item.options.all()
        return ChecklistItemOptionSerializer(options, many=True).data

    def get_maker_name(self, obj):
        return f"User {obj.user}" if obj.user else "Unknown User"


class ChecklistItemWithPendingSubmissionsSerializer(serializers.ModelSerializer):
    submissions = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItem
        fields = [
            "id",
            "description",
            "status",
            "sequence",
            "photo_required",
            "is_done",
            "submissions",
        ]

    def get_submissions(self, obj):
        # Only submissions waiting for checker review
        subs = obj.submissions.filter(selected_option__isnull=True).order_by(
            "-accepted_at"
        )
        return ChecklistItemSubmissionPendingSerializer(subs, many=True).data


class ChecklistWithItemsAndPendingSubmissionsSerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()

    class Meta:
        model = Checklist
        fields = [
            "id",
            "name",
            "project_id",
            "building_id",
            "zone_id",
            "flat_id",
            "category",
            "status",
            "items",
        ]

    def get_items(self, obj):
        # Only items with status 'DONE' or 'IN_PROGRESS'
        items = obj.items.filter(status="DONE")
        return ChecklistItemWithPendingSubmissionsSerializer(items, many=True).data


class ChecklistItemSubmissionWithOptionsSerializer(serializers.ModelSerializer):
    checklist_item_options = serializers.SerializerMethodField()
    maker_name = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItemSubmission
        fields = [
            "id",
            "status",
            "user",
            "accepted_at",
            "maker_photo",
            "checked_by_id",
            "checked_at",
            "check_photo",
            "check_remark",
            "selected_option",
            "checklist_item_options",
            "maker_name",
        ]

    def get_checklist_item_options(self, obj):
        """Get all available options for this checklist item"""
        if obj.checklist_item and hasattr(obj.checklist_item, "options"):
            options = obj.checklist_item.options.all()
            return ChecklistItemOptionSerializer(options, many=True).data
        return []

    def get_maker_name(self, obj):
        """Get the name of the user who made this submission"""
        return f"User {obj.user}" if obj.user else "Unknown User"


class ChecklistItemWithSubmissionsSerializer(serializers.ModelSerializer):
    submissions = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItem
        fields = [
            "id",
            "description",
            "status",
            "sequence",
            "photo_required",
            "is_done",
            "submissions",
        ]

    def get_submissions(self, obj):
        """Get submissions that need verification by the current user"""
        request = self.context.get("request")
        user_id = request.user.id if request else None

        if not user_id:
            return []

        # Get submissions assigned to this checker that haven't been verified
        # yet
        subs = obj.submissions.filter(
            checked_by_id=user_id, selected_option__isnull=True
        ).order_by("-accepted_at")

        print(
            f"📝 Item {obj.id} has {subs.count()} pending submissions for checker {user_id}"
        )

        return ChecklistItemSubmissionWithOptionsSerializer(subs, many=True).data


class ChecklistWithNestedItemsSerializer(serializers.ModelSerializer):
    items = ChecklistItemWithSubmissionsSerializer(many=True, read_only=True)
    total_pending_verifications = serializers.SerializerMethodField()

    class Meta:
        model = Checklist
        fields = [
            "id",
            "name",
            "project_id",
            "building_id",
            "zone_id",
            "flat_id",
            "category",
            "status",
            "items",
            "total_pending_verifications",
        ]

    def get_total_pending_verifications(self, obj):
        """Count total pending verifications in this checklist"""
        request = self.context.get("request")
        user_id = request.user.id if request else None

        if not user_id:
            return 0

        count = ChecklistItemSubmission.objects.filter(
            checklist_item__checklist=obj,
            checked_by_id=user_id,
            selected_option__isnull=True,
        ).count()

        return count


class ChecklistItemSerializer(serializers.ModelSerializer):
    options = ChecklistItemOptionSerializer(many=True, read_only=True)
    room_id = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItem
        fields = "__all__"

    def get_room_id(self, obj):
        if obj.checklist:
            return obj.checklist.room_id
        return None

    def validate(self, data):
        """Validate required fields"""
        if not data.get("checklist"):
            raise serializers.ValidationError("Checklist is required")
        if not data.get("title"):
            raise serializers.ValidationError("Title is required")
        return data


class ChecklistSerializer(serializers.ModelSerializer):
    # 'items' comes from related_name on FK
    items = ChecklistItemSerializer(many=True, read_only=True)
    assigned_checker_id = serializers.IntegerField(required=False, allow_null=True)
    assigned_checker_name = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )

    class Meta:
        model = Checklist
        fields = "__all__"  # Includes 'items'

    def validate(self, data):
        """Validate required fields"""
        if not data.get("project_id"):
            raise serializers.ValidationError("project_id is required")
        if not data.get("purpose_id"):
            raise serializers.ValidationError("purpose_id is required")
        if not data.get("category"):
            raise serializers.ValidationError("category is required")
        if not data.get("name"):
            raise serializers.ValidationError("name is required")
        return data


class ChecklistItemSubmissionFilteredSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistItemSubmission
        fields = ["id", "user", "accepted_at", "maker_photo", "status"]


class ChecklistItemWithFilteredSubmissionsSerializer(serializers.ModelSerializer):
    submissions = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItem
        fields = ["id", "description", "status", "submissions"]

    def get_submissions(self, obj):
        subs = obj.submissions.filter(
            status="COMPLETED",
            selected_option__isnull=True,
            check_photo__isnull=True,
            checked_by_id__isnull=True,
            checked_at__isnull=True,
        ).filter(models.Q(check_remark__isnull=True) | models.Q(check_remark__exact=""))
        return ChecklistItemSubmissionFilteredSerializer(subs, many=True).data


class ChecklistItemSubmissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChecklistItemSubmission
        fields = "__all__"


class ChecklistItemWithSubmissionsSerializer(serializers.ModelSerializer):
    options = ChecklistItemOptionSerializer(many=True, read_only=True)
    submissions = ChecklistItemSubmissionSerializer(many=True, read_only=True)

    class Meta:
        model = ChecklistItem
        fields = [
            "id",
            "title",
            "description",
            "status",
            "ignore_now",
            "photo_required",
            "options",
            "submissions",
        ]


class ChecklistWithItemsAndSubmissionsSerializer(serializers.ModelSerializer):
    items = ChecklistItemWithSubmissionsSerializer(many=True, read_only=True)

    class Meta:
        model = Checklist
        fields = [
            "id",
            "name",
            "description",
            "status",
            "project_id",
            "items",
            "room_id",
        ]


class ChecklistWithItemsAndFilteredSubmissionsSerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()

    class Meta:
        model = Checklist
        fields = ["id", "name", "items"]

    def get_items(self, obj):
        # Only items that are 'DONE'
        items = obj.items.filter(status="DONE")
        return ChecklistItemWithFilteredSubmissionsSerializer(items, many=True).data

    class ChecklistItemSerializer(serializers.ModelSerializer):
        options = ChecklistItemOptionSerializer(many=True, read_only=True)

        class Meta:
            model = ChecklistItem
            fields = "__all__"

        def validate(self, data):
            """Validate required fields"""
            if not data.get("checklist"):
                raise serializers.ValidationError("checklist is required")
            if not data.get("title"):
                raise serializers.ValidationError("description is required")
            return data


class ChecklistItemSubmissionSerializer(serializers.ModelSerializer):
    checklist_item_description = serializers.CharField(
        source="checklist_item.description", read_only=True
    )
    photo_required = serializers.BooleanField(
        source="checklist_item.photo_required", read_only=True
    )

    class Meta:
        model = ChecklistItemSubmission
        fields = "__all__"

    def validate(self, data):
        """
        Enforce: If the parent ChecklistItem has photo_required==True,
        user MUST upload a photo to complete.
        """
        instance = self.instance  # Will be non-None for updates
        checklist_item = data.get("checklist_item") or (
            instance and instance.checklist_item
        )
        if checklist_item and checklist_item.photo_required:
            # "maker_photo" in request.FILES for new uploads, or keep old one if present
            maker_photo = data.get("maker_photo") or (instance and instance.maker_photo)
            # Only enforce if status is being set to COMPLETED or DONE or
            # IN_PROGRESS etc.
            new_status = data.get("status") or (instance and instance.status)
            if new_status in ("COMPLETED", "DONE", "IN_PROGRESS"):
                if not maker_photo:
                    raise serializers.ValidationError(
                        {
                            "maker_photo": "Photo is required for this item (ChecklistItem.photo_required = True)."
                        }
                    )
        return data


from django.conf import settings
from rest_framework import serializers
from .models import ChecklistItemSubmission
from .serializers import ChecklistItemSerializer


class ChecklistItemSubmissionSerializer(serializers.ModelSerializer):
    checklist_item = ChecklistItemSerializer(read_only=True)

    maker_media = serializers.SerializerMethodField()
    reviewer_photo = serializers.SerializerMethodField()
    inspector_photo = serializers.SerializerMethodField()

    class Meta:
        model = ChecklistItemSubmission
        fields = "__all__"

    def build_url(self, request, file_field):
        """
        Build a secure HTTPS URL with '/checklists' prefix.
        """
        if not file_field:
            return None

        if request:
            url = request.build_absolute_uri(f"/checklists{file_field.url}")
            # Force https (in case request is marked as http internally)
            return url.replace("http://", "https://")

        # Fallback if request is missing
        return f"https://{settings.ALLOWED_HOSTS[0]}/checklists{file_field}"

    def get_maker_media(self, obj):
        return self.build_url(self.context.get("request"), obj.maker_media)

    def get_reviewer_photo(self, obj):
        return self.build_url(self.context.get("request"), obj.reviewer_photo)

    def get_inspector_photo(self, obj):
        return self.build_url(self.context.get("request"), obj.inspector_photo)


# class ChecklistItemSubmissionSerializer(serializers.ModelSerializer):
#     checklist_item = ChecklistItemSerializer(read_only=True)

#     class Meta:
#         model = ChecklistItemSubmission
#         fields = '__all__'


# ///////////////////////////////////////// SAFETY SERIALIZERS ////////////////////////////////////////


class SafetyCategorySerializer(serializers.ModelSerializer):
    """
    Serializer for creating/listing safety categories (wizard step 1).
    """

    class Meta:
        model = SafetyCategory
        fields = [
            "id",
            "org_id",
            "project_id",
            "name",
            "description",
            "active",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        """
        Prevent duplicate category names within same org + project.
        """
        org_id = attrs.get("org_id")
        project_id = attrs.get("project_id")
        name = attrs.get("name")

        # On update, allow keeping same name
        qs = SafetyCategory.objects.filter(
            org_id=org_id,
            project_id=project_id,
            name__iexact=name,
        )
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                {"name": "Category with this name already exists for this project."}
            )

        return attrs


class SafetyTemplateQuestionImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyTemplateQuestionImage
        fields = ["id", "image", "created_at"]
        read_only_fields = ["id", "created_at"]


class SafetyTemplateQuestionSerializer(serializers.ModelSerializer):
    """
    Serializer for a single question in a safety checklist template.
    Used nested inside SafetyChecklistTemplateSerializer.
    """
    reference_images = SafetyTemplateQuestionImageSerializer(many=True, read_only=True)

    class Meta:
        model = SafetyTemplateQuestion
        fields = [
            "id",
            "order_index",
            "text",
            "description",
            "type",
            "options",
            "required",
            "photo_required",
            "reference_images",
        ]
        read_only_fields = ["id"]


class SafetyTemplateHeaderFieldSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyTemplateHeaderField
        fields = [
            "id",
            "key",
            "label",
            "order_index",
            "row_index",
            "column_index",
            "source",
            "input_type",
            "default_value",
            "system_key",
            "required",
            "editable_by_maker",
            "visible_in_report",
            "visible_in_preview",
            "validation_config",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        source = attrs.get("source")
        system_key = str(attrs.get("system_key") or "").strip()
        editable_by_maker = attrs.get("editable_by_maker", False)

        if source in ("SYSTEM_GENERATED", "PROJECT_CONTEXT") and not system_key:
            raise serializers.ValidationError(
                {
                    "system_key": (
                        "system_key is required for SYSTEM_GENERATED "
                        "and PROJECT_CONTEXT fields."
                    )
                }
            )

        if source != "MAKER_INPUT" and editable_by_maker:
            raise serializers.ValidationError(
                {
                    "editable_by_maker": (
                        "Only MAKER_INPUT fields may be editable by Maker."
                    )
                }
            )

        return attrs


class SafetyWorkflowStepConfigSerializer(serializers.Serializer):
    order_index = serializers.IntegerField(required=False)
    role = serializers.ChoiceField(
        choices=[
            ("INITIALIZER", "Initializer"),
            ("MAKER", "Maker"),
            ("CHECKER", "Checker"),
            ("SUPERVISOR", "Supervisor"),
        ]
    )


class SafetyChecklistTemplateSerializer(serializers.ModelSerializer):
    """
    Main serializer for SafetyChecklistTemplate used in the Safety Setup wizard.

    - Handles create with nested questions.
    - Automatically manages versioning and is_latest flag per (org, project, template_code).
    """

    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
    )
    questions = SafetyTemplateQuestionSerializer(many=True)
    header_fields = SafetyTemplateHeaderFieldSerializer(
        many=True,
        required=False,
    )
    workflow_config = serializers.SerializerMethodField(read_only=True)
    flow_config = SafetyWorkflowStepConfigSerializer(
        many=True,
        required=False,
        write_only=True,
    )
    report_logo = serializers.ImageField(required=False,allow_null=True,)
    report_logo_right = serializers.ImageField(required=False,allow_null=True)
    authorizer_signature = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = SafetyChecklistTemplate
        fields = [
            "id",
            "org_id",
            "project_id",
            "category",
            "category_name",
            "title",
            "template_code",
            "header_fields",
            "version",
            "is_latest",
            "status",
            "source_excel_key",
            "report_template_key",
            "report_template_type",
            "template_engine",
            "report_logo",
            "report_logo_right",
            "authorizer_signature",
            "report_header_meta",
            "report_number_config",
            "report_layout",
            "workflow_config",
            "flow_config",
            "created_by_id",
            "published_at",
            "created_at",
            "updated_at",
            "questions",
        ]
        read_only_fields = [
            "id",
            "version",
            "is_latest",
            "created_at",
            "updated_at",
            "published_at",
        ]

    def get_workflow_config(self, obj):
        """
        Return role-only workflow config saved against this template.
        Fallback to report_layout.workflow_config for older templates.
        """
        try:
            workflow = obj.workflow
            steps = workflow.steps.all().order_by("order_index", "id")
            if steps.exists():
                return [
                    {
                        "order_index": step.order_index,
                        "role": step.role,
                    }
                    for step in steps
                ]
        except SafetyWorkflowTemplate.DoesNotExist:
            pass

        layout = obj.report_layout or {}
        fallback = layout.get("workflow_config") or []
        cleaned = []

        for idx, step in enumerate(fallback):
            role = str(step.get("role") or "").upper().strip()
            if role:
                cleaned.append(
                    {
                        "order_index": int(step.get("order_index") or idx + 1),
                        "role": role,
                    }
                )

        return cleaned

    def _replace_template_workflow(self, template, flow_config):
        """
        Stores role-only setup flow in SafetyWorkflowTemplate/SafetyWorkflowStep.
        """
        if not flow_config:
            return

        workflow, _ = SafetyWorkflowTemplate.objects.get_or_create(
            template=template,
            defaults={
                "name": "Safety Flow",
            },
        )

        workflow.steps.all().delete()

        for idx, step in enumerate(flow_config):
            role = str(step.get("role") or "").upper().strip()
            if not role:
                continue

            SafetyWorkflowStep.objects.create(
                workflow=workflow,
                order_index=int(step.get("order_index") or idx + 1),
                role=role,
                assignment_rules={
                    "mode": "ROLE_BASED",
                },
            )

    def _replace_template_header_fields(self, template, header_fields_data):
        template.header_fields.all().delete()

        for index, field_data in enumerate(header_fields_data or []):
            field_data.setdefault("order_index", index + 1)

            SafetyTemplateHeaderField.objects.create(
                template=template,
                **field_data,
            )

    def to_representation(self, instance):
        data = super().to_representation(instance)

        data["report_logo"] = (
            instance.report_logo.url
            if instance.report_logo
            else None
        )

        data["report_logo_right"] = (
            instance.report_logo_right.url
            if instance.report_logo_right
            else None
        )

        data["authorizer_signature"] = (
            instance.authorizer_signature.url
            if instance.authorizer_signature
            else None
        )

        return data

    # OLD VALIDATION BOX
    # def validate(self, attrs):
    #     """
    #     Basic validation for required fields used by the wizard.
    #     """
    #     required = ["org_id", "project_id", "category", "title", "template_code"]
    #     missing = [f for f in required if not attrs.get(f)]
    #     if missing:
    #         raise serializers.ValidationError(
    #             {field: "This field is required." for field in missing}
    #         )
    #     return attrs

    def validate(self, attrs):
        required = ["org_id", "project_id", "category", "title", "template_code"]

        if not self.instance:
            missing = [field for field in required if not attrs.get(field)]

            if missing:
                raise serializers.ValidationError(
                    {field: "This field is required." for field in missing}
                )

        header_fields = attrs.get("header_fields")

        if header_fields is not None:
            keys = [
                str(field.get("key") or "").strip().lower() for field in header_fields
            ]

            duplicate_keys = {key for key in keys if key and keys.count(key) > 1}

            if duplicate_keys:
                raise serializers.ValidationError(
                    {
                        "header_fields": (
                            "Duplicate header field keys are not allowed: "
                            + ", ".join(sorted(duplicate_keys))
                        )
                    }
                )

        return attrs

    # def create(self, validated_data):
    #     from .models import SafetyChecklistTemplate, SafetyTemplateQuestion

    #     flow_config = validated_data.pop("flow_config", None)
    #     questions_data = validated_data.pop("questions", [])

    #     org_id = validated_data["org_id"]
    #     project_id = validated_data["project_id"]
    #     template_code = validated_data["template_code"]

    #     latest = (
    #         SafetyChecklistTemplate.objects.filter(
    #             org_id=org_id,
    #             project_id=project_id,
    #             template_code=template_code,
    #         )
    #         .order_by("-version")
    #         .first()
    #     )

    #     if latest:
    #         next_version = latest.version + 1
    #         validated_data["version"] = next_version

    #         SafetyChecklistTemplate.objects.filter(
    #             org_id=org_id,
    #             project_id=project_id,
    #             template_code=template_code,
    #             is_latest=True,
    #         ).update(is_latest=False)

    #         validated_data["is_latest"] = True
    #     else:
    #         validated_data.setdefault("version", 1)
    #         validated_data.setdefault("is_latest", True)

    #     template = SafetyChecklistTemplate.objects.create(**validated_data)

    #     for index, question_data in enumerate(questions_data):
    #         question_data.setdefault("order_index", index + 1)
    #         SafetyTemplateQuestion.objects.create(
    #             template=template,
    #             **question_data,
    #         )

    #     if flow_config is None:
    #         layout = validated_data.get("report_layout") or {}
    #         flow_config = layout.get("workflow_config") or []

    #     self._replace_template_workflow(template, flow_config)

    #     return template

    @transaction.atomic
    def create(self, validated_data):
        flow_config = validated_data.pop("flow_config", None)
        questions_data = validated_data.pop("questions", [])
        header_fields_data = validated_data.pop("header_fields", [])

        org_id = validated_data["org_id"]
        project_id = validated_data["project_id"]
        template_code = validated_data["template_code"]

        latest = (
            SafetyChecklistTemplate.objects.filter(
                org_id=org_id,
                project_id=project_id,
                template_code=template_code,
            )
            .order_by("-version")
            .first()
        )

        if latest:
            validated_data["version"] = latest.version + 1

            SafetyChecklistTemplate.objects.filter(
                org_id=org_id,
                project_id=project_id,
                template_code=template_code,
                is_latest=True,
            ).update(is_latest=False)

            validated_data["is_latest"] = True
        else:
            validated_data.setdefault("version", 1)
            validated_data.setdefault("is_latest", True)

        template = SafetyChecklistTemplate.objects.create(**validated_data)

        for index, question_data in enumerate(questions_data):
            question_data.setdefault("order_index", index + 1)

            SafetyTemplateQuestion.objects.create(
                template=template,
                **question_data,
            )

        if header_fields_data:
            self._replace_template_header_fields(
                template,
                header_fields_data,
            )

        if flow_config is None:
            layout = validated_data.get("report_layout") or {}
            flow_config = layout.get("workflow_config") or []

        self._replace_template_workflow(template, flow_config)

        return template

    # OLD UPDATE METHOD
    # def update(self, instance, validated_data):
    #     from .models import SafetyTemplateQuestion

    #     flow_config = validated_data.pop("flow_config", None)
    #     questions_data = validated_data.pop("questions", None)

    #     for attr, value in validated_data.items():
    #         setattr(instance, attr, value)
    #     instance.save()

    #     if questions_data is not None:
    #         instance.questions.all().delete()
    #         for index, question_data in enumerate(questions_data):
    #             question_data.setdefault("order_index", index + 1)
    #             SafetyTemplateQuestion.objects.create(
    #                 template=instance,
    #                 **question_data,
    #             )

    #     if flow_config is None:
    #         layout = validated_data.get("report_layout") or {}
    #         flow_config = layout.get("workflow_config")

    #     if flow_config is not None:
    #         self._replace_template_workflow(instance, flow_config)

    #     return instance


    @transaction.atomic
    def update(self, instance, validated_data):
        flow_config = validated_data.pop("flow_config", None)
        questions_data = validated_data.pop("questions", None)
        header_fields_data = validated_data.pop("header_fields", None)

        configuration_fields = {
            "report_header_meta",
            "report_number_config",
            "report_layout",
            "report_logo",
            "report_logo_right",
        }

        configuration_changed = (
            questions_data is not None
            or header_fields_data is not None
            or flow_config is not None
            or any(field in validated_data for field in configuration_fields)
        )

        already_used = Checklist.objects.filter(safety_template_id=instance.id).exists()

        if already_used and configuration_changed:
            raise serializers.ValidationError(
                {
                    "detail": (
                        "This template has already been used for checklist instances. "
                        "Do not modify its questions or report configuration. "
                        "Create a new template version instead."
                    )
                }
            )

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if questions_data is not None:
            instance.questions.all().delete()

            for index, question_data in enumerate(questions_data):
                question_data.setdefault("order_index", index + 1)

                SafetyTemplateQuestion.objects.create(
                    template=instance,
                    **question_data,
                )

        if header_fields_data is not None:
            self._replace_template_header_fields(
                instance,
                header_fields_data,
            )

        if flow_config is None:
            layout = validated_data.get("report_layout") or {}
            flow_config = layout.get("workflow_config")

        if flow_config is not None:
            self._replace_template_workflow(instance, flow_config)

        return instance


class SafetyChecklistTemplateListSerializer(serializers.ModelSerializer):
    """
    Lightweight serializer for listing templates:
    category, report_header_meta (format no), etc.
    """

    workflow_config = serializers.SerializerMethodField()
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = SafetyChecklistTemplate
        fields = [
            "id",
            "org_id",
            "project_id",
            "title",
            "template_code",
            "version",
            "is_latest",
            "status",
            "category",
            "category_name",
            "report_header_meta",
            "report_logo",
            "report_logo_right",
            "workflow_config",
        ]

    def get_workflow_config(self, obj):
        try:
            workflow = obj.workflow
            steps = workflow.steps.all().order_by("order_index", "id")
            if steps.exists():
                return [
                    {
                        "order_index": step.order_index,
                        "role": step.role,
                    }
                    for step in steps
                ]
        except SafetyWorkflowTemplate.DoesNotExist:
            pass

        layout = obj.report_layout or {}
        return layout.get("workflow_config") or []


# ---- Safety Checklist Instance (Manager creates from template) ----


class SafetyChecklistWorkflowAssignmentSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(required=False, allow_null=True)
    user_name = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = SafetyChecklistWorkflowAssignment
        fields = ["order_index", "role", "user_id", "user_name"]
        read_only_fields = []


class SafetyChecklistQuestionOverrideSerializer(serializers.Serializer):
    """Optional per-question overrides when creating a checklist from a template."""

    template_question_id = serializers.IntegerField()
    photo_required = serializers.BooleanField()


class SafetyChecklistCreateSerializer(serializers.Serializer):
    """
    Creates a safety checklist from template.

    New behavior:
    - Frontend does NOT send movement_assignments.
    - Template contains role-only flow config.
    - MAKER resolves to current logged-in user.
    - CHECKER resolves to safety officer pool.
    """

    template_id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    org_id = serializers.IntegerField()
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)

    # Legacy support only. New frontend should not send this.
    movement_assignments = SafetyChecklistWorkflowAssignmentSerializer(
        many=True,
        required=False,
    )

    question_overrides = SafetyChecklistQuestionOverrideSerializer(
        many=True,
        required=False,
    )

    def validate_template_id(self, value):
        if not SafetyChecklistTemplate.objects.filter(id=value).exists():
            raise serializers.ValidationError("Template not found.")
        return value

    def _current_user_display_name(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if not user:
            return ""

        full_name = ""
        try:
            full_name = user.get_full_name()
        except Exception:
            full_name = ""

        return (
            full_name
            or getattr(user, "first_name", "")
            or getattr(user, "username", "")
            or f"User {getattr(user, 'id', '')}"
        )

    def _get_template_flow_config(self, template):
        """
        Primary source: SafetyWorkflowTemplate/SafetyWorkflowStep.
        Fallback: template.report_layout.workflow_config.
        """
        steps = []

        try:
            workflow = template.workflow
            qs = workflow.steps.all().order_by("order_index", "id")
            if qs.exists():
                steps = [
                    {
                        "order_index": step.order_index,
                        "role": step.role,
                    }
                    for step in qs
                ]
        except SafetyWorkflowTemplate.DoesNotExist:
            steps = []

        if not steps:
            layout = template.report_layout or {}
            raw = layout.get("workflow_config") or []
            for idx, item in enumerate(raw):
                role = str(item.get("role") or "").upper().strip()
                if role:
                    steps.append(
                        {
                            "order_index": int(item.get("order_index") or idx + 1),
                            "role": role,
                        }
                    )

        return steps

    def _runtime_assignments_from_flow(self, flow_steps):
        """
        Convert role-only template flow into checklist runtime assignments.

        MAKER / INITIALIZER = current logged-in user
        CHECKER = safety officer pool, so user_id remains NULL
        """
        request = self.context.get("request")
        user_id = getattr(getattr(request, "user", None), "id", None)
        user_name = self._current_user_display_name()

        if not user_id:
            raise serializers.ValidationError(
                {"detail": "User not identified. Cannot create safety checklist."}
            )

        assignments = []

        for idx, step in enumerate(
            sorted(flow_steps, key=lambda x: x.get("order_index") or 999)
        ):
            role = str(step.get("role") or "").upper().strip()

            if not role:
                continue

            if role in ("MAKER", "INITIALIZER"):
                assignments.append(
                    {
                        "order_index": idx + 1,
                        "role": role,
                        "user_id": user_id,
                        "user_name": user_name,
                    }
                )

            elif role == "CHECKER":
                assignments.append(
                    {
                        "order_index": idx + 1,
                        "role": "CHECKER",
                        "user_id": None,
                        "user_name": "Safety Officer Pool",
                    }
                )

            elif role == "SUPERVISOR":
                # Keep role pool structure ready for later.
                # Actual supervisor pool permissions can be added later.
                assignments.append(
                    {
                        "order_index": idx + 1,
                        "role": "SUPERVISOR",
                        "user_id": None,
                        "user_name": "Supervisor Pool",
                    }
                )

        return assignments

    def validate(self, attrs):
        template = SafetyChecklistTemplate.objects.get(id=attrs["template_id"])

        if (
            template.org_id != attrs["org_id"]
            or template.project_id != attrs["project_id"]
        ):
            raise serializers.ValidationError(
                {"template_id": "Template org_id/project_id must match request."}
            )

        flow_steps = self._get_template_flow_config(template)

        # Backward compatibility for old frontend.
        legacy_assignments = attrs.get("movement_assignments") or []

        if not flow_steps and not legacy_assignments:
            raise serializers.ValidationError(
                {
                    "flow_config": (
                        "This safety template does not have Flow Config. "
                        "Please configure the flow in Safety Setup."
                    )
                }
            )

        attrs["_template"] = template
        attrs["_flow_steps"] = flow_steps

        return attrs

    def create(self, validated_data):
        template = validated_data["_template"]
        flow_steps = validated_data.get("_flow_steps") or []

        template_id = validated_data["template_id"]
        project_id = validated_data["project_id"]
        org_id = validated_data["org_id"]
        title = validated_data.get("title") or ""

        overrides_payload = validated_data.get("question_overrides") or []
        overrides_by_id = {
            o["template_question_id"]: o["photo_required"] for o in overrides_payload
        }

        # New flow: role-only config from template.
        if flow_steps:
            sorted_assignments = self._runtime_assignments_from_flow(flow_steps)
        else:
            # Legacy fallback.
            sorted_assignments = sorted(
                validated_data.get("movement_assignments") or [],
                key=lambda x: x["order_index"],
            )

        if not sorted_assignments:
            raise serializers.ValidationError(
                {"detail": "No workflow assignments could be resolved."}
            )

        first_role = (sorted_assignments[0].get("role") or "").strip().upper()

        if first_role in ("INITIALIZER", "INTIALIZER"):
            checklist_status = "not_started"
            item_status = "not_started"
            submission_status = "created"
        elif first_role == "MAKER":
            checklist_status = "in_progress"
            item_status = "not_started"
            submission_status = "Pending for Maker"
        elif first_role == "CHECKER":
            checklist_status = "in_progress"
            item_status = "not_started"
            submission_status = "pending_checker"
        else:
            checklist_status = "in_progress"
            item_status = "not_started"
            submission_status = "Pending for Maker"

        request = self.context.get("request")
        created_by_id = getattr(getattr(request, "user", None), "id", None)

        # OLD CODE
        # checklist = Checklist.objects.create(
        #     name=title or template.title,
        #     project_id=project_id,
        #     purpose_id=0,
        #     category=template.category_id,
        #     phase_id=None,
        #     stage_id=None,
        #     status=checklist_status,
        #     remarks="",
        #     safety_template_id=template_id,
        #     created_by_id=created_by_id,
        # )

        header_schema_snapshot = SafetyReportHeaderService.snapshot_template_schema(
            template
        )

        checklist = Checklist.objects.create(
            name=title or template.title,
            project_id=project_id,
            purpose_id=0,
            category=template.category_id,
            phase_id=None,
            stage_id=None,
            status=checklist_status,
            remarks="",
            safety_template_id=template_id,
            safety_report_schema_snapshot=header_schema_snapshot,
            created_by_id=created_by_id,
        )

        SafetyReportHeaderService.assign_report_number(checklist)

        # Create ChecklistItems from template questions.
        for idx, q in enumerate(template.questions.all().order_by("order_index")):
            photo_required = overrides_by_id.get(q.id, q.photo_required)

            item = ChecklistItem.objects.create(
                checklist=checklist,
                title=q.text or f"Question {idx + 1}",
                description=q.description or "",
                status=item_status,
                photo_required=photo_required,
            )

            for opt_idx, opt in enumerate(q.options or []):
                if isinstance(opt, str):
                    option_name = opt.strip()
                    option_choice = (
                        "N" if option_name.lower() in ("no", "n", "negative") else "P"
                    )
                elif isinstance(opt, dict):
                    option_name = str(
                        opt.get("label")
                        or opt.get("name")
                        or opt.get("title")
                        or opt.get("text")
                        or ""
                    ).strip()

                    raw_choice = str(opt.get("choice") or "").strip().upper()

                    if raw_choice in ("P", "N"):
                        option_choice = raw_choice
                    else:
                        option_choice = (
                            "N"
                            if option_name.lower() in ("no", "n", "negative")
                            else "P"
                        )
                else:
                    continue

                if not option_name:
                    continue

                ChecklistItemOption.objects.create(
                    checklist_item=item,
                    name=option_name,
                    choice=option_choice,
                )

            ChecklistItemSubmission.objects.create(
                checklist_item=item,
                status=submission_status,
                attempts=0,
            )

        # Report rows.
        for idx, item in enumerate(
            ChecklistItem.objects.filter(checklist=checklist).order_by("id")
        ):
            SafetyChecklistReportRow.objects.get_or_create(
                checklist=checklist,
                item_id=item.id,
                defaults={
                    "item_order": idx + 1,
                    "question": item.title,
                },
            )

        first_checker_id = None

        for a in sorted_assignments:
            role = a.get("role", "MAKER")
            user_id = a.get("user_id")

            if role == "CHECKER" and user_id and first_checker_id is None:
                first_checker_id = user_id

            SafetyChecklistWorkflowAssignment.objects.create(
                checklist=checklist,
                order_index=a["order_index"],
                role=role,
                user_id=user_id,
                user_name=a.get("user_name", ""),
            )

        first = sorted_assignments[0]

        SafetyChecklistCurrentAssignee.objects.create(
            checklist=checklist,
            role=first.get("role", ""),
            user_id=first.get("user_id"),
            user_name=first.get("user_name", ""),
            step_index=first["order_index"],
        )

        if first_checker_id:
            checklist.assigned_checker_id = first_checker_id
            checklist.save(update_fields=["assigned_checker_id"])

        repeat_config = (template.report_layout or {}).get("repeat_config") or {}

        mode = str(repeat_config.get("mode") or "TILL_APPROVED").upper()
        if mode not in ("TILL_APPROVED", "COUNT"):
            mode = "TILL_APPROVED"

        max_rounds = repeat_config.get("count")

        if mode == "COUNT":
            try:
                max_rounds = int(max_rounds or 1)
            except Exception:
                max_rounds = 1

            if max_rounds < 1:
                max_rounds = 1
        else:
            max_rounds = None

        SafetyChecklistRuntimeState.objects.get_or_create(
            checklist=checklist,
            defaults={
                "approval_mode": mode,
                "max_review_rounds": max_rounds,
                "completed_review_rounds": 0,
                "current_round": 1,
            },
        )

        return checklist


class SafetyChecklistListSerializer(serializers.ModelSerializer):
    """Lightweight list for safety checklists (manager / assignee views)."""

    template_title = serializers.SerializerMethodField()
    contractor_name = serializers.SerializerMethodField()
    current_assignee_id = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    current_assignee_role = serializers.SerializerMethodField()
    assignment_count = serializers.SerializerMethodField()
    items_count = serializers.SerializerMethodField()
    maker_rejected_points = serializers.SerializerMethodField()
    maker_in_workflow = serializers.SerializerMethodField()
    review_state = serializers.SerializerMethodField()

    class Meta:
        model = Checklist
        fields = [
            "id",
            "name",
            "project_id",
            "status",
            "safety_template_id",
            "template_title",
            "contractor_name",
            "assigned_checker_id",
            "current_assignee_id",
            "current_assignee_name",
            "current_assignee_role",
            "assignment_count",
            "items_count",
            "maker_rejected_points",
            "review_state",
            "maker_in_workflow",
            "created_at",
        ]

    def get_template_title(self, obj):
        if not obj.safety_template_id:
            return None
        try:
            t = SafetyChecklistTemplate.objects.get(id=obj.safety_template_id)
            return t.title
        except SafetyChecklistTemplate.DoesNotExist:
            return None

    def get_contractor_name(self, obj):
        meta = getattr(obj, "safety_report_meta", None) or {}

        if not isinstance(meta, dict):
            return ""

        return str(
            meta.get("name_of_contractor") or meta.get("contractor_name") or ""
        ).strip()

    def get_current_assignee_id(self, obj):
        try:
            return obj.safety_current_assignee.user_id
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return None

    def get_current_assignee_name(self, obj):
        try:
            current = obj.safety_current_assignee

            if current.user_name:
                return current.user_name

            if current.role == "CHECKER" and current.user_id is None:
                return "Safety Officer Pool"

            return ""
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return None

    def get_current_assignee_role(self, obj):
        try:
            current = obj.safety_current_assignee

            if getattr(current, "role", ""):
                return current.role

            a = obj.safety_workflow_assignments.filter(
                order_index=current.step_index,
            ).first()

            return a.role if a else None

        except (SafetyChecklistCurrentAssignee.DoesNotExist, AttributeError):
            return None

    def get_assignment_count(self, obj):
        return obj.safety_workflow_assignments.count()

    def get_items_count(self, obj):
        v = getattr(obj, "_safety_items_count", None)
        if v is not None:
            return v
        return obj.items.count()

    def get_maker_rejected_points(self, obj):
        v = getattr(obj, "_safety_maker_rejected_count", None)
        if v is not None:
            return v
        return ChecklistItemSubmission.objects.filter(
            checklist_item__checklist=obj,
            status__in=("rejected_by_checker", "rejected_by_supervisor"),
        ).count()

    def get_maker_in_workflow(self, obj):
        request = self.context.get("request")
        uid = (
            getattr(request.user, "id", None)
            if request and getattr(request, "user", None)
            else None
        )
        if uid is None:
            return False
        maker_role = SafetyChecklistWorkflowAssignment.Role.MAKER
        for a in obj.safety_workflow_assignments.all():
            if a.user_id == uid and a.role == maker_role:
                return True
        return False

    def get_review_state(self, obj):
        try:
            state = obj.safety_runtime_state
        except Exception:
            return {
                "approval_mode": "TILL_APPROVED",
                "max_review_rounds": None,
                "completed_review_rounds": 0,
                "current_round": 1,
                "is_first_review": True,
                "max_round_reached": False,
                "is_closed": False,
                "closed_reason": "",
            }

        max_rounds = state.max_review_rounds

        return {
            "approval_mode": state.approval_mode,
            "max_review_rounds": max_rounds,
            "completed_review_rounds": state.completed_review_rounds,
            "current_round": state.current_round,
            "is_first_review": state.completed_review_rounds == 0,
            "max_round_reached": (
                state.approval_mode == "COUNT"
                and max_rounds is not None
                and state.completed_review_rounds >= max_rounds
            ),
            "is_closed": state.is_closed,
            "closed_reason": state.closed_reason,
        }


def safety_submission_display_image_field(submission):
    """Effective photo for UX: supervisor beats checker beats maker."""
    if submission.inspector_photo:
        return submission.inspector_photo
    if submission.reviewer_photo:
        return submission.reviewer_photo
    if submission.maker_media:
        return submission.maker_media
    return None


def safety_user_can_view_submission_extras(request, checklist):
    if not checklist or not getattr(checklist, "safety_template_id", None):
        return False

    uid = getattr(request.user, "id", None) if request else None

    if not uid:
        return False

    # 1. Specific workflow user: maker / specific checker / supervisor
    if SafetyChecklistWorkflowAssignment.objects.filter(
        checklist=checklist,
        user_id=uid,
    ).exists():
        return True

    # 2. Checker who already acted on any submission
    if ChecklistItemSubmission.objects.filter(
        checklist_item__checklist=checklist,
        checker_id=uid,
    ).exists():
        return True

    # 3. SimpleJWT / request.auth payload support
    auth_payload = getattr(request, "auth", None)
    payload = getattr(auth_payload, "payload", None)

    if not isinstance(payload, dict):
        payload = auth_payload if isinstance(auth_payload, dict) else {}

    is_safety_officer = bool(
        payload.get("is_safetyOfficer")
        or payload.get("is_safety_officer")
        or getattr(request.user, "is_safetyOfficer", False)
    )

    if not is_safety_officer:
        return False

    # 4. Project-specific access check
    access_project_ids = set()

    accesses = payload.get("accesses") or []

    if isinstance(accesses, list):
        for access in accesses:
            if not isinstance(access, dict):
                continue

            if access.get("active") is False:
                continue

            project_id = access.get("project_id")

            if project_id:
                try:
                    access_project_ids.add(int(project_id))
                except Exception:
                    pass

    if access_project_ids and int(checklist.project_id) not in access_project_ids:
        return False

    # 5. Checker pool current assignment
    try:
        current = checklist.safety_current_assignee

        if current.role == "CHECKER" and current.user_id is None:
            return True

    except SafetyChecklistCurrentAssignee.DoesNotExist:
        pass

    return False


def safety_clear_submission_reviewer_inspector_files(submission):
    """Drop reviewer/supervisor images in-memory; caller must save()."""
    if submission.reviewer_photo:
        submission.reviewer_photo.delete(save=False)
        submission.reviewer_photo = None
    if submission.inspector_photo:
        submission.inspector_photo.delete(save=False)
        submission.inspector_photo = None


def safety_apply_base64_to_imagefield(submission, attr_name, b64_string, filename):
    import base64
    from django.core.files.base import ContentFile

    if not b64_string:
        return False
    try:
        raw = base64.b64decode(b64_string)
    except Exception:
        return False
    field = getattr(submission, attr_name)
    if field:
        field.delete(save=False)
    getattr(submission, attr_name).save(filename, ContentFile(raw), save=False)
    return True


class SafetyChecklistDetailSerializer(serializers.ModelSerializer):
    """Full detail for a safety checklist (items + submissions + workflow)."""

    template_title = serializers.SerializerMethodField()
    workflow_assignments = SafetyChecklistWorkflowAssignmentSerializer(
        source="safety_workflow_assignments", many=True, read_only=True
    )
    report_header_meta = serializers.SerializerMethodField()
    report_header_fields = serializers.SerializerMethodField()
    current_assignee_id = serializers.SerializerMethodField()
    current_assignee_name = serializers.SerializerMethodField()
    current_assignee_role = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()
    maker_name = serializers.SerializerMethodField()
    checker_name = serializers.SerializerMethodField()
    maker_signature = serializers.SerializerMethodField()
    checker_signature = serializers.SerializerMethodField()
    review_state = serializers.SerializerMethodField()

    class Meta:
        model = Checklist
        fields = [
            "id",
            "name",
            "project_id",
            "status",
            "safety_template_id",
            "template_title",
            "report_header_meta",
            "report_header_fields",
            "assigned_checker_id",
            "workflow_assignments",
            "current_assignee_id",
            "current_assignee_name",
            "current_assignee_role",
            "review_state",
            "maker_name",
            "checker_name",
            "maker_signature",
            "checker_signature",
            "items",
            "created_at",
        ]
        
        
        
    def _latest_actor_name(self, obj, actor_role, actions=None):
        from .models import SafetyChecklistResponseLog

        qs = SafetyChecklistResponseLog.objects.filter(
            checklist=obj,
            actor_role=actor_role,
        ).exclude(actor_name="")

        if actions:
            qs = qs.filter(action__in=actions)

        log = qs.order_by("-created_at", "-id").first()

        if log and log.actor_name:
            return str(log.actor_name).strip()

        return ""


    def get_maker_name(self, obj):
        name = self._latest_actor_name(
            obj,
            "MAKER",
            actions=["SUBMITTED", "REWORK_SUBMITTED", "CREATED"],
        )

        if name:
            return name

        maker_assignment = (
            obj.safety_workflow_assignments.filter(role="MAKER")
            .order_by("order_index", "id")
            .first()
        )

        if maker_assignment and maker_assignment.user_name:
            return str(maker_assignment.user_name).strip()

        return ""


    def get_checker_name(self, obj):
        name = self._latest_actor_name(
            obj,
            "CHECKER",
            actions=["APPROVED", "REJECTED"],
        )

        if name:
            return name

        if getattr(obj, "assigned_checker_name", None):
            return str(obj.assigned_checker_name).strip()

        checker_submission = (
            ChecklistItemSubmission.objects.filter(
                checklist_item__checklist=obj,
                checker_id__isnull=False,
            )
            .order_by("-checked_at", "-id")
            .first()
        )

        if checker_submission and checker_submission.checker_id:
            return f"User {checker_submission.checker_id}"

        return ""

    def get_template_title(self, obj):
        if not obj.safety_template_id:
            return None
        try:
            t = SafetyChecklistTemplate.objects.get(id=obj.safety_template_id)
            return t.title
        except SafetyChecklistTemplate.DoesNotExist:
            return None

    def     _resolved_report_header(self, obj):
        cache_name = "_safety_resolved_report_header_cache"

        if not hasattr(self, cache_name):
            request = self.context.get("request")

            setattr(
                self,
                cache_name,
                SafetyReportHeaderService.resolve_values(
                    obj,
                    request=request,
                ),
            )

        return getattr(self, cache_name)

    def get_report_header_meta(self, obj):
        return self._resolved_report_header(obj)["meta"]

    def get_report_header_fields(self, obj):
        return self._resolved_report_header(obj)["fields"]
    
    def get_current_assignee_id(self, obj):
        try:
            return obj.safety_current_assignee.user_id
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return None

    def get_current_assignee_name(self, obj):
        try:
            current = obj.safety_current_assignee

            if current.user_name:
                return current.user_name

            if current.role == "CHECKER" and current.user_id is None:
                return "Safety Officer Pool"

            return ""
        except SafetyChecklistCurrentAssignee.DoesNotExist:
            return None

    def get_current_assignee_role(self, obj):
        try:
            current = obj.safety_current_assignee

            if getattr(current, "role", ""):
                return current.role

            a = obj.safety_workflow_assignments.filter(
                order_index=current.step_index,
            ).first()

            return a.role if a else None

        except (SafetyChecklistCurrentAssignee.DoesNotExist, AttributeError):
            return None

    def _relative_media_url(self, field):
        if not field:
            return None
        try:
            raw = field.url or ""
            if not raw:
                return None

            if raw.startswith("http://") or raw.startswith("https://"):
                from urllib.parse import urlparse

                raw = urlparse(raw).path or ""

            return raw.lstrip("/")
        except Exception:
            return None

    def _signature_url(self, request, field):
        return self._relative_media_url(field)

    # def _signature_url(self, request, field):
    #     if not field:
    #         return None
    #     try:
    #         return request.build_absolute_uri(field.url) if request else field.url
    #     except Exception:
    #         return None

    def get_maker_signature(self, obj):
        request = self.context.get("request")
        return self._signature_url(request, getattr(obj, "maker_signature", None))

    def get_checker_signature(self, obj):
        request = self.context.get("request")
        return self._signature_url(request, getattr(obj, "checker_signature", None))

    def get_items(self, obj):
        from .models import ChecklistItem, SafetyChecklistResponseLog

        request = self.context.get("request")
        items = (
            ChecklistItem.objects.filter(checklist=obj)
            .prefetch_related("options", "submissions")
            .order_by("id")
        )

        is_safety = bool(obj.safety_template_id)
        can_extras = bool(
            request and safety_user_can_view_submission_extras(request, obj)
        )

        def option_label(opt):
            return (
                getattr(opt, "label", None)
                or getattr(opt, "name", None)
                or getattr(opt, "title", None)
                or getattr(opt, "text", None)
                or str(opt)
            )

        def latest_log(item, submission, actor_role=None, action=None):
            qs = SafetyChecklistResponseLog.objects.filter(
                checklist=obj,
                checklist_item=item,
                submission=submission,
            )

            if actor_role:
                qs = qs.filter(actor_role=actor_role)

            if action:
                qs = qs.filter(action=action)

            return qs.order_by("-round_no", "-created_at", "-id").first()

        def latest_maker_log(item, submission):
            return latest_log(
                item,
                submission,
                actor_role="MAKER",
            )

        def latest_checker_log(item, submission):
            return latest_log(
                item,
                submission,
                actor_role="CHECKER",
            )

        def latest_checker_reject_log(item, submission):
            return latest_log(
                item,
                submission,
                actor_role="CHECKER",
                action="REJECTED",
            )

        def field_url(field):
            return self._relative_media_url(field) if field else None

        def submission_row(item, s):
            row = {
                "id": s.id,
                "status": s.status,
                "maker_id": s.maker_id,
                "checker_id": s.checker_id,
            }

            if not is_safety:
                return row

            maker_log = latest_maker_log(item, s)
            checker_log = latest_checker_log(item, s)
            checker_reject_log = latest_checker_reject_log(item, s)

            maker_actor_name = ""

            if maker_log and maker_log.actor_name:
                maker_actor_name = str(maker_log.actor_name).strip()

            if not maker_actor_name:
                maker_assignment = (
                    obj.safety_workflow_assignments.filter(role="MAKER")
                    .order_by("order_index")
                    .first()
                )
                if maker_assignment and maker_assignment.user_name:
                    maker_actor_name = str(maker_assignment.user_name).strip()

            if not maker_actor_name and s.maker_id:
                maker_actor_name = f"User {s.maker_id}"

            maker_round = maker_log.round_no if maker_log else 0
            checker_reject_round = (
                checker_reject_log.round_no if checker_reject_log else 0
            )

            maker_answer = maker_log.answer if maker_log else ""
            maker_remarks = (
                maker_log.remarks
                if maker_log and maker_log.remarks
                else (s.maker_remarks or "")
            )
            
            
            checker_actor_name = ""

            if checker_log and checker_log.actor_name:
                checker_actor_name = str(checker_log.actor_name).strip()

            if not checker_actor_name and checker_reject_log and checker_reject_log.actor_name:
                checker_actor_name = str(checker_reject_log.actor_name).strip()

            if not checker_actor_name and getattr(obj, "assigned_checker_name", None):
                checker_actor_name = str(obj.assigned_checker_name).strip()

            if not checker_actor_name and s.checker_id:
                checker_actor_name = f"User {s.checker_id}"

            checker_remarks = (
                checker_log.remarks
                if checker_log and checker_log.remarks
                else (s.checker_remarks or "")
            )

            checker_reject_remarks = (
                checker_reject_log.remarks
                if checker_reject_log and checker_reject_log.remarks
                else (s.checker_remarks or "")
            )

            maker_photo_field = (
                maker_log.photo if maker_log and maker_log.photo else s.maker_media
            )

            checker_photo_field = (
                checker_log.photo
                if checker_log and checker_log.photo
                else s.reviewer_photo
            )

            checker_reject_photo_field = (
                checker_reject_log.photo
                if checker_reject_log and checker_reject_log.photo
                else s.reviewer_photo
            )

            display_img = safety_submission_display_image_field(s)

            has_checker_comment_or_photo = bool(
                checker_reject_remarks or checker_reject_photo_field
            )

            row["has_photo"] = bool(display_img)

            # Maker answer is required for both maker rework UI and checker read-only UI.
            row["latest_maker_answer"] = maker_answer
            row["latest_maker_round_no"] = maker_round
            row["latest_maker_name"] = maker_actor_name
            row["latest_checker_name"] = checker_actor_name

            # Flags for frontend behavior.
            row["is_rejected_for_maker"] = s.status in (
                "rejected_by_checker",
                "rejected_by_supervisor",
            )

            row["has_checker_objection"] = has_checker_comment_or_photo

            row["is_pending_checker"] = s.status == "pending_checker"

            row["is_resubmitted_after_rejection"] = (
                s.status == "pending_checker"
                and checker_reject_round > 0
                and maker_round > checker_reject_round
            )

            # Keep old fields for old UI compatibility.
            if can_extras:
                row["photo_url"] = field_url(display_img)
                row["maker_remarks"] = s.maker_remarks or ""
                row["checker_remarks"] = s.checker_remarks or ""
                row["supervisor_remarks"] = s.supervisor_remarks or ""

                row["latest_maker_remarks"] = (
                    maker_log.remarks
                    if maker_log and maker_log.remarks
                    else (s.maker_remarks or "")
                )

                row["latest_checker_remarks"] = (
                    checker_remarks or s.checker_remarks or ""
                )

                row["latest_checker_reject_remarks"] = (
                    checker_reject_remarks or s.checker_remarks or ""
                )

                row["latest_maker_photo_url"] = (
                    field_url(maker_photo_field) or row["photo_url"]
                )

                row["latest_checker_photo_url"] = field_url(checker_photo_field)

                row["latest_checker_reject_photo_url"] = field_url(
                    checker_reject_photo_field
                )

            return row

        return [
            {
                "id": i.id,
                "title": i.title,
                "status": i.status,
                "photo_required": i.photo_required,
                "options": [
                    option_label(opt) for opt in i.options.all().order_by("id")
                ],
                "submissions": [
                    submission_row(i, s) for s in i.submissions.all().order_by("id")
                ],
            }
            for i in items
        ]

    def get_review_state(self, obj):
        try:
            state = obj.safety_runtime_state
        except Exception:
            return {
                "approval_mode": "TILL_APPROVED",
                "max_review_rounds": None,
                "completed_review_rounds": 0,
                "current_round": 1,
                "is_first_review": True,
                "max_round_reached": False,
                "is_closed": False,
                "closed_reason": "",
            }

        max_rounds = state.max_review_rounds

        return {
            "approval_mode": state.approval_mode,
            "max_review_rounds": max_rounds,
            "completed_review_rounds": state.completed_review_rounds,
            "current_round": state.current_round,
            "is_first_review": state.completed_review_rounds == 0,
            "max_round_reached": (
                state.approval_mode == "COUNT"
                and max_rounds is not None
                and state.completed_review_rounds >= max_rounds
            ),
            "is_closed": state.is_closed,
            "closed_reason": state.closed_reason,
        }


# ==============================================================================
# PERMIT TO WORK (PTW) — DYNAMIC SERIALIZERS (source: permit_serializers.py)
# ==============================================================================
from .permit_serializers import (
    PTWFieldDefinitionSerializer,
    PTWChecklistQuestionSerializer,
    PTWChecklistTemplateSerializer,
    PTWApprovalFlowStageSerializer,
    PTWApprovalFlowSerializer,
    PTWFormTemplateListSerializer,
    PTWFormTemplateDetailSerializer,
    PermitSignatureReadSerializer,
    PermitWorkflowLogSerializer,
    PermitCreateSerializer,
    PermitDraftUpdateSerializer,
    PermitListSerializer,
    PermitDetailSerializer,
)

# Compatibility aliases for existing view imports in views.py
PermitToWorkListSerializer = PermitListSerializer
PermitToWorkDetailSerializer = PermitDetailSerializer


class PermitToWorkWriteSerializer(PermitCreateSerializer):
    """
    Backward-compatible serializer name used by existing PTW viewset.
    Supports create + draft update via the dynamic service layer.
    """

    def update(self, instance, validated_data):
        updater = PermitDraftUpdateSerializer(
            context=self.context, data=validated_data, partial=True
        )
        updater.is_valid(raise_exception=True)
        return updater.update(instance, updater.validated_data)


PermitDynamicWriteSerializer = PermitToWorkWriteSerializer
PermitDynamicDetailSerializer = PermitDetailSerializer
