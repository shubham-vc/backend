import copy
from .serializers import UserWithAccessesSerializer
from django.db.models import Q
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import (
    CustomTokenObtainPairSerializer,
    UserSerializer,
    UserAccessSerializer,
    UserAccessRoleSerializer,
    UserAccessFullSerializer,
    UserAccessWithRolesCreateSerializer,
)
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser
from PIL import Image
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, permissions, status
from .models import User, UserAccess, UserAccessRole
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.mail import send_mail
import requests
from rest_framework import generics, permissions
from collections import defaultdict
import requests
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from django.core.files.base import ContentFile

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from .models import User, UserAccess, UserAccessRole, Attendance
from copy import deepcopy
from .models import User, UserAccess, UserAccessRole


# PROJECT_SERVICE_URL = "https://konstruct.world/projects/"
# ORG_SERVICE_URL = "https://konstruct.world/organizations/"
# USER_SERVICE_URL = "https://konstruct.world/users/"
# CHECKLIST_SERVICE_URL = "https://konstruct.world/checklists/"

PROJECT_SERVICE_URL = "http://localhost:8002/api/"
ORG_SERVICE_URL = "http://localhost:8003/api/"
USER_SERVICE_URL = "http://localhost:8000/api/"
CHECKLIST_SERVICE_URL = "http://localhost:8001/api/"

from django.utils.http import urlsafe_base64_decode
from rest_framework import status

import random
from django.conf import settings
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions

from .models import PasswordResetOTP


from accounts.permissions import is_org_admin_like
from accounts.permissions import user_has_admin_access_role
# from accounts.permissions import is_org_admin_like

User = get_user_model()


def _gen_otp(length=6) -> str:
    # 6-digit numeric OTP
    return "".join(str(random.SystemRandom().randint(0, 9)) for _ in range(length))


class PasswordResetRequestView(APIView):
    """
    POST /password-reset/
    Body: { "email": "user@example.com" }

    - If logged-in and email missing => uses request.user.email
    - If user not found => returns "Email not found." (as per your ask)
    """

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()

        # ✅ email optional for logged-in user
        if (
            not email
            and getattr(request, "user", None)
            and request.user.is_authenticated
        ):
            email = (getattr(request.user, "email", "") or "").strip().lower()

        if not email:
            return Response(
                {"detail": "email is required."}, status=status.HTTP_400_BAD_REQUEST
            )

        user = User.objects.filter(email__iexact=email).only("id", "email").first()
        if not user:
            return Response(
                {"detail": "Email not found."}, status=status.HTTP_400_BAD_REQUEST
            )

        # ✅ create OTP
        otp = _gen_otp(6)
        PasswordResetOTP.objects.create(email=email, code=otp, used=False)

        ttl = getattr(settings, "PASSWORD_RESET_OTP_TTL_MINUTES", 10)

        # ✅ send email
        subject = "Your Password Reset OTP"
        message = f"Your OTP is: {otp}\nIt is valid for {ttl} minutes."
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@yourdomain.com")

        send_mail(
            subject,
            message,
            from_email,
            [email],
            fail_silently=False,
        )

        return Response({"detail": "OTP sent to email."}, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """
    POST /password-reset-confirm/
    Body:
      { "email": "user@example.com", "otp": "123456", "new_password": "New@12345" }

    ✅ email optional:
      - if logged-in and email missing -> request.user.email
      - else if not logged-in -> email required
    """

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        otp = (request.data.get("otp") or "").strip()
        new_password = request.data.get("new_password")

        email = (request.data.get("email") or "").strip().lower()
        if (
            not email
            and getattr(request, "user", None)
            and request.user.is_authenticated
        ):
            email = (getattr(request.user, "email", "") or "").strip().lower()

        if not otp or not new_password:
            return Response(
                {"detail": "otp and new_password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not email:
            return Response(
                {"detail": "email is required (or login first)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        if not user:
            return Response(
                {"detail": "Email not found."}, status=status.HTTP_400_BAD_REQUEST
            )

        rec = (
            PasswordResetOTP.objects.filter(email__iexact=email, used=False)
            .order_by("-created_at")
            .first()
        )
        if not rec:
            return Response(
                {"detail": "OTP not found. Please request again."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if rec.is_expired():
            return Response(
                {"detail": "OTP expired. Please request again."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (rec.code or "").strip() != otp:
            return Response(
                {"detail": "Invalid OTP."}, status=status.HTTP_400_BAD_REQUEST
            )

        user.set_password(new_password)
        user.save()

        rec.used = True
        rec.save(update_fields=["used"])

        return Response(
            {"detail": "Password reset successful."}, status=status.HTTP_200_OK
        )


class PasswordChangeView(APIView):
    """
    POST /password-change/
    Headers: Authorization: Bearer <token>
    Body: { "current_password": "...", "new_password": "..." }

    ✅ Use when user is logged-in and wants to change password normally (no OTP)
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        current_password = request.data.get("current_password")
        new_password = request.data.get("new_password")

        if not current_password or not new_password:
            return Response(
                {"detail": "current_password and new_password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = request.user
        if not user.check_password(current_password):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save()

        return Response(
            {"detail": "Password changed successfully."}, status=status.HTTP_200_OK
        )


def fetch_checklist_analytics(user_id, project_id, role, auth_token):
    try:
        resp = requests.get(
            f"http://127.0.0.1:8001/api/checklist-analytics /",
            params={"user_id": user_id, "project_id": project_id, "role": role},
            headers={"Authorization": f"Bearer {auth_token}"},
            timeout=5,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


class ClientUserListAPIView(generics.ListAPIView):
    serializer_class = UserSerializer

    def get_queryset(self):
        return User.objects.filter(is_client=True, has_access=True)


def fetch_org_project_user_summary(auth_token):
    try:
        resp = requests.get(
            f"{PROJECT_SERVICE_URL}/org-project-user-summary/",
            headers={"Authorization": f"Bearer {auth_token}"},
            timeout=5,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


class UserDashboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        auth_token = request.META.get("HTTP_AUTHORIZATION", "").replace("Bearer ", "")
        dashboard = {}
        
# ///////////////////////////////////////// OLD CODE //////////////////////////////////////

        # if user.is_staff or user.is_manager:
        #     total_users = User.objects.count()
        #     total_makers = UserAccessRole.objects.filter(role="MAKER").count()
        #     total_checkers = UserAccessRole.objects.filter(role="CHECKER").count()
        #     try:
        #         projects_resp = requests.get(
        #             f"{PROJECT_SERVICE_URL}/projects/",
        #             headers={"Authorization": f"Bearer {auth_token}"},
        #             timeout=5,
        #         )
        #         total_projects = len(projects_resp.json())
        #     except Exception:
        #         total_projects = None
        #     try:
        #         checklists_resp = requests.get(
        #             f"{CHECKLIST_SERVICE_URL}/checklists/",
        #             headers={"Authorization": f"Bearer {auth_token}"},
        #             timeout=5,
        #         )
        #         total_checklists = len(checklists_resp.json())
        #     except Exception:
        #         total_checklists = None

        #     org_summary = fetch_org_project_user_summary(auth_token)
        #     dashboard.update(
        #         {
        #             "role": "SUPER_ADMIN" if user.is_staff else "MANAGER",
        #             "total_users": total_users,
        #             "total_projects": total_projects,
        #             "total_makers": total_makers,
        #             "total_checkers": total_checkers,
        #             "total_checklists": total_checklists,
        #             "org_project_user_summary": org_summary,  # <--- NEW
        #         }
        #     )

        # ///////////////////////////////////// Merge Admin and manager /////////////////////////////////////////
        if is_org_admin_like(user):
            total_users = User.objects.count()
            total_makers = UserAccessRole.objects.filter(role="MAKER").count()
            total_checkers = UserAccessRole.objects.filter(role="CHECKER").count()

            try:
                projects_resp = requests.get(
                    f"{PROJECT_SERVICE_URL}/projects/",
                    headers={"Authorization": f"Bearer {auth_token}"},
                    timeout=5,
                )
                total_projects = len(projects_resp.json())
            except Exception:
                total_projects = None
            try:
                checklists_resp = requests.get(
                    f"{CHECKLIST_SERVICE_URL}/checklists/",
                    headers={"Authorization": f"Bearer {auth_token}"},
                    timeout=5,
                )
                total_checklists = len(checklists_resp.json())
            except Exception:
                total_checklists = None

            org_summary = fetch_org_project_user_summary(auth_token)

            # Keep existing response role for managers for compatibility
            if user.is_staff:
                dash_role = "SUPER_ADMIN"
            elif getattr(user, "is_manager", False):
                dash_role = "MANAGER"
            else:
                # NEW: allow pure ADMIN (no is_manager flag) to be recognized
                dash_role = "ADMIN"
            dashboard.update(
                {
                    "role": dash_role,
                    "total_users": total_users,
                    "total_projects": total_projects,
                    "total_makers": total_makers,
                    "total_checkers": total_checkers,
                    "total_checklists": total_checklists,
                    "org_project_user_summary": org_summary,
                }
            )

        elif user.is_client:
            try:
                projects_resp = requests.get(
                    f"{PROJECT_SERVICE_URL}/projects/?created_by={user.id}",
                    headers={"Authorization": f"Bearer {auth_token}"},
                    timeout=5,
                )
                user_projects = projects_resp.json()
            except Exception:
                user_projects = []
            dashboard.update(
                {
                    "role": "CLIENT",
                    "created_projects": user_projects,
                    "created_project_count": len(user_projects),
                }
            )

        else:
            accesses = UserAccess.objects.filter(user=user, active=True)
            roles_data = []
            for access in accesses:
                project_id = access.project_id
                for role in access.roles.values_list("role", flat=True):
                    if role not in ["SUPERVISOR", "MAKER", "CHECKER", "Intializer"]:
                        continue
                    analytics = fetch_checklist_analytics(
                        user.id, project_id, role, auth_token
                    )
                    roles_data.append(
                        {"project_id": project_id, "role": role, "analytics": analytics}
                    )
            dashboard.update({"role": "USER", "projects_roles_analytics": roles_data})

        org_count = 0
        company_count = 0
        entity_count = 0
        try:
            org_resp = requests.get(
                f"{ORG_SERVICE_URL}/organizations/?created_by={user.id}",
                headers={"Authorization": f"Bearer {auth_token}"},
                timeout=5,
            )
            if org_resp.ok:
                org_count = len(org_resp.json())
        except Exception:
            pass

        dashboard.update(
            {
                "organizations_created": org_count,
                "companies_created": company_count,
                "entities_created": entity_count,
            }
        )
        print(dashboard)
        return Response(
            {
                "user_id": user.id,
                "dashboard": dashboard,
            }
        )


"""

class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)
        self.perform_create(serializer)
        return Response(serializer.data, status=201)

"""
"""

class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["patch"],
        url_path="signature",
        permission_classes=[permissions.IsAuthenticated],
        parser_classes=[MultiPartParser, FormParser],
    )
    def update_signature(self, request, pk=None):
        PATCH /users/{id}/signature/

        Body (multipart/form-data):
          - signature: image file (required)

        Response example:
        {
          "user_id": 7,
          "signature_url": "https://konstruct.world/media/user_signatures/abc.png",
          "signature_width": 320,
          "signature_height": 90
        }
        # 1) jis user ka signature update karna hai
        user = self.get_object()  # router se pk aa raha hai

        # 2) permission check:
        #    - user apna khud ka signature update kar sakta hai
        #    - ya staff / manager / client kisi ka bhi change kar sakte
        if (
            user.id != request.user.id
            and not (
                getattr(request.user, "is_staff", False)
                or getattr(request.user, "is_manager", False)
                or getattr(request.user, "is_client", False)
            )
        ):
            return Response(
                {"detail": "You are not allowed to update this user's signature."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 3) file nikalo
        signature_file = request.FILES.get("signature")
        if not signature_file:
            return Response(
                {"detail": "signature file is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 4) purana signature delete (optional safety)
        old_sig = getattr(user, "signature", None)
        if old_sig and getattr(old_sig, "name", None):
            try:
                old_sig.delete(save=False)
            except Exception:
                # agar file missing ho / FS error ho to ignore
                pass

        # 5) width/height nikal lo (optional but useful for FE)
        width = height = None
        try:
            img = Image.open(signature_file)
            width, height = img.size
            img.close()
            try:
                signature_file.seek(0)
            except Exception:
                pass
        except Exception:
            # agar image load nahi hui to just ignore; signature phir bhi save karo
            pass

        # 6) user par fields set karo
        user.signature = signature_file
        if hasattr(user, "signature_width"):
            user.signature_width = width
        if hasattr(user, "signature_height"):
            user.signature_height = height

        update_fields = ["signature"]
        if hasattr(user, "signature_width"):
            update_fields.append("signature_width")
        if hasattr(user, "signature_height"):
            update_fields.append("signature_height")

        user.save(update_fields=update_fields)

        # 7) absolute URL banao
        signature_url = None
        try:
            if user.signature and hasattr(user.signature, "url"):
                signature_url = request.build_absolute_uri(user.signature.url)
        except Exception:
            signature_url = None

        return Response(
            {
                "user_id": user.id,
                "signature_url": signature_url,
                "signature_width": getattr(user, "signature_width", None),
                "signature_height": getattr(user, "signature_height", None),
            },
            status=status.HTTP_200_OK,
        )
"""


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by("id")
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    # ❗ parsers – normal JSON + multipart support
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            print("Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=400)
        self.perform_create(serializer)
        return Response(serializer.data, status=201)

    # ---------------------------
    #  PATCH /users/<id>/signature/
    # ---------------------------
    @action(
        detail=True,
        methods=["patch"],
        url_path="signature",
        parser_classes=[MultiPartParser, FormParser],
    )
    def update_signature(self, request, pk=None):
        """
        Signature upload / replace:
        PATCH /users/<id>/signature/
          - multipart/form-data:
              signature: <image file>
              signature_width:  optional int
              signature_height: optional int
        """
        user = self.get_object()

        # (optional) permission: only self or admin
        if (
            request.user != user
            and not request.user.is_staff
            and not request.user.is_superuser
        ):
            return Response(
                {"detail": "You cannot modify this user's signature."},
                status=status.HTTP_403_FORBIDDEN,
            )

        uploaded = request.FILES.get("signature")
        if not uploaded:
            return Response(
                {"signature": ["This field is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---- SAFE COPY: avoid I/O on closed file ----
        # read bytes from uploaded (even if backend closes it later,
        # we already have our own ContentFile)
        data = uploaded.read()
        content = ContentFile(data)
        filename = uploaded.name or "signature.png"

        # existing signature ko delete kar sakte ho (optional)
        if user.signature:
            try:
                user.signature.delete(save=False)
            except Exception:
                pass

        # assign new file
        user.signature.save(filename, content, save=False)

        # optional width / height
        sig_w = request.data.get("signature_width")
        sig_h = request.data.get("signature_height")

        if sig_w not in (None, "", "null"):
            try:
                user.signature_width = int(sig_w)
            except (TypeError, ValueError):
                pass

        if sig_h not in (None, "", "null"):
            try:
                user.signature_height = int(sig_h)
            except (TypeError, ValueError):
                pass

        user.save()

        # response – simple JSON that FE expects
        # (FE already using these keys in Profile component)
        #  - signature_url
        #  - signature_width
        #  - signature_height
        try:
            sig_url = user.signature.url
        except Exception:
            sig_url = None

        return Response(
            {
                "user_id": user.id,
                "signature_url": sig_url,
                "signature_width": user.signature_width,
                "signature_height": user.signature_height,
            },
            status=status.HTTP_200_OK,
        )


class UserAccessViewSet(viewsets.ModelViewSet):
    queryset = UserAccess.objects.all()
    serializer_class = UserAccessSerializer
    permission_classes = [permissions.IsAuthenticated]

# class UserAccessViewSet(viewsets.ModelViewSet):
#    serializer_class = UserAccessSerializer
#    permission_classes = [permissions.IsAuthenticated]

#    def get_queryset(self):
#        qs = UserAccess.objects.all().prefetch_related("roles")

#        project_id = self.request.query_params.get("project_id")
#        user_id = self.request.query_params.get("user_id")
#        active = self.request.query_params.get("active")

#        if project_id:
#            qs = qs.filter(project_id=project_id)

#        if user_id:
#            qs = qs.filter(user=user_id)

#        if active is not None:
#            if str(active).lower() in ("true", "1", "yes"):
#                qs = qs.filter(active=True)
#            elif str(active).lower() in ("false", "0", "no"):
#                qs = qs.filter(active=False)

#        return qs.order_by("-id")

class UserAccessRoleViewSet(viewsets.ModelViewSet):
    queryset = UserAccessRole.objects.all()
    serializer_class = UserAccessRoleSerializer
    permission_classes = [permissions.IsAuthenticated]


"""
from .permissions import IsAuthenticatedOrInternalService  # 👈 yeh import add karo


class UserAccessRoleViewSet(viewsets.ModelViewSet):
    queryset = UserAccessRole.objects.all()
    serializer_class = UserAccessRoleSerializer
    permission_classes = [IsAuthenticatedOrInternalService] 

"""


class CustomTokenView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes


class UserAccessFullPatchView(APIView):
    """
    PATCH /api/v2/users/access-full/<user_id>/

    Accepts a payload like:
    {
      "user": {...},                 # optional
      "access": {...},               # optional (targeted by access.id or project_id)
      "roles": [{"role": "CHECKER"}] # optional (replaces roles for that access)
    }
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request, user_id: int):
        data = deepcopy(request.data)

        with transaction.atomic():
            # 1) USER
            user = get_object_or_404(User, pk=user_id)

            if "user" in data and isinstance(data["user"], dict):
                user_payload = data["user"].copy()

                # handle password specially
                raw_password = user_payload.pop("password", None)

                user_ser = UserSerializer(user, data=user_payload, partial=True)
                user_ser.is_valid(raise_exception=True)
                user = user_ser.save()

                if raw_password:
                    user.set_password(raw_password)
                    user.save(update_fields=["password"])

            # 2) ACCESS (by access.id OR project_id)
            access_obj = None
            access_ser = None

            if "access" in data and isinstance(data["access"], dict):
                access_payload = data["access"].copy()
                access_id = access_payload.get("id")
                project_id = access_payload.get("project_id")

                if access_id:
                    access_obj = get_object_or_404(UserAccess, pk=access_id, user=user)
                elif project_id is not None:
                    access_obj = UserAccess.objects.filter(
                        user=user, project_id=project_id
                    ).first()
                    if access_obj is None:
                        # create an access row if not present
                        access_obj = UserAccess.objects.create(
                            user=user, project_id=project_id
                        )

                if access_obj:
                    # make sure we never try to swap the linked user via payload
                    access_payload["user"] = user.id
                    access_ser = UserAccessSerializer(
                        access_obj, data=access_payload, partial=True
                    )
                    access_ser.is_valid(raise_exception=True)
                    access_ser.save()

            # 3) ROLES (replace set for the access we just patched/created)
            roles_ser = []
            if "roles" in data and isinstance(data["roles"], list) and access_obj:
                incoming_roles = [
                    r.get("role")
                    for r in data["roles"]
                    if isinstance(r, dict) and r.get("role")
                ]
                incoming_roles = list(
                    {str(r).upper() for r in incoming_roles}
                )  # normalize & dedupe

                existing_roles = set(
                    UserAccessRole.objects.filter(user_access=access_obj).values_list(
                        "role", flat=True
                    )
                )

                # add missing
                to_add = [
                    UserAccessRole(user_access=access_obj, role=r)
                    for r in incoming_roles
                    if r not in existing_roles
                ]
                if to_add:
                    UserAccessRole.objects.bulk_create(to_add)

                # remove extras
                UserAccessRole.objects.filter(user_access=access_obj).exclude(
                    role__in=incoming_roles
                ).delete()

                roles_qs = UserAccessRole.objects.filter(
                    user_access=access_obj
                ).order_by("role")
                roles_ser = UserAccessRoleSerializer(roles_qs, many=True).data

            # Build response
            resp = {
                "user": UserSerializer(user).data,
                "access": (
                    access_ser.data
                    if access_ser
                    else (UserAccessSerializer(access_obj).data if access_obj else None)
                ),
                "roles": roles_ser if roles_ser else None,
            }
            return Response(resp, status=status.HTTP_200_OK)


"""
class UserAccessFullCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        mutable_data = copy.deepcopy(request.data)

        # Extract raw password from nested 'user' dictionary
        raw_password = None
        if "user" in request.data:
            raw_password = request.data["user"].get("password")

        # Set password into mutable_data if available
        if raw_password:
            if "user" in mutable_data:
                mutable_data["user"]["password"] = raw_password
            else:
                mutable_data["password"] = raw_password

        # Set created_by
        if "user" in mutable_data:
            mutable_data["user"]["created_by"] = request.user.id
        else:
            mutable_data["created_by"] = request.user.id

        # ✅ Ensure all_cat default (False) so create accepts/propagates it
        if "access" in mutable_data:
            mutable_data["access"].setdefault("all_cat", False)

        serializer = UserAccessFullSerializer(data=mutable_data)
        if serializer.is_valid():
            objs = serializer.save()
            user = objs["user"]
            user_email = user.email
            user_name = user.username
            project = objs["access"].project_id
            user_fullname = user.get_full_name() or user.username

            # --- Password Reset Link ---
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"https://konstruct.world/users/password-reset?uid={uid}&token={token}"

            email_subject = "Welcome to Project Portal"
            email_body = f
Hello {user_fullname},

Your account has been created!

Username: {user_name}
Password: {raw_password or "N/A"}
Project ID: {project}

To set your password, click the link below:
{reset_url}

If you did not request this account, please ignore this email.

Thanks,
Your Team


            try:
                send_mail(
                    subject=email_subject,
                    message=email_body,
                    from_email=None,  # uses DEFAULT_FROM_EMAIL from settings.py
                    recipient_list=[user_email],
                    fail_silently=False,
                )
            except Exception as e:
                print(f"Failed to send email: {e}")

            return Response({
                "user": UserSerializer(user).data,
                "access": UserAccessSerializer(objs["access"]).data,
                "roles": UserAccessRoleSerializer(objs["roles"], many=True).data,
                "email_sent": True,
                "reset_link": reset_url,
            }, status=status.HTTP_201_CREATED)
        else:
            print("UserAccessFullSerializer validation errors:", serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

"""


class UserAccessFullCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        mutable_data = copy.deepcopy(request.data)

        # 🔴 NEW: Manager dropdown ka value nikaal lo (agar bhej rahe ho)
        manager_role = None
        if "user" in request.data and isinstance(request.data["user"], dict):
            manager_role = (
                request.data["user"].get("manager_role")
                or request.data["user"].get("managerRole")
                or request.data["user"].get("role")
            )

        # serializer ko unknown fields na mile, isliye helper fields hata do
        if "user" in mutable_data and isinstance(mutable_data["user"], dict):
            mutable_data["user"].pop("is_manager", None)
            mutable_data["user"].pop("manager_role", None)
            mutable_data["user"].pop("managerRole", None)
            mutable_data["user"].pop("role", None)

        # Extract raw password from nested 'user' dictionary
        raw_password = None
        if "user" in request.data:
            raw_password = request.data["user"].get("password")

        # Set password into mutable_data if available
        if raw_password:
            if "user" in mutable_data:
                mutable_data["user"]["password"] = raw_password
            else:
                mutable_data["password"] = raw_password

        # Set created_by
        if "user" in mutable_data:
            mutable_data["user"]["created_by"] = request.user.id
        else:
            mutable_data["created_by"] = request.user.id

        # ✅ Ensure all_cat default (False) so create accepts/propagates it
        if "access" in mutable_data:
            mutable_data["access"].setdefault("all_cat", False)

        serializer = UserAccessFullSerializer(data=mutable_data)
        if serializer.is_valid():
            objs = serializer.save()
            user = objs["user"]
            user_email = user.email
            user_name = user.username
            project = objs["access"].project_id
            user_fullname = user.get_full_name() or user.username

            # 🔴 NEW: manager_role ke basis pe flags set karo
            if manager_role:
                mr = str(manager_role).strip().upper()

                # thode common variants normalize
                if mr in ["PROJECT MANAGER", "PM"]:
                    mr = "PROJECT_MANAGER"
                elif mr in ["PROJECT HEAD", "PH"]:
                    mr = "PROJECT_HEAD"

                update_fields = []

                if mr == "PROJECT_MANAGER":
                    # sab project-manager type user manager bhi hai
                    if hasattr(user, "is_manager") and not getattr(
                        user, "is_manager", False
                    ):
                        user.is_manager = True
                        update_fields.append("is_manager")
                    if hasattr(user, "is_project_manager") and not getattr(
                        user, "is_project_manager", False
                    ):
                        user.is_project_manager = True
                        update_fields.append("is_project_manager")
                    # ek time pe sirf ek watcher-type flag true rakhna chahe to:
                    if hasattr(user, "is_project_head") and getattr(
                        user, "is_project_head", False
                    ):
                        user.is_project_head = False
                        update_fields.append("is_project_head")

                elif mr == "PROJECT_HEAD":
                    if hasattr(user, "is_manager") and not getattr(
                        user, "is_manager", False
                    ):
                        user.is_manager = True
                        update_fields.append("is_manager")
                    if hasattr(user, "is_project_head") and not getattr(
                        user, "is_project_head", False
                    ):
                        user.is_project_head = True
                        update_fields.append("is_project_head")
                    if hasattr(user, "is_project_manager") and getattr(
                        user, "is_project_manager", False
                    ):
                        user.is_project_manager = False
                        update_fields.append("is_project_manager")

                if update_fields:
                    user.save(update_fields=update_fields)

            # --- Password Reset Link ---
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = (
                # f"https://konstruct.world/users/password-reset?uid={uid}&token={token}"
                f"http://localhost:8000/api/password-reset?uid={uid}&token={token}"
            )

            email_subject = "Welcome to Project Portal"
            email_body = f"""
Hello {user_fullname},

Your account has been created!

Username: {user_name}
Password: {raw_password or "N/A"}
Project ID: {project}

To set your password, click the link below:
{reset_url}

If you did not request this account, please ignore this email.

Thanks,
Your Team
"""

            try:
                send_mail(
                    subject=email_subject,
                    message=email_body,
                    from_email=None,  # uses DEFAULT_FROM_EMAIL from settings.py
                    recipient_list=[user_email],
                    fail_silently=False,
                )
            except Exception as e:
                print(f"Failed to send email: {e}")

            return Response(
                {
                    "user": UserSerializer(user).data,
                    "access": UserAccessSerializer(objs["access"]).data,
                    "roles": UserAccessRoleSerializer(objs["roles"], many=True).data,
                    "email_sent": True,
                    "reset_link": reset_url,
                },
                status=status.HTTP_201_CREATED,
            )
        else:
            print("UserAccessFullSerializer validation errors:", serializer.errors)
            import json
            try:
                with open(r"C:\Users\hp\.gemini\antigravity-ide\brain\1423f3a7-c9d6-4b75-9ca5-bb03ef059c16\scratch\validation_errors.txt", "w") as f:
                    json.dump(serializer.errors, f)
            except Exception:
                pass
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserAccessListByUserView(APIView):
    def get(self, request, user_id):
        accesses = UserAccess.objects.filter(user__id=user_id)
        serializer = UserAccessSerializer(accesses, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class UserAccessRoleDeleteView(APIView):
    def delete(self, request, user_id, role_id):
        try:
            user_access_role = UserAccessRole.objects.select_related("user_access").get(
                id=role_id
            )
            if user_access_role.user_access.user.id != user_id:
                return Response(
                    {"detail": "Role does not belong to this user."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            user_access_role.delete()
            return Response(
                {"detail": "Role deleted successfully."},
                status=status.HTTP_204_NO_CONTENT,
            )
        except UserAccessRole.DoesNotExist:
            return Response(
                {"detail": "Role not found."}, status=status.HTTP_404_NOT_FOUND
            )


class AddRolesToUserAccessView(APIView):
    def post(self, request, access_id):
        """Expects: { "roles": [ { "role": "ADMIN" }, { "role": "CHECKER" } ] }"""
        try:
            user_access = UserAccess.objects.get(id=access_id)
        except UserAccess.DoesNotExist:
            return Response(
                {"detail": "UserAccess not found."}, status=status.HTTP_404_NOT_FOUND
            )

        roles_data = request.data.get("roles")
        if not isinstance(roles_data, list) or not roles_data:
            return Response(
                {"detail": "roles must be a non-empty list"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_roles = []
        errors = []
        for role_data in roles_data:
            serializer = UserAccessRoleSerializer(data=role_data)
            if serializer.is_valid():
                obj, created = UserAccessRole.objects.get_or_create(
                    user_access=user_access,
                    role=serializer.validated_data["role"],
                    defaults={
                        "assigned_at": serializer.validated_data.get("assigned_at")
                    },
                )
                if created:
                    created_roles.append(obj)
                else:
                    errors.append(
                        f"Role '{obj.role}' already exists for this UserAccess."
                    )
            else:
                errors.append(serializer.errors)
        response = {
            "created_roles": UserAccessRoleSerializer(created_roles, many=True).data,
            "errors": errors,
        }
        return Response(
            response,
            status=(
                status.HTTP_201_CREATED
                if created_roles
                else status.HTTP_400_BAD_REQUEST
            ),
        )


class UsersWithAccessesAndRolesByCreatorAPIView(APIView):
    """
    Returns users with accesses and roles, filtered by creator.
    - Staff: all clients
    - Client: only users they created
    - Manager: all users in their org EXCEPT clients
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        
# /////////////////////////////////////// OLD CODE //////////////////////////
        # if user.is_staff:
        #     print("is_staff: showing all clients")
        #     users = (
        #         User.objects.filter(is_client=True)
        #         .prefetch_related("accesses__roles")
        #         .order_by("id")
        #     )
        # elif user.is_client:
        #     print("is_client: showing users created by this client")
        #     users = (
        #         User.objects.filter(created_by=user)
        #         .prefetch_related("accesses__roles")
        #         .order_by("id")
        #     )
        # elif user.is_manager:
        #     print("is_manager: showing all users in org except clients")
        #     users = (
        #         User.objects.filter(org=user.org)
        #         .exclude(is_client=True)
        #         .exclude(id=user.id)
        #         .prefetch_related("accesses__roles")
        #         .order_by("id")
        #     )

        # else:
        #     users = User.objects.none()
        
# ////////////////////////////////////////////////// NEW CODE ////////////////////////////////////
        if user.is_staff:
            print("is_staff: showing all clients")
            users = (
                User.objects.filter(is_client=True)
                .prefetch_related("accesses__roles")
                .order_by("id")
            )
        elif user.is_client:
            print("is_client: showing users created by this client")
            users = (
                User.objects.filter(created_by=user)
                .prefetch_related("accesses__roles")
                .order_by("id")
            )
        elif is_org_admin_like(user) and not user.is_staff and not user.is_client:
            # Manager OR Admin (org-level) – same behavior
            print("org_admin_like: showing all users in org except clients")
            users = (
                User.objects.filter(org=user.org)
                .exclude(is_client=True)
                .exclude(id=user.id)
                .prefetch_related("accesses__roles")
                .order_by("id")
            )
        else:
            users = User.objects.none()

        data = []
        for u in users:
            user_data = UserSerializer(u).data
            accesses = []
            for access in u.accesses.all():
                access_data = UserAccessSerializer(access).data
                access_data["roles"] = UserAccessRoleSerializer(
                    access.roles.all(), many=True
                ).data
                accesses.append(access_data)
            user_data["accesses"] = accesses
            data.append(user_data)
        return Response(data, status=200)


class UserAccessListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user_id = request.query_params.get("user_id")
        project_id = request.query_params.get("project_id")
        if not user_id or not project_id:
            return Response({"detail": "user_id and project_id required."}, status=400)

        qs = UserAccess.objects.filter(
            user_id=user_id, project_id=project_id, active=True
        )
        serializer = UserAccessSerializer(qs, many=True)
        print(serializer.data, "this is am snding")
        return Response(serializer.data, status=200)


class ProjectCategoryUserAccessAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        print("🔥 ProjectCategoryUserAccessAPIView HIT!")
        print("📋 Query params:", dict(request.query_params))

        # Collect all query params
        project_id = request.query_params.get("project_id")
        category = request.query_params.get(
            "category_id"
        )  # Change this to match frontend
        building_id = request.query_params.get("building_id")
        zone_id = request.query_params.get("zone_id")
        flat_id = request.query_params.get("flat_id")
        levels = [request.query_params.get(f"CategoryLevel{i}") for i in range(1, 7)]

        # --- VALIDATION ---
        errors = {}
        if not project_id:
            errors["project_id"] = "This parameter is required."
        if not category:
            errors["category_id"] = "This parameter is required."

        if errors:
            print("❌ VALIDATION ERROR:", errors)
            print("📋 QUERY PARAMS RECEIVED:", dict(request.query_params))
            return Response(
                {
                    "status": "error",
                    "message": "Validation failed.",
                    "errors": errors,
                    "query_params": dict(request.query_params),
                },
                status=400,
            )

        print(f"🔍 Looking for project_id={project_id}, category={category}")

        # --- FILTER LOGIC ---
        # ✅ Include users with (category == requested) OR (all_cat=True) for the same project
        access_filter = Q(project_id=project_id, active=True) & (
            Q(category=category) | Q(all_cat=True)
        )

        # location scopes (still honored for both sides of the OR)
        if building_id:
            access_filter &= Q(building_id=building_id) | Q(building_id__isnull=True)
        if zone_id:
            access_filter &= Q(zone_id=zone_id) | Q(zone_id__isnull=True)
        if flat_id:
            access_filter &= Q(flat_id=flat_id) | Q(flat_id__isnull=True)

        # Levels only constrain specific category grants; with all_cat=True, user is included anyway by the OR
        for idx, val in enumerate(levels):
            if val:
                key = f"CategoryLevel{idx+1}"
                access_filter &= Q(**{key: val}) | Q(**{f"{key}__isnull": True})

        # Query and group by role
        matching_accesses = (
            UserAccess.objects.filter(access_filter)
            .select_related("user")
            .prefetch_related("roles")
        )

        print(f"📊 Found {matching_accesses.count()} matching user accesses")

        role_dict = defaultdict(list)
        user_seen_by_role = defaultdict(set)

        for access in matching_accesses:
            user = access.user
            user_data = UserSerializer(user).data
            user_data["access_id"] = access.id
            user_data["project_id"] = access.project_id
            user_data["category"] = access.category
            user_data["all_cat"] = getattr(
                access, "all_cat", False
            )  # 👈 expose flag per item

            for role in access.roles.all():
                role_name = role.role.upper()
                if user.id not in user_seen_by_role[role_name]:
                    role_dict[role_name].append(user_data)
                    user_seen_by_role[role_name].add(user.id)
                    print(f"✅ Added {user.username} to {role_name}")

        # Ensure all expected roles exist in response
        final_result = {
            "CHECKER": role_dict.get("CHECKER", []),
            "MAKER": role_dict.get("MAKER", []),
            "SUPERVISOR": role_dict.get("SUPERVISOR", []),
        }

        print(f"🎯 Final result: {final_result}")
        return Response(final_result, status=200)


class UserRoleForProjectAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.query_params.get("user_id")
        project_id = request.query_params.get("project_id")

        if not user_id or not project_id:
            return Response(
                {"detail": "user_id and project_id are required."}, status=400
            )

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return Response({"detail": "User does not exist."}, status=404)

        # Single highest-priority role (manager > client > staff > project role > None)
# ////////////////////////////////////// Old code ////////////////////////////
        # role = None
        # if user.is_manager:
        #     role = "manager"
        # elif user.is_client:
        #     role = "client"
        # elif user.is_staff:
        #     role = "staff"
        # else:
        #     # Check for project-specific roles (independent of category)
        #     user_access_qs = UserAccess.objects.filter(
        #         user=user, project_id=project_id, active=True
        #     )
        #     print(user_access_qs)
        #     access_role = (
        #         UserAccessRole.objects.filter(user_access__in=user_access_qs)
        #         .order_by("id")
        #         .first()
        #     )
        #     if access_role:
        #         role = access_role.role
        
        
        
# ///////////////////////////////////////////// New code ////////////////////
        role = None
        if user.is_manager:
            # Backward-compatible – managers still get "manager"
            role = "manager"
        elif user.is_client:
            role = "client"
        elif user.is_staff:
            role = "staff"
        elif user_has_admin_access_role(user):
            # NEW: admin-only users (no is_manager flag)
            role = "admin"
        else:
            # Check for project-specific roles (independent of category)
            user_access_qs = UserAccess.objects.filter(
                user=user, project_id=project_id, active=True
            )
            access_role = (
                UserAccessRole.objects.filter(user_access__in=user_access_qs)
                .order_by("id")
                .first()
            )
            if access_role:
                role = access_role.role
                
        print(
            {
                "user_id": user_id,
                "project_id": project_id,
                "role": role,  # single role string, or null if none
            }
        )
        return Response(
            {
                "user_id": user_id,
                "project_id": project_id,
                "role": role,  # single role string, or null if none
            }
        )


# --- Users by project with roles ---
from collections import defaultdict
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .models import (
    User,
    UserAccess,
    UserAccessRole,
)  # make sure these exist in your app


class UsersByProjectWithRolesAPIView(APIView):
    """
    GET /api/v2/users/by-project/?project_id=123
    Optional: &role=MAKER|CHECKER|SUPERVISOR (case-insensitive)
    Response:
    {
      "project_id": 123,
      "count": 2,
      "users": [
        {"user_id": 7, "name": "Alice Doe", "username": "alice", "email": "alice@x.com", "roles": ["MAKER","CHECKER"]},
        ...
      ]
    }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get("project_id")
        role_filter = request.query_params.get("role")  # optional

        if not project_id:
            return Response(
                {"detail": "project_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Pull all active accesses for the project, along with roles
        qs = (
            UserAccess.objects.filter(project_id=project_id, active=True)
            .select_related("user")
            .prefetch_related("roles")
        )

        # Aggregate roles per user (union across multiple accesses)
        roles_by_user = defaultdict(set)
        user_ref = {}  # user_id -> user object

        for access in qs:
            u = access.user
            user_ref[u.id] = u
            for r in access.roles.all():
                if r.role:
                    roles_by_user[u.id].add(str(r.role).upper())

        # Build output list
        users_out = []
        for uid, user in user_ref.items():
            roles = sorted(list(roles_by_user.get(uid, set())))
            # Only include users that actually have at least one role
            if not roles:
                continue
            # Optional role filter
            if role_filter and role_filter.upper() not in roles:
                continue

            users_out.append(
                {
                    "user_id": uid,
                    "name": (user.get_full_name() or user.username or f"user-{uid}"),
                    "username": user.username,
                    "email": user.email,
                    "roles": roles,
                }
            )

        # Sort by name for a stable response
        users_out.sort(key=lambda x: (x["name"] or "").lower())

        return Response(
            {
                "project_id": int(project_id),
                "count": len(users_out),
                "users": users_out,
            },
            status=status.HTTP_200_OK,
        )


class ProjectDeepDeleteInUserServiceAPIView(APIView):
    """
    🔴 INTERNAL ONLY
    DELETE /internal/projects/<project_id>/deep-delete/

    Deletes *project-scoped* data in the User service:
      - UserAccess rows with project_id = project_id
      - UserAccessRole rows for those accesses
      - Attendance rows for that project

    It does NOT delete User accounts themselves.
    """

    permission_classes = [IsAuthenticated]

    def delete(self, request, project_id: int):
        user = request.user
        if not user.is_staff:
            return Response(
                {
                    "detail": "Only SUPERADMIN can deep-delete project data in User service."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            access_qs = UserAccess.objects.filter(project_id=project_id)
            roles_qs = UserAccessRole.objects.filter(user_access__in=access_qs)
            attendance_qs = Attendance.objects.filter(project_id=project_id)

            roles_deleted, _ = roles_qs.delete()
            accesses_deleted, _ = access_qs.delete()
            attendance_deleted, _ = attendance_qs.delete()

        return Response(
            {
                "project_id": project_id,
                "deleted": {
                    "user_access_roles": roles_deleted,
                    "user_accesses": accesses_deleted,
                    "attendances": attendance_deleted,
                },
            },
            status=status.HTTP_200_OK,
        )


# accounts/views.py

from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions

from .serializers import SimpleUserSerializer
from .models import UserAccess  # <-- yaha apna correct model naam daalo

User = get_user_model()

"""

class UsersByProjectView(APIView):
    GET /users/by-project/?project_id=108

    - given project_id -> us project ke sab active users laao
      jinke paas UserAccess me entry ho.

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")

        if not project_id:
            return Response(
                {"detail": "project_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 🔹 Access mapping se sab user_ids lo
        access_qs = UserAccess.objects.filter(
            project_id=project_id,
            active=True,
        )

        user_ids = (
            access_qs.values_list("user_id", flat=True)
            .distinct()
        )

        # 🔹 Actual User table se users nikalo
        users = User.objects.filter(id__in=user_ids, is_active=True)

        serializer = SimpleUserSerializer(users, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
"""
from collections import defaultdict
from django.db.models import Prefetch
from rest_framework.views import APIView
from rest_framework import permissions, status
from rest_framework.response import Response
from django.contrib.auth import get_user_model

from .models import UserAccess, UserAccessRole

User = get_user_model()


class UsersByProjectView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        if not project_id:
            return Response(
                {"detail": "project_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        project_id_int = int(project_id)

        # ✅ roles table has NO active flag, so just prefetch normally
        roles_prefetch = Prefetch(
            "roles",
            queryset=UserAccessRole.objects.only("id", "role", "user_access_id"),
        )

        access_qs = (
            UserAccess.objects.filter(
                project_id=project_id_int, active=True
            )  # ✅ exclude inactive UserAccess
            .select_related("user")
            .prefetch_related(roles_prefetch)
        )

        roles_by_user = defaultdict(set)
        user_ids = set()

        for access in access_qs:
            if not access.user_id:
                continue
            user_ids.add(access.user_id)
            for r in access.roles.all():
                if r.role:
                    roles_by_user[access.user_id].add(str(r.role).upper())

        users = (
            User.objects.filter(
                id__in=user_ids, is_active=True, has_access=True
            )  # ✅ exclude inactive users
            # optional: if you want your custom flag too
            # .filter(has_access=True)
            .order_by("username")
        )

        ROLE_PRIORITY = [
            "ADMIN",
            "PROJECT_HEAD",
            "PROJECT_MANAGER",
            "SUPERVISOR",
            "CHECKER",
            "MAKER",
            "STAFF",
            "SECURITY_GUARD",
            "INTIALIZER",
        ]

        serializer = SimpleUserSerializer(
            users,
            many=True,
            context={
                "request": request,
                "project_id": project_id_int,
                "roles_by_user": roles_by_user,
                "role_priority": ROLE_PRIORITY,
            },
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


# FOR ORGANIZATION TO GET USERS(Doing Locally)

from user_service import settings


class UsersByOrganizationAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        organization_id = request.query_params.get("organization_id")
        if not organization_id:
            return Response(
                {"detail": "organization_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            organization_id_int = int(organization_id)
        except (TypeError, ValueError):
            return Response(
                {"detail": "organization_id must be an integer"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        base = str(settings.PROJECT_SERVICE_URL).rstrip("/")
        project_service_url = f"{base}/projects/by-organization/{organization_id_int}/"

        headers = {}
        auth_header = request.META.get("HTTP_AUTHORIZATION")
        if auth_header:
            headers["Authorization"] = auth_header

        try:
            resp = requests.get(project_service_url, headers=headers, timeout=10)
            resp.raise_for_status()
        except requests.RequestException:
            return Response(
                {"detail": "Failed to fetch projects for organization."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        project_payload = resp.json()
        if isinstance(project_payload, list):
            if project_payload and isinstance(project_payload[0], dict):
                project_ids = [p.get("id") for p in project_payload if p.get("id") is not None]
            else:
                project_ids = [p for p in project_payload if p is not None]
        else:
            project_ids = []

        if not project_ids:
            return Response([], status=status.HTTP_200_OK)

        roles_prefetch = Prefetch(
            "roles",
            queryset=UserAccessRole.objects.only("id", "role", "user_access_id"),
        )
        access_qs = (
            UserAccess.objects.filter(project_id__in=project_ids, active=True)
            .select_related("user")
            .prefetch_related(roles_prefetch)
        )

        roles_by_user = defaultdict(set)
        user_ids = set()
        for access in access_qs:
            if not access.user_id:
                continue
            user_ids.add(access.user_id)
            for role_row in access.roles.all():
                if role_row.role:
                    roles_by_user[access.user_id].add(str(role_row.role).upper())

        users = User.objects.filter(id__in=user_ids, is_active=True, has_access=True).order_by(
            "username"
        )

        role_priority = [
            "ADMIN",
            "PROJECT_HEAD",
            "PROJECT_MANAGER",
            "SUPERVISOR",
            "CHECKER",
            "MAKER",
            "STAFF",
            "SECURITY_GUARD",
            "INTIALIZER",
        ]
        serializer = SimpleUserSerializer(
            users,
            many=True,
            context={
                "request": request,
                "roles_by_user": roles_by_user,
                "role_priority": role_priority,
            },
        )
        return Response(serializer.data, status=status.HTTP_200_OK)
