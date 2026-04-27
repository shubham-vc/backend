from django.shortcuts import render

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Project
from .serializers import ProjectSerializer, ProjectListSerializer


class ProjectViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Project.objects.all().order_by("-created_at", "id")

        organization_id = self.request.query_params.get("organization_id")
        company_id = self.request.query_params.get("company_id")
        entity_id = self.request.query_params.get("entity_id")
        project_category = self.request.query_params.get("project_category")
        status_value = self.request.query_params.get("status")
        is_active = self.request.query_params.get("is_active")
        created_by = self.request.query_params.get("created_by")

        if organization_id:
            qs = qs.filter(organization_id=organization_id)

        if company_id:
            qs = qs.filter(company_id=company_id)

        if entity_id:
            qs = qs.filter(entity_id=entity_id)

        if project_category:
            qs = qs.filter(project_category=str(project_category).strip().lower())

        if status_value:
            qs = qs.filter(status=str(status_value).strip().lower())

        if is_active in ("true", "1", "yes"):
            qs = qs.filter(is_active=True)
        elif is_active in ("false", "0", "no"):
            qs = qs.filter(is_active=False)

        if created_by:
            qs = qs.filter(created_by=created_by)

        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return ProjectListSerializer
        return ProjectSerializer

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user.id)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user.id)

    @action(detail=True, methods=["get"], url_path="flags")
    def flags(self, request, pk=None):
        project = self.get_object()
        return Response(
            {
                "id": project.id,
                "skip_supervisory": project.skip_supervisory,
                "checklist_repository": project.checklist_repository,
                "maker_to_checker": project.maker_to_checker,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="set-flags")
    def set_flags(self, request, pk=None):
        project = self.get_object()

        allowed_fields = [
            "skip_supervisory",
            "checklist_repository",
            "maker_to_checker",
        ]

        updated_fields = []

        for field in allowed_fields:
            if field in request.data:
                value = request.data.get(field)
                if isinstance(value, bool):
                    parsed_value = value
                else:
                    parsed_value = str(value).strip().lower() in (
                        "1",
                        "true",
                        "yes",
                        "y",
                    )

                if getattr(project, field) != parsed_value:
                    setattr(project, field, parsed_value)
                    updated_fields.append(field)

        if updated_fields:
            project.updated_by = request.user.id
            updated_fields.append("updated_by")
            project.save(update_fields=updated_fields + ["updated_at"])

        return Response(
            {
                "id": project.id,
                "skip_supervisory": project.skip_supervisory,
                "checklist_repository": project.checklist_repository,
                "maker_to_checker": project.maker_to_checker,
                "updated_fields": updated_fields,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"], url_path="my")
    def my_projects(self, request):
        qs = self.get_queryset().filter(created_by=request.user.id)
        serializer = ProjectListSerializer(
            qs,
            many=True,
            context={"request": request},
        )
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="by-ids")
    def by_ids(self, request):
        ids = request.data.get("ids")

        if not ids or not isinstance(ids, list):
            return Response(
                {"detail": "List of ids required as 'ids'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = Project.objects.filter(id__in=ids)
        serializer = ProjectListSerializer(
            qs,
            many=True,
            context={"request": request},
        )

        result = {str(item["id"]): item for item in serializer.data}
        return Response(result, status=status.HTTP_200_OK)