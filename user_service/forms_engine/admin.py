from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import (
    FormTemplate,
    FormTemplateVersion,
    FormAssignment,
    FormResponse,
    FieldDefinition,
    FormAsset,
)


class FormTemplateVersionInline(admin.TabularInline):
    model = FormTemplateVersion
    extra = 0
    readonly_fields = ("version", "created_at")
    fields = ("version", "title", "is_published", "is_default_for_new_responses", "created_at")


@admin.register(FormTemplate)
class FormTemplateAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "owner_org_id", "current_version", "is_active", "created_at")
    search_fields = ("name", "code")
    list_filter = ("is_active",)
    inlines = [FormTemplateVersionInline]


@admin.register(FormTemplateVersion)
class FormTemplateVersionAdmin(admin.ModelAdmin):
    list_display = ("id", "template", "version", "is_published", "is_default_for_new_responses", "created_at")
    list_filter = ("is_published", "is_default_for_new_responses", "template")
    search_fields = ("template__name", "template__code")


@admin.register(FormAssignment)
class FormAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "template_version",
        "client_id",
        "project_id",
        "usage_type",
        "is_required",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "is_required")
    search_fields = ("usage_type", "client_id", "project_id")


@admin.register(FormResponse)
class FormResponseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "template_version",
        "client_id",
        "project_id",
        "related_object_type",
        "related_object_id",
        "submitted_by",
        "status",
        "created_at",
    )
    list_filter = ("status", "related_object_type")
    search_fields = ("related_object_id", "client_id", "project_id")


@admin.register(FieldDefinition)
class FieldDefinitionAdmin(admin.ModelAdmin):
    list_display = ("id", "label", "key", "field_type", "source", "client_id", "created_at")
    search_fields = ("label", "key", "field_type")
    list_filter = ("source",)


@admin.register(FormAsset)
class FormAssetAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "asset_type",
        "label",
        "owner_org_id",
        "client_id",
        "project_id",
        "is_default_org_logo",
        "is_default_client_logo",
        "created_at",
    )
    list_filter = ("asset_type", "is_default_org_logo", "is_default_client_logo")
    search_fields = ("label", "client_id", "project_id")
