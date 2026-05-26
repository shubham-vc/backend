# accounts/views_access_roles.py

from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import UserAccessRole, UserAccess, User
from .serializers import UserAccessRoleDetailSerializer

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q

# views_access_roles.py

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .permissions import IsInternalService

from .serializers import (
    UserStageAccessMultiProjectSerializer,
    UserSerializer,
    UserAccessSerializer,
    UserAccessRoleSerializer,
)


class UserStageAccessMultiProjectView(APIView):
    """
    POST /users/access-stage-tree/

    Ek hi request me:
    - ek user
    - multiple projects
    - har project ke andar: purpose → phases → stages → roles

    * Initializer ko yahan map NHI karte (woh pura project level pe alag flow se aayega).
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = UserStageAccessMultiProjectSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        result = serializer.save()
        user = result["user"]
        accesses = result["accesses"]
        roles = result["roles"]

        return Response(
            {
                "user": UserSerializer(user).data,
                "accesses": UserAccessSerializer(accesses, many=True).data,
                "roles": UserAccessRoleSerializer(roles, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )


class MyAccessRolesView(APIView):
    """
    GET /users/my-access-roles/

    Current logged-in user ke saare UserAccessRole + scope return karega.
    FE is list se dropdown banayega.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        roles_qs = (
            UserAccessRole.objects.select_related("user_access")
            .filter(user_access__user=request.user, user_access__active=True)
            .order_by(
                "user_access__project_id",
                "user_access__stage_id",
                "role",
                "id",
            )
        )

        serializer = UserAccessRoleDetailSerializer(roles_qs, many=True)
        return Response(serializer.data)


class UserAccessRoleDetailView(APIView):
    """
    GET /users/access-roles/<id>/

    Checklist microservice yahi API call karega.
    - Verify karega ki ye role current user ka hi hai.
    - Agar nahi, to 403.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        role = get_object_or_404(
            UserAccessRole.objects.select_related("user_access"),
            pk=pk,
        )

        # basic safety: jo user logged in hai, wohi apna role dekh sakta hai
        if role.user_access.user_id != request.user.id and not request.user.is_staff:
            return Response(
                {"detail": "You do not have permission to access this role."},
                status=403,
            )

        serializer = UserAccessRoleDetailSerializer(role)
        return Response(serializer.data)


class InternalUserAccessByRoleAPIView(APIView):
    """
    INTERNAL ONLY
    GET /internal/user-access-by-role/?project_id=109&flat_id=5728&role=CHECKER

    Response:
      [
        {"user_id": 787},
        {"user_id": 900}
      ]
    """

    permission_classes = [IsInternalService]

    def get(self, request):
        project_id = request.query_params.get("project_id")
        flat_id = request.query_params.get("flat_id")
        role = request.query_params.get("role")

        if not project_id or not role:
            return Response(
                {"detail": "project_id and role are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        role = str(role).upper()

        # Base filter: active accesses for project
        access_qs = UserAccess.objects.filter(
            project_id=project_id,
            active=True,
        )

        # Optional flat-wise narrowing:
        # same flat OR project-level (flat_id is null)
        if flat_id:
            access_qs = access_qs.filter(Q(flat_id=flat_id) | Q(flat_id__isnull=True))

        # Join roles table
        role_qs = UserAccessRole.objects.filter(
            user_access__in=access_qs, role__iexact=role
        ).select_related("user_access")

        user_ids = role_qs.values_list("user_access__user_id", flat=True).distinct()

        data = [{"user_id": uid} for uid in user_ids]

        return Response(data, status=status.HTTP_200_OK)


class InternalUserSafetyStatusAPIView(APIView):
    """
    INTERNAL ONLY

    GET /internal/user-safety-status/?user_id=995

    Used by checklist microservice to check whether current user is a safety officer.
    """

    permission_classes = [IsInternalService]

    def get(self, request):
        user_id = request.query_params.get("user_id")

        if not user_id:
            return Response(
                {"detail": "user_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = (
            User.objects.filter(id=user_id)
            .only("id", "is_safetyOfficer", "has_access", "org")
            .first()
        )

        if not user:
            return Response(
                {"detail": "User not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                "user_id": user.id,
                "is_safetyOfficer": bool(user.is_safetyOfficer),
                "is_safety_officer": bool(user.is_safetyOfficer),
                "has_access": bool(user.has_access),
                "org": user.org,
            },
            status=status.HTTP_200_OK,
        )


from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions

User = get_user_model()


class ContractorNameListAPIView(APIView):
    """
    Returns distinct contractor names within an organization and project.

    Used by INTERNAL maker while creating safety checklist.
    External makers don't need this dropdown.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org_id = request.query_params.get("org_id")
        project_id = request.query_params.get("project_id")

        if not org_id:
            return Response(
                {"detail": "org_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not project_id:
            return Response(
                {"detail": "project_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        contractor_names = (
            UserAccess.objects.filter(
                project_id=project_id,
                active=True,
                user__org=org_id,
                user__user_type__iexact="EXTERNAL",
                user__has_access=True,
            )
            .exclude(user__contractor_name__isnull=True)
            .exclude(user__contractor_name__exact="")
            .values_list("user__contractor_name", flat=True)
            .distinct()
            .order_by("user__contractor_name")
        )

        return Response(
            [
                {
                    "id": idx + 1,
                    "name": name,
                }
                for idx, name in enumerate(contractor_names)
            ],
            status=status.HTTP_200_OK,
        )
