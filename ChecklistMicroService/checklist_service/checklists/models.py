from django.db import models
from .notifications import notify_user
from django.db.models.signals import pre_save, post_save  # 👈 yeh add
from django.dispatch import receiver
from django.utils import timezone


from .notifications import (
    notify_checkers_on_checklist_initialized,
    notify_initializers_on_new_stage_started,
)


class Checklist(models.Model):
    STATUS_CHOICES = [
        ("not_started", "Not Started"),
        ("in_progress", "In Progress"),
        ("work_in_progress", "Work in Progress"),
        ("completed", "Completed"),
        ("closed_rejected", "Closed With Rejections"),
    ]

    name = models.CharField(max_length=550)
    description = models.TextField(blank=True, null=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="not_started"
    )
    user_generated_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="User ID from the User microservice who generated this checklist",
    )
    project_id = models.IntegerField()
    building_id = models.IntegerField(null=True, blank=True)
    zone_id = models.IntegerField(null=True, blank=True)
    room_id = models.IntegerField(null=True, blank=True)
    flat_id = models.IntegerField(null=True, blank=True)
    subzone_id = models.IntegerField(null=True, blank=True)  # <-- add this
    level_id = models.IntegerField(null=True, blank=True)  # <-- add this (floor)

    purpose_id = models.IntegerField()
    phase_id = models.IntegerField(null=True, blank=True)
    stage_id = models.IntegerField(null=True, blank=True)
    initialized_at = models.DateTimeField(null=True, blank=True)
    category = models.IntegerField()
    category_level1 = models.IntegerField(null=True, blank=True)
    category_level2 = models.IntegerField(null=True, blank=True)
    category_level3 = models.IntegerField(null=True, blank=True)
    category_level4 = models.IntegerField(null=True, blank=True)
    category_level5 = models.IntegerField(null=True, blank=True)
    category_level6 = models.IntegerField(null=True, blank=True)
    assigned_checker_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="User ID (from Users microservice) of the checker this checklist is assigned to",
    )
    assigned_checker_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Cached checker name for display (optional)",
    )
    # Safety checklist: links to SafetyChecklistTemplate. NULL = legacy checklist (no impact on existing).
    safety_template_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text="FK to SafetyChecklistTemplate. Set only for safety inspection checklists.",
    )
    checker_signature = models.ImageField(
        upload_to="checker_signatures/",
        null=True,
        blank=True,
        help_text="Latest digital signature captured from checker approval or rejection action.",
    )
    maker_signature = models.ImageField(
        upload_to="maker_signatures/",
        null=True,
        blank=True,
        help_text="Digital signature captured on maker's first full forward submit (safety only).",
    )

    # REALATED SAFETY
    safety_report_meta = models.JSONField(
        default=dict,
        blank=True,
        null=True,
        help_text="Runtime report header values entered or resolved for this checklist instance.",
    )

    safety_report_schema_snapshot = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "Frozen report header field configuration copied from the safety template "
            "when this checklist instance is created."
        ),
    )

    safety_report_no = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        db_index=True,
    )

    remarks = models.TextField(blank=True)
    created_by_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class ChecklistItem(models.Model):
    checklist = models.ForeignKey(
        Checklist, on_delete=models.CASCADE, related_name="items"
    )
    title = models.CharField(max_length=550)
    description = models.TextField(blank=True, null=True)
    STATUS_CHOICES = [
        ("not_started", "Not Started"),
        # ("in_progress", "In Progress"),
        ("pending_for_inspector", "Pending for Inspector"),
        ("tetmpory_inspctor", "tetmpory_inspctor"),
        ("tetmpory_Maker", "tetmpory_Maker"),
        ("pending_for_maker", "Pending for Maker"),
        ("pending_for_supervisor", "Pending for Supervisor"),
        ("completed", "Completed"),
    ]
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default="not_started"
    )
    ignore_now = models.BooleanField(default=False)
    photo_required = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.title} ({self.checklist.name})"


class ChecklistItemOption(models.Model):
    checklist_item = models.ForeignKey(
        ChecklistItem, on_delete=models.CASCADE, related_name="options"
    )
    name = models.CharField(max_length=550)
    choice = models.CharField(
        max_length=20, choices=[("P", "Positive"), ("N", "Negative")]
    )

    def __str__(self):
        return f"{self.name} ({self.choice})"


class ChecklistItemSubmission(models.Model):
    STATUS_CHOICES = [
        ("created", "Created"),
        ("completed", "Completed"),
        ("Pending for Maker", "Pending for Maker"),
        ("pending_supervisor", "Pending Supervisor"),
        ("pending_checker", "Pending Checker"),
        ("rejected_by_supervisor", "Rejected by Supervisor"),
        ("rejected_by_checker", "Rejected by Checker"),
    ]
    attempts = models.IntegerField(default=0)
    checklist_item = models.ForeignKey(
        ChecklistItem, on_delete=models.CASCADE, related_name="submissions"
    )
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="created")

    maker_id = models.IntegerField(null=True, blank=True)
    maker_remarks = models.TextField(blank=True, null=True)
    maker_media = models.ImageField(upload_to="maker_media/", null=True, blank=True)
    maker_at = models.DateTimeField(null=True, blank=True)

    supervisor_id = models.IntegerField(null=True, blank=True)
    supervisor_remarks = models.TextField(blank=True, null=True)
    reviewer_photo = models.ImageField(
        upload_to="reviewer_photos/", null=True, blank=True
    )
    supervised_at = models.DateTimeField(null=True, blank=True)

    inspector_photo = models.ImageField(
        upload_to="inspector_photos/", null=True, blank=True
    )
    checker_id = models.IntegerField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    checker_remarks = models.TextField(blank=True, null=True)

    remarks = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Submission for {self.checklist_item.title} - {self.status}"


class StageHistory(models.Model):
    STATUS_CHOICES = [
        ("started", "Started"),
        ("move_to_next_stage", "Move to Next Stage"),
        ("move_to_next_phase", "Move to Next Phase"),
        ("completed", "Completed"),
    ]

    project = models.IntegerField(null=True, blank=True)

    # ✅ NEW: tower/building id (same as Checklist.building_id)
    building = models.IntegerField(null=True, blank=True, db_index=True)
    level = models.IntegerField(null=True, blank=True, db_index=True)
    zone = models.IntegerField(null=True, blank=True)
    flat = models.IntegerField(null=True, blank=True)
    room = models.IntegerField(null=True, blank=True)

    checklist = models.ForeignKey(
        "Checklist", on_delete=models.CASCADE, null=True, blank=True
    )

    phase_id = models.IntegerField(null=True, blank=True)
    stage = models.IntegerField(null=True, blank=True)

    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="started")

    completed_by_name = models.CharField(null=True, blank=True, max_length=40)
    crm_completed_by_name = models.CharField(null=True, blank=True, max_length=40)
    crm_completed_by = models.IntegerField(null=True, blank=True)
    crm_hoto = models.BooleanField(default=False)
    crm_date = models.DateTimeField(null=True, blank=True)

    is_current = models.BooleanField(default=False)

    class Meta:
        # ✅ add building here (old rows me building NULL rahega, so old flow break nahi hota)
        unique_together = (
            "project",
            "building",
            "stage",
            "level",
            "zone",
            "flat",
            "room",
            "checklist",
        )

        indexes = [
            # ✅ lookup index (old code same fields use karta hai, bas building add)
            models.Index(
                fields=[
                    "project",
                    "building",
                    "zone",
                    "flat",
                    "level",
                    "room",
                    "checklist",
                    "is_current",
                ],
                name="ix_stage_hist_lookup",
            ),
        ]

    def __str__(self):
        idents = []
        if self.building:
            idents.append(f"Building:{self.building}")
        if self.zone:
            idents.append(f"Zone:{self.zone}")
        if self.flat:
            idents.append(f"Flat:{self.flat}")
        if self.room:
            idents.append(f"Room:{self.room}")
        return f"StageHistory[{self.project}, {self.stage}] - {'/'.join(idents)} - Status: {self.status}"


"""


class StageHistory(models.Model):
    STATUS_CHOICES = [
        ('started', 'Started'),
        ('move_to_next_stage', 'Move to Next Stage'),
        ('move_to_next_phase', 'Move to Next Phase'),
        ('completed', 'Completed'),
    ]

    project = models.IntegerField(null=True, blank=True)
    zone = models.IntegerField(null=True, blank=True)
    flat = models.IntegerField(null=True, blank=True)
    room = models.IntegerField(null=True, blank=True)
    checklist = models.ForeignKey('Checklist', on_delete=models.CASCADE, null=True, blank=True)

    phase_id = models.IntegerField(null=True, blank=True)
    stage = models.IntegerField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='started')
    completed_by_name=models.CharField(null=True,blank=True,max_length=40)
    crm_completed_by_name=models.CharField(null=True,blank=True,max_length=40)
    crm_completed_by = models.IntegerField(null=True, blank=True)
    crm_hoto=models.BooleanField(default=False)
    crm_date=models.DateTimeField(null=True,blank=True)
    is_current = models.BooleanField(default=False)

    class Meta:
        unique_together = ('project', 'stage', 'zone', 'flat', 'room', 'checklist')
        indexes = [
            models.Index(fields=['project', 'zone', 'flat', 'room', 'checklist', 'is_current'], name='ix_stage_history_lookup')
        ]

    def __str__(self):
        idents = []
        if self.zone:
            idents.append(f"Zone:{self.zone}")
        if self.flat:
            idents.append(f"Flat:{self.flat}")
        if self.room:
            idents.append(f"Room:{self.room}")
        return f"StageHistory[{self.project}, {self.stage}] - {'/'.join(idents)} - Status: {self.status}"


"""


def submission_image_upload_to(instance, filename):
    return f"submission_images/s{instance.submission_id}/{filename}"


SUBMISSION_MEDIA_ROLE = [
    ("maker", "Maker"),
    ("supervisor", "Supervisor"),
    ("checker", "Checker"),
    ("inspector", "Inspector"),
]


class ChecklistItemSubmissionImage(models.Model):
    """
    Extra images attached to a ChecklistItemSubmission.
    Does NOT replace existing single image fields; purely additive.
    """

    submission = models.ForeignKey(
        "ChecklistItemSubmission", on_delete=models.CASCADE, related_name="extra_images"
    )
    image = models.ImageField(upload_to=submission_image_upload_to)
    who_did = models.CharField(max_length=20, choices=SUBMISSION_MEDIA_ROLE)
    uploaded_by_id = models.IntegerField(
        null=True, blank=True
    )  # user id from your Users service
    remarks = models.TextField(blank=True, null=True)
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["submission", "who_did", "-captured_at"],
                name="ix_subm_img_lookup",
            )
        ]
        ordering = ["-captured_at"]

    def __str__(self):
        return f"Image[{self.id}] for Sub#{self.submission_id} by {self.who_did}"


def all_media(self):
    """
    Returns a unified list of all media (legacy single-image fields + extra_images).
    Useful for read-only display in APIs.
    """
    items = []
    if self.maker_media:
        items.append(
            {
                "role": "maker",
                "source": "legacy",
                "field": "maker_media",
                "url": getattr(self.maker_media, "url", None),
            }
        )
    if self.reviewer_photo:
        items.append(
            {
                "role": "supervisor",
                "source": "legacy",
                "field": "reviewer_photo",
                "url": getattr(self.reviewer_photo, "url", None),
            }
        )
    if self.inspector_photo:
        items.append(
            {
                "role": "inspector",
                "source": "legacy",
                "field": "inspector_photo",
                "url": getattr(self.inspector_photo, "url", None),
            }
        )
    for im in self.extra_images.all():
        items.append(
            {
                "role": im.who_did,
                "source": "extra",
                "id": im.id,
                "url": getattr(im.image, "url", None),
                "remarks": im.remarks,
                "uploaded_by_id": im.uploaded_by_id,
                "captured_at": im.captured_at,
            }
        )
    return items


"""




# -----------------------------
# SIGNAL 1: Initializer → Checker
# -----------------------------

@receiver(pre_save, sender=Checklist)
def notify_checker_on_initialize(sender, instance: Checklist, **kwargs):
    Jab Checklist.status 'not_started' se 'in_progress' me change hota hai
    tab assigned checker ko push notification bhejte hain.

    Ye wahi moment hoga jab Initializer ne 'Initialize' button se
    flat ki checklist start ki hogi.
    # Naya object create ho raha hai -> koi purana status hi nahi, skip
    if instance.pk is None:
        return

    try:
        previous = Checklist.objects.get(pk=instance.pk)
    except Checklist.DoesNotExist:
        return

    old_status = previous.status
    new_status = instance.status

    # Sirf transition not_started -> in_progress pe fire kare
    if old_status == "not_started" and new_status == "in_progress":
        checker_id = instance.assigned_checker_id

        # Agar koi checker assign hi nahi hai to abhi ke liye skip
        if not checker_id:
            # future me yahan "all checkers for project" ka logic daal sakte hain
            return

        title = "New checklist initialized"
        body = "A new checklist has been initialized and is ready for checking."

        data = {
            "type": "CHECKLIST_INITIALIZED",
            "checklist_id": instance.id,
            "project_id": instance.project_id,
            "flat_id": instance.flat_id,
            "room_id": instance.room_id,
            "stage_id": instance.stage_id,
            "role": "CHECKER",
        }

        notify_user(checker_id, title, body, data)





def _stagehistory_location_filter(instance: StageHistory):
    Same project + same location (flat / room / zone) ke saare StageHistory rows
    filter karne ke liye helper.
    f = {"project": instance.project}
    if instance.flat is not None:
        f["flat"] = instance.flat
    if instance.room is not None:
        f["room"] = instance.room
    if instance.zone is not None:
        f["zone"] = instance.zone
    return f






# -----------------------------
# SIGNAL 2: Next Stage → Initializer
# -----------------------------

@receiver(post_save, sender=StageHistory)
def notify_initializer_on_new_stage(sender, instance: StageHistory, created, **kwargs):
    Jab ek naya StageHistory row create hota hai (is_current=True) aur
    usi flat/zone ke liye koi previous row 'completed' milta hai, tab
    Initializer ko notify karo ki: 'Next stage ki checklist ab ready hai'.

    Assumption:
      - Initializer woh user hai jiska id Checklist.created_by_id me store hai
        (same project + same flat/zone + same stage).

    # Sirf "naya row + is_current" pe react karo
    if not created or not instance.is_current:
        return

    # Pehle dekhte hain, is location ke liye koi "completed" stage tha kya
    loc_filter = _stagehistory_location_filter(instance)

    prev_qs = (
        StageHistory.objects
        .filter(**loc_filter)
        .exclude(id=instance.id)
        .order_by("-completed_at", "-started_at")
    )
    prev_completed = prev_qs.filter(status="completed").first()

    # Agar koi previous completed nahi mila, matlab shayad ye first stage hai -> skip
    if not prev_completed:
        return

    # Ab naye stage ke checklists nikaalte hain
    cl_filter = {
        "project_id": instance.project,
        "stage_id": instance.stage,
    }
    if instance.flat is not None:
        cl_filter["flat_id"] = instance.flat
    if instance.room is not None:
        cl_filter["room_id"] = instance.room
    if instance.zone is not None:
        cl_filter["zone_id"] = instance.zone

    qs = Checklist.objects.filter(**cl_filter).exclude(created_by_id__isnull=True)

    first_cl = qs.order_by("id").first()
    if not first_cl:
        return

    initializer_id = first_cl.created_by_id
    if not initializer_id:
        return

    title = "Next stage checklist is ready"
    body = "Next stage checklists are now available for this flat. Please initialize them."

    data = {
        "type": "NEXT_STAGE_CHECKLIST",
        "project_id": instance.project,
        "stage_id": instance.stage,
        "phase_id": instance.phase_id,
        "flat_id": instance.flat,
        "zone_id": instance.zone,
        "room_id": instance.room,
    }

    notify_user(initializer_id, title, body, data)


"""


# working perfect
# ==========================
# SIGNALS for notifications
# ==========================
import logging

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=Checklist)
def checklist_status_initialize_notify_checker(sender, instance: Checklist, **kwargs):
    if not instance.pk:
        return

    try:
        old = Checklist.objects.get(pk=instance.pk)
    except Checklist.DoesNotExist:
        return

    logger.warning(
        "🔔 CHECKLIST SIGNAL: pk=%s old=%s new=%s",
        instance.pk,
        old.status,
        instance.status,
    )

    if old.status == "not_started" and instance.status in (
        "in_progress",
        "work_in_progress",
    ):
        if not instance.flat_id:
            return
        logger.warning(
            "🔔 CHECKLIST → NOTIFY CHECKERS | project=%s flat=%s stage=%s checklist=%s",
            instance.project_id,
            instance.flat_id,
            instance.stage_id,
            instance.id,
        )
        notify_checkers_on_checklist_initialized(
            project_id=instance.project_id,
            flat_id=instance.flat_id,
            stage_id=instance.stage_id,
            checklist_id=instance.id,
        )


"""

@receiver(pre_save, sender=Checklist)
def checklist_status_initialize_notify_checker(sender, instance: Checklist, **kwargs):
    NOT_STARTED → IN_PROGRESS / WORK_IN_PROGRESS ke transition par
    CHECKER ko notification.

    Ye purely backend se detect hoga, chahe FE kaun sa API call kare.
    # naya object create ho raha ho to skip
    if not instance.pk:
        return

    try:
        old = Checklist.objects.get(pk=instance.pk)
    except Checklist.DoesNotExist:
        return

    if old.status == "not_started" and instance.status in ("in_progress", "work_in_progress"):
        if not instance.flat_id:
            return  # flat nai hai to location based notification avoid
        notify_checkers_on_checklist_initialized(
            project_id=instance.project_id,
            flat_id=instance.flat_id,
            stage_id=instance.stage_id,
            checklist_id=instance.id,
        )
"""

"""

@receiver(post_save, sender=StageHistory)
def stagehistory_new_stage_notify_initializer(sender, instance: StageHistory, created, **kwargs):
    Jab naya StageHistory row create ho jisme:
      - created == True
      - status == 'started'
      - is_current == True
    tab INITIALIZER ko bolo: "is flat/room/zone ka next stage started – jao initialize karo".
    if not created:
        return
    if instance.status != "started":
        return
    if not instance.is_current:
        return

    notify_initializers_on_new_stage_started(
        project_id=instance.project,
        flat_id=instance.flat,
        zone_id=instance.zone,
        room_id=instance.room,
        stage_id=instance.stage,
        phase_id=instance.phase_id,
    )
"""


# ==========================
# SIGNALS for notifications
# ==========================
import logging
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver

from .notifications import (
    notify_user,
    notify_checkers_on_checklist_initialized,
    notify_initializers_on_new_stage_started,
)

logger = logging.getLogger(__name__)


def _normalize_status(val):
    if not val:
        return ""
    return str(val).strip().lower().replace(" ", "_")


"""

# -------------------------------------------------
# SIGNAL 1: Checklist.status → CHECKER (initialize)
# -------------------------------------------------
@receiver(pre_save, sender=Checklist)
def checklist_status_initialize_notify_checker(sender, instance: Checklist, **kwargs):
    # New object – no previous status
    if not instance.pk:
        return

    try:
        old = Checklist.objects.get(pk=instance.pk)
    except Checklist.DoesNotExist:
        return

    old_status = old.status
    new_status = instance.status

    logger.warning(
        "🔔 CHECKLIST SIGNAL: pk=%s old=%s new=%s",
        instance.pk, old_status, new_status
    )

    if old_status == "not_started" and new_status in ("in_progress", "work_in_progress"):
        if not instance.flat_id:
            return

        logger.warning(
            "🔔 CHECKLIST → NOTIFY CHECKERS | project=%s flat=%s stage=%s checklist=%s",
            instance.project_id, instance.flat_id, instance.stage_id, instance.id,
        )
        notify_checkers_on_checklist_initialized(
            project_id=instance.project_id,
            flat_id=instance.flat_id,
            stage_id=instance.stage_id,
            checklist_id=instance.id,
        )

"""


# -------------------------------------------------
# SIGNAL 2: StageHistory.new stage → INITIALIZER
# -------------------------------------------------
@receiver(post_save, sender=StageHistory)
def stagehistory_new_stage_notify_initializer(
    sender, instance: StageHistory, created, **kwargs
):
    """
    When a new StageHistory row is created with:
      - created == True
      - status == 'started'
      - is_current == True
    notify INITIALIZER users for that location.
    """
    if not created:
        return
    if instance.status != "started":
        return
    if not instance.is_current:
        return

    logger.warning(
        "🔔 STAGEHISTORY SIGNAL: project=%s flat=%s zone=%s room=%s stage=%s",
        instance.project,
        instance.flat,
        instance.zone,
        instance.room,
        instance.stage,
    )

    notify_initializers_on_new_stage_started(
        project_id=instance.project,
        flat_id=instance.flat,
        zone_id=instance.zone,
        room_id=instance.room,
        stage_id=instance.stage,
        phase_id=instance.phase_id,
    )


"""

# -------------------------------------------------
# SIGNAL 3: ChecklistItemSubmission.status → Maker/Supervisor/Checker
# -------------------------------------------------
@receiver(pre_save, sender=ChecklistItemSubmission)
def submission_status_notify_roles(sender, instance: ChecklistItemSubmission, **kwargs):
    When ChecklistItemSubmission.status changes, notify Maker / Supervisor / Checker.

    old_status = None
    if instance.pk:
        try:
            old = ChecklistItemSubmission.objects.get(pk=instance.pk)
            old_status = old.status
        except ChecklistItemSubmission.DoesNotExist:
            old_status = None

    new_status = instance.status

    old_norm = _normalize_status(old_status)
    new_norm = _normalize_status(new_status)

    # No real change → skip
    if old_norm == new_norm:
        return

    logger.warning(
        "🔔 SUBMISSION SIGNAL: pk=%s old=%s(%s) new=%s(%s)",
        instance.pk,
        old_status, old_norm,
        new_status, new_norm,
    )

    title = None
    body = None
    recipients = []

    # 1) Item goes to Maker
    if new_norm == "pending_for_maker":
        if instance.maker_id:
            recipients.append(instance.maker_id)
            title = "Checklist item pending with you"
            body = "A checklist item has been assigned to you. Please complete it."

    # 2) Maker → Supervisor
    elif new_norm == "pending_supervisor":
        if instance.supervisor_id:
            recipients.append(instance.supervisor_id)
            title = "Checklist item pending for supervisor review"
            body = "A checklist item is ready for your review."

    # 3) Supervisor → Checker
    elif new_norm == "pending_checker":
        if instance.checker_id:
            recipients.append(instance.checker_id)
            title = "Checklist item pending for checking"
            body = "A checklist item has been approved by the supervisor and is waiting for your check."

    # 4) Supervisor rejected → back to Maker
    elif new_norm == "rejected_by_supervisor":
        if instance.maker_id:
            recipients.append(instance.maker_id)
            title = "Checklist item rejected by supervisor"
            body = "Your checklist item was rejected by the supervisor. Please check the remarks and update it."

    # 5) Checker rejected → back to Maker
    elif new_norm == "rejected_by_checker":
        if instance.maker_id:
            recipients.append(instance.maker_id)
            title = "Checklist item rejected by checker"
            body = "Your checklist item was rejected by the checker. Please check the remarks and update it."

    # 6) Final completed → info to Maker + Supervisor
    elif new_norm == "completed":
        if instance.maker_id:
            recipients.append(instance.maker_id)
        if instance.supervisor_id:
            recipients.append(instance.supervisor_id)
        title = "Checklist item completed"
        body = "A checklist item has been checked and marked as completed."

    # Nothing to send
    if not title or not recipients:
        return

    # De-duplicate recipients
    recipients = list(dict.fromkeys(recipients))

    try:
        checklist_id = instance.checklist_item.checklist_id
    except Exception:
        checklist_id = None

    data = {
        "type": "submission_status",
        "submission_id": instance.id,
        "checklist_id": checklist_id,
        "item_id": instance.checklist_item_id,
        "new_status": new_status,
    }

    for uid in recipients:
        logger.warning(
            "🔔 SUBMISSION → NOTIFY | user_id=%s status=%s submission=%s",
            uid,
            new_status,
            instance.id,
        )
        notify_user(uid, title, body, data)

"""


# ==========================
# SUBMISSION STATUS → MAKER ON CHECKER REJECT
# ==========================


@receiver(pre_save, sender=ChecklistItemSubmission)
def notify_maker_on_checker_reject(sender, instance: ChecklistItemSubmission, **kwargs):
    """
    Jab checker kisi item ko reject kare (status -> rejected_by_checker),
    tab Maker ko push notification bhejna.
    """
    # Naya object create ho raha hai -> purana status hi nahi, skip
    if not instance.pk:
        return

    try:
        old = ChecklistItemSubmission.objects.get(pk=instance.pk)
    except ChecklistItemSubmission.DoesNotExist:
        return

    # same helper jo tumne neeche define kiya hai
    old_norm = _normalize_status(old.status)
    new_norm = _normalize_status(instance.status)

    # Agar status change hi nahi hua to kuch mat karo
    if old_norm == new_norm:
        return

    # Sirf rejected_by_checker wale case pe fire
    if new_norm != "rejected_by_checker":
        return

    # maker assign hi nahi hai to kisko bheje?
    if not instance.maker_id:
        return

    try:
        checklist_id = instance.checklist_item.checklist_id
    except Exception:
        checklist_id = None

    title = "Checklist item rejected by checker"
    body = (
        "Your checklist item was rejected by the checker. "
        "Please check the remarks and update it."
    )

    data = {
        "type": "submission_rejected_by_checker",
        "submission_id": instance.id,
        "checklist_id": checklist_id,
        "item_id": instance.checklist_item_id,
        "new_status": instance.status,
    }

    logger.warning(
        "🔔 SUBMISSION → CHECKER_REJECT | notify maker=%s submission=%s",
        instance.maker_id,
        instance.id,
    )
    notify_user(instance.maker_id, title, body, data)


# ////////////////////////////////// SAFETY DOMAIN ///////////////////////////////////////


class SafetyCategory(models.Model):
    """
    Logical bucket for safety checklist templates (wizard step 1).
    Kept separate from existing Checklist categories.
    """

    org_id = models.IntegerField(db_index=True)
    project_id = models.IntegerField(db_index=True)

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")

    active = models.BooleanField(default=True)

    created_by_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="User id from User Service who created this category",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id", "active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["org_id", "project_id", "name"],
                name="uq_safety_category_org_project_name",
            ),
        ]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class SafetyChecklistTemplate(models.Model):
    """
    Output of the Safety Setup wizard.
    Stores questions + report configuration, but is NOT a live Checklist.
    """

    class Status(models.TextChoices):
        DEACTIVE = "DEACTIVE", "Deactive"
        ACTIVE = "ACTIVE", "Active"
        ARCHIVED = "ARCHIVED", "Archived"

    class ReportTemplateType(models.TextChoices):
        EXCEL = "excel", "Excel"
        DOCX = "docx", "DOCX"

    org_id = models.IntegerField(db_index=True)
    project_id = models.IntegerField(db_index=True)

    category = models.ForeignKey(
        SafetyCategory,
        on_delete=models.PROTECT,
        related_name="templates",
    )

    title = models.CharField(max_length=255)
    template_code = models.CharField(
        max_length=120,
        db_index=True,
        help_text="Stable code for template family, e.g. AMBULANCE_ROOM",
    )
    version = models.PositiveIntegerField(default=1)
    is_latest = models.BooleanField(
        default=True,
        help_text="Marks latest editable/usable version in a template family",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    # Where original Excel is stored (S3 key, path, etc.)
    source_excel_key = models.CharField(
        max_length=512,
        blank=True,
        default="",
        help_text="Storage key / path of source Excel used to build this template",
    )
    report_template_key = models.CharField(
        max_length=512,
        blank=True,
        default="",
        help_text="Storage key/path of master report template (.xlsx/.docx)",
    )
    report_template_type = models.CharField(
        max_length=16,
        choices=ReportTemplateType.choices,
        default=ReportTemplateType.EXCEL,
        help_text="File type of report template stored in object storage",
    )
    template_engine = models.CharField(
        max_length=64,
        blank=True,
        default="openpyxl",
        help_text="Rendering engine identifier, e.g. openpyxl/docxtpl",
    )

    # Logo to show on report (optional)
    report_logo = models.ImageField(
        upload_to="safety_report_logos/",
        null=True,
        blank=True,
    )

    report_logo_right = models.ImageField(
        upload_to="safety_report_logos/",
        null=True,
        blank=True,
    )
    
    report_number_config = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Inspection report number sequence configuration. "
            "Example: {'prefix': 'ADL-NEST-AC', 'padding': 2}."
        ),
    )

    # Header meta: Format No., Revision No., etc. (what UI edits in report step)
    report_header_meta = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured header fields for the report (format no, revision, dates, etc.)",
    )

    # Optional future use – keep column layout / extra report config
    report_layout = models.JSONField(
        default=dict,
        blank=True,
        help_text="Layout configuration for the generated report template",
    )

    created_by_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="User id from User Service who created this template",
    )
    published_at = models.DateTimeField(null=True, blank=True)

    authorizer_signature = models.ImageField(
        upload_to="safety_template_signatures/",
        null=True,
        blank=True,
        help_text="Signature of the template authorizer/creator",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id", "status"]),
            models.Index(
                fields=["org_id", "project_id", "category", "status", "is_latest"]
            ),
            models.Index(fields=["org_id", "project_id", "template_code", "is_latest"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["org_id", "project_id", "template_code", "version"],
                name="uq_safety_template_family_version",
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} v{self.version} ({self.get_status_display()})"



class SafetyTemplateHeaderField(models.Model):
    """
    Configurable report-header field defined during Safety Checklist Setup.

    Example:
    - Format No.          -> TEMPLATE_FIXED
    - Equipment ID        -> MAKER_INPUT
    - Inspection Report No. -> SYSTEM_GENERATED
    - Project             -> PROJECT_CONTEXT
    """

    class Source(models.TextChoices):
        TEMPLATE_FIXED = "TEMPLATE_FIXED", "Template Fixed Value"
        MAKER_INPUT = "MAKER_INPUT", "Maker Input"
        SYSTEM_GENERATED = "SYSTEM_GENERATED", "System Generated"
        PROJECT_CONTEXT = "PROJECT_CONTEXT", "Project Context"

    class InputType(models.TextChoices):
        TEXT = "text", "Text"
        DATE = "date", "Date"
        NUMBER = "number", "Number"
        SELECT = "select", "Select"

    template = models.ForeignKey(
        SafetyChecklistTemplate,
        on_delete=models.CASCADE,
        related_name="header_fields",
    )

    key = models.SlugField(
        max_length=100,
        help_text=(
            "Stable internal key. Example: format_no, equipment_id, "
            "scaffold_tag_no, lifting_capacity."
        ),
    )

    label = models.CharField(
        max_length=255,
        help_text="Visible label shown in checklist screen and PDF.",
    )

    order_index = models.PositiveIntegerField(default=0)

    row_index = models.PositiveIntegerField(
        default=1,
        help_text="Header row number in PDF/info card.",
    )

    column_index = models.PositiveSmallIntegerField(
        default=1,
        help_text="Header column position, normally 1 or 2.",
    )

    source = models.CharField(
        max_length=32,
        choices=Source.choices,
        default=Source.MAKER_INPUT,
    )

    input_type = models.CharField(
        max_length=20,
        choices=InputType.choices,
        default=InputType.TEXT,
    )

    default_value = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Configured default value for fixed fields or optional defaults.",
    )

    system_key = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text=(
            "Resolver key for system/context fields. "
            "Examples: report_no, inspection_date, project_name."
        ),
    )

    required = models.BooleanField(default=False)

    editable_by_maker = models.BooleanField(
        default=False,
        help_text="Only fields enabled here may be edited while Maker fills checklist.",
    )

    visible_in_report = models.BooleanField(default=True)
    visible_in_preview = models.BooleanField(default=True)

    validation_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Future validation config such as options, regex, min/max length.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["row_index", "column_index", "order_index", "id"]
        indexes = [
            models.Index(fields=["template", "row_index", "column_index"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "key"],
                name="uq_safety_template_header_field_key",
            ),
        ]

    def __str__(self):
        return f"{self.template_id} / {self.label}"


class SafetyTemplateQuestion(models.Model):
    """
    Question blueprint for a safety checklist template.
    These are later materialized into ChecklistItem + ChecklistItemOption.
    """

    class QuestionType(models.TextChoices):
        MULTIPLE_CHOICE = "multiple_choice", "Multiple choice"
        CHECKBOX = "checkbox", "Checkboxes"
        DROPDOWN = "dropdown", "Dropdown"
        SHORT_ANSWER = "short_answer", "Short answer"
        PARAGRAPH = "paragraph", "Paragraph"
        DATE = "date", "Date"
        FILE_UPLOAD = "file_upload", "File upload"
        SIGNATURE = "signature", "Signature"

    template = models.ForeignKey(
        SafetyChecklistTemplate,
        on_delete=models.CASCADE,
        related_name="questions",
    )

    order_index = models.PositiveIntegerField(default=0, db_index=True)

    text = models.TextField()
    description = models.TextField(blank=True, default="")

    type = models.CharField(
        max_length=32,
        choices=QuestionType.choices,
        default=QuestionType.MULTIPLE_CHOICE,
    )

    # For MC/checkbox/dropdown – mirrors structure from FinalPreview
    options = models.JSONField(
        default=list,
        blank=True,
        help_text="List of option labels in display order",
    )

    required = models.BooleanField(default=False)
    photo_required = models.BooleanField(default=False)

    class Meta:
        ordering = ["order_index", "id"]

    def __str__(self) -> str:
        return f"{self.order_index}. {self.text[:80]}"


class SafetyTemplateQuestionImage(models.Model):
    """
    Reference images for a SafetyTemplateQuestion.
    """
    question = models.ForeignKey(
        SafetyTemplateQuestion,
        on_delete=models.CASCADE,
        related_name="reference_images",
    )
    image = models.ImageField(
        upload_to="safety_template_reference_images/",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Image for question {self.question_id}"



class SafetyWorkflowTemplate(models.Model):
    """
    High-level workflow configuration for a safety checklist template.
    Controls who sees the checklist next (maker/checker/initializer/etc).
    """

    template = models.OneToOneField(
        SafetyChecklistTemplate,
        on_delete=models.CASCADE,
        related_name="workflow",
    )

    name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Optional label, e.g. 'Maker -> Checker -> Supervisor'",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.name or f"Workflow for template {self.template_id}"


class SafetyWorkflowStep(models.Model):
    """
    Single step in the safety workflow (dynamic routing).
    Does NOT directly change existing ChecklistItemSubmission statuses;
    you will interpret these steps when instantiating/executing.
    """

    class Role(models.TextChoices):
        INITIALIZER = "INITIALIZER", "Initializer"
        MAKER = "MAKER", "Maker"
        CHECKER = "CHECKER", "Checker"
        SUPERVISOR = "SUPERVISOR", "Supervisor"

    workflow = models.ForeignKey(
        SafetyWorkflowTemplate,
        on_delete=models.CASCADE,
        related_name="steps",
    )

    order_index = models.PositiveIntegerField(db_index=True)

    role = models.CharField(
        max_length=32,
        choices=Role.choices,
    )

    # How to auto-assign in this step (optional)
    assignment_rules = models.JSONField(
        default=dict,
        blank=True,
        help_text="Assignment rules, e.g. fixed user, role, group, etc.",
    )

    # Optional mapping to existing ChecklistItemSubmission statuses
    on_enter_status = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Status to set when this step becomes active (optional)",
    )
    on_approve_status = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Status to set on approve (optional)",
    )
    on_reject_status = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Status to set on reject (optional)",
    )

    notify_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Notification configuration (who to notify on enter/complete)",
    )

    class Meta:
        ordering = ["order_index", "id"]

    def __str__(self) -> str:
        return f"{self.order_index}. {self.get_role_display()} ({self.workflow_id})"


class SafetyChecklistWorkflowAssignment(models.Model):
    """
    Manager-defined movement: who receives the checklist at each step.
    Only for checklists with safety_template_id set. Does NOT affect legacy checklists.
    """

    class Role(models.TextChoices):
        INITIALIZER = "INITIALIZER", "Initializer"
        MAKER = "MAKER", "Maker"
        CHECKER = "CHECKER", "Checker"
        SUPERVISOR = "SUPERVISOR", "Supervisor"

    checklist = models.ForeignKey(
        Checklist,
        on_delete=models.CASCADE,
        related_name="safety_workflow_assignments",
    )
    order_index = models.PositiveIntegerField(
        help_text="1 = first receiver, 2 = second, etc.",
    )
    role = models.CharField(max_length=32, choices=Role.choices)
    user_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text=(
            "User ID from Users microservice. NULL means role pool assignment, "
            "for example all project safety officers for CHECKER."
        ),
    )
    user_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["order_index", "id"]
        indexes = [
            models.Index(fields=["checklist", "order_index"]),
        ]

    def __str__(self) -> str:
        return (
            f"Step {self.order_index}: {self.get_role_display()} (user={self.user_id})"
        )


class SafetyChecklistCurrentAssignee(models.Model):
    """
    Tracks who currently has the safety checklist.

    user_id NULL means role-pool assignment.
    Example:
    - role=CHECKER + user_id=NULL => all safety officers of that project can see/action it.
    - role=MAKER + user_id=993 => specific maker has it.
    """

    checklist = models.OneToOneField(
        Checklist,
        on_delete=models.CASCADE,
        related_name="safety_current_assignee",
    )

    role = models.CharField(
        max_length=32,
        choices=SafetyChecklistWorkflowAssignment.Role.choices,
        blank=True,
        default="",
        db_index=True,
    )

    user_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
    )

    user_name = models.CharField(max_length=255, blank=True, default="")
    step_index = models.PositiveIntegerField(default=0)
    assigned_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        if self.user_id:
            return f"Checklist {self.checklist_id} → user {self.user_id}"
        return f"Checklist {self.checklist_id} → role pool {self.role}"



class SafetyChecklistRuntimeState(models.Model):
    """
    Runtime approval-loop state for a generated safety checklist.
    One row per checklist.
    """

    class ApprovalMode(models.TextChoices):
        TILL_APPROVED = "TILL_APPROVED", "Till Approved"
        COUNT = "COUNT", "Fixed Round Count"

    checklist = models.OneToOneField(
        Checklist,
        on_delete=models.CASCADE,
        related_name="safety_runtime_state",
    )

    approval_mode = models.CharField(
        max_length=32,
        choices=ApprovalMode.choices,
        default=ApprovalMode.TILL_APPROVED,
        db_index=True,
    )

    max_review_rounds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Only used when approval_mode=COUNT.",
    )

    completed_review_rounds = models.PositiveIntegerField(
        default=0,
        help_text="How many checker review rounds are completed.",
    )

    current_round = models.PositiveIntegerField(default=1)

    is_closed = models.BooleanField(default=False)
    closed_reason = models.CharField(max_length=255, blank=True, default="")
    closed_at = models.DateTimeField(null=True, blank=True)

    last_reviewed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["approval_mode", "is_closed"]),
            models.Index(fields=["completed_review_rounds"]),
        ]

    def __str__(self):
        return f"Checklist {self.checklist_id} - {self.approval_mode}"



class SafetyChecklistReportRow(models.Model):
    """
    Snapshot of each checklist question for PDF report.
    before_status = when first inspected by Checker.
    after_status = final status when completed (always Yes).
    """

    checklist = models.ForeignKey(
        Checklist,
        on_delete=models.CASCADE,
        related_name="report_rows",
    )
    item_id = models.IntegerField(db_index=True)
    item_order = models.IntegerField(default=0)
    question = models.TextField()
    before_status = models.CharField(max_length=10, null=True, blank=True)  # YES/NO/NA
    after_status = models.CharField(
        max_length=10, null=True, blank=True
    )  # YES when completed
    approved_by_name = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        ordering = ["item_order", "item_id"]
        indexes = [models.Index(fields=["checklist"])]


class SafetyReportArtifact(models.Model):
    """
    Tracks generated report files for a checklist and the template version used.
    Useful for re-download, audit, and regenerate.
    """

    class OutputFormat(models.TextChoices):
        XLSX = "xlsx", "XLSX"
        DOCX = "docx", "DOCX"
        PDF = "pdf", "PDF"

    org_id = models.IntegerField(db_index=True)
    project_id = models.IntegerField(db_index=True)

    checklist = models.ForeignKey(
        Checklist,
        on_delete=models.CASCADE,
        related_name="safety_report_artifacts",
    )
    template = models.ForeignKey(
        SafetyChecklistTemplate,
        on_delete=models.PROTECT,
        related_name="report_artifacts",
    )
    template_version = models.PositiveIntegerField()

    input_payload = models.JSONField(
        default=dict,
        blank=True,
        help_text="Final answer payload used to render this artifact",
    )
    output_file_key = models.CharField(
        max_length=512,
        help_text="Object storage key/path of generated file",
    )
    output_format = models.CharField(
        max_length=16,
        choices=OutputFormat.choices,
        default=OutputFormat.PDF,
    )

    generated_by_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="User id from User Service who triggered generation",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "project_id", "checklist", "created_at"]),
            models.Index(fields=["template", "template_version"]),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return (
            f"Report {self.output_format.upper()} for checklist {self.checklist_id} "
            f"(template {self.template_id} v{self.template_version})"
        )



class SafetyReportNumberSequence(models.Model):
    """
    Per safety template + prefix report number sequence.

    Example:
    template_id=12, prefix=ADL-NEST-AC
    last_number=2
    Next generated report no = ADL-NEST-AC-03
    """

    template_id = models.IntegerField(db_index=True)
    prefix = models.CharField(max_length=100, db_index=True)
    last_number = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("template_id", "prefix")
        indexes = [
            models.Index(fields=["template_id", "prefix"]),
        ]

    def __str__(self):
        return f"{self.prefix} / Template {self.template_id} / Last {self.last_number}"


class SafetyChecklistResponseLog(models.Model):
    """
    Immutable audit/history log for every safety checklist response round.
    Do not update these rows after creation.
    """

    class ActorRole(models.TextChoices):
        MAKER = "MAKER", "Maker"
        CHECKER = "CHECKER", "Checker"
        SUPERVISOR = "SUPERVISOR", "Supervisor"
        INITIALIZER = "INITIALIZER", "Initializer"

    class Action(models.TextChoices):
        CREATED = "CREATED", "Created"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        REWORK_SUBMITTED = "REWORK_SUBMITTED", "Rework Submitted"

    checklist = models.ForeignKey(
        Checklist,
        on_delete=models.CASCADE,
        related_name="safety_response_logs",
    )
    checklist_item = models.ForeignKey(
        ChecklistItem,
        on_delete=models.CASCADE,
        related_name="safety_response_logs",
    )
    submission = models.ForeignKey(
        ChecklistItemSubmission,
        on_delete=models.CASCADE,
        related_name="safety_response_logs",
    )

    round_no = models.PositiveIntegerField(default=1, db_index=True)

    actor_role = models.CharField(max_length=32, choices=ActorRole.choices)
    actor_id = models.IntegerField(db_index=True)
    actor_name = models.CharField(max_length=255, blank=True, default="")

    action = models.CharField(max_length=32, choices=Action.choices)

    answer = models.CharField(max_length=50, blank=True, default="")
    remarks = models.TextField(blank=True, default="")
    photo = models.ImageField(
        upload_to="safety_response_logs/",
        null=True,
        blank=True,
    )
    
    signature = models.ImageField(
        upload_to="safety_response_signatures/",
        null=True,
        blank=True,
        help_text="Actor signature captured for this maker/checker/supervisor action.",
    )

    status_from = models.CharField(max_length=64, blank=True, default="")
    status_to = models.CharField(max_length=64, blank=True, default="")

    extra = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["checklist_id", "round_no", "id"]
        indexes = [
            models.Index(fields=["checklist", "round_no"]),
            models.Index(fields=["checklist_item", "round_no"]),
            models.Index(fields=["actor_id", "actor_role"]),
        ]

    def __str__(self):
        return f"{self.checklist_id} / {self.checklist_item_id} / R{self.round_no} / {self.actor_role}"



# =============================================================================
# Permit To Work — implementations in permit_models.py (not mixed with Checklist)
# =============================================================================
from .permit_models import (  # noqa: E402,F401
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFieldDefinition,
    PTWFormTemplate,
    PTWFormTemplateFlow,
    PTWFormTemplateField,
    PTWReportTemplate,
    PermitSignature,
    PermitStageAssignment,
    PermitStatus,
    PermitToWork,
    PermitWorkflowAction,
    PermitWorkflowLog,
)
