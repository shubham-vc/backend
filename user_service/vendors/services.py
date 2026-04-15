from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Iterable, List, Optional, Sequence, Tuple

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import UserAccess
from accounts.permissions import is_org_admin_like

from .emails import send_invitation_email
from .models import (
    Vendor,
    VendorCommunicationContact,
    VendorInvitation,
    VendorInvitationStatus,
    VendorStatus,
)

logger = logging.getLogger(__name__)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def fetch_project_json(project_id: str, authorization_header: Optional[str] = None) -> Optional[dict]:
    """
    Resolve project from project service. Uses caller's JWT when provided.
    """
    base = getattr(settings, "PROJECT_SERVICE_URL", "").rstrip("/")
    if not base:
        logger.warning("PROJECT_SERVICE_URL is not configured")
        return None
    url = f"{base}/projects/{project_id}/"
    headers = {"Content-Type": "application/json"}
    if authorization_header:
        headers["Authorization"] = authorization_header
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException as exc:
        logger.exception("Project service request failed: %s", exc)
    return None


def fetch_project_names_bulk(
    project_ids: Iterable[str],
    authorization_header: Optional[str] = None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    for pid in {str(p) for p in project_ids if p}:
        data = fetch_project_json(pid, authorization_header)
        if isinstance(data, dict):
            name = data.get("name") or data.get("project_name") or ""
            out[pid] = str(name) if name else pid
        else:
            out[pid] = pid
    return out


def user_can_view_vendors_for_project(
    user,
    project_id: str,
    authorization_header: Optional[str] = None,
) -> bool:
    """
    Whether the user may list or filter the vendor directory for this project.
    Mirrors invite access: project membership, org admin for project's org, or staff.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(settings, "VENDOR_INVITE_SKIP_PROJECT_SERVICE_CHECK", False):
        return True
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True
    try:
        pid_int = int(project_id)
    except (TypeError, ValueError):
        return False
    if UserAccess.objects.filter(user=user, active=True, project_id=pid_int).exists():
        return True
    if is_org_admin_like(user) and getattr(user, "org", None) is not None:
        project = fetch_project_json(project_id, authorization_header)
        if not project:
            return False
        org_id = project.get("organization_id")
        try:
            return org_id is not None and int(org_id) == int(user.org)
        except (TypeError, ValueError):
            return False
    return False


def user_can_invite_to_project(
    user,
    project_id: str,
    authorization_header: Optional[str] = None,
) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(settings, "VENDOR_INVITE_SKIP_PROJECT_SERVICE_CHECK", False):
        return True
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return fetch_project_json(project_id, authorization_header) is not None

    try:
        pid_int = int(project_id)
    except (TypeError, ValueError):
        return False

    if UserAccess.objects.filter(user=user, active=True, project_id=pid_int).exists():
        return True

    project = fetch_project_json(project_id, authorization_header)
    if not project:
        return False
    org_id = project.get("organization_id")
    if is_org_admin_like(user) and org_id is not None and getattr(user, "org", None) is not None:
        try:
            return int(org_id) == int(user.org)
        except (TypeError, ValueError):
            return False
    return False


def get_accessible_vendor_scope_q(user) -> Optional[Q]:
    """
    None = no extra restriction (staff/superuser).
    Q object = filter Vendor queryset (org + project isolation for everyone else).
    """
    if not user or not getattr(user, "is_authenticated", False):
        return Q(pk__in=[])

    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return None

    # Always allow users to see vendors they invited (stubs + completed rows).
    q = Q(created_by=user)

    project_ids = list(
        UserAccess.objects.filter(user=user, active=True)
        .exclude(project_id__isnull=True)
        .values_list("project_id", flat=True)
    )
    if project_ids:
        q |= Q(project_id__in=[str(x) for x in project_ids])

    if is_org_admin_like(user) and getattr(user, "org", None) is not None:
        q |= Q(organization_id=str(user.org))

    # Users with a home org cannot read vendors stamped to another organization.
    user_org = getattr(user, "org", None)
    if user_org is not None:
        q &= Q(organization_id__isnull=True) | Q(organization_id=str(user_org))

    return q


def get_vendor_directory(
    user,
    *,
    project_id: Optional[str] = None,
    search: Optional[str] = None,
    authorization_header: Optional[str] = None,
) -> Tuple[List[Vendor], dict[str, str]]:
    if project_id:
        pid = str(project_id).strip()
        if not user_can_view_vendors_for_project(user, pid, authorization_header):
            raise PermissionError(
                "You cannot access vendors for this project."
            )

    qs = Vendor.objects.all().order_by("-updated_at")
    scope = get_accessible_vendor_scope_q(user)
    if scope is not None:
        qs = qs.filter(scope)

    if project_id:
        qs = qs.filter(project_id=str(project_id).strip())

    if search:
        term = search.strip()
        if term:
            qs = qs.filter(
                Q(full_name__icontains=term)
                | Q(email__icontains=term)
                | Q(role__icontains=term)
                | Q(department__icontains=term)
            )

    vendors = list(qs)
    names = fetch_project_names_bulk([v.project_id for v in vendors], authorization_header)
    return vendors, names


def _revoke_pending_invites(email: str, project_id: str) -> None:
    VendorInvitation.objects.filter(
        email=normalize_email(email),
        project_id=str(project_id),
        status__in=[VendorInvitationStatus.PENDING, VendorInvitationStatus.OPENED],
    ).update(
        status=VendorInvitationStatus.REVOKED,
        revoked_at=timezone.now(),
    )


@transaction.atomic
def create_vendor_invitation(
    *,
    email: str,
    project_id: str,
    invitation_message: str,
    invited_by,
    authorization_header: Optional[str] = None,
    create_vendor_stub: bool = True,
) -> VendorInvitation:
    em = normalize_email(email)
    pid = str(project_id)

    if not user_can_invite_to_project(invited_by, pid, authorization_header):
        raise PermissionError("You cannot invite vendors for this project.")

    project = fetch_project_json(pid, authorization_header)
    if not project and getattr(settings, "VENDOR_INVITE_SKIP_PROJECT_SERVICE_CHECK", False):
        project = {
            "organization_id": getattr(invited_by, "org", None),
            "name": "",
        }
    elif not project:
        raise ValueError("Project could not be resolved or does not exist.")

    org_id = project.get("organization_id")
    org_str = str(org_id) if org_id is not None else None

    existing_vendor = Vendor.objects.filter(email=em, project_id=pid).first()
    if existing_vendor and existing_vendor.status == VendorStatus.ACTIVE:
        raise ValueError("This vendor is already active for this project.")

    _revoke_pending_invites(em, pid)

    expires_at = timezone.now() + timedelta(
        days=int(getattr(settings, "VENDOR_INVITE_EXPIRY_DAYS", 7))
    )

    invitation = VendorInvitation.objects.create(
        email=em,
        project_id=pid,
        organization_id=org_str,
        invitation_message=invitation_message or "",
        invited_by=invited_by,
        expires_at=expires_at,
        status=VendorInvitationStatus.PENDING,
    )

    if create_vendor_stub:
        if existing_vendor:
            existing_vendor.status = VendorStatus.INVITED
            existing_vendor.is_active = False
            existing_vendor.organization_id = org_str
            existing_vendor.updated_by = invited_by
            existing_vendor.save(
                update_fields=[
                    "status",
                    "is_active",
                    "organization_id",
                    "updated_by",
                    "updated_at",
                ]
            )
        else:
            Vendor.objects.create(
                email=em,
                project_id=pid,
                organization_id=org_str,
                status=VendorStatus.INVITED,
                is_active=False,
                created_by=invited_by,
                updated_by=invited_by,
            )

    return invitation


def get_invitation_for_token(token: str) -> VendorInvitation:
    return VendorInvitation.objects.get(token=token)


def verify_invitation_token(token: str) -> Tuple[Optional[VendorInvitation], dict[str, Any]]:
    try:
        invitation = get_invitation_for_token(token)
    except VendorInvitation.DoesNotExist:
        return None, {"valid": False, "reason": "not_found"}

    now = timezone.now()
    if invitation.status == VendorInvitationStatus.REVOKED:
        return invitation, {"valid": False, "reason": "revoked"}
    if invitation.status == VendorInvitationStatus.ACCEPTED:
        return invitation, {"valid": False, "reason": "already_accepted"}
    if invitation.expires_at <= now:
        if invitation.status != VendorInvitationStatus.EXPIRED:
            invitation.status = VendorInvitationStatus.EXPIRED
            invitation.save(update_fields=["status", "updated_at"])
        return invitation, {"valid": False, "reason": "expired"}

    if invitation.status == VendorInvitationStatus.PENDING:
        invitation.status = VendorInvitationStatus.OPENED
        invitation.opened_at = now
        invitation.save(update_fields=["status", "opened_at", "updated_at"])

    project = fetch_project_json(invitation.project_id, authorization_header=None)
    project_name = ""
    if isinstance(project, dict):
        project_name = str(project.get("name") or project.get("project_name") or "")

    return invitation, {
        "valid": True,
        "email": invitation.email,
        "project_id": invitation.project_id,
        "project_name": project_name or invitation.project_id,
        "status": invitation.status,
        "expires_at": invitation.expires_at,
    }


@transaction.atomic
def complete_vendor_onboarding(
    *,
    token: str,
    full_name: str,
    phone: str,
    email: str,
    department: str,
    role: str,
    escalation_trigger: str,
    contacts: Sequence[dict[str, str]],
) -> Vendor:
    invitation = get_invitation_for_token(token)
    now = timezone.now()

    if invitation.status == VendorInvitationStatus.ACCEPTED:
        raise ValueError("This invitation has already been used.")
    if invitation.status == VendorInvitationStatus.REVOKED:
        raise ValueError("This invitation is no longer valid.")
    if invitation.expires_at <= now:
        invitation.status = VendorInvitationStatus.EXPIRED
        invitation.save(update_fields=["status", "updated_at"])
        raise ValueError("This invitation has expired.")

    em = normalize_email(email)
    if em != invitation.email:
        raise ValueError("Email does not match the invitation.")

    org_str = (getattr(invitation, "organization_id", None) or "").strip() or None
    if not org_str:
        project = fetch_project_json(invitation.project_id, authorization_header=None)
        if isinstance(project, dict) and project.get("organization_id") is not None:
            org_str = str(project["organization_id"])

    defaults = {
        "full_name": full_name.strip(),
        "phone": phone.strip(),
        "department": department.strip(),
        "role": role.strip(),
        "escalation_trigger": escalation_trigger.strip(),
        "status": VendorStatus.ACTIVE,
        "is_active": True,
        "onboarded_at": now,
        "created_by": invitation.invited_by,
        "updated_by": None,
    }
    if org_str:
        defaults["organization_id"] = org_str

    vendor, _ = Vendor.objects.update_or_create(
        email=em,
        project_id=str(invitation.project_id),
        defaults=defaults,
    )

    VendorCommunicationContact.objects.filter(vendor=vendor).delete()
    for i, c in enumerate(contacts):
        VendorCommunicationContact.objects.create(
            vendor=vendor,
            name=c["name"].strip(),
            position=c["position"].strip(),
            escalation_level=(c.get("escalation_level") or "E2").strip().upper(),
            escalation_trigger=(c.get("escalation_trigger") or "").strip(),
            email=normalize_email(c["email"]),
            phone=c["phone"].strip(),
            sort_order=i,
            is_primary=False,
        )

    invitation.status = VendorInvitationStatus.ACCEPTED
    invitation.accepted_at = now
    invitation.save(update_fields=["status", "accepted_at", "updated_at"])

    return vendor
