from django.db import models

from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError


class RBACModule(models.TextChoices):
    GLOBAL = "global", "Global"
    PROJECTS = "projects", "Projects"
    DMS = "dms", "DMS"
    CHECKLISTS = "checklists", "Checklists"
    FORMS = "forms", "Forms"
    SAFETY = "safety", "Safety"
    MIR = "mir", "MIR"
    WIR = "wir", "WIR"
    USERS = "users", "Users"


class RBACRole(models.Model):
    """
    Organization-scoped custom role.

    Example:
    - Document Controller
    - QHSE Manager
    - Site Engineer
    - Store Keeper
    """

    organization_id = models.CharField(
        max_length=64,
        db_index=True,
        help_text="Organization ID from organization service.",
    )

    name = models.CharField(max_length=100)
    code = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
        help_text="Optional machine-friendly code. Auto-generated if empty.",
    )

    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rbac_roles_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rbac_roles_updated",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["organization_id", "name"]
        indexes = [
            models.Index(fields=["organization_id", "is_active"]),
            models.Index(fields=["organization_id", "name"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization_id", "name"],
                name="uq_rbac_role_org_name",
            ),
        ]

    def clean(self):
        if not str(self.organization_id or "").strip():
            raise ValidationError({"organization_id": "Organization is required."})

        if not str(self.name or "").strip():
            raise ValidationError({"name": "Role name is required."})

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = (
                str(self.name).strip().lower().replace(" ", "_").replace("-", "_")
            )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.organization_id})"


class RBACRolePermission(models.Model):
    """
    Module-wise permissions for a role.

    For simple phase-1 role creation, use module='global'.
    Later we can create separate rows for DMS, Projects, Checklists, etc.
    """

    role = models.ForeignKey(
        RBACRole,
        on_delete=models.CASCADE,
        related_name="permissions",
    )

    module = models.CharField(
        max_length=40,
        choices=RBACModule.choices,
        default=RBACModule.GLOBAL,
        db_index=True,
    )

    can_read = models.BooleanField(default=True)
    can_create = models.BooleanField(default=False)
    can_update = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["role", "module"]
        constraints = [
            models.UniqueConstraint(
                fields=["role", "module"],
                name="uq_rbac_role_permission_module",
            ),
        ]

    def clean(self):
        if self.can_create or self.can_update or self.can_delete:
            self.can_read = True

    def save(self, *args, **kwargs):
        if self.can_create or self.can_update or self.can_delete:
            self.can_read = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.role.name} - {self.module}"
