from django.db import models

# Create your models here.
from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class WIRStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PENDING = "PENDING", "Pending (forwarded)"
    UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
    COMPLETED = "COMPLETED", "Completed"
    CLOSED = "CLOSED", "Closed"


class WIRDecision(models.TextChoices):
    NONE = "NONE", "None"
    A = "A", "Proceed With Works"
    B = "B", "Proceed With Works As Noted Above"
    C = "C", "Revise And Re-Submit"
    D = "D", "Rejected"


class WIRAttachmentCategory(models.TextChoices):
    KEY_PLAN = "KEY_PLAN", "Area marked in Key Plan"
    CHECKLIST = "CHECKLIST", "Checklist of the Activity"
    CLEARANCE = "CLEARANCE", "MEP / Interface / Area Clearance Form"
    DRAWING = "DRAWING", "GFC/Shop Drawing"
    OTHER = "OTHER", "Other Documents"


class WorkInspectionRequest(TimeStampedModel):
    # scope
    project_id = models.IntegerField()
    client_id = models.BigIntegerField(null=True, blank=True)

    # header fields (from format)
    date_of_submission = models.DateField(null=True, blank=True)
    inspection_request_no = models.CharField(max_length=120, blank=True)

    date_of_inspection = models.DateField(null=True, blank=True)
    time_of_inspection = models.CharField(max_length=50, blank=True)

    description_of_work = models.TextField(blank=True)
    # tick-box style list (unknown options in excel object, so keep flexible)
    work_types = models.JSONField(default=list, blank=True)

    location_gridlines = models.CharField(max_length=255, blank=True)
    zone_area = models.CharField(max_length=255, blank=True)
    approved_wms_ref_no = models.CharField(max_length=255, blank=True)
    element = models.CharField(max_length=255, blank=True)

    # attachments checkboxes + other text
    att_key_plan = models.BooleanField(default=False)
    att_checklist = models.BooleanField(default=False)
    att_clearance = models.BooleanField(default=False)
    att_drawing = models.BooleanField(default=False)
    att_other = models.BooleanField(default=False)
    att_other_text = models.CharField(max_length=255, blank=True)

    project_display_name = models.CharField(max_length=255, blank=True)
    wir_title = models.CharField(max_length=255, blank=True, default="WORK INSPECTION REQUEST (WIR)")
    # workflow ownership
    client_logo = models.ImageField(upload_to="wir_logos/client/", null=True, blank=True)
    pmc_logo = models.ImageField(upload_to="wir_logos/pmc/", null=True, blank=True)
    contractor_logo = models.ImageField(upload_to="wir_logos/contractor/", null=True, blank=True)

    # ✅ optional header text (if you want)
    client_name = models.CharField(max_length=255, blank=True)
    client_subtitle = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="wir_created",
    )
    current_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="wir_assigned",
    )

    status = models.CharField(max_length=20, choices=WIRStatus.choices, default=WIRStatus.DRAFT)
    decision = models.CharField(max_length=10, choices=WIRDecision.choices, default=WIRDecision.NONE)

    # consultant / inspector response section
    consultant_comments = models.TextField(blank=True)

    # signatures (only 2 as you said)
    contractor_rep_name = models.CharField(max_length=255, blank=True)
    contractor_rep_sign = models.ImageField(upload_to="wir_signatures/contractor/", null=True, blank=True)
    contractor_rep_sign_date = models.DateTimeField(null=True, blank=True)

    inspector_name = models.CharField(max_length=255, blank=True)
    inspector_sign = models.ImageField(upload_to="wir_signatures/inspector/", null=True, blank=True)
    inspector_sign_date = models.DateTimeField(null=True, blank=True)

    # future-proof
    extra_data = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"WIR {self.inspection_request_no or self.id} (Project {self.project_id})"


class WIRWorkflowAction(TimeStampedModel):
    class ActionType(models.TextChoices):
        FORWARDED = "FORWARDED", "Forwarded"
        DECIDED = "DECIDED", "Decision Submitted"
        COMMENTED = "COMMENTED", "Commented"
        REVERTED = "REVERTED", "Reverted"   # ✅ NEW

    wir = models.ForeignKey(
        WorkInspectionRequest,
        on_delete=models.CASCADE,
        related_name="actions",
    )
    action = models.CharField(max_length=20, choices=ActionType.choices)

    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="wir_actions_from",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="wir_actions_to",
    )

    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)

    previous_decision = models.CharField(max_length=10, blank=True)
    new_decision = models.CharField(max_length=10, blank=True)

    comment = models.TextField(blank=True)

    def __str__(self):
        return f"{self.action} on WIR {self.wir_id} by {self.from_user_id}"


class WIRAttachment(TimeStampedModel):
    wir = models.ForeignKey(
        WorkInspectionRequest,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    category = models.CharField(max_length=30, choices=WIRAttachmentCategory.choices)
    file = models.FileField(upload_to="wir_attachments/")
    name = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name or f"Attachment #{self.id} for WIR {self.wir_id}"
