# scheduling/urls.py
from django.urls import path
from .views import (
    ScheduleCreateAPIView,
    ScheduleListAPIView,
    MyScheduleListAPIView,
    MyScheduledChecklistsAPIView,  # ✅ NEW
)

urlpatterns = [
    # Create schedule
    path("schedules/create/", ScheduleCreateAPIView.as_view(), name="schedule-create"),

    # List (aliases for FE fallbacks)
    path("schedules/list/", ScheduleListAPIView.as_view(), name="schedule-list"),
    path("schedules/", ScheduleListAPIView.as_view(), name="schedule-list-alias-1"),
    path("list/", ScheduleListAPIView.as_view(), name="schedule-list-alias-2"),
    path("", ScheduleListAPIView.as_view(), name="schedule-list-root"),

    # My schedules (created by me OR assigned to me)
    path("schedules/my/", MyScheduleListAPIView.as_view(), name="schedule-my"),
    path("my/", MyScheduleListAPIView.as_view(), name="schedule-my-alias"),

    # ✅ NEW: My scheduled checklists (only assigned user will see)
    path(
        "my-scheduled-checklists/",
        MyScheduledChecklistsAPIView.as_view(),
        name="my-scheduled-checklists",
    ),
]
