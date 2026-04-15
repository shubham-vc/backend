from django.shortcuts import render

# Create your views here.
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError

from .models import (
    FormTemplate,
    FormTemplateVersion,
    FormAssignment,
    FormResponse,
    FieldDefinition,
    FormAsset,
    FormPack,
    FormPackItem,
)

from .serializers import (
    FormTemplateSerializer,
    FormTemplateVersionSerializer,
    FormAssignmentSerializer,
    FormResponseSerializer,
    FieldDefinitionSerializer,
    FormAssetSerializer,
    FormPackSerializer,
    FormPackItemSerializer,

)


class IsSuperAdmin(permissions.BasePermission):
    """
    TODO: Replace with your real superadmin check.
    For now, treat is_staff as superadmin.
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_staff)


# ---------- Superadmin side ----------


class FormTemplateViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for form templates.
    """

    queryset = FormTemplate.objects.all()
    serializer_class = FormTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormTemplateVersionViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for specific form versions.
    """

    queryset = FormTemplateVersion.objects.select_related("template").all()
    serializer_class = FormTemplateVersionSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        template = serializer.validated_data["template"]
        # auto-increment version based on existing max
        last_version = (
            FormTemplateVersion.objects.filter(template=template)
            .order_by("-version")
            .first()
        )
        next_version = (last_version.version + 1) if last_version else 1
        serializer.save(version=next_version, created_by=self.request.user)


class FormAssignmentViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for assigning forms to clients/projects.
    """

    queryset = FormAssignment.objects.select_related("template_version").all()
    serializer_class = FormAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]


class FieldDefinitionViewSet(viewsets.ModelViewSet):
    """
    Manage reusable field definitions (Field Library).
    """

    queryset = FieldDefinition.objects.all()
    serializer_class = FieldDefinitionSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormAssetViewSet(viewsets.ModelViewSet):
    """
    Manage logos / images used in forms.
    """

    queryset = FormAsset.objects.all()
    serializer_class = FormAssetSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]


# ---------- Client / project side ----------

"""

class AssignedFormsForProjectAPIView(APIView):
    GET /api/forms/assigned/?project_id=...&usage_type=...
    Returns list of assignments with template + version + schema.

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = FormAssignment.objects.select_related("template_version", "template_version__template").filter(
            project_id=project_id,
            is_active=True,
        )
        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        if assignment_id:
            qs = qs.filter(id=assignment_id)

        serializer = FormAssignmentSerializer(qs, many=True)
        return Response(serializer.data)
"""
class AssignedFormsForProjectAPIView(APIView):
    """
    GET /api/forms/assigned/?project_id=...&usage_type=...&assignment_id=...
    Returns list of assignments with template + version + schema.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        project_id = request.query_params.get("project_id")
        usage_type = request.query_params.get("usage_type")
        assignment_id = request.query_params.get("assignment_id")  # <--- read it here

        if not project_id:
            raise ValidationError({"project_id": "This query param is required."})

        qs = (
            FormAssignment.objects.select_related(
                "template_version", "template_version__template"
            )
            .filter(project_id=project_id, is_active=True)
        )

        if usage_type:
            qs = qs.filter(usage_type=usage_type)

        # If assignment_id provided, try to apply filter safely
        if assignment_id:
            try:
                qs = qs.filter(id=int(assignment_id))
            except (ValueError, TypeError):
                # don't raise — just warn so invalid param doesn't crash the view
                import logging

                logging.getLogger(__name__).warning(
                    "AssignedFormsForProjectAPIView: invalid assignment_id=%r",
                    assignment_id,
                )

        serializer = FormAssignmentSerializer(qs, many=True)
        return Response(serializer.data)


class FormResponseViewSet(viewsets.ModelViewSet):
    """
    Create/list/update form responses (filled forms).
    """

    queryset = FormResponse.objects.select_related("template_version", "assignment").all()
    serializer_class = FormResponseSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs






class FormPackViewSet(viewsets.ModelViewSet):
    """
    Superadmin CRUD for form packs (bundles).
    """

    queryset = FormPack.objects.all()
    serializer_class = FormPackSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class FormPackItemViewSet(viewsets.ModelViewSet):
    """
    Manage membership of forms inside a pack.
    """

    queryset = FormPackItem.objects.select_related("pack", "template").all()
    serializer_class = FormPackItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]






class ApplyFormPacksToProjectAPIView(APIView):
    """
    POST /users/forms/packs/apply-to-project/
    body:
    {
      "project_id": 123,
      "client_id": 45,          # optional
      "pack_ids": [1, 2, 3],
      "replace": true           # optional, default true
    }

    For each (pack, item, template):
      - find latest published/default FormTemplateVersion
      - create/update FormAssignment(project_id, template_version, source_pack=pack)
    """

    permission_classes = [permissions.IsAuthenticated, IsSuperAdmin]

    def post(self, request, *args, **kwargs):
        project_id = request.data.get("project_id")
        client_id = request.data.get("client_id")
        pack_ids = request.data.get("pack_ids") or []
        replace = request.data.get("replace", True)

        if not project_id:
            raise ValidationError({"project_id": "This field is required."})

        if not isinstance(pack_ids, list) or not pack_ids:
            raise ValidationError({"pack_ids": "Non-empty list of IDs required."})

        # Optional: clean previous assignments from these packs for this project
        if replace:
            FormAssignment.objects.filter(
                project_id=project_id,
                source_pack_id__in=pack_ids,
            ).delete()

        packs = FormPack.objects.filter(id__in=pack_ids, is_active=True)
        created_count = 0
        updated_count = 0
        skipped_no_version = 0

        for pack in packs:
            items = pack.items.select_related("template").all()
            for item in items:
                template = item.template

                # Decide which version to use:
                # 1) default_for_new_responses & published
                # 2) fallback: latest published
                tv_qs = FormTemplateVersion.objects.filter(
                    template=template,
                    is_published=True,
                ).order_by("-is_default_for_new_responses", "-version")

                tv = tv_qs.first()
                if not tv:
                    skipped_no_version += 1
                    continue

                assignment, created = FormAssignment.objects.update_or_create(
                    project_id=project_id,
                    template_version=tv,
                    source_pack=pack,
                    defaults={
                        "client_id": client_id,
                        "usage_type": item.usage_type or "",
                        "visible_to_roles": item.visible_to_roles or [],
                        "is_required": item.is_required,
                        "is_active": True,
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1

        return Response(
            {
                "project_id": project_id,
                "pack_ids": list(packs.values_list("id", flat=True)),
                "created": created_count,
                "updated": updated_count,
                "skipped_no_published_version": skipped_no_version,
            }
        )






