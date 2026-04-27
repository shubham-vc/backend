from django.contrib import admin

from .models import Folder
from .box_file_models import BoxFileRegisterRow, BoxFileRowAttachment
from .construction_programs_models import MinutesOfMeeting, MinutesOfMeetingAttachment
from .manpower_models import MinimumManpowerEntry, MinimumManpowerTemplate
from .qc_asset_models import QCAssetEntry, QCAssetTemplate


class MinutesOfMeetingAttachmentInline(admin.TabularInline):
    model = MinutesOfMeetingAttachment
    extra = 0
    readonly_fields = ("id", "original_filename", "size", "created_at")


@admin.register(MinutesOfMeeting)
class MinutesOfMeetingAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "meeting_type",
        "meeting_on",
        "basic_tag",
        "folder",
        "created_by",
        "created_at",
    )
    list_filter = ("meeting_type", "meeting_on", "created_at")
    search_fields = ("basic_tag", "folder__name")
    readonly_fields = ("id", "created_at", "updated_at", "created_by", "updated_by")
    inlines = [MinutesOfMeetingAttachmentInline]
    ordering = ("-meeting_on", "-created_at")


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "sequence_no", "folder_kind", "parent", "can_upload_files", "created_by", "created_at")
    list_filter = ("folder_kind", "can_upload_files", "created_at")
    search_fields = ("name", "created_by__username")
    ordering = ("parent", "sequence_no", "name", "created_at")
    list_editable = ("sequence_no", "folder_kind", "can_upload_files")
    readonly_fields = ("created_at",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("parent", "created_by")


@admin.register(MinimumManpowerTemplate)
class MinimumManpowerTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "scope",
        "serial_no",
        "position",
        "required_number",
        "org_id",
        "is_global",
        "is_active",
        "display_order",
    )
    list_filter = ("scope", "is_global", "is_active", "org_id")
    search_fields = ("position", "code", "org_id")
    ordering = ("scope", "display_order", "serial_no", "id")
    list_editable = ("is_active", "display_order")
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")

    fieldsets = (
        ("Scope & ownership", {"fields": ("scope", "org_id", "is_global", "is_active")}),
        (
            "Row data",
            {
                "fields": (
                    "code",
                    "serial_no",
                    "position",
                    "min_experience_years",
                    "required_number",
                    "remarks_hint",
                    "display_order",
                )
            },
        ),
        ("Audit", {"classes": ("collapse",), "fields": ("created_by", "updated_by", "created_at", "updated_at")}),
    )

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MinimumManpowerEntry)
class MinimumManpowerEntryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "org_id",
        "project_id",
        "template",
        "position_label",
        "deployment",
        "actual_deployment",
        "updated_at",
    )
    list_filter = ("org_id", "template__scope")
    search_fields = (
        "project_id",
        "template__position",
        "template__code",
        "position_label",
        "remark",
    )
    autocomplete_fields = ("template",)
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(QCAssetTemplate)
class QCAssetTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "scope",
        "serial_no",
        "description",
        "minimum_number",
        "org_id",
        "is_global",
        "is_active",
        "display_order",
    )
    list_filter = ("scope", "is_global", "is_active", "org_id")
    search_fields = ("description", "code", "org_id")
    ordering = ("scope", "display_order", "serial_no", "id")
    list_editable = ("is_active", "display_order")
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")

    fieldsets = (
        ("Scope & ownership", {"fields": ("scope", "org_id", "is_global", "is_active")}),
        (
            "Row data",
            {
                "fields": (
                    "code",
                    "serial_no",
                    "description",
                    "minimum_number",
                    "remarks_hint",
                    "display_order",
                )
            },
        ),
        ("Audit", {"classes": ("collapse",), "fields": ("created_by", "updated_by", "created_at", "updated_at")}),
    )

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(QCAssetEntry)
class QCAssetEntryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "org_id",
        "project_id",
        "template",
        "description_label",
        "actual_count",
        "updated_at",
    )
    list_filter = ("org_id", "template__scope")
    search_fields = (
        "project_id",
        "template__description",
        "template__code",
        "description_label",
        "remark",
    )
    autocomplete_fields = ("template",)
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


class BoxFileRowAttachmentInline(admin.TabularInline):
    model = BoxFileRowAttachment
    extra = 0
    readonly_fields = ("id", "original_filename", "size", "created_at")


@admin.register(BoxFileRegisterRow)
class BoxFileRegisterRowAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "register_type",
        "project_id",
        "file_name",
        "file_no",
        "folder",
        "sort_order",
        "created_by",
        "updated_at",
    )
    list_filter = ("register_type", "folder")
    search_fields = ("file_name", "file_no", "project_id", "remarks")
    readonly_fields = ("id", "created_at", "updated_at", "created_by", "updated_by")
    autocomplete_fields = ("folder",)
    inlines = [BoxFileRowAttachmentInline]
    ordering = ("folder", "project_id", "register_type", "sort_order")

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(BoxFileRowAttachment)
class BoxFileRowAttachmentAdmin(admin.ModelAdmin):
    list_display = ("id", "original_filename", "row", "size", "created_by", "created_at")
    search_fields = ("original_filename",)
    readonly_fields = ("id", "size", "created_at")

    def save_model(self, request, obj, form, change):
        if not change and getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
