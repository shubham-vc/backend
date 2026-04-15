from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    FormTemplateViewSet,
    FormTemplateVersionViewSet,
    FormAssignmentViewSet,
    FieldDefinitionViewSet,
    FormAssetViewSet,
    FormResponseViewSet,
    AssignedFormsForProjectAPIView,
    FormPackViewSet,
    FormPackItemViewSet,
    ApplyFormPacksToProjectAPIView,

)
from .views_excel import FormExcelPreviewAPIView


router = DefaultRouter()
router.register(r"templates", FormTemplateViewSet, basename="forms-templates")
router.register(r"template-versions", FormTemplateVersionViewSet, basename="forms-template-versions")
router.register(r"assignments", FormAssignmentViewSet, basename="forms-assignments")
router.register(r"fields", FieldDefinitionViewSet, basename="forms-fields")
router.register(r"assets", FormAssetViewSet, basename="forms-assets")
router.register(r"responses", FormResponseViewSet, basename="forms-responses")
router.register(r"packs", FormPackViewSet, basename="forms-packs")
router.register(r"pack-items", FormPackItemViewSet, basename="forms-pack-items")




urlpatterns = [
    
    path("excel/preview/", FormExcelPreviewAPIView.as_view(), name="form-excel-preview"),
    path(
        "packs/apply-to-project/",
        ApplyFormPacksToProjectAPIView.as_view(),
        name="forms-apply-packs-to-project",
    ),
    path("assigned/", AssignedFormsForProjectAPIView.as_view(), name="forms-assigned-for-project"),
    path("", include(router.urls)),
]
