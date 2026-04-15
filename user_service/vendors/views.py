import logging

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .emails import send_invitation_email
from .models import VendorInvitation
from .permissions import IsAuthenticatedVendorUser
from .models import Vendor
from .serializers import (
    VendorDetailSerializer,
    VendorDirectorySerializer,
    VendorInvitationCreatedSerializer,
    VendorInviteSerializer,
    VendorOnboardingSerializer,
)
from .services import (
    complete_vendor_onboarding,
    create_vendor_invitation,
    fetch_project_json,
    fetch_project_names_bulk,
    get_accessible_vendor_scope_q,
    user_can_invite_to_project,
    verify_invitation_token,
)

logger = logging.getLogger(__name__)


class VendorDirectoryAPIView(APIView):
    permission_classes = [IsAuthenticatedVendorUser]

    def get(self, request):
        project_id = request.query_params.get("project_id")
        search = request.query_params.get("search")
        auth_header = request.headers.get("Authorization")

        from .services import get_vendor_directory

        try:
            vendors, names = get_vendor_directory(
                request.user,
                project_id=project_id,
                search=search,
                authorization_header=auth_header,
            )
        except PermissionError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = VendorDirectorySerializer(
            vendors,
            many=True,
            context={"project_names": names},
        )
        return Response(serializer.data)


class VendorDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedVendorUser]

    def get(self, request, pk):
        auth_header = request.headers.get("Authorization")

        qs = Vendor.objects.prefetch_related("communication_contacts")
        scope = get_accessible_vendor_scope_q(request.user)
        if scope is not None:
            qs = qs.filter(scope)
        vendor = get_object_or_404(qs, pk=pk)

        names = fetch_project_names_bulk(
            [vendor.project_id],
            authorization_header=auth_header,
        )

        serializer = VendorDetailSerializer(
            vendor,
            context={"project_names": names},
        )

        return Response(
            {"vendor": serializer.data},
            status=status.HTTP_200_OK,
        )


class VendorInviteAPIView(APIView):
    permission_classes = [IsAuthenticatedVendorUser]

    def post(self, request):
        serializer = VendorInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pid = str(serializer.validated_data["project_id"])
        message = serializer.validated_data.get("invitation_message") or ""
        emails = serializer.validated_data["emails"]
        auth_header = request.headers.get("Authorization")

        if not user_can_invite_to_project(request.user, pid, auth_header):
            return Response(
                {"detail": "You cannot invite vendors for this project."},
                status=status.HTTP_403_FORBIDDEN,
            )

        project = fetch_project_json(pid, auth_header)
        if not project and getattr(
            settings, "VENDOR_INVITE_SKIP_PROJECT_SERVICE_CHECK", False
        ):
            project = {
                "organization_id": getattr(request.user, "org", None),
                "name": "",
            }
        elif not project:
            return Response(
                {"detail": "Project could not be resolved or does not exist."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        project_name = str(project.get("name") or project.get("project_name") or "")

        created = []
        errors = []
        send_email = getattr(settings, "VENDOR_INVITE_SEND_EMAIL", True)

        for email in emails:
            try:
                invitation = create_vendor_invitation(
                    email=email,
                    project_id=pid,
                    invitation_message=message,
                    invited_by=request.user,
                    authorization_header=auth_header,
                    create_vendor_stub=True,
                )
                if send_email:
                    admin_reply_email = (
                        getattr(request.user, "email", None) or ""
                    ).strip() or None
                    send_invitation_email(
                        invitation,
                        project_name=project_name or pid,
                        reply_to=admin_reply_email,
                    )
                created.append(VendorInvitationCreatedSerializer(invitation).data)
            except PermissionError as exc:
                errors.append({"email": email, "error": str(exc)})
            except ValueError as exc:
                errors.append({"email": email, "error": str(exc)})
            except Exception as exc:
                logger.exception("Invite failed for %s", email)
                errors.append({"email": email, "error": str(exc)})

        return Response(
            {
                "invitations": created,
                "errors": errors,
                "email_sent": bool(send_email),
            },
            status=status.HTTP_200_OK,
        )


class VendorInvitationVerifyAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token):
        _invitation, payload = verify_invitation_token(token)
        return Response(payload, status=status.HTTP_200_OK)


class VendorInvitationCompleteAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token):
        serializer = VendorOnboardingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        contacts = [
            {
                "name": c["name"],
                "position": c["position"],
                "escalation_level": c["escalation_level"],
                "escalation_trigger": c["escalation_trigger"],
                "email": c["email"],
                "phone": c["phone"],
            }
            for c in data.get("contacts", [])
        ]
        try:
            vendor = complete_vendor_onboarding(
                token=token,
                full_name=data["full_name"],
                phone=data["mobile"],
                email=data["email"],
                department=data["department"],
                role=data["role"],
                escalation_trigger=data["escalation_trigger"],
                contacts=contacts,
            )
        except VendorInvitation.DoesNotExist:
            return Response(
                {"detail": "Invalid invitation token."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        vendor = Vendor.objects.prefetch_related("communication_contacts").get(
            pk=vendor.pk
        )
        names = fetch_project_names_bulk([vendor.project_id], authorization_header=None)
        vendor_payload = VendorDetailSerializer(
            vendor,
            context={"project_names": names},
        ).data

        return Response(
            {
                "detail": "Vendor onboarded successfully.",
                "vendor": vendor_payload,
            },
            status=status.HTTP_200_OK,
        )
