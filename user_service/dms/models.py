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
        BOX_FILE_REGISTER = "box_file_register", "Registers & box files"

    name = models.CharField(max_length=255)
    folder_kind = models.CharField(
        max_length=48,
        choices=FolderKind.choices,
        default=FolderKind.GENERIC,
        db_index=True,
        help_text="Frontend rendering hint for special folder behavior.",
    )
    can_upload_files = models.BooleanField(
        default=False,
        help_text="If enabled, folder view shows direct upload action in DMS UI.",
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
        db_index=True,  # index requirement
    )

    class Meta:
        indexes = [
            models.Index(fields=["parent"]),
            models.Index(fields=["created_by", "parent"]),
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Document(BaseModel):
    name = models.CharField(max_length=255)  # REQUIRED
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
            models.Index(fields=["folder"]),
            models.Index(fields=["created_by", "folder"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.ref_no} - {self.name}"


class DocumentFile(BaseModel):
    name = models.CharField(max_length=255)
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

    # user asked uploaded_at
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["folder"]),
            models.Index(fields=["created_by", "folder"]),
        ]
        ordering = ["-uploaded_at"]

    def save(self, *args, **kwargs):
        if self.file and not self.size:
            self.size = self.file.size
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Draft(BaseModel):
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
            models.Index(fields=["created_at"]),
            models.Index(fields=["created_by", "created_at"]),
        ]
        ordering = ["-created_at"]

    def is_expired(self):
        return timezone.now() > self.created_at + timedelta(hours=24)

    def __str__(self):
        return f"Draft {self.id}"


# Resource register module (template + transactional entries).
from .manpower_models import MinimumManpowerEntry, MinimumManpowerTemplate  # noqa: E402, F401
from .qc_asset_models import QCAssetEntry, QCAssetTemplate  # noqa: E402, F401
from .construction_programs_models import (  # noqa: E402, F401
    MeetingType,
    MinutesOfMeeting,
    MinutesOfMeetingAttachment,
)
from .box_file_models import BoxFileRegisterRow, BoxFileRowAttachment  # noqa: E402, F401
