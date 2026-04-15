# accounts/permissions.py

from rest_framework.permissions import BasePermission
from django.conf import settings

from django.contrib.auth import get_user_model
from .models import UserAccess, UserAccessRole

User = get_user_model()


# accounts/permissions.py

from rest_framework.permissions import BasePermission
from django.conf import settings


class IsAuthenticatedOrInternalService(BasePermission):
    """
    Ya to normal logged-in user (request.user.is_authenticated)
    YA phir internal microservice jo X-Internal-Service-Token bhej raha hai.
    Dono me se koi ek true ho to allow.
    """

    def has_permission(self, request, view):
        # 1) Internal service header check
        expected = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
        header_token = request.headers.get("X-Internal-Service-Token", "").strip()

        if expected and header_token and header_token == expected:
            # ChecklistMicroService / dusre services ke liye
            return True

        # 2) Normal DRF auth (Session / JWT / Token jo bhi configured hai)
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            return True

        return False


class IsInternalService(BasePermission):
    """
    Microservices ke beech internal calls ke liye.
    Checklist service X-Internal-Service-Token bhejega.
    """

    def has_permission(self, request, view):
        expected = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
        header_token = request.headers.get("X-Internal-Service-Token", "").strip()

        if not expected or not header_token:
            return False

        return header_token == expected


def user_has_admin_access_role(user) -> bool:
    """
    Returns True if the user has at least one active UserAccess with role 'ADMIN'.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return UserAccessRole.objects.filter(
        user_access__user=user,
        user_access__active=True,
        role="ADMIN",
    ).exists()


def is_org_admin_like(user) -> bool:
    """
    Central definition of 'org admin'-like users:
    - Super Admin (is_staff)
    - Any user flagged as manager (legacy is_manager)
    - Any user who has ADMIN role via UserAccessRole
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_staff", False):
        return True
    if getattr(user, "is_manager", False):
        return True
    if user_has_admin_access_role(user):
        return True
    return False
