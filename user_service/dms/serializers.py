from django.db.models import Sum, Q, Value, IntegerField
from django.db.models.functions import Coalesce
from rest_framework import serializers

from .manpower_models import (
    ManpowerScope,
    MinimumManpowerEntry,
    MinimumManpowerTemplate,
)
from .models import Folder, Document, DocumentFile, Draft
from .qc_asset_models import QCAssetEntry, QCAssetTemplate
from .construction_programs_models import MinutesOfMeeting, MinutesOfMeetingAttachment
from .box_file_models import (
    BoxFileRegisterRow,
    BoxFileRowAttachment,
    folder_accepts_box_file_register,
)


def _folder_owner_display(obj):
    user = getattr(obj, "created_by", None)
    if not user:
        return ""
    return getattr(user, "username", "") or ""


def _get_request_scope(context):
    request = context.get("request") if context else None
    if not request:
        return "", "", ""

    org_id = (request.query_params.get("org_id") or "").strip()
    project_id = (request.query_params.get("project_id") or "").strip()
    project_category = (
        (request.query_params.get("project_category") or "").strip().lower()
    )

    return org_id, project_id, project_category


def _folder_tree_total_size(folder):
    pending = [folder.id]
    seen = set()
    folder_ids = []
    while pending:
        current = pending.pop(0)
        if current in seen:
            continue
        seen.add(current)
        folder_ids.append(current)
        child_ids = list(
            Folder.objects.filter(
                created_by=folder.created_by, parent_id=current
            ).values_list("id", flat=True)
        )
        pending.extend(child_ids)

    total = (
        DocumentFile.objects.filter(
            created_by=folder.created_by, folder_id__in=folder_ids
        ).aggregate(total_size=Sum("size"))["total_size"]
        or 0
    )
    return int(total)


class FolderCreateSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()
    size = serializers.SerializerMethodField()
    effective_sequence_no = serializers.SerializerMethodField()

    class Meta:
        model = Folder
        fields = [
            "id",
            "org_id",
            "project_id",
            "project_category",
            "name",
            "parent",
            "sequence_no",
            "greenfield_sequence_no",
            "brownfield_sequence_no",
            "effective_sequence_no",
            "folder_kind",
            "can_upload_files",
            "created_by",
            "size",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "size",
            "created_at",
            "effective_sequence_no",
        ]

    def get_created_by(self, obj):
        return _folder_owner_display(obj)

    def get_size(self, obj):
        return _folder_tree_total_size(obj)

    def get_effective_sequence_no(self, obj):
        request = self.context.get("request")
        project_category = ""

        if request:
            project_category = (
                (request.query_params.get("project_category") or "").strip().lower()
            )

        if project_category == "greenfield":
            return (
                obj.greenfield_sequence_no
                if obj.greenfield_sequence_no is not None
                else obj.sequence_no
            )

        if project_category == "brownfield":
            return (
                obj.brownfield_sequence_no
                if obj.brownfield_sequence_no is not None
                else obj.sequence_no
            )

        return obj.sequence_no

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        org_id = str(attrs.get("org_id", getattr(instance, "org_id", "")) or "").strip()

        project_id = str(
            attrs.get("project_id", getattr(instance, "project_id", "")) or ""
        ).strip()

        parent = attrs.get("parent", getattr(instance, "parent", None))

        project_category = (
            str(
                attrs.get(
                    "project_category",
                    getattr(instance, "project_category", Folder.ProjectCategory.BOTH),
                )
                or Folder.ProjectCategory.BOTH
            )
            .strip()
            .lower()
        )

        legacy_seq = attrs.get(
            "sequence_no",
            getattr(instance, "sequence_no", 0),
        )

        green_seq = attrs.get(
            "greenfield_sequence_no",
            getattr(instance, "greenfield_sequence_no", None),
        )

        brown_seq = attrs.get(
            "brownfield_sequence_no",
            getattr(instance, "brownfield_sequence_no", None),
        )

        if not org_id:
            raise serializers.ValidationError({"org_id": "Organization is required."})

        # Backward compatibility:
        # if frontend still sends only sequence_no, copy it into active category field.
        if project_category == Folder.ProjectCategory.GREENFIELD:
            if green_seq is None:
                green_seq = legacy_seq
            brown_seq = None

        elif project_category == Folder.ProjectCategory.BROWNFIELD:
            if brown_seq is None:
                brown_seq = legacy_seq
            green_seq = None

        elif project_category == Folder.ProjectCategory.BOTH:
            if green_seq is None:
                green_seq = legacy_seq
            if brown_seq is None:
                brown_seq = legacy_seq

        attrs["greenfield_sequence_no"] = green_seq
        attrs["brownfield_sequence_no"] = brown_seq

        def base_queryset():
            qs = Folder.objects.filter(
                org_id=org_id,
                parent=parent,
            )

            if project_id:
                qs = qs.filter(
                    Q(project_id="")
                    | Q(project_id__isnull=True)
                    | Q(project_id=project_id)
                )
            else:
                qs = qs.filter(Q(project_id="") | Q(project_id__isnull=True))

            if instance:
                qs = qs.exclude(pk=instance.pk)

            return qs

        if (
            project_category
            in (
                Folder.ProjectCategory.GREENFIELD,
                Folder.ProjectCategory.BOTH,
            )
            and green_seq is not None
        ):
            exists = (
                base_queryset()
                .filter(
                    project_category__in=[
                        Folder.ProjectCategory.GREENFIELD,
                        Folder.ProjectCategory.BOTH,
                    ],
                    greenfield_sequence_no=green_seq,
                )
                .exists()
            )

            if exists:
                raise serializers.ValidationError(
                    {
                        "greenfield_sequence_no": (
                            "This Greenfield sequence number is already used by another visible folder."
                        )
                    }
                )

        if (
            project_category
            in (
                Folder.ProjectCategory.BROWNFIELD,
                Folder.ProjectCategory.BOTH,
            )
            and brown_seq is not None
        ):
            exists = (
                base_queryset()
                .filter(
                    project_category__in=[
                        Folder.ProjectCategory.BROWNFIELD,
                        Folder.ProjectCategory.BOTH,
                    ],
                    brownfield_sequence_no=brown_seq,
                )
                .exists()
            )

            if exists:
                raise serializers.ValidationError(
                    {
                        "brownfield_sequence_no": (
                            "This Brownfield sequence number is already used by another visible folder."
                        )
                    }
                )

        return attrs


class FolderNestedSerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()
    documents = serializers.SerializerMethodField()
    files = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    size = serializers.SerializerMethodField()
    effective_sequence_no = serializers.SerializerMethodField()

    class Meta:
        model = Folder
        fields = [
            "id",
            "org_id",
            "project_id",
            "project_category",
            "name",
            "parent",
            "sequence_no",
            "greenfield_sequence_no",
            "brownfield_sequence_no",
            "effective_sequence_no",
            "folder_kind",
            "can_upload_files",
            "created_by",
            "size",
            "created_at",
            "children",
            "documents",
            "files",
        ]

    def get_effective_sequence_no(self, obj):
        request = self.context.get("request")
        project_category = ""

        if request:
            project_category = (
                (request.query_params.get("project_category") or "").strip().lower()
            )

        if project_category == "greenfield":
            return (
                obj.greenfield_sequence_no
                if obj.greenfield_sequence_no is not None
                else obj.sequence_no
            )

        if project_category == "brownfield":
            return (
                obj.brownfield_sequence_no
                if obj.brownfield_sequence_no is not None
                else obj.sequence_no
            )

        return obj.sequence_no

    def get_children(self, obj):
        org_id, project_id, project_category = _get_request_scope(self.context)

        qs = obj.children.filter(org_id=obj.org_id)

        if project_id:
            qs = qs.filter(
                Q(project_id="") | Q(project_id__isnull=True) | Q(project_id=project_id)
            )
        else:
            qs = qs.filter(Q(project_id="") | Q(project_id__isnull=True))

        if project_category in ("greenfield", "brownfield"):
            qs = qs.filter(
                Q(project_category=project_category)
                | Q(project_category=Folder.ProjectCategory.BOTH)
            )

        if project_category == "greenfield":
            qs = qs.annotate(
                effective_sequence_no_db=Coalesce(
                    "greenfield_sequence_no",
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )
        elif project_category == "brownfield":
            qs = qs.annotate(
                effective_sequence_no_db=Coalesce(
                    "brownfield_sequence_no",
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )
        else:
            qs = qs.annotate(
                effective_sequence_no_db=Coalesce(
                    "sequence_no",
                    Value(0),
                    output_field=IntegerField(),
                )
            )

        qs = qs.order_by("effective_sequence_no_db", "name")

        return FolderNestedSerializer(qs, many=True, context=self.context).data

    def get_documents(self, obj):
        org_id, project_id, _project_category = _get_request_scope(self.context)

        docs = obj.documents.all().order_by("-created_at")

        if org_id and project_id:
            docs = docs.filter(org_id=org_id, project_id=project_id)
        else:
            docs = docs.filter(created_by=obj.created_by)

        return DocumentSerializer(docs, many=True, context=self.context).data

    def get_files(self, obj):
        org_id, project_id, _project_category = _get_request_scope(self.context)

        files = obj.files.all().order_by("uploaded_at", "id")

        if org_id and project_id:
            files = files.filter(org_id=org_id, project_id=project_id)
        else:
            files = files.filter(created_by=obj.created_by)

        return DocumentFileSerializer(files, many=True, context=self.context).data

    def get_created_by(self, obj):
        return _folder_owner_display(obj)

    def get_size(self, obj):
        return _folder_tree_total_size(obj)


class DocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Document
        fields = [
            "id",
            "org_id",
            "project_id",
            "name",
            "ref_no",
            "project_name",
            "folder",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

#   SERIALIZER WHEN IMPLEMENTING DRIVE (GOOGLE SHEET) API

# class DocumentFileUploadSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = DocumentFile
#         fields = [
#             "id",
#             "org_id",
#             "project_id",
#             "name",
#             "file",
#             "file_url",
#             "folder",
#             "size",
#             "extension",
#             "mime_type",
#             "conversion_status",
#             "conversion_error",
#             "google_drive_file_id",
#             "google_sheet_url",
#             "google_mime_type",
#             "conversion_started_at",
#             "converted_at",
#             "conversion_attempts",
#             "uploaded_at",
#         ]
#         read_only_fields = ["id", "size", "uploaded_at"]

#     def validate(self, attrs):
#         file_obj = attrs.get("file")
#         if file_obj and file_obj.size > 10 * 1024 * 1024:
#             raise serializers.ValidationError({"file": "File size must be <= 10MB."})

#         org_id = str(attrs.get("org_id") or "").strip()
#         project_id = str(attrs.get("project_id") or "").strip()
#         folder = attrs.get("folder")

#         if not org_id:
#             raise serializers.ValidationError({"org_id": "org_id is required."})

#         if not project_id:
#             raise serializers.ValidationError({"project_id": "project_id is required."})

#         if folder:
#             if str(folder.org_id) != org_id:
#                 raise serializers.ValidationError(
#                     {"folder": "Folder does not belong to this organization."}
#                 )

#             folder_project_id = str(folder.project_id or "").strip()
#             if folder_project_id and folder_project_id != project_id:
#                 raise serializers.ValidationError(
#                     {"folder": "Folder does not belong to this project."}
#                 )

#         return attrs

#     def create(self, validated_data):
#         file_obj = validated_data["file"]
#         validated_data["size"] = file_obj.size
#         return super().create(validated_data)


class DocumentFileUploadSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentFile
        fields = [
            "id",
            "org_id",
            "project_id",
            "name",
            "file",
            "file_url",
            "folder",
            "size",
            "extension",
            "mime_type",
            "conversion_status",
            "conversion_error",
            "google_drive_file_id",
            "google_sheet_url",
            "google_mime_type",
            "conversion_started_at",
            "converted_at",
            "conversion_attempts",
            "uploaded_at",
        ]

        read_only_fields = [
            "id",
            "file_url",
            "size",
            "extension",
            "mime_type",
            "conversion_status",
            "conversion_error",
            "google_drive_file_id",
            "google_sheet_url",
            "google_mime_type",
            "conversion_started_at",
            "converted_at",
            "conversion_attempts",
            "uploaded_at",
        ]

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None

        url = obj.file.url
        return request.build_absolute_uri(url) if request else url

    def validate(self, attrs):
        file_obj = attrs.get("file")

        if file_obj and file_obj.size > 10 * 1024 * 1024:
            raise serializers.ValidationError({"file": "File size must be <= 10MB."})

        org_id = str(attrs.get("org_id") or "").strip()
        project_id = str(attrs.get("project_id") or "").strip()
        folder = attrs.get("folder")

        if not org_id:
            raise serializers.ValidationError({"org_id": "org_id is required."})

        if not project_id:
            raise serializers.ValidationError({"project_id": "project_id is required."})

        if folder:
            if str(folder.org_id) != org_id:
                raise serializers.ValidationError(
                    {"folder": "Folder does not belong to this organization."}
                )

            folder_project_id = str(folder.project_id or "").strip()

            # Folder structure org-scoped hai, isliye folder.project_id blank allowed hai.
            # Agar folder project-specific hai, tab selected project_id match hona chahiye.
            if folder_project_id and folder_project_id != project_id:
                raise serializers.ValidationError(
                    {"folder": "Folder does not belong to this project."}
                )

        return attrs

    def create(self, validated_data):
        file_obj = validated_data["file"]
        validated_data["size"] = file_obj.size
        return super().create(validated_data)


#   SERIALIZER WHEN IMPLEMENTING DRIVE (GOOGLE SHEET) API
# class DocumentFileSerializer(serializers.ModelSerializer):
#     file_url = serializers.SerializerMethodField()

#     class Meta:
#         model = DocumentFile
#         fields = [
#             "id",
#             "org_id",
#             "project_id",
#             "name",
#             "file",
#             "file_url",
#             "folder",
#             "size",
#             "uploaded_at",
#         ]

#     def get_file_url(self, obj):
#         request = self.context.get("request")
#         if not obj.file:
#             return None
#         url = obj.file.url
#         return request.build_absolute_uri(url) if request else url


class DocumentFileSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentFile
        fields = [
            "id",
            "org_id",
            "project_id",
            "name",
            "file",
            "file_url",
            "folder",
            "size",
            "extension",
            "mime_type",
            "conversion_status",
            "conversion_error",
            "google_drive_file_id",
            "google_sheet_url",
            "google_mime_type",
            "conversion_started_at",
            "converted_at",
            "conversion_attempts",
            "uploaded_at",
        ]

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None

        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class DraftSerializer(serializers.ModelSerializer):
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = Draft
        fields = [
            "id",
            "org_id",
            "project_id",
            "form_data",
            "folder",
            "created_at",
            "is_expired",
        ]
        read_only_fields = ["id", "created_at", "is_expired"]

    def get_is_expired(self, obj):
        return obj.is_expired()


# ============================================================================
# Resource register serializers (template + entry)
# ============================================================================


class MinimumManpowerTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = MinimumManpowerTemplate
        fields = [
            "id",
            "org_id",
            "is_global",
            "scope",
            "code",
            "serial_no",
            "position",
            "min_experience_years",
            "required_number",
            "remarks_hint",
            "display_order",
            "is_active",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]


class QCAssetTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QCAssetTemplate
        fields = [
            "id",
            "org_id",
            "is_global",
            "scope",
            "code",
            "serial_no",
            "description",
            "minimum_number",
            "remarks_hint",
            "display_order",
            "is_active",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]


class MinimumManpowerEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = MinimumManpowerEntry
        fields = [
            "id",
            "org_id",
            "project_id",
            "template",
            "position_label",
            "min_experience_text",
            "required_number_text",
            "deployment",
            "actual_deployment",
            "remark",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]


class QCAssetEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = QCAssetEntry
        fields = [
            "id",
            "org_id",
            "project_id",
            "template",
            "description_label",
            "minimum_number_text",
            "actual_count",
            "remark",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]


def _validate_mmr_deployment(value):
    if value in (None, ""):
        return ""
    v = str(value).strip().upper()[:1]
    if v not in ("B", "P", "S"):
        raise serializers.ValidationError(
            "Must be B (From Beginning), P (Progressive), S (Shared Resource), or empty."
        )
    return v


def _strip_actual_deployment(value):
    if value in (None, ""):
        return ""
    return str(value).strip()[:255]


class ResourceRegisterSaveLineSerializer(serializers.Serializer):
    """Combined POST body line: MMR and QC each send only relevant fields."""

    template_id = serializers.IntegerField(required=False, allow_null=True)
    entry_id = serializers.IntegerField(required=False, allow_null=True)
    is_custom = serializers.BooleanField(required=False, default=False)
    position = serializers.CharField(required=False, allow_blank=True, max_length=500)
    min_experience_years = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    required_number = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    description = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
    minimum_number = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    deployment = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=1
    )
    actual_deployment = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=255
    )
    actual_count = serializers.IntegerField(required=False, allow_null=True)
    remark = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_deployment(self, value):
        return _validate_mmr_deployment(value)

    def validate_actual_deployment(self, value):
        return _strip_actual_deployment(value)


class ResourceRegisterSaveSerializer(serializers.Serializer):
    org_id = serializers.CharField(max_length=64)
    project_id = serializers.CharField(max_length=64)
    scope = serializers.ChoiceField(choices=ManpowerScope.choices)
    minimum_manpower = ResourceRegisterSaveLineSerializer(
        many=True, required=False, default=list
    )
    qc_assets = ResourceRegisterSaveLineSerializer(
        many=True, required=False, default=list
    )


class MinimumManpowerRegisterLineSerializer(serializers.Serializer):
    template_id = serializers.IntegerField(required=False, allow_null=True)
    entry_id = serializers.IntegerField(required=False, allow_null=True)
    is_custom = serializers.BooleanField(required=False, default=False)
    position = serializers.CharField(required=False, allow_blank=True, max_length=500)
    min_experience_years = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    required_number = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    deployment = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=1
    )
    actual_deployment = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=255
    )
    remark = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_deployment(self, value):
        return _validate_mmr_deployment(value)

    def validate_actual_deployment(self, value):
        return _strip_actual_deployment(value)

    def validate(self, attrs):
        tid = attrs.get("template_id")
        if tid is not None:
            return attrs
        if not attrs.get("is_custom"):
            raise serializers.ValidationError(
                {
                    "template_id": "Required for template rows, or set is_custom with null template_id."
                }
            )
        return attrs


class MinimumManpowerRegisterSaveSerializer(serializers.Serializer):
    org_id = serializers.CharField(max_length=64)
    project_id = serializers.CharField(max_length=64)
    scope = serializers.ChoiceField(choices=ManpowerScope.choices)
    minimum_manpower = MinimumManpowerRegisterLineSerializer(many=True)


class QCAssetsRegisterLineSerializer(serializers.Serializer):
    template_id = serializers.IntegerField(required=False, allow_null=True)
    entry_id = serializers.IntegerField(required=False, allow_null=True)
    is_custom = serializers.BooleanField(required=False, default=False)
    description = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
    minimum_number = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )
    actual_count = serializers.IntegerField(required=False, allow_null=True)
    remark = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        tid = attrs.get("template_id")
        if tid is not None:
            return attrs
        if not attrs.get("is_custom"):
            raise serializers.ValidationError(
                {
                    "template_id": "Required for template rows, or set is_custom with null template_id."
                }
            )
        return attrs


class QCAssetsRegisterSaveSerializer(serializers.Serializer):
    org_id = serializers.CharField(max_length=64)
    project_id = serializers.CharField(max_length=64)
    scope = serializers.ChoiceField(choices=ManpowerScope.choices)
    qc_assets = QCAssetsRegisterLineSerializer(many=True)


class CommunicationContactSerializer(serializers.Serializer):
    name = serializers.CharField()
    email = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    is_primary = serializers.BooleanField(default=False)


class CommunicationMatrixRowSerializer(serializers.Serializer):
    sr_no = serializers.IntegerField()
    project_activity = serializers.CharField()
    to = CommunicationContactSerializer()
    cc = CommunicationContactSerializer(many=True)


class EscalationMatrixRowSerializer(serializers.Serializer):
    """One active vendor per row; ``levels`` is always length 5 (E1–E5), null = not configured."""

    id = serializers.IntegerField()
    sr_no = serializers.IntegerField()
    department = serializers.CharField()
    levels = serializers.ListField(
        child=serializers.JSONField(allow_null=True),
        min_length=5,
        max_length=5,
    )


# =============================================================================
# Construction Programs — Minutes of Meeting
# =============================================================================


class MinutesOfMeetingAttachmentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = MinutesOfMeetingAttachment
        fields = [
            "id",
            "original_filename",
            "size",
            "content_type",
            "file_url",
            "created_at",
        ]
        read_only_fields = fields

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class MinutesOfMeetingAttachmentCreateSerializer(serializers.Serializer):
    """
    Multipart upload: form field name must be ``file``.
    Use a plain Serializer so DRF binds ``request.FILES`` reliably (any binary type: PDF, images, etc.).
    """

    file = serializers.FileField(required=True, allow_empty_file=False)

    def validate_file(self, file_obj):
        if file_obj and file_obj.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size must be <= 10MB.")
        return file_obj

    def create(self, validated_data):
        request = self.context["request"]
        mom = self.context["minutes_of_meeting"]
        f = validated_data["file"]
        name = getattr(f, "name", "") or "attachment"
        ctype = getattr(f, "content_type", None) or ""
        return MinutesOfMeetingAttachment.objects.create(
            created_by=request.user,
            minutes_of_meeting=mom,
            file=f,
            original_filename=name,
            size=getattr(f, "size", 0) or 0,
            content_type=ctype,
        )


class MinutesOfMeetingSerializer(serializers.ModelSerializer):
    attachments = MinutesOfMeetingAttachmentSerializer(many=True, read_only=True)
    meeting_type_display = serializers.CharField(
        source="get_meeting_type_display", read_only=True
    )

    class Meta:
        model = MinutesOfMeeting
        fields = [
            "id",
            "folder",
            "meeting_type",
            "meeting_type_display",
            "meeting_on",
            "basic_tag",
            "discussion_points",
            "attendees",
            "attachments",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "attachments",
            "created_at",
            "updated_at",
            "meeting_type_display",
        ]

    def validate_folder(self, folder):
        request = self.context.get("request")
        if request and folder.created_by_id != request.user.id:
            raise serializers.ValidationError("Invalid folder for this user.")
        return folder

    def validate_discussion_points(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Expected a list.")
        return value

    def validate_attendees(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Expected a list.")
        return value


# =============================================================================
# Registers & Box Files
# =============================================================================


class BoxFileRowAttachmentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = BoxFileRowAttachment
        fields = [
            "id",
            "original_filename",
            "size",
            "content_type",
            "file_url",
            "created_at",
        ]
        read_only_fields = fields

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class BoxFileRowAttachmentCreateSerializer(serializers.Serializer):
    """Multipart: field name ``file``."""

    file = serializers.FileField(required=True, allow_empty_file=False)

    def validate_file(self, file_obj):
        if file_obj and file_obj.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size must be <= 10MB.")
        return file_obj

    def create(self, validated_data):
        request = self.context["request"]
        row = self.context["row"]
        f = validated_data["file"]
        name = getattr(f, "name", "") or "attachment"
        ctype = getattr(f, "content_type", None) or ""
        return BoxFileRowAttachment.objects.create(
            created_by=request.user,
            row=row,
            file=f,
            original_filename=name[:255],
            size=getattr(f, "size", 0) or 0,
            content_type=str(ctype)[:128],
        )


class BoxFileRegisterRowWriteSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, allow_null=True)
    sort_order = serializers.IntegerField(required=False, min_value=0, default=0)
    file_name = serializers.CharField(required=False, allow_blank=True, max_length=500)
    file_no = serializers.CharField(required=False, allow_blank=True, max_length=128)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=5000)
    volumes = serializers.ListField(
        child=serializers.CharField(allow_blank=True, max_length=64),
        required=False,
        default=list,
    )


class BoxFileRegisterPutSerializer(serializers.Serializer):
    folder = serializers.UUIDField()
    project_id = serializers.CharField(max_length=64)
    quality_rows = BoxFileRegisterRowWriteSerializer(many=True)
    hse_rows = BoxFileRegisterRowWriteSerializer(many=True)

    def validate_folder(self, value):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError("Authentication required.")
        try:
            folder = Folder.objects.get(pk=value, created_by=request.user)
        except Folder.DoesNotExist:
            raise serializers.ValidationError("Invalid folder or not owned by you.")
        if not folder_accepts_box_file_register(folder):
            raise serializers.ValidationError(
                "Folder must be a Registers & box files folder (box_file_register), "
                "or a mis-tagged folder with that name."
            )
        return folder

    def validate_project_id(self, value):
        s = (value or "").strip()
        if not s:
            raise serializers.ValidationError("project_id is required.")
        return s[:64]
