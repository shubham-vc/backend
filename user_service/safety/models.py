from django.db import models

# Create your models here.
# safety/models.py

from decimal import Decimal
from django.conf import settings
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SafetySession(TimeStampedModel):
    """
    One unified model for both modes:
      - SELF_PACED: video/ppt/pdf assets + optional quiz + user progress (view/complete)
      - IN_PERSON: leader marks attendance + photos (group + per participant) + report lock
    """

    class Mode(models.TextChoices):
        SELF_PACED = "SELF_PACED", "Self Paced"
        IN_PERSON = "IN_PERSON", "In Person"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        ARCHIVED = "ARCHIVED", "Archived"

    # ✅ tenant scope = accounts.User.org (IntegerField in your system)
    org_id = models.IntegerField(db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_sessions_created",
    )

    mode = models.CharField(max_length=20, choices=Mode.choices, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    location = models.CharField(max_length=255, blank=True, default="")

    # Optional schedule + compliance
    scheduled_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)

    acknowledgement_text = models.TextField(
        blank=True,
        default="I confirm I have understood the safety training/session.",
    )

    published_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    # ✅ IN_PERSON: one leader
    in_person_leader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_sessions_led",
        null=True,
        blank=True,
    )

    # ✅ IN_PERSON: report submit lock (leader locked; manager can still edit)
    report_submitted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    report_submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_reports_submitted",
        null=True,
        blank=True,
    )
    topics_discussed = models.TextField(blank=True, default="")

    class Meta:
        indexes = [
            models.Index(fields=["org_id", "status", "mode"]),
            models.Index(fields=["org_id", "created_by"]),
            models.Index(fields=["org_id", "mode", "report_submitted_at"]),
        ]
        ordering = ["-created_at"]

    def publish(self):
        self.status = self.Status.PUBLISHED
        self.published_at = timezone.now()
        self.save(update_fields=["status", "published_at", "updated_at"])

    def archive(self):
        self.status = self.Status.ARCHIVED
        self.archived_at = timezone.now()
        self.save(update_fields=["status", "archived_at", "updated_at"])

    @property
    def leader_locked(self):
        return bool(self.report_submitted_at)

    def __str__(self):
        return f"{self.title} ({self.mode})"


class SafetySessionProject(TimeStampedModel):
    """
    Multi-project support (no local Project table in User Service).
    Store project_id as int (from ProjectService).
    """

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="projects"
    )
    project_id = models.IntegerField(db_index=True)
    project_label = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "project_id"],
                name="uniq_safety_session_project",
            )
        ]
        indexes = [
            models.Index(fields=["project_id", "session"]),
        ]

    def __str__(self):
        return f"{self.session_id} -> {self.project_id}"


class SafetySessionAssignment(TimeStampedModel):
    """
    Who can see the session (visibility restricted).
    """

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="assignments"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="safety_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_assignments_done",
        null=True,
        blank=True,
    )
    assigned_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                name="uniq_safety_session_user_assignment",
            )
        ]
        indexes = [
            models.Index(fields=["user", "assigned_at"]),
            models.Index(fields=["session", "assigned_at"]),
        ]

    def __str__(self):
        return f"{self.session_id} -> {self.user_id}"


class SafetySessionAsset(TimeStampedModel):
    """
    Video/PPT/PDF content for SELF_PACED sessions (can also attach to IN_PERSON if needed).
    """

    class AssetType(models.TextChoices):
        VIDEO = "VIDEO", "Video"
        PPT = "PPT", "PPT"
        PDF = "PDF", "PDF"
        OTHER = "OTHER", "Other"

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="assets"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_assets_uploaded",
    )
    asset_type = models.CharField(
        max_length=10, choices=AssetType.choices, db_index=True
    )
    title = models.CharField(max_length=255, blank=True, default="")
    file = models.FileField(upload_to="safety/assets/%Y/%m/")
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "asset_type"]),
            models.Index(fields=["session", "uploaded_at"]),
        ]
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.session_id} {self.asset_type}"


class SafetySessionProgress(TimeStampedModel):
    """
    Self-paced completion tracking ("I have watched/seen").
    """

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="progress"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="safety_progress",
    )

    started_at = models.DateTimeField(null=True, blank=True)
    viewed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    acknowledged = models.BooleanField(default=False)
    acknowledgement_text = models.TextField(blank=True, default="")

    # optional future tracking
    last_position_seconds = models.IntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                name="uniq_safety_progress_user_session",
            )
        ]
        indexes = [
            models.Index(fields=["user", "completed_at"]),
            models.Index(fields=["session", "completed_at"]),
        ]

    def __str__(self):
        return f"{self.session_id} {self.user_id}"


# -------------------- QUIZ (Optional per session) --------------------


class SafetyQuiz(TimeStampedModel):
    """
    One quiz per session (optional).
    """

    session = models.OneToOneField(
        SafetySession, on_delete=models.CASCADE, related_name="quiz"
    )

    pass_mark = models.PositiveSmallIntegerField(default=70)  # percentage
    attempt_limit = models.PositiveSmallIntegerField(default=1)
    allow_retakes = models.BooleanField(default=False)

    shuffle_questions = models.BooleanField(default=False)
    shuffle_options = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Quiz for session {self.session_id}"


class SafetyQuizQuestion(TimeStampedModel):
    class QuestionType(models.TextChoices):
        SINGLE = "SINGLE", "Single Choice"
        MULTI = "MULTI", "Multi Choice"
        TRUE_FALSE = "TRUE_FALSE", "True/False"

    quiz = models.ForeignKey(
        SafetyQuiz, on_delete=models.CASCADE, related_name="questions"
    )
    order = models.PositiveIntegerField(default=0, db_index=True)
    question_text = models.TextField()
    question_type = models.CharField(max_length=20, choices=QuestionType.choices)
    points = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(fields=["quiz", "order"]),
        ]
        ordering = ["order", "id"]

    def __str__(self):
        return f"Q{self.id} ({self.question_type})"


class SafetyQuizOption(TimeStampedModel):
    question = models.ForeignKey(
        SafetyQuizQuestion, on_delete=models.CASCADE, related_name="options"
    )
    order = models.PositiveIntegerField(default=0, db_index=True)
    option_text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(fields=["question", "order"]),
        ]
        ordering = ["order", "id"]

    def __str__(self):
        return f"Opt{self.id}"


class SafetyQuizSubmission(TimeStampedModel):
    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        SUBMITTED = "SUBMITTED", "Submitted"

    quiz = models.ForeignKey(
        SafetyQuiz, on_delete=models.CASCADE, related_name="submissions"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="safety_quiz_submissions",
    )
    attempt_no = models.PositiveSmallIntegerField(default=1, db_index=True)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.IN_PROGRESS
    )

    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    score = models.PositiveIntegerField(default=0)
    max_score = models.PositiveIntegerField(default=0)
    percentage = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal("0.00")
    )
    passed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["quiz", "user", "attempt_no"],
                name="uniq_safety_quiz_attempt",
            )
        ]
        indexes = [
            models.Index(fields=["user", "started_at"]),
            models.Index(fields=["quiz", "submitted_at"]),
        ]
        ordering = ["-started_at"]

    def __str__(self):
        return f"Submission {self.id} quiz={self.quiz_id} user={self.user_id}"


class SafetyQuizAnswer(TimeStampedModel):
    submission = models.ForeignKey(
        SafetyQuizSubmission, on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(
        SafetyQuizQuestion, on_delete=models.CASCADE, related_name="answers"
    )
    selected_options = models.ManyToManyField(
        SafetyQuizOption,
        blank=True,
        related_name="selected_in_answers",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "question"],
                name="uniq_safety_answer_per_question",
            )
        ]

    def __str__(self):
        return f"Ans sub={self.submission_id} q={self.question_id}"


# -------------------- IN-PERSON (Photos + Attendance) --------------------


class SafetySessionPhoto(TimeStampedModel):
    class PhotoKind(models.TextChoices):
        GROUP = "GROUP", "Group"
        PARTICIPANT = "PARTICIPANT", "Participant"

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="photos"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_photos_uploaded",
    )

    # ✅ NEW: group vs participant photo
    kind = models.CharField(
        max_length=20,
        choices=PhotoKind.choices,
        default=PhotoKind.GROUP,
        db_index=True,
    )

    # ✅ NEW: when kind=PARTICIPANT
    participant_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="safety_participant_photos",
    )

    image = models.ImageField(upload_to="safety/photos/%Y/%m/")
    caption = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "uploaded_at"]),
            models.Index(fields=["session", "kind"]),
            models.Index(fields=["session", "participant_user"]),
        ]
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"Photo {self.id} session={self.session_id} kind={self.kind}"


class SafetySessionAttendance(TimeStampedModel):
    class AttendanceStatus(models.TextChoices):
        PRESENT = "PRESENT", "Present"
        ABSENT = "ABSENT", "Absent"
        UNKNOWN = "UNKNOWN", "Unknown"

    session = models.ForeignKey(
        SafetySession, on_delete=models.CASCADE, related_name="attendance"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="safety_attendance",
    )

    status = models.CharField(
        max_length=10,
        choices=AttendanceStatus.choices,
        default=AttendanceStatus.UNKNOWN,
    )

    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_attendance_marked",
        null=True,
        blank=True,
    )
    marked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                name="uniq_safety_attendance_user_session",
            )
        ]
        indexes = [
            models.Index(fields=["session", "status"]),
            models.Index(fields=["user", "marked_at"]),
        ]

    def __str__(self):
        return f"{self.session_id} {self.user_id} {self.status}"


# -------------------- SAFETY OBSERVATION (CreateSafetyObservation form) --------------------


class SafetyObservation(TimeStampedModel):
    """
    Safety observation report (unsafe act, near miss, etc.).
    Fields aligned with CreateSafetyObservation.jsx form.
    """

    class Type(models.TextChoices):
        UNSAFE_ACT = "unsafe_act", "Unsafe Act"
        UNSAFE_CONDITION = "unsafe_condition", "Unsafe Condition"
        NEAR_MISS = "near_miss", "Near Miss"
        POSITIVE_OBSERVATION = "positive_observation", "Positive Observation"

    class Category(models.TextChoices):
        PPE = "ppe", "PPE"
        HOUSEKEEPING = "housekeeping", "Housekeeping"
        FIRE_SAFETY = "fire_safety", "Fire Safety"
        ELECTRICAL = "electrical", "Electrical"
        CHEMICAL = "chemical", "Chemical"
        ERGONOMICS = "ergonomics", "Ergonomics"
        FALL_PROTECTION = "fall_protection", "Fall Protection"
        OTHER = "other", "Other"

    class RiskLevel(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class TurnaroundTime(models.TextChoices):
        H24 = "24_hours", "24 Hours"
        H48 = "48_hours", "48 Hours"
        WEEK1 = "1_week", "1 Week"
        WEEKS2 = "2_weeks", "2 Weeks"
        MONTH1 = "1_month", "1 Month"

    class Source(models.TextChoices):
        FIELD_INSPECTION = "field_inspection", "Field Inspection"
        ROUTINE_WALKTHROUGH = "routine_walkthrough", "Routine Walkthrough"
        INCIDENT_INVESTIGATION = "incident_investigation", "Incident Investigation"
        EMPLOYEE_REPORT = "employee_report", "Employee Report"
        AUDIT = "audit", "Audit"

    class Area(models.TextChoices):
        WORKSHOP = "workshop", "Workshop"
        OFFICE = "office", "Office"
        WAREHOUSE = "warehouse", "Warehouse"
        CONSTRUCTION_SITE = "construction_site", "Construction Site"
        OUTDOOR = "outdoor", "Outdoor"
        LABORATORY = "laboratory", "Laboratory"

    org_id = models.IntegerField(db_index=True, null=True, blank=True)
    project_id = models.IntegerField(null=True, blank=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="safety_observations_created",
        null=True,
        blank=True,
    )

    type = models.CharField(max_length=32, choices=Type.choices, db_index=True)
    category = models.CharField(max_length=32, choices=Category.choices, db_index=True)
    details = models.TextField()
    recommendation = models.TextField(blank=True, default="")
    location_of_breach = models.CharField(max_length=255, blank=True, default="")
    risk_level = models.CharField(
        max_length=20, choices=RiskLevel.choices, blank=True, default="", db_index=True
    )
    turnaround_time = models.CharField(
        max_length=20, choices=TurnaroundTime.choices, blank=True, default=""
    )
    source_of_observation = models.CharField(
        max_length=32, choices=Source.choices, blank=True, default=""
    )
    area_of_observation = models.CharField(
        max_length=32, choices=Area.choices, blank=True, default=""
    )

    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="safety_observations_assigned",
        null=True,
        blank=True,
    )
    informed_people = models.CharField(max_length=500, blank=True, default="")
    involved_person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="safety_observations_involved",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["org_id", "created_at"]),
            models.Index(fields=["project_id", "created_at"]),
            models.Index(fields=["created_by", "created_at"]),
            models.Index(fields=["type", "category"]),
        ]

    def __str__(self):
        return f"SafetyObservation #{self.id} ({self.type})"

class SafetyObservationMedia(TimeStampedModel):
    """Photo/Video attachments for a safety observation."""

    observation = models.ForeignKey(
        SafetyObservation,
        on_delete=models.CASCADE,
        related_name="media",
    )
    file = models.FileField(upload_to="safety/observations/%Y/%m/")
    caption = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"Media {self.id} obs={self.observation_id}"
