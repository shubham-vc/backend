from rest_framework.permissions import BasePermission, IsAuthenticated


class IsAuthenticatedVendorUser(IsAuthenticated):
    """Directory and invite require a logged-in user (JWT)."""

    pass


class AllowPublicVendorOnboarding(BasePermission):
    """Token-based onboarding endpoints are public."""

    def has_permission(self, request, view):
        return True
