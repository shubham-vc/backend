from django.contrib import admin

from .models import Vendor, VendorCommunicationContact, VendorInvitation


class VendorCommunicationContactInline(admin.TabularInline):
    model = VendorCommunicationContact
    extra = 0


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "email",
        "full_name",
        "project_id",
        "department",
        "role",
        "status",
        "is_active",
        "created_at",
    )
    list_filter = ("status", "project_id", "is_active")
    search_fields = ("email", "full_name", "phone", "project_id")
    readonly_fields = ("created_at", "updated_at")
    inlines = [VendorCommunicationContactInline]


@admin.register(VendorInvitation)
class VendorInvitationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "email",
        "project_id",
        "status",
        "expires_at",
        "invited_by",
        "created_at",
    )
    list_filter = ("status", "project_id")
    search_fields = ("email", "token")
    readonly_fields = ("token", "created_at", "updated_at", "opened_at", "accepted_at", "revoked_at")
