import secrets

from django.conf import settings
from django.db import models


class VendorStatus(models.TextChoices):
    INVITED = "invited", "Invited"
    ONBOARDING = "onboarding", "Onboarding"
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"


class VendorInvitationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    OPENED = "opened", "Opened"
    ACCEPTED = "accepted", "Accepted"
    EXPIRED = "expired", "Expired"
    REVOKED = "revoked", "Revoked"


def _default_invite_token():
    return secrets.token_urlsafe(32)


class Vendor(models.Model):
    email = models.EmailField(db_index=True)
    full_name = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    department = models.CharField(max_length=255, blank=True, default="")
    role = models.CharField(max_length=255, blank=True, default="")
    escalation_trigger = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=VendorStatus.choices,
        default=VendorStatus.INVITED,
        db_index=True,
    )
    project_id = models.CharField(max_length=32, db_index=True)
    organization_id = models.CharField(max_length=32, null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=False)
    onboarded_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vendors_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vendors_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email", "project_id"],
                name="vendor_unique_email_per_project",
            ),
        ]
        indexes = [
            models.Index(fields=["project_id", "status"], name="vendor_project_status_idx"),
            models.Index(fields=["email", "project_id"], name="vendor_email_project_idx"),
        ]

    def __str__(self):
        return f"{self.email} @ project {self.project_id}"


class VendorInvitation(models.Model):
    email = models.EmailField(db_index=True)
    project_id = models.CharField(max_length=32, db_index=True)
    organization_id = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        db_index=True,
        help_text="Owning org from project service; used to scope vendor data.",
    )
    token = models.CharField(max_length=64, unique=True, db_index=True, default=_default_invite_token)
    invitation_message = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=VendorInvitationStatus.choices,
        default=VendorInvitationStatus.PENDING,
        db_index=True,
    )
    expires_at = models.DateTimeField(db_index=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vendor_invitations_sent",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["email", "project_id"], name="vinv_email_project_idx"),
        ]

    def __str__(self):
        return f"Invite {self.email} → {self.project_id}"


class VendorCommunicationContact(models.Model):
    vendor = models.ForeignKey(
        Vendor,
        on_delete=models.CASCADE,
        related_name="communication_contacts",
    )
    name = models.CharField(max_length=255)
    position = models.CharField(max_length=255, blank=True, default="")
    escalation_level = models.CharField(
        max_length=8,
        default="E2",
        help_text="E2–E5 for CC contacts; E1 is the invited vendor (Vendor record).",
    )
    escalation_trigger = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Per-contact trigger (same scale as vendor escalation trigger).",
    )
    email = models.EmailField()
    phone = models.CharField(max_length=32)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.name} ({self.vendor_id})"
