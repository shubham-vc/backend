"""
Manpower domain models: position master data and per-project requirements.

`org_id` and `project_id` are intentionally plain fields (CharField) so this app can
integrate with external org/project services without tight FK coupling. You can
later swap these to ForeignKey with a managed migration once local tables exist.
"""

from __future__ import annotations

import re
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.text import slugify


class TimeStampedModel(models.Model):
    """Reusable created/updated timestamps for audit-friendly rows."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ManpowerScope(models.TextChoices):
    """Work-scope values aligned with the frontend dropdown."""

    CIVIL = "Civil", "Civil"
    STRUCTURE = "Structure", "Structure"
    MEP = "MEP", "MEP"
    FINISHING = "Finishing", "Finishing"
    EXTERNAL_WORKS = "External works", "External works"
    GENERAL = "General", "General"


class ManpowerRequirementStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    OPEN = "open", "Open"
    FULFILLED = "fulfilled", "Fulfilled"
    CLOSED = "closed", "Closed"


class ManpowerApprovalStatus(models.TextChoices):
    """
    Placeholder workflow for approvals. Extend with real transitions when
    business rules are finalized.
    """

    NOT_APPLICABLE = "not_applicable", "Not applicable"
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


def validate_min_experience(value: Decimal) -> None:
    if value < 0:
        raise ValidationError("Minimum experience cannot be negative.")


class PositionMaster(TimeStampedModel):
    """
    Reusable job titles / roles for manpower planning.

    Use PROTECT on ManpowerRequirement.position so master rows cannot be deleted
    while still referenced; deactivate with is_active instead.
    """

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=64, blank=True, db_index=True)
    description = models.TextField(blank=True, default="")
    org_id = models.CharField(
        max_length=64,
        db_index=True,
        blank=True,
        null=True,
        help_text="Optional. Leave empty for system-wide catalog positions (is_global).",
    )
    project_id = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        db_index=True,
        help_text="When set, position applies to this project; null for org-wide templates.",
    )
    is_global = models.BooleanField(
        default=False,
        help_text="If true, position is intended for use across projects in the org.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_position_masters_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_position_masters_updated",
    )

    class Meta:
        db_table = "dms_position_master"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["org_id", "is_active"]),
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "is_deleted", "name"]),
        ]
        constraints = [
            # System catalog: no org, no project, global — one row per name.
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(
                    org_id__isnull=True,
                    project_id__isnull=True,
                    is_global=True,
                    is_deleted=False,
                ),
                name="uq_dms_position_system_catalog_name",
            ),
            # Org-wide template: org set, no project — one name per org.
            models.UniqueConstraint(
                fields=["org_id", "name"],
                condition=Q(
                    org_id__isnull=False,
                    project_id__isnull=True,
                    is_deleted=False,
                ),
                name="uq_dms_position_org_name_global_row",
            ),
            # Project-specific rows.
            models.UniqueConstraint(
                fields=["org_id", "project_id", "name"],
                condition=Q(project_id__isnull=False, is_deleted=False),
                name="uq_dms_position_org_project_name",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code or 'no-code'})"

    def clean(self) -> None:
        if self.is_deleted:
            return
        if self.is_global and self.project_id:
            raise ValidationError(
                {"project_id": "Global positions must not be tied to a single project."}
            )
        has_org = self.org_id is not None and str(self.org_id).strip() != ""
        if self.is_global:
            if self.project_id:
                raise ValidationError(
                    {"project_id": "Global positions must not be tied to a single project."}
                )
            return
        if not has_org:
            raise ValidationError(
                {"org_id": "Project-specific positions require org_id."}
            )
        if not (self.project_id and str(self.project_id).strip()):
            raise ValidationError(
                {"project_id": "Non-global positions must set project_id."}
            )

    def _ensure_code(self) -> None:
        base = slugify(self.name)[:50] or "position"
        base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-") or "position"
        candidate = base
        n = 1
        if self.org_id is not None and str(self.org_id).strip() != "":
            qs = PositionMaster.objects.filter(org_id=self.org_id)
        else:
            qs = PositionMaster.objects.filter(
                Q(org_id__isnull=True) | Q(org_id="")
            )
        if self.project_id:
            qs = qs.filter(project_id=self.project_id)
        else:
            qs = qs.filter(project_id__isnull=True)
        while qs.filter(code=candidate).exclude(pk=self.pk).exists():
            n += 1
            suffix = f"-{n}"
            candidate = f"{base[: 50 - len(suffix)]}{suffix}"
        self.code = candidate

    def save(self, *args, **kwargs):
        if not (self.code and str(self.code).strip()):
            self._ensure_code()
        super().save(*args, **kwargs)


class ActualDeployLegend(models.TextChoices):
    B = "B", "From Beginning"
    P = "P", "Progressive"
    S = "S", "Shared Resource"


class ManpowerRequirement(TimeStampedModel):
    """
    One row = one position requirement for a project + scope combination.

    Uniqueness (when not soft-deleted) is enforced at DB level on
    org_id + project_id + scope + position to prevent duplicate lines.
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, db_index=True)
    project_id = models.CharField(max_length=64, db_index=True)
    position = models.ForeignKey(
        PositionMaster,
        on_delete=models.PROTECT,
        related_name="manpower_requirements",
    )
    scope = models.CharField(max_length=64, choices=ManpowerScope.choices)
    min_experience = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Free text (e.g. '>3', '5 years', '3').",
    )
    number_required = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Free text or digits (e.g. '2', 'As per BOQ').",
    )
    # actual_deploy = models.CharField(
    #     max_length=128,
    #     blank=True,
    #     default="",
    #     help_text="Free text or digits.",
    # )
    actual_deploy = models.CharField(
        max_length=1,
        choices=ActualDeployLegend.choices,
        blank=True,
        default="",
        help_text="Legend: B = From Beginning, P = Progressive, S = Shared Resource.",
    )
    remark = models.TextField(blank=True, default="")
    required_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=32,
        choices=ManpowerRequirementStatus.choices,
        default=ManpowerRequirementStatus.DRAFT,
        db_index=True,
    )
    approval_status = models.CharField(
        max_length=32,
        choices=ManpowerApprovalStatus.choices,
        default=ManpowerApprovalStatus.NOT_APPLICABLE,
        db_index=True,
        help_text="Placeholder for future approval workflows.",
    )

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_manpower_requirements_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_manpower_requirements_updated",
    )

    class Meta:
        db_table = "dms_manpower_requirement"
        ordering = ["project_id", "scope", "created_at", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "scope"]),
            models.Index(fields=["project_id", "status"]),
            models.Index(fields=["org_id", "is_deleted", "status"]),
        ]
        constraints = [
            # One active row per position per project (scope is descriptive only for that row).
            models.UniqueConstraint(
                fields=["org_id", "project_id", "position"],
                condition=Q(is_deleted=False),
                name="uq_dms_manpower_org_project_position_active",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.project_id} / {self.scope} / {self.position_id}"

    @staticmethod
    def _digits_int(value) -> int:
        """Best-effort integer from text (digits only) for shortage display."""
        digits = "".join(c for c in str(value or "") if c.isdigit())
        return int(digits) if digits else 0

    @property
    def shortage(self) -> int:
        """
        Headcount gap from digit runs in ``number_required`` minus deploy count when
        ``actual_deploy`` holds digits. For deployment legend B/P/S, count-based gap
        is not defined — returns 0.
        """
        req = self._digits_int(self.number_required)
        ad_raw = str(self.actual_deploy or "").strip()
        if ad_raw in (
            ActualDeployLegend.B,
            ActualDeployLegend.P,
            ActualDeployLegend.S,
        ):
            return 0
        return max(req - self._digits_int(ad_raw), 0)

    # def clean(self) -> None:
    #     for fname in ("min_experience", "number_required", "actual_deploy"):
    #         val = getattr(self, fname, "") or ""
    #         if len(str(val)) > 128:
    #             raise ValidationError({fname: "Maximum length is 128 characters."})
    
    def clean(self) -> None:
        for fname in ("min_experience", "number_required"):
            val = getattr(self, fname, "") or ""
            if len(str(val)) > 128:
                raise ValidationError({fname: "Maximum length is 128 characters."})

        if self.actual_deploy and self.actual_deploy not in {
            ActualDeployLegend.B,
            ActualDeployLegend.P,
            ActualDeployLegend.S,
        }:
            raise ValidationError(
                {"actual_deploy": "Actual deploy must be one of B, P, or S."}
            )


# ============================================================================
# New architecture: Minimum Manpower Template + Entry
# ============================================================================


class MinimumManpowerTemplate(TimeStampedModel):
    """
    Backend-defined rows shown in the register.
    - Global rows: is_global=True and org_id is empty
    - Org rows: is_global=False and org_id is set
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    is_global = models.BooleanField(default=True, db_index=True)
    scope = models.CharField(
        max_length=64,
        choices=ManpowerScope.choices,
        default=ManpowerScope.GENERAL,
        db_index=True,
    )
    code = models.CharField(
        max_length=64,
        help_text="Unique business key for global/org override (e.g. SR_PROJECT_MANAGER).",
    )
    serial_no = models.PositiveIntegerField(default=1)
    position = models.CharField(max_length=255)
    min_experience_years = models.CharField(max_length=128, blank=True, default="")
    required_number = models.CharField(max_length=128, blank=True, default="")
    remarks_hint = models.CharField(max_length=255, blank=True, default="")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_minimum_manpower_templates_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_minimum_manpower_templates_updated",
    )

    class Meta:
        db_table = "dms_minimum_manpower_template"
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
                name="uq_dms_mmr_template_global_scope_code",
            ),
            models.UniqueConstraint(
                fields=["org_id", "scope", "code"],
                condition=Q(
                    is_global=False,
                    org_id__isnull=False,
                ),
                name="uq_dms_mmr_template_org_scope_code",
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
        return f"{self.scope} / {self.code} / {self.position}"


class MinimumManpowerEntry(TimeStampedModel):
    """
    User-entered values only. ``template`` set → columns come from template;
    ``template`` null → ad-hoc row; use ``position_label`` / ``min_experience_text`` / ``required_number_text``.
    """

    id = models.BigAutoField(primary_key=True)
    org_id = models.CharField(max_length=64, db_index=True)
    project_id = models.CharField(max_length=64, db_index=True)
    template = models.ForeignKey(
        MinimumManpowerTemplate,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entries",
    )
    position_label = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Ad-hoc row: position/title when template is null.",
    )
    min_experience_text = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Ad-hoc row: min experience when template is null.",
    )
    required_number_text = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Ad-hoc row: required headcount when template is null.",
    )
    deployment = models.CharField(
        max_length=1,
        choices=ActualDeployLegend.choices,
        blank=True,
        default="",
        help_text="Legend: B = From Beginning, P = Progressive, S = Shared Resource.",
    )
    actual_deployment = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Free-text actual deployment (counts, notes, etc.).",
    )
    remark = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_minimum_manpower_entries_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_minimum_manpower_entries_updated",
    )

    class Meta:
        db_table = "dms_minimum_manpower_entry"
        ordering = ["project_id", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["project_id", "template"],
                condition=Q(template__isnull=False),
                name="uq_dms_mmr_entry_project_template_when_set",
            )
        ]

    def clean(self) -> None:
        if self.deployment and self.deployment not in {
            ActualDeployLegend.B,
            ActualDeployLegend.P,
            ActualDeployLegend.S,
        }:
            raise ValidationError(
                {"deployment": "Deployment must be one of B, P, or S."}
            )

    def __str__(self) -> str:
        if self.template_id:
            return f"{self.project_id} / template={self.template_id}"
        return f"{self.project_id} / ad-hoc id={self.pk}"

