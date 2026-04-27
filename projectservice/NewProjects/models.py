from django.db import models
from django.core.exceptions import ValidationError


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Project(TimeStampedModel):
    class ProjectCategory(models.TextChoices):
        GREENFIELD = "greenfield", "Greenfield"
        BROWNFIELD = "brownfield", "Brownfield"

    class ProjectStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On hold"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"

    name = models.CharField(max_length=150)

    # External service IDs
    organization_id = models.IntegerField(db_index=True)
    company_id = models.IntegerField(null=True, blank=True, db_index=True)
    entity_id = models.IntegerField(null=True, blank=True, db_index=True)

    project_category = models.CharField(
        max_length=20,
        choices=ProjectCategory.choices,
        default=ProjectCategory.GREENFIELD,
        db_index=True,
        help_text="Used by DMS to decide Greenfield/Brownfield folder structure.",
    )

    image = models.ImageField(
        upload_to="new_project_images/",
        default="project_images/Project.png",
        blank=True,
    )

    description = models.TextField(blank=True, default="")

    # Existing project flags, keeping compatibility
    skip_supervisory = models.BooleanField(default=False)
    checklist_repository = models.BooleanField(default=False)
    maker_to_checker = models.BooleanField(default=False)

    status = models.CharField(
        max_length=20,
        choices=ProjectStatus.choices,
        default=ProjectStatus.DRAFT,
        db_index=True,
    )

    is_active = models.BooleanField(default=True, db_index=True)

    # For now keep integer because user service is separate
    created_by = models.IntegerField(db_index=True)
    updated_by = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "newprojects_project"
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(fields=["organization_id", "status"]),
            models.Index(fields=["organization_id", "project_category"]),
            models.Index(fields=["created_by", "is_active"]),
            models.Index(fields=["organization_id", "company_id", "entity_id"]),
        ]

    def clean(self):
        owners = [self.organization_id, self.company_id, self.entity_id]
        if sum(bool(owner) for owner in owners) < 1:
            raise ValidationError(
                "At least one of organization_id, company_id, or entity_id must be set."
            )

    def __str__(self):
        return f"{self.name} ({self.project_category})"
