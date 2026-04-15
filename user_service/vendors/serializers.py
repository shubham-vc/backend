from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Vendor, VendorCommunicationContact, VendorInvitation


class VendorDirectorySerializer(serializers.ModelSerializer):
    project_name = serializers.SerializerMethodField()

    class Meta:
        model = Vendor
        fields = (
            "id",
            "full_name",
            "phone",
            "email",
            "project_id",
            "project_name",
            "department",
            "role",
            "status",
        )

    def get_project_name(self, obj: Vendor) -> str:
        names = self.context.get("project_names") or {}
        return names.get(str(obj.project_id), str(obj.project_id))


class VendorCommunicationContactReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorCommunicationContact
        fields = (
            "id",
            "name",
            "position",
            "escalation_level",
            "escalation_trigger",
            "email",
            "phone",
            "sort_order",
            "is_primary",
        )


class VendorDetailSerializer(serializers.ModelSerializer):
    """Full vendor payload (e.g. after onboarding complete)."""

    project_name = serializers.SerializerMethodField()
    escalation_level = serializers.SerializerMethodField()
    communication_contacts = VendorCommunicationContactReadSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = Vendor
        fields = (
            "id",
            "email",
            "full_name",
            "phone",
            "department",
            "role",
            "escalation_level",
            "escalation_trigger",
            "status",
            "project_id",
            "project_name",
            "organization_id",
            "is_active",
            "onboarded_at",
            "created_at",
            "updated_at",
            "communication_contacts",
        )

    def get_escalation_level(self, obj: Vendor) -> str:
        """Invited / primary vendor contact is always E1 in the escalation matrix."""
        return "E1"

    def get_project_name(self, obj: Vendor) -> str:
        names = self.context.get("project_names") or {}
        return names.get(str(obj.project_id), str(obj.project_id))


class VendorInviteSerializer(serializers.Serializer):
    project_id = serializers.IntegerField(required=True, min_value=1)
    emails = serializers.ListField(child=serializers.CharField(), allow_empty=False)
    invitation_message = serializers.CharField(allow_blank=True, required=False, default="")

    def validate_emails(self, value):
        if not value:
            raise serializers.ValidationError("At least one email is required.")
        cleaned = []
        seen = set()
        for raw in value:
            em = (raw or "").strip().lower()
            if not em:
                raise serializers.ValidationError("Empty email in list.")
            try:
                validate_email(em)
            except DjangoValidationError:
                raise serializers.ValidationError(f"Invalid email: {raw!r}")
            if em in seen:
                continue
            seen.add(em)
            cleaned.append(em)
        if not cleaned:
            raise serializers.ValidationError("At least one valid email is required.")
        return cleaned


class VendorContactSerializer(serializers.Serializer):
    name = serializers.CharField(required=True, allow_blank=False, max_length=255)
    position = serializers.CharField(required=True, allow_blank=False, max_length=255)
    escalation_level = serializers.CharField(required=True, allow_blank=False, max_length=8)
    escalation_trigger = serializers.CharField(
        required=True, allow_blank=False, max_length=255
    )
    email = serializers.EmailField(required=True)
    phone = serializers.CharField(required=True, allow_blank=False, max_length=32)


class VendorOnboardingSerializer(serializers.Serializer):
    department = serializers.CharField(required=True, allow_blank=False, max_length=255)
    role = serializers.CharField(required=True, allow_blank=False, max_length=255)
    full_name = serializers.CharField(required=True, allow_blank=False, max_length=255)
    mobile = serializers.CharField(required=True, allow_blank=False, max_length=32)
    email = serializers.EmailField(required=True)
    escalation_trigger = serializers.CharField(required=True, allow_blank=False, max_length=255)
    contacts = VendorContactSerializer(
        many=True,
        required=False,
        allow_empty=True,
    )

    def validate_contacts(self, value):
        if len(value) > 4:
            raise serializers.ValidationError(
                "A maximum of 4 CC communication contacts is allowed (E2–E5)."
            )
        cc_levels = {"E2", "E3", "E4", "E5"}
        levels = []
        for row in value:
            lvl = (row.get("escalation_level") or "").strip().upper()
            if lvl not in cc_levels:
                raise serializers.ValidationError(
                    f"Invalid escalation_level {row.get('escalation_level')!r}; "
                    "CC contacts must use E2–E5. E1 is the invited vendor (personal details)."
                )
            levels.append(lvl)
        if len(set(levels)) != len(levels):
            raise serializers.ValidationError(
                "Each escalation level (E2–E5) may only be assigned once."
            )
        return value


class VendorInvitationCreatedSerializer(serializers.ModelSerializer):
    onboarding_url = serializers.SerializerMethodField()

    class Meta:
        model = VendorInvitation
        fields = ("id", "email", "project_id", "expires_at", "status", "onboarding_url")

    def get_onboarding_url(self, obj: VendorInvitation) -> str:
        from .emails import build_onboarding_link

        return build_onboarding_link(obj)
