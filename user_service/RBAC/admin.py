from django.contrib import admin

from .models import RBACRole, RBACRolePermission


class RBACRolePermissionInline(admin.TabularInline):
    model = RBACRolePermission
    extra = 0


@admin.register(RBACRole)
class RBACRoleAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "name",
        "organization_id",
        "is_active",
        "created_by",
        "created_at",
    ]
    list_filter = ["is_active", "organization_id"]
    search_fields = ["name", "code", "organization_id"]
    inlines = [RBACRolePermissionInline]


@admin.register(RBACRolePermission)
class RBACRolePermissionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "role",
        "module",
        "can_read",
        "can_create",
        "can_update",
        "can_delete",
    ]
    list_filter = ["module", "can_read", "can_create", "can_update", "can_delete"]
