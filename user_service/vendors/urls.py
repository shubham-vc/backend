from django.urls import path

from .views import (
    VendorDetailAPIView,
    VendorDirectoryAPIView,
    VendorInvitationCompleteAPIView,
    VendorInvitationVerifyAPIView,
    VendorInviteAPIView,
)

urlpatterns = [
    path("vendors/directory/", VendorDirectoryAPIView.as_view(), name="vendor-directory"),
    path("vendors/directory/<int:pk>/", VendorDetailAPIView.as_view(), name="vendor-detail"),
    path("vendors/invite/", VendorInviteAPIView.as_view(), name="vendor-invite"),
    path(
        "vendors/invitations/verify/<str:token>/",
        VendorInvitationVerifyAPIView.as_view(),
        name="vendor-invitation-verify",
    ),
    path(
        "vendors/invitations/complete/<str:token>/",
        VendorInvitationCompleteAPIView.as_view(),
        name="vendor-invitation-complete",
    ),
]