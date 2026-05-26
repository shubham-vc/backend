from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings
from django.db.models import JSONField

USER_ROLE_CHOICES = (
    ("ADMIN", "Admin"),
    ("Intializer", "Intializer"),
    ("SUPERVISOR", "Supervisor"),
    ("CHECKER", "Checker"),
    ("STAFF", "Staff"),
    ("MAKER", "Maker"),
    ("SECURITY_GUARD", "Security Guard"),
    # ('INSPECTOR', 'Inspector'),
    ("PROJECT_MANAGER", "Project Manager"),
    ("PROJECT_HEAD", "Project Head"),
)

USER_TYPE_CHOICES = (
    ("INTERNAL", "Internal"),
    ("EXTERNAL", "External"),
)


class User(AbstractUser):
    phone_number = models.CharField(max_length=15, blank=True)
    has_access = models.BooleanField(default=True)
    is_safetyOfficer = models.BooleanField(default=False, db_index=True)
    is_client = models.BooleanField(default=False)
    is_manager = models.BooleanField(default=False)
    is_project_manager = models.BooleanField(default=False)
    is_project_head = models.BooleanField(default=False)
    org = models.IntegerField(null=True, blank=True)
    company = models.IntegerField(null=True, blank=True)
    entity = models.IntegerField(null=True, blank=True)
    adharcard_nummber = models.CharField(
        max_length=12, null=True, blank=True
    )  # Aadhaar
    photo = models.ImageField(upload_to="user_photos/", null=True, blank=True)  # upload
    face_templates = models.JSONField(default=list, blank=True)
    
    
    user_type = models.CharField(
        max_length=10,
        choices=USER_TYPE_CHOICES,
        default="INTERNAL",
        db_index=True,
    )
    
    contractor_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
    )
    
    
    created_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_users",
    )
    signature = models.ImageField(
        upload_to="user_signatures/",
        null=True,
        blank=True,
        help_text="User's default signature image",
    )
    signature_width = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Preferred signature display width in px",
    )
    signature_height = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Preferred signature display height in px",
    )

    def __str__(self):
        return self.username
    
    @property
    def is_external(self):
        return self.user_type == "EXTERNAL"


class UserAccess(models.Model):
    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="accesses"
    )
    project_id = models.IntegerField(null=True, blank=True)
    building_id = models.IntegerField(null=True, blank=True)
    zone_id = models.IntegerField(null=True, blank=True)
    flat_id = models.IntegerField(null=True, blank=True)

    All_checklist = models.BooleanField(default=False)
    purpose_id = models.IntegerField(null=True, blank=True, db_index=True)
    phase_id = models.IntegerField(null=True, blank=True, db_index=True)
    stage_id = models.IntegerField(null=True, blank=True, db_index=True)

    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    all_cat = models.BooleanField(default=False)
    category = models.IntegerField(null=True, blank=True)
    CategoryLevel1 = models.IntegerField(null=True, blank=True)
    CategoryLevel2 = models.IntegerField(null=True, blank=True)
    CategoryLevel3 = models.IntegerField(null=True, blank=True)
    CategoryLevel4 = models.IntegerField(null=True, blank=True)
    CategoryLevel5 = models.IntegerField(null=True, blank=True)
    CategoryLevel6 = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} Access to Project {self.project_id}"


class UserAccessRole(models.Model):
    user_access = models.ForeignKey(
        UserAccess, on_delete=models.CASCADE, related_name="roles"
    )
    role = models.CharField(max_length=50, choices=USER_ROLE_CHOICES)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user_access", "role")


# accounts/models.py  (add this)
from django.conf import settings
from django.db import models


class Attendance(models.Model):
    ACTION_CHOICES = [
        ("IN", "Check-in"),
        ("OUT", "Check-out"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="attendances",
    )
    project_id = models.IntegerField(db_index=True)
    action = models.CharField(max_length=3, choices=ACTION_CHOICES)

    # check-in fields
    check_in_at = models.DateTimeField(null=True, blank=True)
    lat_in = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lon_in = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    face_distance_in = models.FloatField(null=True, blank=True)
    is_match_in = models.BooleanField(default=False)

    # check-out fields
    check_out_at = models.DateTimeField(null=True, blank=True)
    lat_out = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lon_out = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    face_distance_out = models.FloatField(null=True, blank=True)
    is_match_out = models.BooleanField(default=False)

    # anything extra you want to store (device info, IP, notes, etc.)
    meta = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "project_id"]),
            models.Index(fields=["project_id", "created_at"]),
            models.Index(fields=["action"]),
        ]

    def __str__(self):
        return f"{self.user_id} {self.action} @ {self.created_at:%Y-%m-%d %H:%M}"


# accounts/models.py (append)

from django.conf import settings
from django.db import models


class UserDevice(models.Model):
    PLATFORM_CHOICES = [
        ("android", "Android"),
        ("ios", "iOS"),
        ("web", "Web"),
    ]

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="devices",
    )
    token = models.CharField(max_length=512, db_index=True)  # FCM token
    platform = models.CharField(
        max_length=16, choices=PLATFORM_CHOICES, default="android"
    )
    device_id = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    app = models.CharField(max_length=64, null=True, blank=True)  # optional app name
    is_active = models.BooleanField(default=True)

    last_seen = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = ("user", "token")  # avoid duplicates

    def __str__(self):
        return f"{self.user_id} @ {self.platform} active={self.is_active}"


from django.db import models
from django.utils import timezone
from datetime import timedelta


class PasswordResetOTP(models.Model):
    email = models.EmailField()
    code = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    used = models.BooleanField(default=False)

    def is_expired(self):
        return self.created_at < timezone.now() - timedelta(minutes=10)
