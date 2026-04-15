from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

from .models import VendorInvitation

logger = logging.getLogger(__name__)


def build_onboarding_link(invitation: VendorInvitation) -> str:
    base = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    return f"{base}/vendor/onboarding/{invitation.token}"


def send_invitation_email(
    invitation: VendorInvitation,
    *,
    project_name: str,
    reply_to: Optional[str] = None,
) -> None:
    link = build_onboarding_link(invitation)
    subject = "Vendor Invitation"
    plain_message = (invitation.invitation_message or "").strip() or "You have been invited as a vendor."
    safe_message = escape(plain_message)
    safe_project = escape(project_name or f"Project {invitation.project_id}")

    text_body = (
        f"{plain_message}\n\n"
        f"Project: {project_name or invitation.project_id}\n\n"
        f"Complete your onboarding here:\n{link}\n"
    )

    html_body = f"""
    <html>
      <body style="font-family: system-ui, sans-serif; line-height: 1.5;">
        <p>{safe_message}</p>
        <p><strong>Project:</strong> {safe_project}</p>
        <p>
          <a href="{link}" style="display:inline-block;padding:10px 18px;background:#ea580c;color:#fff;
            text-decoration:none;border-radius:8px;font-weight:600;">Complete onboarding</a>
        </p>
        <p style="font-size:12px;color:#666;">If the button does not work, copy this link:<br/>
        <span style="word-break:break-all;">{link}</span></p>
      </body>
    </html>
    """

    # SMTP auth is still EMAIL_HOST_USER (e.g. Gmail). "From" must usually match that
    # account or a verified alias, or the provider may reject the send.
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None) or getattr(
        settings,
        "EMAIL_HOST_USER",
        "noreply@localhost",
    )
    recipient = invitation.email

    reply_to_list = []
    if reply_to and (rt := reply_to.strip()):
        reply_to_list = [rt]

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=from_email,
            to=[recipient],
            reply_to=reply_to_list or None,
        )
        msg.attach_alternative(html_body, "text/html")
        msg.send(fail_silently=False)
    except Exception:
        logger.exception("Failed to send vendor invitation email to %s", recipient)
        raise
