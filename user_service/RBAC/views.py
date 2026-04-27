from rest_framework import viewsets, status
from rest_framework.response import Response

from .models import RBACRole
from .serializers import RBACRoleSerializer
from .permissions import IsRBACAdmin


class RBACRoleViewSet(viewsets.ModelViewSet):
    serializer_class = RBACRoleSerializer
    permission_classes = [IsRBACAdmin]

    def get_queryset(self):
        qs = (
            RBACRole.objects.prefetch_related("permissions")
            .select_related("created_by", "updated_by")
            .all()
        )

        organization_id = self.request.query_params.get("organization_id")
        is_active = self.request.query_params.get("is_active")

        if organization_id:
            qs = qs.filter(organization_id=str(organization_id).strip())

        if is_active in ("true", "1", "yes"):
            qs = qs.filter(is_active=True)
        elif is_active in ("false", "0", "no"):
            qs = qs.filter(is_active=False)

        return qs.order_by("name")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        """
        Soft delete role instead of hard delete.
        """
        role = self.get_object()
        role.is_active = False
        role.updated_by = request.user
        role.save(update_fields=["is_active", "updated_by", "updated_at"])

        return Response(
            {"detail": "Role deactivated successfully."},
            status=status.HTTP_200_OK,
        )
