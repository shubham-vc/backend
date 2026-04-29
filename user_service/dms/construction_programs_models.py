"""
Construction Programs — Minutes of Meeting (MOM) domain.

Schema is aligned with migration ``0015_construction_programs_mom``; attachments are stored
in ``MinutesOfMeetingAttachment`` with the same 10MB cap as other DMS uploads.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from .models import Folder, validate_file_size_10mb


class MeetingType(models.TextChoices):
    KICK_OFF = "kick_off", "Kick-Off"
    WEEKLY_PROGRESS_REVIEW = "weekly_progress_review", "Weekly Progress Review"
    WEEKLY_QHSE = "weekly_qhse", "Weekly QHSE"
    SAFETY_COMMITTEE_MEETING = "safety_committee_meeting", "Safety Committee Meeting"


class MinutesOfMeeting(models.Model):
    """
    One MOM record per submission; linked to the DMS folder (e.g. MOM under Construction Programs).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="%(class)s_created",
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.CASCADE,
        related_name="minutes_of_meeting_records",
        help_text="DMS folder this MOM belongs to (e.g. Construction Programs).",
    )
    org_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    project_id = models.CharField(max_length=64, db_index=True, blank=True, default="")
    meeting_type = models.CharField(
        max_length=64,
        choices=MeetingType.choices,
        db_index=True,
    )
    meeting_on = models.DateField(db_index=True)
    basic_tag = models.CharField(max_length=128, blank=True, default="")
    discussion_points = models.JSONField(
        default=list,
        help_text="List of discussion point objects (structure defined by client contract).",
    )
    attendees = models.JSONField(
        default=list,
        help_text="List of attendee objects (structure defined by client contract).",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dms_mom_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-meeting_on", "-created_at"]
        verbose_name = "Minutes of meeting"
        verbose_name_plural = "Minutes of meeting"
        indexes = [
            models.Index(fields=["org_id", "project_id"]),
            models.Index(fields=["org_id", "project_id", "folder"]),
            models.Index(fields=["folder", "-meeting_on"]),
            models.Index(fields=["created_by", "folder"]),
        ]

    def __str__(self):
        return f"{self.get_meeting_type_display()} @ {self.meeting_on}"


class MinutesOfMeetingAttachment(models.Model):
    """Files attached to a single MOM (multiple per record)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="%(class)s_created",
    )
    minutes_of_meeting = models.ForeignKey(
        MinutesOfMeeting,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to="dms/mom_attachments/%Y/%m/%d/",
        validators=[validate_file_size_10mb],
    )
    original_filename = models.CharField(max_length=255)
    size = models.BigIntegerField()
    content_type = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["minutes_of_meeting"]),
            models.Index(fields=["created_by", "minutes_of_meeting"]),
        ]

    def save(self, *args, **kwargs):
        if self.file and not self.size:
            self.size = self.file.size
        super().save(*args, **kwargs)

    def __str__(self):
        return self.original_filename or str(self.id)
