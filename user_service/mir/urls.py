from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    MaterialInspectionRequestViewSet,
    MIRWorkflowActionViewSet,
)

router = DefaultRouter()

# 🔹 Main MIR form:
#   /api/mir/              -> list/create
#   /api/mir/{id}/         -> retrieve/update
#   /api/mir/{id}/forward/ -> forward
#   /api/mir/{id}/accept/  -> accept
#   /api/mir/{id}/reject/  -> reject
#   /api/mir/{id}/sign_store/
#   /api/mir/{id}/sign_qc/
#   /api/mir/{id}/sign_project_incharge/
router.register(r"mir", MaterialInspectionRequestViewSet, basename="mir")

# 🔹 Workflow history:
#   /api/mir-actions/?mir_id=123
router.register(r"mir-actions", MIRWorkflowActionViewSet, basename="mir-actions")

urlpatterns = [
    path("", include(router.urls)),
]

