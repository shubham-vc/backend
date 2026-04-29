"""
Registers & Box Files — per-project manual register rows with optional attachments.

Rows are scoped to a DMS folder (``folder_kind=box_file_register``), project, and register type
(Quality vs HSE). Attachments support future View/Download flows in the UI.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from .models import Folder, validate_file_size_10mb


class BoxFileRegisterType(models.TextChoices):
    QUALITY = "quality", "Quality"
    HSE = "hse", "HSE"


class BoxFileRegisterRow(models.Model):
    """
    One line on the box-file master list (name of file, file no., volumes, remarks).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="box_file_register_rows_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="box_file_register_rows_updated",
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.CASCADE,
        related_name="box_file_register_rows",
        help_text="Must be a folder with folder_kind=box_file_register.",
    )
    org_id = models.CharField(
        max_length=64,
        db_index=True,
        blank=True,
        default="",
        help_text="Organization ID from organization service.",
    )
    project_id = models.CharField(
        max_length=64,
        db_index=True,
        help_text="Project UUID string from the projects service (same as other DMS registers).",
    )
    register_type = models.CharField(
        max_length=16,
        choices=BoxFileRegisterType.choices,
        db_index=True,
    )
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    file_name = models.CharField(max_length=500, blank=True, default="")
    file_no = models.CharField(max_length=128, blank=True, default="")
    remarks = models.TextField(blank=True, default="")
    volumes = models.JSONField(
        default=list,
        help_text='List of volume labels, e.g. ["1","2"].',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["register_type", "sort_order", "created_at", "id"]
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(
                fields=["folder", "org_id", "project_id", "register_type", "sort_order"]
            ),
            models.Index(fields=["created_by", "folder", "project_id"]),
        ]

    def __str__(self):
        return f"{self.register_type} {self.file_name or self.id}"


class BoxFileRowAttachment(models.Model):
    """File linked to a single register row (View/Download in UI)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="box_file_row_attachments_created",
    )
    row = models.ForeignKey(
        BoxFileRegisterRow,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to="dms/box_file_attachments/%Y/%m/%d/",
        validators=[validate_file_size_10mb],
    )
    original_filename = models.CharField(max_length=255)
    size = models.BigIntegerField()
    content_type = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["row"]),
            models.Index(fields=["created_by", "row"]),
        ]

    def save(self, *args, **kwargs):
        if self.file and not self.size:
            self.size = self.file.size
        super().save(*args, **kwargs)

    def __str__(self):
        return self.original_filename or str(self.id)


def folder_accepts_box_file_register(folder) -> bool:
    """
    True for ``box_file_register``, or for ``minimum_manpower`` folders whose name looks like
    a Registers & Box Files root (mis-tagged). Real “Minimum Manpower” names do not match.
    """
    if folder is None:
        return False
    k = folder.folder_kind
    if k == Folder.FolderKind.BOX_FILE_REGISTER:
        return True
    if k != Folder.FolderKind.MINIMUM_MANPOWER:
        return False
    n = " ".join(str(folder.name or "").lower().split())
    return "register" in n and "box" in n and "file" in n
