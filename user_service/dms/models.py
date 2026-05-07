from django.db import models

import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def validate_file_size_10mb(file_obj):
    max_size = 10 * 1024 * 1024  # 10MB
    if file_obj.size > max_size:
        raise ValidationError("File size must be <= 10MB.")


class BaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="%(class)s_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Folder(BaseModel):
    class FolderKind(models.TextChoices):
        GENERIC = "generic", "Generic"
        MINIMUM_MANPOWER = "minimum_manpower", "Minimum manpower"
        QC_ASSETS = "qc_assets", "QC assets"
        COMMUNICATION_MATRIX = "communication_matrix", "Communication matrix"
        ESCALATION_MATRIX = "escalation_matrix", "Escalation matrix"
        BOX_FILE_REGISTER = "box_file_register", "Registers & box files"

    class ProjectCategory(models.TextChoices):
        BOTH = "both", "Both"
        GREENFIELD = "greenfield", "Greenfield"
        BROWNFIELD = "brownfield", "Brownfield"

    org_id = models.CharField(
        max_length=64,
        db_index=True,
        blank=True,
        default="",
        help_text="Organization UUID/string from organization service.",
    )

    project_id = models.CharField(
        max_length=64,
        db_index=True,
        blank=True,
        default="",
        help_text="Blank means organization-level reusable folder. Filled only for project-specific custom folder.",
    )

    project_category = models.CharField(
        max_length=20,
        choices=ProjectCategory.choices,
        default=ProjectCategory.BOTH,
        db_index=True,
        help_text="Folder applicability: greenfield, brownfield, or both.",
    )

    name = models.CharField(max_length=255)
    sequence_no = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Legacy/default sequence. Use category-specific sequence fields for display ordering.",
    )

    greenfield_sequence_no = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Folder order when selected project is Greenfield.",
    )

    brownfield_sequence_no = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Folder order when selected project is Brownfield.",
    )
    
    folder_kind = models.CharField(
        max_length=48,
        choices=FolderKind.choices,
        default=FolderKind.GENERIC,
        db_index=True,
    )
    can_upload_files = models.BooleanField(default=False)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
        db_index=True,
    )


    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "parent"]),
            models.Index(fields=["org_id", "project_id", "project_category"]),
            models.Index(fields=["org_id", "project_id", "project_category", "greenfield_sequence_no"]),
            models.Index(fields=["org_id", "project_id", "project_category", "brownfield_sequence_no"]),
            models.Index(fields=["parent", "sequence_no", "name"]),
        ]
        ordering = ["sequence_no", "name"]

    def __str__(self):
        return self.name


class Document(BaseModel):
    name = models.CharField(max_length=255)  # REQUIRED
    org_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    project_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    ref_no = models.CharField(max_length=255, unique=True)
    project_name = models.CharField(max_length=255, blank=True, default="")
    folder = models.ForeignKey(
        Folder,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,  # keep unfiled if folder removed
        related_name="documents",
        db_index=True,  # index requirement
    )

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "folder"]),
            models.Index(fields=["folder"]),
            models.Index(fields=["created_by", "folder"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.ref_no} - {self.name}"


class DocumentFile(BaseModel):
    name = models.CharField(max_length=255)
    org_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    project_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    file = models.FileField(
        upload_to="documents/%Y/%m/%d/",
        validators=[validate_file_size_10mb],
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.CASCADE,
        related_name="files",
        db_index=True,  # index requirement
    )
    size = models.BigIntegerField()
    
    
    class ConversionStatus(models.TextChoices):
        NOT_REQUIRED = "not_required", "Not required"
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    extension = models.CharField(
        max_length=16,
        blank=True,
        default="",
        db_index=True,
        help_text="Lowercase file extension without dot, e.g. pdf/xlsx/csv.",
    )

    mime_type = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Uploaded file MIME/content type.",
    )

    google_drive_file_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        db_index=True,
    )

    google_sheet_url = models.URLField(
        max_length=2048,
        blank=True,
        default="",
    )

    google_mime_type = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    conversion_status = models.CharField(
        max_length=24,
        choices=ConversionStatus.choices,
        default=ConversionStatus.NOT_REQUIRED,
        db_index=True,
    )

    conversion_error = models.TextField(
        blank=True,
        default="",
    )

    conversion_started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    converted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    conversion_attempts = models.PositiveIntegerField(default=0)
    

    # user asked uploaded_at
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "folder"]),
            models.Index(fields=["folder"]),
            models.Index(fields=["created_by", "folder"]),
            models.Index(fields=["conversion_status"]),
            models.Index(fields=["extension"]),
        ]
        ordering = ["uploaded_at", "id"]

    def save(self, *args, **kwargs):
        if self.file and not self.size:
            self.size = self.file.size
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Draft(BaseModel):
    org_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    project_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    form_data = models.JSONField()
    folder = models.ForeignKey(
        Folder,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="drafts",
    )

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["created_by", "created_at"]),
        ]

        ordering = ["-created_at"]

    def is_expired(self):
        return timezone.now() > self.created_at + timedelta(hours=24)

    def __str__(self):
        return f"Draft {self.id}"


# Resource register module (template + transactional entries).
from .manpower_models import (
    MinimumManpowerEntry,
    MinimumManpowerTemplate,
)  # noqa: E402, F401
from .qc_asset_models import QCAssetEntry, QCAssetTemplate  # noqa: E402, F401
from .construction_programs_models import (  # noqa: E402, F401
    MeetingType,
    MinutesOfMeeting,
    MinutesOfMeetingAttachment,
)
from .box_file_models import (
    BoxFileRegisterRow,
    BoxFileRowAttachment,
)  # noqa: E402, F401
