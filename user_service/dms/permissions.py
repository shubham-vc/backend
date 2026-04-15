from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """
    Basic authenticated + owner-only object access.
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        return getattr(obj, "created_by_id", None) == request.user.id
