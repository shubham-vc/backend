"""
QC Assets: master catalog (instruments / equipment) and per-project requirements.

`org_id` and `project_id` are plain CharField values for external service compatibility.
"""

from __future__ import annotations

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.text import slugify

from .manpower_models import ManpowerScope, TimeStampedModel


class QCAssetCategory(models.TextChoices):
    QC_LAB = "qc_lab", "QC Lab"
    SURVEY_INSTRUMENT = "survey_instrument", "Survey instrument"


class QCAssetType(models.TextChoices):
    INSTRUMENT = "instrument", "Instrument"
    EQUIPMENT = "equipment", "Equipment"
    TOOL = "tool", "Tool"
    ACCESSORY = "accessory", "Accessory"
    CONSUMABLE = "consumable", "Consumable"


class QCAssetUnit(models.TextChoices):
    NOS = "nos", "Nos"
    EACH = "each", "Each"
    SET = "set", "Set"
    KG = "kg", "Kg"
    LTR = "ltr", "Ltr"
    NA = "na", "N/A"


class QCAssetRequirementStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    OPEN = "open", "Open"
    AVAILABLE = "available", "Available"
    PARTIAL = "partial", "Partial"
    CLOSED = "closed", "Closed"


class QCAssetApprovalStatus(models.TextChoices):
    NOT_APPLICABLE = "not_applicable", "Not applicable"
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class QCAssetMaster(TimeStampedModel):
    """
    Reusable QC / survey asset definitions for dropdowns.

    Uniqueness (when not soft-deleted):
    - System catalog: org_id and project_id empty, is_global=True → one row per name.
    - Org-level: org_id set, project_id empty → unique (org_id, name).
    - Project-level: org_id + project_id + name unique.
    """

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=64, blank=True, db_index=True)
    description = models.TextField(blank=True, default="")
    category = models.CharField(
        max_length=32,
        choices=QCAssetCategory.choices,
        db_index=True,
    )
    asset_type = models.CharField(
        max_length=32,
        choices=QCAssetType.choices,
        default=QCAssetType.INSTRUMENT,
    )
    unit = models.CharField(
        max_length=16,
        choices=QCAssetUnit.choices,
        default=QCAssetUnit.NOS,
    )
    org_id = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    project_id = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    is_global = models.BooleanField(
        default=False,
        help_text="If true, asset is not tied to a single project (system or org-wide).",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.IntegerField(default=0)

    calibration_required = models.BooleanField(default=False)
    calibration_due_date = models.DateField(null=True, blank=True)

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_masters_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_masters_updated",
    )

    class Meta:
        db_table = "dms_qc_asset_master"
        ordering = ["category", "sort_order", "name", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["category", "is_active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=(
                    (Q(org_id__isnull=True) | Q(org_id=""))
                    & (Q(project_id__isnull=True) | Q(project_id=""))
                    & Q(is_global=True, is_deleted=False)
                ),
                name="uq_dms_qc_asset_system_catalog_name",
            ),
            models.UniqueConstraint(
                fields=["org_id", "name"],
                condition=(
                    Q(org_id__isnull=False)
                    & ~Q(org_id="")
                    & (Q(project_id__isnull=True) | Q(project_id=""))
                    & Q(is_deleted=False)
                ),
                name="uq_dms_qc_asset_org_name",
            ),
            models.UniqueConstraint(
                fields=["org_id", "project_id", "name"],
                condition=(
                    Q(project_id__isnull=False)
                    & ~Q(project_id="")
                    & Q(is_deleted=False)
                ),
                name="uq_dms_qc_asset_org_project_name",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code or 'no-code'})"

    def clean(self) -> None:
        if self.is_deleted:
            return
        proj = str(self.project_id or "").strip()
        org = str(self.org_id or "").strip()
        if self.is_global and proj:
            raise ValidationError(
                {"project_id": "Global assets must not be tied to a single project."}
            )
        if proj and not org:
            raise ValidationError(
                {"org_id": "Project-level assets require org_id when project_id is set."}
            )

    def _base_qs_for_code(self):
        qs = QCAssetMaster.objects.all()
        o = str(self.org_id or "").strip()
        p = str(self.project_id or "").strip()
        if not o and not p:
            qs = qs.filter(
                Q(org_id__isnull=True) | Q(org_id=""),
                Q(project_id__isnull=True) | Q(project_id=""),
            )
        elif o and not p:
            qs = qs.filter(org_id=o).filter(
                Q(project_id__isnull=True) | Q(project_id="")
            )
        else:
            qs = qs.filter(org_id=o, project_id=p)
        return qs

    def _ensure_code(self) -> None:
        base = slugify(self.name)[:50] or "asset"
        base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-") or "asset"
        candidate = base
        n = 1
        qs = self._base_qs_for_code()
        while qs.filter(code=candidate).exclude(pk=self.pk).exists():
            n += 1
            suffix = f"-{n}"
            candidate = f"{base[: 50 - len(suffix)]}{suffix}"
        self.code = candidate

    def save(self, *args, **kwargs):
        if not (self.code and str(self.code).strip()):
            self._ensure_code()
        super().save(*args, **kwargs)


class QCAssetRequirement(TimeStampedModel):
    """
    One row = one master asset requirement for a project + scope.
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, db_index=True)
    project_id = models.CharField(max_length=64, db_index=True)
    scope = models.CharField(max_length=64, choices=ManpowerScope.choices, db_index=True)
    asset = models.ForeignKey(
        QCAssetMaster,
        on_delete=models.PROTECT,
        related_name="qc_requirements",
    )
    minimum_required = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Numeric minimum when known (e.g. 3).",
    )
    minimum_required_text = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text='Non-numeric minima (e.g. "AS REQUIRED", "1 SET").',
    )
    actual_available = models.PositiveIntegerField(default=0)
    remarks = models.TextField(blank=True, default="")
    required_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=32,
        choices=QCAssetRequirementStatus.choices,
        default=QCAssetRequirementStatus.DRAFT,
        db_index=True,
    )
    approval_status = models.CharField(
        max_length=32,
        choices=QCAssetApprovalStatus.choices,
        default=QCAssetApprovalStatus.NOT_APPLICABLE,
        db_index=True,
    )

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_requirements_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_requirements_updated",
    )

    class Meta:
        db_table = "dms_qc_asset_requirement"
        ordering = ["project_id", "scope", "created_at", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "scope"]),
            models.Index(fields=["project_id", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["org_id", "project_id", "scope", "asset"],
                condition=Q(is_deleted=False),
                name="uq_dms_qc_req_org_project_scope_asset_active",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.project_id} / {self.scope} / asset={self.asset_id}"

    @property
    def shortage(self) -> int:
        if self.minimum_required is None:
            return 0
        return max(int(self.minimum_required) - int(self.actual_available), 0)

    def clean(self) -> None:
        if self.minimum_required is not None and self.minimum_required < 0:
            raise ValidationError({"minimum_required": "Cannot be negative."})
        if self.actual_available is not None and self.actual_available < 0:
            raise ValidationError({"actual_available": "Cannot be negative."})


# ============================================================================
# New architecture: QC Asset Template + Entry
# ============================================================================


class QCAssetTemplate(TimeStampedModel):
    """
    Backend-defined QC rows shown in the register.
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    is_global = models.BooleanField(default=True, db_index=True)
    scope = models.CharField(
        max_length=64,
        choices=ManpowerScope.choices,
        blank=True,
        null=True,
        db_index=True,
        help_text="Optional scope filter; blank means all scopes.",
    )
    code = models.CharField(max_length=64)
    serial_no = models.PositiveIntegerField(default=1)
    description = models.CharField(max_length=255)
    minimum_number = models.CharField(max_length=128, blank=True, default="")
    remarks_hint = models.CharField(max_length=255, blank=True, default="")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_templates_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_templates_updated",
    )

    class Meta:
        db_table = "dms_qc_asset_template"
        ordering = ["display_order", "serial_no", "id"]
        indexes = [
            models.Index(fields=["scope", "is_active", "display_order"]),
            models.Index(fields=["org_id", "scope", "is_active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "code"],
                condition=Q(
                    is_global=True,
                    org_id__isnull=True,
                ),
                name="uq_dms_qc_template_global_scope_code",
            ),
            models.UniqueConstraint(
                fields=["org_id", "scope", "code"],
                condition=Q(
                    is_global=False,
                    org_id__isnull=False,
                ),
                name="uq_dms_qc_template_org_scope_code",
            ),
        ]

    def clean(self) -> None:
        has_org = bool(str(self.org_id or "").strip())
        if self.is_global and has_org:
            raise ValidationError({"org_id": "Global templates cannot have org_id."})
        if not self.is_global and not has_org:
            raise ValidationError({"org_id": "Organization template must set org_id."})
        if not str(self.code or "").strip():
            raise ValidationError({"code": "Code is required."})

    def __str__(self) -> str:
        return f"{self.code} / {self.description}"


class QCAssetEntry(TimeStampedModel):
    """
    User-entered values only. ``template`` set → description/minimum from template;
    ``template`` null → ad-hoc row using ``description_label`` / ``minimum_number_text``.
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, db_index=True)
    project_id = models.CharField(max_length=64, db_index=True)
    template = models.ForeignKey(
        QCAssetTemplate,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entries",
    )
    description_label = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Ad-hoc row: description when template is null.",
    )
    minimum_number_text = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Ad-hoc row: minimum number text when template is null.",
    )
    actual_count = models.IntegerField(null=True, blank=True)
    remark = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_entries_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_qc_asset_entries_updated",
    )

    class Meta:
        db_table = "dms_qc_asset_entry"
        ordering = ["project_id", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["project_id", "template"],
                condition=Q(template__isnull=False),
                name="uq_dms_qc_entry_project_template_when_set",
            )
        ]

    def clean(self) -> None:
        if self.actual_count is not None and self.actual_count < 0:
            raise ValidationError({"actual_count": "Actual count cannot be negative."})

    def __str__(self) -> str:
        if self.template_id:
            return f"{self.project_id} / template={self.template_id}"
        return f"{self.project_id} / ad-hoc id={self.pk}"
