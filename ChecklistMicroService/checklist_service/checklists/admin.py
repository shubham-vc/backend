from django.contrib import admin

from .models import Checklist, ChecklistItem, ChecklistItemOption, ChecklistItemSubmission
from .permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFieldDefinition,
    PTWFormTemplate,
    PTWFormTemplateField,
    PTWFormTemplateFlow,
    PTWReportTemplate,
    PermitSignature,
    PermitStageAssignment,
    PermitToWork,
    PermitWorkflowLog,
)


class ChecklistItemInline(admin.TabularInline):
    model = ChecklistItem
    extra = 0
    show_change_link = True


class ChecklistItemOptionInline(admin.TabularInline):
    model = ChecklistItemOption
    extra = 0


class ChecklistItemSubmissionInline(admin.TabularInline):
    model = ChecklistItemSubmission
    extra = 0


@admin.register(Checklist)
class ChecklistAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "project_id", "status", "created_by_id", "created_at")
    search_fields = ("id", "name", "description", "project_id", "building_id", "flat_id", "zone_id")
    list_filter = (
        "status",
        "project_id",
        "purpose_id",
        "building_id",
        "zone_id",
        "flat_id",
        "category",
        "category_level1",
        "category_level2",
        "category_level3",
        "category_level4",
        "category_level5",
        "category_level6",
    )
    inlines = [ChecklistItemInline]
    ordering = ("-created_at",)


@admin.register(ChecklistItem)
class ChecklistItemAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "checklist", "status", "photo_required")
    search_fields = ("id", "title", "description", "checklist__name")
    list_filter = ("status", "checklist__project_id", "checklist__status", "photo_required")
    inlines = [ChecklistItemOptionInline, ChecklistItemSubmissionInline]
    ordering = ("checklist", "id")


@admin.register(ChecklistItemOption)
class ChecklistItemOptionAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "choice", "checklist_item")
    search_fields = ("id", "name", "choice", "checklist_item__title")
    list_filter = ("choice", "checklist_item")


@admin.register(ChecklistItemSubmission)
class ChecklistItemSubmissionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "checklist_item",
        "status",
        "maker_id",
        "supervisor_id",
        "checker_id",
        "created_at",
    )
    search_fields = ("id", "checklist_item__title", "maker_id", "supervisor_id", "checker_id")
    list_filter = ("status", "maker_id", "supervisor_id", "checker_id")
    ordering = ("-created_at",)


class PTWChecklistQuestionInline(admin.TabularInline):
    model = PTWChecklistQuestion
    extra = 0
    fields = ("sort_order", "key", "question", "photo_required", "is_active")
    ordering = ("sort_order", "id")
    show_change_link = True


class PTWApprovalFlowStageInline(admin.TabularInline):
    model = PTWApprovalFlowStage
    extra = 0
    fields = (
        "sort_order",
        "stage_key",
        "stage_label",
        "role_name",
        "requires_signature",
        "is_final_stage",
        "is_active",
    )
    ordering = ("sort_order", "id")
    show_change_link = True


class PTWFormTemplateFlowInline(admin.TabularInline):
    model = PTWFormTemplateFlow
    extra = 0
    autocomplete_fields = ("approval_flow",)
    fields = ("approval_flow", "is_default", "created_at")
    readonly_fields = ("created_at",)


class PTWFormTemplateFieldInline(admin.TabularInline):
    model = PTWFormTemplateField
    extra = 0
    autocomplete_fields = ("field_definition",)
    fields = ("sort_order", "field_definition", "required_override", "visibility_rules")
    ordering = ("sort_order", "id")


class PermitStageAssignmentInline(admin.TabularInline):
    model = PermitStageAssignment
    extra = 0
    autocomplete_fields = ("flow_stage",)
    fields = (
        "flow_stage",
        "assigned_user_id",
        "assigned_user_name",
        "assigned_role_name",
        "is_current",
        "acted_at",
        "created_at",
    )
    readonly_fields = ("created_at", "acted_at")
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PermitSignatureInline(admin.TabularInline):
    model = PermitSignature
    extra = 0
    autocomplete_fields = ("flow_stage",)
    fields = ("flow_stage", "image", "signed_date", "signed_by_id", "created_at")
    readonly_fields = ("created_at",)
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PermitWorkflowLogInline(admin.TabularInline):
    model = PermitWorkflowLog
    extra = 0
    fields = (
        "from_stage",
        "to_stage",
        "action",
        "remarks",
        "performed_by_id",
        "performed_at",
        "created_at",
    )
    readonly_fields = fields
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PTWFieldDefinition)
class PTWFieldDefinitionAdmin(admin.ModelAdmin):
    list_display = ("id", "key", "label", "field_type", "required_default", "is_active", "updated_at")
    list_filter = ("field_type", "required_default", "is_active")
    search_fields = ("key", "label")
    ordering = ("key",)


@admin.register(PTWChecklistTemplate)
class PTWChecklistTemplateAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)
    inlines = [PTWChecklistQuestionInline]


@admin.register(PTWChecklistQuestion)
class PTWChecklistQuestionAdmin(admin.ModelAdmin):
    list_display = ("id", "template", "sort_order", "key", "photo_required", "is_active")
    list_filter = ("is_active", "photo_required", "template")
    search_fields = ("key", "question", "template__name")
    autocomplete_fields = ("template",)
    ordering = ("template", "sort_order", "id")


@admin.register(PTWReportTemplate)
class PTWReportTemplateAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)


@admin.register(PTWApprovalFlow)
class PTWApprovalFlowAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "description")
    ordering = ("name",)
    inlines = [PTWApprovalFlowStageInline]


@admin.register(PTWApprovalFlowStage)
class PTWApprovalFlowStageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "flow",
        "sort_order",
        "stage_key",
        "stage_label",
        "role_name",
        "requires_signature",
        "is_final_stage",
        "is_active",
    )
    list_filter = ("is_active", "requires_signature", "is_final_stage", "flow")
    search_fields = ("stage_key", "stage_label", "role_name", "flow__code", "flow__name")
    autocomplete_fields = ("flow",)
    ordering = ("flow", "sort_order", "id")


@admin.register(PTWFormTemplate)
class PTWFormTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "code",
        "name",
        "version",
        "checklist_template",
        "report_template",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "version", "checklist_template", "report_template")
    search_fields = ("code", "name", "description")
    ordering = ("code", "-version")
    autocomplete_fields = ("checklist_template", "report_template")
    inlines = [PTWFormTemplateFlowInline, PTWFormTemplateFieldInline]


@admin.register(PTWFormTemplateFlow)
class PTWFormTemplateFlowAdmin(admin.ModelAdmin):
    list_display = ("id", "template", "approval_flow", "is_default", "created_at")
    list_filter = ("is_default", "approval_flow", "template")
    search_fields = ("template__code", "template__name", "approval_flow__code", "approval_flow__name")
    autocomplete_fields = ("template", "approval_flow")
    ordering = ("template", "-is_default", "id")


@admin.register(PTWFormTemplateField)
class PTWFormTemplateFieldAdmin(admin.ModelAdmin):
    list_display = ("id", "template", "sort_order", "field_definition", "required_override")
    list_filter = ("required_override", "template")
    search_fields = ("template__code", "template__name", "field_definition__key", "field_definition__label")
    autocomplete_fields = ("template", "field_definition")
    ordering = ("template", "sort_order", "id")


@admin.register(PermitToWork)
class PermitToWorkAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "template",
        "selected_flow",
        "current_status",
        "current_stage",
        "project_id",
        "organization_id",
        "created_by_id",
        "created_at",
    )
    list_filter = ("current_status", "current_stage", "template", "selected_flow")
    search_fields = ("id", "template__code", "template__name", "selected_flow__code", "selected_flow__name")
    ordering = ("-created_at",)
    autocomplete_fields = ("template", "selected_flow", "current_stage_config")
    inlines = [PermitStageAssignmentInline, PermitSignatureInline, PermitWorkflowLogInline]
    readonly_fields = (
        "template",
        "selected_flow",
        "template_version",
        "template_snapshot",
        "form_data",
        "checklist_response",
        "current_status",
        "current_stage",
        "current_stage_config",
        "submitted_at",
        "project_id",
        "organization_id",
        "created_by_id",
        "updated_by_id",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PermitStageAssignment)
class PermitStageAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "permit",
        "flow_stage",
        "assigned_user_id",
        "assigned_user_name",
        "assigned_role_name",
        "is_current",
        "acted_at",
    )
    list_filter = ("is_current", "flow_stage")
    search_fields = ("permit__id", "flow_stage__stage_key", "assigned_user_id", "assigned_user_name")
    autocomplete_fields = ("permit", "flow_stage")
    ordering = ("permit", "flow_stage__sort_order", "id")


@admin.register(PermitSignature)
class PermitSignatureAdmin(admin.ModelAdmin):
    list_display = ("id", "permit", "flow_stage", "signed_date", "signed_by_id", "created_at")
    list_filter = ("flow_stage", "signed_date")
    search_fields = ("permit__id", "flow_stage__stage_key", "signed_by_id")
    autocomplete_fields = ("permit", "flow_stage")
    ordering = ("-created_at",)


@admin.register(PermitWorkflowLog)
class PermitWorkflowLogAdmin(admin.ModelAdmin):
    list_display = ("id", "permit", "action", "from_stage", "to_stage", "performed_by_id", "performed_at")
    list_filter = ("action", "performed_at")
    search_fields = ("permit__id", "from_stage", "to_stage", "remarks", "performed_by_id")
    autocomplete_fields = ("permit",)
    ordering = ("permit", "id")
    readonly_fields = (
        "permit",
        "from_stage",
        "to_stage",
        "action",
        "remarks",
        "performed_by_id",
        "performed_at",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
