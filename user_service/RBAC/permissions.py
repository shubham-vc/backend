from rest_framework.permissions import BasePermission


class IsRBACAdmin(BasePermission):
    """
    Phase-1 permission:
    Only superuser/staff/manager can manage RBAC roles.

    Later we can connect this with accounts.UserAccessRole ADMIN.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        return bool(
            getattr(user, "is_superuser", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_manager", False)
        )