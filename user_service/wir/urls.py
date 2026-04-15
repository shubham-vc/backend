from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import WorkInspectionRequestViewSet, WIRWorkflowActionViewSet

router = DefaultRouter()
router.register(r"wir", WorkInspectionRequestViewSet, basename="wir")
router.register(r"wir-actions", WIRWorkflowActionViewSet, basename="wir-actions")

urlpatterns = [
    path("", include(router.urls)),
]
