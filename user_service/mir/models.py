from django.db import models

# Create your models here.
# mir/models.py

from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    """Common created_at / updated_at fields."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class MaterialInspectionRequest(TimeStampedModel):
    """
    General MIR form – modular, koi bhi dekh sakta + fill kar sakta.
    Toggle: inhouse / contractor
    Forward dropdown: kis user ko forward kia hai.
    """

    class SourceType(models.TextChoices):
        INHOUSE = "INHOUSE", "In-house"
        CONTRACTOR = "CONTRACTOR", "Contractor"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING = "PENDING", "Pending (created & forwarded)"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        CLOSED = "CLOSED", "Closed"

    # ------------ Basic / header fields (from MIR form) ------------

    project_id = models.IntegerField()  # Project microservice ka ID
    
    mir_number = models.CharField(max_length=50, blank=True)  # "MIR No"
    date = models.DateField(null=True, blank=True)            # "Date"

    location = models.CharField(max_length=255, blank=True)   # Location field on form
    logo = models.ImageField(
        upload_to="mir_logos/",
        null=True,
        blank=True,
        help_text="Optional logo to display on MIR PDF header (top-right).",
    )

    ims_title = models.CharField(
        max_length=255,
        blank=True,
        default="INTEGRATED MANAGEMENT SYSTEM",
        help_text="Top heading on MIR PDF.",
    )

    report_title = models.CharField(
        max_length=255,
        blank=True,
        default="MATERIAL INSPECTION REPORT",
        help_text="Report title on MIR PDF.",
    )


    company_name = models.CharField(
        max_length=255,
        blank=True,
        default="ARKADE DEVELOPERS LTD",
        help_text="Company name shown below report title.",
    )


    # Inhouse vs Contractor toggle
    source_type = models.CharField(
        max_length=20,
        choices=SourceType.choices,
        default=SourceType.CONTRACTOR,
    )

    # Kisne banaya
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mir_created",
    )

    # Abhi currently kiske court me hai (jis user ko last forward hua)
    current_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mir_assigned",
    )

    # Status of the whole MIR
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    # ------------ Material related fields (from pdf) ------------

    manufacturer_name = models.CharField(max_length=255, blank=True)
    certificate_no = models.CharField(max_length=100, blank=True)
    certificate_date = models.DateField(null=True, blank=True)

    material_id = models.CharField(max_length=100, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    material_specification = models.TextField(blank=True)
    material_description = models.TextField(blank=True)
    material_unique_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="Unique ID / Serial / Type",
    )

    supplier_qc_report_no = models.CharField(
        max_length=100,
        blank=True,
        help_text="Supplier internal quality inspection report no",
    )
    supplier_qc_report_date = models.DateField(null=True, blank=True)

    details_of_inspection = models.TextField(blank=True)

    # Quantity + result
    total_qty = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )


    min_qty = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Minimum expected / allowed quantity for this MIR",
    )



    max_qty = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Maximum expected / allowed quantity for this MIR",
    )


    stc_parameter_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Name of parameter for Supplier Test Certificate section",
    )


    accepted_qty = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    rejected_qty = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    rejection_reason = models.TextField(blank=True)

    visual_test_result = models.TextField(blank=True)
    criteria_test_result = models.TextField(blank=True)

    process_compatibility_test = models.TextField(
        blank=True,
        help_text="Test for in-process compatibility"
    )

    other_required_tests = models.TextField(
        blank=True,
        help_text="Other tests required to comply and application"
    )



    # As per Supplier Test Certificate
    stc_min_limit = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Min. limit as per Supplier Test Certificate",
    )
    stc_max_limit = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Max. limit as per Supplier Test Certificate",
    )
    stc_doc_reference = models.CharField(
        max_length=255,
        blank=True,
        help_text="Document reference for Supplier Test Certificate",
    )

    # As per Actual Inspection
    inspection_min_limit = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Min. limit as per actual inspection requirement",
    )
    inspection_max_limit = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Max. limit as per actual inspection requirement",
    )
    inspection_actual_value = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Actual inspected value",
    )
    inspection_doc_reference = models.CharField(
        max_length=255,
        blank=True,
        help_text="Document reference for actual inspection",
    )









    # ------------ Modular / extra fields (for future) ------------

    # Yaha koi bhi naya frontend field as key-value json store kar sakte ho
    # e.g. {"gate_entry_no": "...", "truck_no": "..."}
    extra_data = models.JSONField(default=dict, blank=True)

    # ------------ Digital signatures (Store / QC / Project Incharge) ------------

    # Store Team
    store_team_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Store team person name who approved",
    )
    store_team_sign = models.ImageField(
        upload_to="mir_signatures/store/",
        null=True,
        blank=True,
        help_text="Digital signature image for store team",
    )
    store_team_sign_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When store team signed",
    )

    # QC Team
    qc_team_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="QC team person name who approved",
    )
    qc_team_sign = models.ImageField(
        upload_to="mir_signatures/qc/",
        null=True,
        blank=True,
        help_text="Digital signature image for QC team",
    )
    qc_team_sign_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When QC team signed",
    )

    # Project Incharge
    project_incharge_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Project incharge name",
    )
    project_incharge_sign = models.ImageField(
        upload_to="mir_signatures/project_incharge/",
        null=True,
        blank=True,
        help_text="Digital signature image for project incharge",
    )
    project_incharge_sign_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When project incharge signed",
    )

    def __str__(self):
        return f"MIR {self.mir_number or self.id} (Project {self.project_id})"


class MIRWorkflowAction(TimeStampedModel):
    """
    Accept / Reject / Forward ka complete history.

    Har baar jab koi user:
      - MIR ko kisi ko forward kare
      - Accept kare
      - Reject kare
    tab ek row yaha create hoga.
    """

    class ActionType(models.TextChoices):
        FORWARDED = "FORWARDED", "Forwarded"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        COMMENTED = "COMMENTED", "Commented"

    mir = models.ForeignKey(
        MaterialInspectionRequest,
        on_delete=models.CASCADE,
        related_name="actions",
    )

    action = models.CharField(
        max_length=20,
        choices=ActionType.choices,
    )

    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mir_actions_from",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mir_actions_to",
    )

    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)

    comment = models.TextField(blank=True)

    def __str__(self):
        return f"{self.action} on MIR {self.mir_id} by {self.from_user_id}"





class MIRMaterialImage(TimeStampedModel):
    mir = models.ForeignKey(
        MaterialInspectionRequest,
        on_delete=models.CASCADE,
        related_name="material_images",
    )
    image = models.ImageField(upload_to="mir_materials/")
    caption = models.CharField(max_length=255, blank=True)







class MIRAttachment(TimeStampedModel):
    """
    Generic files/docs attached with MIR
    (TC, test report, challan, invoice, etc.)
    """
    mir = models.ForeignKey(
        MaterialInspectionRequest,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(upload_to="mir_attachments/")
    name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Display name for this attachment",
    )
    description = models.TextField(
        blank=True,
        help_text="Optional note like 'Lab TC report', 'Invoice PDF', etc.",
    )

    def __str__(self):
        return self.name or f"Attachment #{self.id} for MIR {self.mir_id}"
