from django.db import models

# Create your models here.
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q, F


SCHEDULE_STATUS_CHOICES = [
    ("ACTIVE", "Active"),
    ("COMPLETED", "Completed"),
    ("REJECTED", "Rejected"),
]


class ScheduleUserRole(models.TextChoices):
    CHECKER = "CHECKER", "Checker"
    # future safe (abhi use na karo to bhi ok)
    INITIALIZER = "INITIALIZER", "Initializer"
    MAKER = "MAKER", "Maker"
    SUPERVISOR = "SUPERVISOR", "Supervisor"


class Schedule(models.Model):
    """
    Manager schedules existing checklists by selecting:
      purpose/phase/stage + tower/flats + users (filtered)
    """

    project_id = models.IntegerField(db_index=True)

    purpose_id = models.IntegerField(db_index=True)
    phase_id = models.IntegerField(null=True, blank=True, db_index=True)
    stage_id = models.IntegerField(null=True, blank=True, db_index=True)

    start_date = models.DateField()
    end_date = models.DateField()

    remind_before_days = models.PositiveSmallIntegerField(
        default=0, validators=[MinValueValidator(0)]
    )

    # New flow behavior:
    # True => scheduled checklists should go directly to selected CHECKERS
    direct_to_checkers = models.BooleanField(default=True)

    status = models.CharField(
        max_length=12, choices=SCHEDULE_STATUS_CHOICES, default="ACTIVE", db_index=True
    )

    rejected_by_id = models.IntegerField(null=True, blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    created_by_id = models.IntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["project_id", "purpose_id", "phase_id", "stage_id"], name="ix_sched_scope"),
            models.Index(fields=["start_date", "end_date"], name="ix_sched_dates"),
            models.Index(fields=["status"], name="ix_sched_status"),
            models.Index(fields=["is_active"], name="ix_sched_active"),
        ]
        constraints = [
            models.CheckConstraint(
                check=Q(end_date__gte=F("start_date")),
                name="chk_sched_end_gte_start",
            ),
        ]

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("end_date must be the same as or after start_date.")

    @property
    def reminder_date(self):
        if not self.start_date:
            return None
        return self.start_date - timedelta(days=int(self.remind_before_days or 0))

    def __str__(self):
        return f"Schedule[{self.id}] project={self.project_id} stage={self.stage_id} ({self.start_date}→{self.end_date})"


class ScheduleChecklist(models.Model):
    """
    Which checklists are scheduled in this schedule.
    Manager selects checklists -> rows here.
    """
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name="checklists")
    checklist = models.ForeignKey("checklists.Checklist", on_delete=models.CASCADE, related_name="schedule_links")

    is_active = models.BooleanField(default=True, db_index=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("schedule", "checklist")
        indexes = [
            models.Index(fields=["schedule"], name="ix_schedchk_schedule"),
            models.Index(fields=["checklist"], name="ix_schedchk_checklist"),
            models.Index(fields=["is_active"], name="ix_schedchk_active"),
        ]

    def __str__(self):
        return f"ScheduleChecklist schedule={self.schedule_id} checklist={self.checklist_id}"


class ScheduleAssignee(models.Model):
    """
    Selected users for this schedule (mostly CHECKER).
    """
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name="assignees")
    user_id = models.IntegerField(db_index=True)
    role = models.CharField(
        max_length=20, choices=ScheduleUserRole.choices, default=ScheduleUserRole.CHECKER, db_index=True
    )

    is_active = models.BooleanField(default=True, db_index=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("schedule", "user_id", "role")
        indexes = [
            models.Index(fields=["schedule", "role"], name="ix_schedasg_schedule_role"),
            models.Index(fields=["user_id"], name="ix_schedasg_user"),
            models.Index(fields=["is_active"], name="ix_schedasg_active"),
        ]

    def __str__(self):
        return f"ScheduleAssignee schedule={self.schedule_id} user={self.user_id} role={self.role}"


class ScheduleTarget(models.Model):
    """
    Tower/flats scope selection.
    Keep only what you need now; rest optional for future.
    """
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name="targets")

    building_id = models.IntegerField(null=True, blank=True, db_index=True)  # tower
    level_id = models.IntegerField(null=True, blank=True, db_index=True)

    zone_id = models.IntegerField(null=True, blank=True, db_index=True)
    subzone_id = models.IntegerField(null=True, blank=True, db_index=True)

    flat_id = models.IntegerField(null=True, blank=True, db_index=True)
    room_id = models.IntegerField(null=True, blank=True, db_index=True)

    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["schedule"], name="ix_schedtgt_schedule"),
            models.Index(fields=["building_id"], name="ix_schedtgt_building"),
            models.Index(fields=["flat_id"], name="ix_schedtgt_flat"),
        ]

    def __str__(self):
        return f"ScheduleTarget schedule={self.schedule_id} building={self.building_id} flat={self.flat_id}"
