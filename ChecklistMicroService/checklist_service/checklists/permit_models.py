# checklists/permit_models.py
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ActiveOnlyDeleteModel(models.Model):
    """
    Guard against physical deletes for template/config records.
    Use is_active=false for deactivation.
    """ 

    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False):
        self.is_active = False
        self.save(update_fields=["is_active", "updated_at"])


class PTWFieldType(models.TextChoices):
    TEXT = "text", "Text"
    TEXTAREA = "textarea", "Textarea"
    NUMBER = "number", "Number"
    BOOLEAN = "boolean", "Boolean"
    DATE = "date", "Date"
    TIME = "time", "Time"
    DATETIME = "datetime", "Datetime"
    SELECT = "select", "Select"
    MULTI_SELECT = "multi_select", "Multi Select"
    ARRAY = "array", "Array"
    JSON = "json", "JSON"


class PTWFieldDefinition(TimeStampedModel, ActiveOnlyDeleteModel):
    key = models.CharField(max_length=128, unique=True, db_index=True)
    label = models.CharField(max_length=255)
    field_type = models.CharField(max_length=32, choices=PTWFieldType.choices)
    required_default = models.BooleanField(default=False)
    default_value = models.JSONField(null=True, blank=True)
    validation_rules = models.JSONField(default=dict, blank=True)
    help_text = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["key"]

    def __str__(self) -> str:
        return f"{self.key} ({self.field_type})"


class PTWChecklistTemplate(TimeStampedModel, ActiveOnlyDeleteModel):
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class PTWChecklistQuestion(TimeStampedModel, ActiveOnlyDeleteModel):
    template = models.ForeignKey(
        PTWChecklistTemplate,
        on_delete=models.CASCADE,
        related_name="questions",
    )
    key = models.CharField(max_length=128)
    question = models.TextField()
    # JSON shape: [{"value": "Yes", "submission": "P"}, ...]
    options = models.JSONField(default=list, blank=True)
    photo_required = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "key"],
                name="uniq_ptw_checklist_question_key_per_template",
            ),
            models.UniqueConstraint(
                fields=["template", "sort_order"],
                name="uniq_ptw_checklist_question_order_per_template",
            ),
        ]
        indexes = [
            models.Index(fields=["template", "is_active", "sort_order"]),
        ]

    def __str__(self) -> str:
        return f"{self.template_id}:{self.key}"


class PTWReportTemplate(TimeStampedModel, ActiveOnlyDeleteModel):
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, default="")
    file = models.FileField(upload_to="ptw/report_templates/", null=True, blank=True)
    html_template = models.TextField(blank=True, default="")
    placeholder_config = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class PTWApprovalFlow(TimeStampedModel, ActiveOnlyDeleteModel):
    code = models.CharField(max_length=64, unique=True, db_index=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class PTWApprovalFlowStage(TimeStampedModel, ActiveOnlyDeleteModel):
    flow = models.ForeignKey(
        PTWApprovalFlow,
        on_delete=models.CASCADE,
        related_name="stages",
    )
    stage_key = models.CharField(max_length=64)
    stage_label = models.CharField(max_length=255)
    role_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    requires_signature = models.BooleanField(default=False)
    is_final_stage = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["flow", "stage_key"],
                name="uniq_ptw_flow_stage_key",
            ),
            models.UniqueConstraint(
                fields=["flow", "sort_order"],
                name="uniq_ptw_flow_stage_order",
            ),
        ]
        indexes = [
            models.Index(fields=["flow", "is_active", "sort_order"]),
        ]

    def __str__(self) -> str:
        return f"{self.flow.code}:{self.stage_key}"


class PTWFormTemplate(TimeStampedModel, ActiveOnlyDeleteModel):
    code = models.CharField(max_length=64, db_index=True)
    name = models.CharField(max_length=255)
    version = models.PositiveIntegerField(default=1)
    description = models.TextField(blank=True, default="")

    checklist_template = models.ForeignKey(
        PTWChecklistTemplate,
        on_delete=models.SET_NULL,
        related_name="form_templates",
        null=True,
        blank=True,
    )
    report_template = models.ForeignKey(
        PTWReportTemplate,
        on_delete=models.SET_NULL,
        related_name="form_templates",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["code", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["code", "version"],
                name="uniq_ptw_form_template_code_version",
            ),
        ]
        indexes = [
            models.Index(fields=["code", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} v{self.version}"


class PTWFormTemplateFlow(TimeStampedModel):
    template = models.ForeignKey(
        PTWFormTemplate,
        on_delete=models.CASCADE,
        related_name="flow_links",
    )
    approval_flow = models.ForeignKey(
        PTWApprovalFlow,
        on_delete=models.PROTECT,
        related_name="template_links",
    )
    is_default = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["template_id", "-is_default", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "approval_flow"],
                name="uniq_ptw_template_flow_link",
            ),
            models.UniqueConstraint(
                fields=["template"],
                condition=models.Q(is_default=True),
                name="uniq_ptw_template_default_flow",
            ),
        ]
        indexes = [
            models.Index(fields=["template", "is_default"]),
            models.Index(fields=["approval_flow", "template"]),
        ]

    def __str__(self) -> str:
        return f"{self.template.code} v{self.template.version} -> {self.approval_flow.code}"


class PTWFormTemplateField(TimeStampedModel):
    template = models.ForeignKey(
        PTWFormTemplate,
        on_delete=models.CASCADE,
        related_name="fields",
    )
    field_definition = models.ForeignKey(
        PTWFieldDefinition,
        on_delete=models.PROTECT,
        related_name="template_links",
    )
    required_override = models.BooleanField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    visibility_rules = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "field_definition"],
                name="uniq_ptw_form_template_field",
            ),
            models.UniqueConstraint(
                fields=["template", "sort_order"],
                name="uniq_ptw_form_template_field_order",
            ),
        ]
        indexes = [
            models.Index(fields=["template", "sort_order"]),
        ]

    def __str__(self) -> str:
        return f"{self.template.code} v{self.template.version} -> {self.field_definition.key}"


class PermitStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    IN_REVIEW = "in_review", "In Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    HOLD = "hold", "Hold"
    STOPPED = "stopped", "Stopped"


class PermitWorkflowAction(models.TextChoices):
    SUBMIT = "submit", "Submit"
    APPROVE = "approve", "Approve"
    REJECT = "reject", "Reject"
    HOLD = "hold", "Hold"
    STOP = "stop", "Stop"
    RESET = "reset", "Reset"


class PermitToWork(TimeStampedModel):
    template = models.ForeignKey(
        PTWFormTemplate,
        on_delete=models.PROTECT,
        related_name="permits",
    )
    selected_flow = models.ForeignKey(
        PTWApprovalFlow,
        on_delete=models.PROTECT,
        related_name="permits",
    )
    template_version = models.PositiveIntegerField()
    template_snapshot = models.JSONField(default=dict)  # immutable snapshot at create
    form_data = models.JSONField(default=dict)
    # JSON shape:
    # [{"question_id": <PTWChecklistQuestion.id>, "answer": "...|[...]",
    #   "legacy_question_id": <optional>, "photo_url": <optional>}]
    checklist_response = models.JSONField(default=list)

    current_status = models.CharField(
        max_length=32,
        choices=PermitStatus.choices,
        default=PermitStatus.DRAFT,
        db_index=True,
    )
    current_stage_config = models.ForeignKey(
        PTWApprovalFlowStage,
        on_delete=models.PROTECT,
        related_name="active_permits",
        null=True,
        blank=True,
    )
    # Mirror of current_stage_config.stage_key (source of truth is current_stage_config).
    # current_stage = models.CharField(max_length=64, db_index=True)
    current_stage = models.CharField(max_length=64, db_index=True, blank=True, default="")

    submitted_at = models.DateTimeField(null=True, blank=True)

    project_id = models.IntegerField(null=True, blank=True, db_index=True)
    organization_id = models.IntegerField(null=True, blank=True, db_index=True)

    created_by_id = models.IntegerField(null=True, blank=True, db_index=True)
    updated_by_id = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["template", "current_status", "created_at"]),
            models.Index(fields=["template", "selected_flow", "current_status"]),
            models.Index(fields=["organization_id", "project_id", "created_at"]),
            models.Index(
                fields=["selected_flow", "current_stage_config", "current_status"]
            ),
        ]

    def __str__(self) -> str:
        return f"PTW #{self.pk} ({self.template.code} v{self.template_version})"


class PermitStageAssignment(TimeStampedModel):
    permit = models.ForeignKey(
        PermitToWork,
        on_delete=models.CASCADE,
        related_name="stage_assignments",
    )
    flow_stage = models.ForeignKey(
        PTWApprovalFlowStage,
        on_delete=models.PROTECT,
        related_name="permit_assignments",
    )
    assigned_user_id = models.IntegerField(db_index=True)
    assigned_user_name = models.CharField(max_length=255, blank=True, default="")
    assigned_role_name = models.CharField(max_length=255, blank=True, default="")
    is_current = models.BooleanField(default=False, db_index=True)
    acted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["flow_stage__sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permit", "flow_stage"],
                name="uniq_ptw_permit_stage_assignment",
            ),
        ]
        indexes = [
            models.Index(fields=["permit", "is_current"]),
            models.Index(fields=["assigned_user_id", "is_current"]),
            models.Index(fields=["permit", "flow_stage"]),
        ]

    def __str__(self) -> str:
        return f"Permit {self.permit_id} / {self.flow_stage.stage_key} / User {self.assigned_user_id}"


class PermitSignature(TimeStampedModel):
    permit = models.ForeignKey(
        PermitToWork,
        on_delete=models.CASCADE,
        related_name="signatures",
    )
    flow_stage = models.ForeignKey(
        PTWApprovalFlowStage,
        on_delete=models.PROTECT,
        related_name="permit_signatures",
    )
    image = models.ImageField(upload_to="permit_signatures/%Y/%m/")
    signed_date = models.DateField(null=True, blank=True)
    signed_by_id = models.IntegerField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["flow_stage__sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permit", "flow_stage"],
                name="uniq_permit_signature_per_stage",
            ),
        ]
        indexes = [
            models.Index(fields=["permit", "flow_stage"]),
        ]

    def __str__(self) -> str:
        return f"Permit {self.permit_id} / Stage {self.flow_stage_id}"


class PermitWorkflowLog(TimeStampedModel):
    permit = models.ForeignKey(
        PermitToWork,
        on_delete=models.CASCADE,
        related_name="workflow_logs",
    )
    from_stage = models.CharField(max_length=64, blank=True, default="")
    to_stage = models.CharField(max_length=64, blank=True, default="")
    action = models.CharField(max_length=32, choices=PermitWorkflowAction.choices)
    remarks = models.TextField(blank=True, default="")
    performed_by_id = models.IntegerField(null=True, blank=True, db_index=True)
    performed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["id"]
        indexes = [
            models.Index(fields=["permit", "performed_at"]),
            models.Index(fields=["permit", "action"]),
        ]

    def __str__(self) -> str:
        return f"{self.permit_id}: {self.action} ({self.from_stage} -> {self.to_stage})"
