"""DMS URLConf."""

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    FolderViewSet,
    DocumentViewSet,
    DraftViewSet,
    FileUploadView,
    FileDetailView,
    MinimumManpowerTemplateViewSet,
    QCAssetTemplateViewSet,
    ResourceRegisterView,
    MinimumManpowerRegisterView,
    QCAssetsRegisterView,
    CommunicationMatrixView,
    EscalationMatrixView,
    MinutesOfMeetingViewSet,
    BoxFileRegisterView,
    BoxFileRegisterRowViewSet,
    FileUploadView,
    FileDetailView,
    FileOpenView,
)

router = DefaultRouter()
router.register(r"folders", FolderViewSet, basename="dms-folder")
router.register(r"documents", DocumentViewSet, basename="dms-document")
router.register(r"drafts", DraftViewSet, basename="dms-draft")
router.register(
    r"manpower/templates",
    MinimumManpowerTemplateViewSet,
    basename="dms-manpower-template",
)
router.register(
    r"qc-assets/templates",
    QCAssetTemplateViewSet,
    basename="dms-qc-asset-template",
)
router.register(
    r"minutes-of-meeting",
    MinutesOfMeetingViewSet,
    basename="dms-minutes-of-meeting",
)
router.register(
    r"box-file-register/rows",
    BoxFileRegisterRowViewSet,
    basename="dms-box-file-row",
)

urlpatterns = [
    path("", include(router.urls)),
    path(
        "resource-register/",
        ResourceRegisterView.as_view(),
        name="dms-resource-register",
    ),
    path(
        "resource-register/minimum-manpower/",
        MinimumManpowerRegisterView.as_view(),
        name="dms-resource-register-minimum-manpower",
    ),
    path(
        "resource-register/qc-assets/",
        QCAssetsRegisterView.as_view(),
        name="dms-resource-register-qc-assets",
    ),
    path(
        "communication-matrix/",
        CommunicationMatrixView.as_view(),
        name="dms-communication-matrix",
    ),
    path(
        "escalation-matrix/",
        EscalationMatrixView.as_view(),
        name="dms-escalation-matrix",
    ),
    path(
        "box-file-register/",
        BoxFileRegisterView.as_view(),
        name="dms-box-file-register",
    ),
    path("files/upload/", FileUploadView.as_view(), name="dms-file-upload"),
    path("files/<uuid:pk>/open/", FileOpenView.as_view(), name="dms-file-open"),
    path("files/<uuid:pk>/", FileDetailView.as_view(), name="dms-file-detail"),
]
