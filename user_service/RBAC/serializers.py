from rest_framework import serializers

from .models import RBACRole, RBACRolePermission, RBACModule


class RBACRolePermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RBACRolePermission
        fields = [
            "id",
            "module",
            "can_read",
            "can_create",
            "can_update",
            "can_delete",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        if (
            attrs.get("can_create")
            or attrs.get("can_update")
            or attrs.get("can_delete")
        ):
            attrs["can_read"] = True
        return attrs


class RBACRoleSerializer(serializers.ModelSerializer):
    permissions = RBACRolePermissionSerializer(many=True, required=False)

    # Phase-1 simple UI fields
    can_read = serializers.BooleanField(write_only=True, required=False, default=True)
    can_create = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    can_update = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    can_delete = serializers.BooleanField(
        write_only=True, required=False, default=False
    )

    access = serializers.SerializerMethodField()

    class Meta:
        model = RBACRole
        fields = [
            "id",
            "organization_id",
            "name",
            "code",
            "description",
            "is_active",
            "permissions",
            "access",
            "can_read",
            "can_create",
            "can_update",
            "can_delete",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "code",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
            "access",
        ]

    def get_access(self, obj):
        global_perm = obj.permissions.filter(module=RBACModule.GLOBAL).first()

        if not global_perm:
            return {
                "can_read": False,
                "can_create": False,
                "can_update": False,
                "can_delete": False,
            }

        return {
            "can_read": global_perm.can_read,
            "can_create": global_perm.can_create,
            "can_update": global_perm.can_update,
            "can_delete": global_perm.can_delete,
        }

    def validate_name(self, value):
        value = str(value or "").strip()
        if not value:
            raise serializers.ValidationError("Role name is required.")
        return value

    def validate_organization_id(self, value):
        value = str(value or "").strip()
        if not value:
            raise serializers.ValidationError("Organization is required.")
        return value

    def validate(self, attrs):
        organization_id = attrs.get(
            "organization_id",
            getattr(self.instance, "organization_id", None),
        )
        name = attrs.get("name", getattr(self.instance, "name", None))

        qs = RBACRole.objects.filter(
            organization_id=str(organization_id).strip(),
            name__iexact=str(name).strip(),
        )

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                {"name": "Role with this name already exists in this organization."}
            )

        return attrs

    def create(self, validated_data):
        permissions_data = validated_data.pop("permissions", None)

        can_read = validated_data.pop("can_read", True)
        can_create = validated_data.pop("can_create", False)
        can_update = validated_data.pop("can_update", False)
        can_delete = validated_data.pop("can_delete", False)

        role = RBACRole.objects.create(**validated_data)

        if permissions_data:
            for perm in permissions_data:
                RBACRolePermission.objects.create(role=role, **perm)
        else:
            RBACRolePermission.objects.create(
                role=role,
                module=RBACModule.GLOBAL,
                can_read=can_read or can_create or can_update or can_delete,
                can_create=can_create,
                can_update=can_update,
                can_delete=can_delete,
            )

        return role

    def update(self, instance, validated_data):
        permissions_data = validated_data.pop("permissions", None)

        validated_data.pop("can_read", None)
        validated_data.pop("can_create", None)
        validated_data.pop("can_update", None)
        validated_data.pop("can_delete", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if permissions_data is not None:
            instance.permissions.all().delete()
            for perm in permissions_data:
                RBACRolePermission.objects.create(role=instance, **perm)

        return instance
