from django.db import models
from django.conf import settings


class FormTemplate(models.Model):
    """
    Logical form, e.g. "Onsite Registration Form", "KYC Form".
    Multiple versions (FormTemplateVersion) can exist for one template.
    """

    name = models.CharField(max_length=255)
    code = models.SlugField(
        max_length=100,
        unique=True,
        help_text="Unique code, e.g. ONSITE_REG, KYC_BASIC",
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    # optional multi-tenant metadata (IDs from other services)
    owner_org_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="ID of owning org/company from Org service",
    )

    current_version = models.PositiveIntegerField(
        default=1,
        help_text="Latest published version number",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_form_templates",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"] 

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class FormTemplateVersion(models.Model):
    """
    Specific version of a form.
    Holds the JSON schema with sections/rows/columns/blocks.
    """

    template = models.ForeignKey(
        FormTemplate,
        on_delete=models.CASCADE,
        related_name="versions",
    )
    version = models.PositiveIntegerField()
    schema = models.JSONField(
        help_text="Form layout + fields JSON schema",
    )

    title = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optional override title for this version",
    )

    is_published = models.BooleanField(default=False)
    is_default_for_new_responses = models.BooleanField(default=False)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_form_versions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("template", "version")
        ordering = ["template", "-version"]

    def __str__(self) -> str:
        return f"{self.template.code} v{self.version}"


class FormPack(models.Model):
    """
    Bundle / profile of forms, e.g. 'Residential Booking Pack',
    'Post-Sales Handover Pack', etc.
    """

    name = models.CharField(max_length=255)
    code = models.SlugField(
        max_length=100,
        unique=True,
        help_text="Unique code, e.g. RESI_BOOKING, POST_SALES_HANDOVER",
    )
    description = models.TextField(blank=True)

    # optional multi-tenant metadata
    owner_org_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Owning org/company ID (from Org service)",
    )
    client_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="If this pack is client-specific",
    )

    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_form_packs",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class FormPackItem(models.Model):
    """
    Single form inside a pack.
    We link to FormTemplate, aur runtime pe latest published/default version pick karenge.
    """

    pack = models.ForeignKey(
        FormPack,
        on_delete=models.CASCADE,
        related_name="items",
    )
    template = models.ForeignKey(
        FormTemplate,
        on_delete=models.PROTECT,
        related_name="pack_items",
    )

    # Business usage tag – same style as FormAssignment. Example:
    # 'BOOKING', 'KYC', 'ONSITE_REG', 'POST_SALES_HANDOVER'
    usage_type = models.CharField(
        max_length=100,
        blank=True,
        help_text="Usage tag for this form inside the pack (e.g. BOOKING, KYC)",
    )

    visible_to_roles = models.JSONField(
        default=list,
        blank=True,
        help_text="List of role codes allowed to see/use this form in this pack",
    )

    is_required = models.BooleanField(
        default=False,
        help_text="If true, form is mandatory for that project/profile",
    )

    sort_order = models.PositiveIntegerField(
        default=1,
        help_text="Order of the form inside the pack",
    )

    class Meta:
        ordering = ["pack", "sort_order", "id"]
        unique_together = ("pack", "template", "usage_type")

    def __str__(self) -> str:
        return f"{self.pack.code} -> {self.template.code} ({self.usage_type or '-'})"

"""

class FormAssignment(models.Model):
    Connects a specific form version to a client / project / module.
    e.g. Onsite Registration v1 -> Client X, Project Y, Usage: ONSITE_REG

    template_version = models.ForeignKey(
        FormTemplateVersion,
        on_delete=models.CASCADE,
        related_name="assignments",
    )

    source_pack = models.ForeignKey(
        FormPack,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="generated_assignments",
        help_text="If this assignment was created via a FormPack bulk apply",
    )

    # External IDs from other microservices (no FK cross-service)
    client_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Client/org ID from Org service",
    )
    project_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Project ID from Project service",
    )

    # Fully dynamic usage tag, no fixed choices
    usage_type = models.CharField(
        max_length=100,
        blank=True,
        help_text=(
            "Free usage tag, e.g. 'BOOKING', 'KYC', 'ONSITE_REGISTRATION', "
            "'POST_SALES_HANDOVER'"
        ),
    )

    visible_to_roles = models.JSONField(
        default=list,
        blank=True,
        help_text="List of role codes allowed to see/use this form",
    )

    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["client_id", "project_id", "usage_type"]),
            models.Index(fields=["project_id", "source_pack"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.template_version} -> "
            f"client={self.client_id}, project={self.project_id}, usage={self.usage_type}"
        )
"""
class FormAssignment(models.Model):
    """
    Connects a specific form version to a client / project / module.
    e.g. Onsite Registration v1 -> Client X, Project Y, Usage: ONSITE_REG
    """

    template_version = models.ForeignKey(
        FormTemplateVersion,
        on_delete=models.CASCADE,
        related_name="assignments",
    )

    source_pack = models.ForeignKey(
        FormPack,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="generated_assignments",
        help_text="If this assignment was created via a FormPack bulk apply",
    )

    # External IDs from other microservices (no FK cross-service)
    client_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Client/org ID from Org service",
    )
    project_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Project ID from Project service",
    )

    # Fully dynamic usage tag, no fixed choices
    usage_type = models.CharField(
        max_length=100,
        blank=True,
        help_text=(
            "Free usage tag, e.g. 'BOOKING', 'KYC', 'ONSITE_REGISTRATION', "
            "'POST_SALES_HANDOVER'"
        ),
    )

    visible_to_roles = models.JSONField(
        default=list,
        blank=True,
        help_text="List of role codes allowed to see/use this form",
    )

    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # 🔍 Helpful indexes for common queries
        indexes = [
            models.Index(fields=["client_id", "project_id", "usage_type"]),
            models.Index(fields=["project_id", "source_pack"]),
        ]
        # 🔑 IMPORTANT:
        # Ek hi row allowed per (project, template_version, usage_type)
        unique_together = ("project_id", "template_version", "usage_type")

    def __str__(self) -> str:
        return (
            f"{self.template_version} -> "
            f"client={self.client_id}, project={self.project_id}, usage={self.usage_type}"
        )


class FormResponseStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    SUBMITTED = "SUBMITTED", "Submitted"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"


class FormFlowMode(models.TextChoices):
    """
    Workflow mode:
    - NONE: no approval chain
    - PLANNED: checker ne full flow plan kiya (1,2,3...)
    - ADHOC: non-planable / free forward
    """

    NONE = "NONE", "No Workflow"
    PLANNED = "PLANNED", "Planned Flow"
    ADHOC = "ADHOC", "Non-planable Flow"


class FormActionType(models.TextChoices):
    START = "START", "Start"
    FORWARD = "FORWARD", "Forward"
    COMPLETE = "COMPLETE", "Complete"


class FormDecision(models.TextChoices):
    NONE = "NONE", "None"
    ACCEPT = "ACCEPT", "Accept"
    REJECT = "REJECT", "Reject"


class FormResponse(models.Model):
    """
    A filled instance of a form.
    answers JSON: { field_key: value }
    """

    template_version = models.ForeignKey(
        FormTemplateVersion,
        on_delete=models.PROTECT,
        related_name="responses",
    )
    assignment = models.ForeignKey(
        FormAssignment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="responses",
    )

    client_id = models.BigIntegerField(null=True, blank=True)
    project_id = models.BigIntegerField(null=True, blank=True)

    # generic relation to other objects (Booking, SalesLead, SiteVisit...)
    related_object_type = models.CharField(
        max_length=50,
        blank=True,
        help_text="e.g. BOOKING, SALES_LEAD, SITE_VISIT",
    )
    related_object_id = models.CharField(
        max_length=64,
        blank=True,
        help_text="ID in the respective service",
    )

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="form_responses",
    )

    # 🔥 workflow ownership
    current_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_form_responses",
        help_text="Jiske paas abhi form hai (edit / forward rights).",
    )

    flow_mode = models.CharField(
        max_length=20,
        choices=FormFlowMode.choices,
        default=FormFlowMode.NONE,
        help_text="Planned ya non-planable flow ka mode.",
    )

    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="participating_form_responses",
        help_text="Flow me jinke paas form gaya ya jayega (checker + users).",
    )

    status = models.CharField(
        max_length=20,
        choices=FormResponseStatus.choices,
        default=FormResponseStatus.DRAFT,
        help_text="Business status (approved / rejected etc.).",
    )

    answers = models.JSONField(
        default=dict,
        blank=True,
        help_text="Field answers: { field_key: value }",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["client_id", "project_id"]),
            models.Index(fields=["related_object_type", "related_object_id"]),
            models.Index(fields=["status"]),
            models.Index(fields=["project_id", "current_owner"]),
        ]

    def __str__(self) -> str:
        return f"Response #{self.id} for {self.template_version}"


class FormWorkflowStep(models.Model):
    """
    Planned flow ke steps:
    Response -> [ user1 (1), user2 (2), ... ]
    """

    response = models.ForeignKey(
        FormResponse,
        on_delete=models.CASCADE,
        related_name="workflow_steps",
    )
    order = models.PositiveIntegerField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="form_workflow_steps",
    )
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["response", "order"]
        unique_together = ("response", "order")

    def __str__(self) -> str:
        return f"Response {self.response_id} -> {self.user} (step {self.order})"


class FormWorkflowAction(models.Model):
    """
    History of forwarding / actions:
    - START / FORWARD / COMPLETE
    - decision: ACCEPT / REJECT / NONE
    """

    response = models.ForeignKey(
        FormResponse,
        on_delete=models.CASCADE,
        related_name="workflow_actions",
    )
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="form_workflow_actions_from",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="form_workflow_actions_to",
    )
    action = models.CharField(
        max_length=20,
        choices=FormActionType.choices,
    )
    decision = models.CharField(
        max_length=20,
        choices=FormDecision.choices,
        default=FormDecision.NONE,
    )
    remark = models.TextField(blank=True)
    signature_url = models.URLField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["response", "created_at"]

    def __str__(self) -> str:
        return f"Resp {self.response_id} {self.action} {self.decision}"


class FieldSource(models.TextChoices):
    STANDARD = "STANDARD", "Standard"
    EXCEL_IMPORT = "EXCEL_IMPORT", "Imported from Excel"
    CUSTOM = "CUSTOM", "Custom"


class FieldDefinition(models.Model):
    """
    Reusable field definitions (for Field Library, Excel import, etc.)
    """

    key = models.SlugField(
        max_length=100,
        unique=True,
        help_text="Internal field key, e.g. applicant_name",
    )
    label = models.CharField(max_length=255)
    field_type = models.CharField(
        max_length=50,
        help_text="TEXT, NUMBER, DATE, PHONE, EMAIL, DROPDOWN, SIGNATURE, etc.",
    )

    config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Extra config: validations, options, default, etc.",
    )

    source = models.CharField(
        max_length=20,
        choices=FieldSource.choices,
        default=FieldSource.CUSTOM,
    )

    # optional: client-specific fields
    client_id = models.BigIntegerField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_field_definitions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["label"]

    def __str__(self) -> str:
        return f"{self.label} ({self.key})"


class FormAssetType(models.TextChoices):
    LOGO = "LOGO", "Logo"
    STAMP = "STAMP", "Stamp"
    BANNER = "BANNER", "Banner"
    OTHER = "OTHER", "Other"


class FormAsset(models.Model):
    """
    Logos / static images used in forms (org logo, client logo, badges, etc.)
    """

    asset_type = models.CharField(
        max_length=20,
        choices=FormAssetType.choices,
        default=FormAssetType.LOGO,
    )

    owner_org_id = models.BigIntegerField(null=True, blank=True)
    client_id = models.BigIntegerField(null=True, blank=True)
    project_id = models.BigIntegerField(null=True, blank=True)

    label = models.CharField(max_length=255, blank=True)

    file = models.ImageField(
        upload_to="form_assets/",
        help_text="Logo / image file",
    )

    is_default_org_logo = models.BooleanField(default=False)
    is_default_client_logo = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["client_id", "project_id"]),
        ]

    def __str__(self) -> str:
        return self.label or f"Asset #{self.id}"
