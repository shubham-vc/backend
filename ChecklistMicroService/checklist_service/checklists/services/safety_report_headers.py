from collections import defaultdict
from copy import deepcopy
from datetime import datetime

import requests
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError
from datetime import date, datetime

from ..models import (
    Checklist,
    SafetyChecklistTemplate,
    SafetyReportNumberSequence,
)


class SafetyReportHeaderService:
    """
    Single source of truth for:
    - template header schema
    - checklist snapshot schema
    - maker editable values
    - generated/context values
    - PDF/readonly output rows
    - report number generation
    """

    LEGACY_SCHEMA = [
        {
            "key": "format_no",
            "label": "Format No.",
            "source": "TEMPLATE_FIXED",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": False,
            "row_index": 1,
            "column_index": 1,
            "order_index": 1,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "revision_no",
            "label": "Revision No.",
            "source": "TEMPLATE_FIXED",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": False,
            "row_index": 1,
            "column_index": 2,
            "order_index": 2,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "issued_date",
            "label": "Issued Date",
            "source": "TEMPLATE_FIXED",
            "input_type": "date",
            "system_key": "",
            "required": False,
            "editable_by_maker": False,
            "row_index": 2,
            "column_index": 1,
            "order_index": 3,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "revision_date",
            "label": "Revision Date",
            "source": "TEMPLATE_FIXED",
            "input_type": "date",
            "system_key": "",
            "required": False,
            "editable_by_maker": False,
            "row_index": 2,
            "column_index": 2,
            "order_index": 4,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "project",
            "label": "Project",
            "source": "PROJECT_CONTEXT",
            "input_type": "text",
            "system_key": "project_name",
            "required": False,
            "editable_by_maker": False,
            "row_index": 3,
            "column_index": 1,
            "order_index": 5,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "inspection_report_no",
            "label": "Inspection Report No.",
            "source": "SYSTEM_GENERATED",
            "input_type": "text",
            "system_key": "report_no",
            "required": False,
            "editable_by_maker": False,
            "row_index": 3,
            "column_index": 2,
            "order_index": 6,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "name_of_contractor",
            "label": "Name of Contractor",
            "source": "MAKER_INPUT",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": True,
            "row_index": 4,
            "column_index": 1,
            "order_index": 7,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "date_of_inspection",
            "label": "Date of Inspection",
            "source": "SYSTEM_GENERATED",
            "input_type": "date",
            "system_key": "inspection_date",
            "required": False,
            "editable_by_maker": False,
            "row_index": 4,
            "column_index": 2,
            "order_index": 8,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "make_model",
            "label": "Make/Model",
            "source": "MAKER_INPUT",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": True,
            "row_index": 5,
            "column_index": 1,
            "order_index": 9,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "identification_no",
            "label": "Identification No.",
            "source": "MAKER_INPUT",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": True,
            "row_index": 5,
            "column_index": 2,
            "order_index": 10,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "location",
            "label": "Location",
            "source": "MAKER_INPUT",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": True,
            "row_index": 6,
            "column_index": 1,
            "order_index": 11,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
        {
            "key": "name_of_operator",
            "label": "Name of Operator",
            "source": "MAKER_INPUT",
            "input_type": "text",
            "system_key": "",
            "required": False,
            "editable_by_maker": True,
            "row_index": 6,
            "column_index": 2,
            "order_index": 12,
            "visible_in_report": True,
            "visible_in_preview": True,
            "validation_config": {},
        },
    ]

    @classmethod
    def _serialize_header_field(cls, field):
        return {
            "key": field.key,
            "label": field.label,
            "order_index": field.order_index,
            "row_index": field.row_index,
            "column_index": field.column_index,
            "source": field.source,
            "input_type": field.input_type,
            "default_value": field.default_value,
            "system_key": field.system_key,
            "required": field.required,
            "editable_by_maker": field.editable_by_maker,
            "visible_in_report": field.visible_in_report,
            "visible_in_preview": field.visible_in_preview,
            "validation_config": field.validation_config or {},
        }

    @classmethod
    def _legacy_schema_from_meta(cls, meta):
        schema = deepcopy(cls.LEGACY_SCHEMA)
        meta = meta if isinstance(meta, dict) else {}

        for field in schema:
            field["default_value"] = str(meta.get(field["key"]) or "").strip()

        return schema

    @classmethod
    def get_template_schema(cls, template):
        header_fields = list(
            template.header_fields.all().order_by(
                "row_index",
                "column_index",
                "order_index",
                "id",
            )
        )

        if header_fields:
            return [cls._serialize_header_field(field) for field in header_fields]

        return cls._legacy_schema_from_meta(template.report_header_meta or {})

    @classmethod
    def snapshot_template_schema(cls, template):
        return deepcopy(cls.get_template_schema(template))

    @classmethod
    def get_checklist_schema(cls, checklist):
        snapshot = checklist.safety_report_schema_snapshot or []

        if isinstance(snapshot, list) and snapshot:
            return deepcopy(snapshot)

        if checklist.safety_template_id:
            template = SafetyChecklistTemplate.objects.filter(
                id=checklist.safety_template_id
            ).first()

            if template:
                return cls.snapshot_template_schema(template)

        return []

    @classmethod
    def maker_editable_keys(cls, checklist):
        schema = cls.get_checklist_schema(checklist)

        return {
            field["key"]
            for field in schema
            if field.get("source") == "MAKER_INPUT"
            and field.get("editable_by_maker") is True
        }

    @classmethod
    def _normalise_value(cls, field, value):
        if value is None:
            return ""

        clean_value = str(value).strip()

        if not clean_value:
            return ""

        if field.get("input_type") == "date":
            for date_format in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    parsed = datetime.strptime(clean_value, date_format)
                    return parsed.strftime("%d-%m-%Y")
                except ValueError:
                    continue

            raise ValidationError(
                {
                    field["key"]: (
                        f'{field["label"]} must be a valid date '
                        "in YYYY-MM-DD or DD-MM-YYYY format."
                    )
                }
            )

        return clean_value
    
    

    @classmethod
    def clean_maker_values(cls, checklist, incoming, require_all=False):
        """
        Accept only MAKER_INPUT + editable_by_maker fields from this checklist snapshot.
        """

        incoming = incoming if isinstance(incoming, dict) else {}
        existing = dict(checklist.safety_report_meta or {})
        schema = cls.get_checklist_schema(checklist)

        cleaned = {}
        errors = {}

        for field in schema:
            if not (
                field.get("source") == "MAKER_INPUT"
                and field.get("editable_by_maker") is True
            ):
                continue

            key = field["key"]

            if key in incoming:
                try:
                    cleaned[key] = cls._normalise_value(field, incoming.get(key))
                except ValidationError as exc:
                    errors.update(exc.detail)

            effective_value = (
                cleaned.get(key)
                if key in cleaned
                else str(existing.get(key) or field.get("default_value") or "").strip()
            )

            if require_all and field.get("required") and not effective_value:
                errors[key] = f'{field["label"]} is required.'

        if errors:
            raise ValidationError({"report_meta": errors})

        return cleaned

    @classmethod
    def _resolve_project_name(cls, checklist, request=None):
        if not checklist.project_id:
            return ""

        if request:
            try:
                api_base = getattr(
                    settings,
                    "PROJECT_SERVICE_API_BASE",
                    "http://127.0.0.1:8002/api",
                ).rstrip("/")

                headers = {}
                if getattr(request, "auth", None):
                    headers["Authorization"] = f"Bearer {request.auth}"

                response = requests.get(
                    f"{api_base}/projects/{checklist.project_id}/",
                    headers=headers,
                    timeout=5,
                )

                if response.status_code == 200:
                    data = response.json() or {}
                    project_name = data.get("name") or data.get("project_name") or ""
                    if project_name:
                        return str(project_name).strip()

            except Exception:
                pass

        return f"Project {checklist.project_id}"


    @classmethod
    def _format_date_dd_mm_yyyy(cls, value):
        """
        Converts date-like values to DD-MM-YYYY.
        Keeps empty values empty.
        """
        if not value:
            return ""

        if isinstance(value, datetime):
            return value.strftime("%d-%m-%Y")

        if isinstance(value, date):
            return value.strftime("%d-%m-%Y")

        text = str(value).strip()

        if not text:
            return ""

        # Already DD-MM-YYYY
        try:
            datetime.strptime(text, "%d-%m-%Y")
            return text
        except ValueError:
            pass

        # HTML date input / DB date string: YYYY-MM-DD
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d-%m-%Y")
        except ValueError:
            return text


    @classmethod
    def _format_header_value(cls, field, value):
        """
        Formats resolved report header values for display/API/PDF.
        Storage/default_value can remain YYYY-MM-DD.
        """
        if not value:
            return ""

        input_type = str(field.get("input_type") or "").lower()
        key = str(field.get("key") or "").lower()
        system_key = str(field.get("system_key") or "").lower()

        is_date_field = (
            input_type == "date"
            or key.endswith("_date")
            or system_key.endswith("_date")
            or system_key in {"inspection_date", "created_date"}
        )

        if is_date_field:
            return cls._format_date_dd_mm_yyyy(value)

        return str(value).strip()

    @classmethod
    def resolve_values(cls, checklist, request=None):
        schema = cls.get_checklist_schema(checklist)
        saved_meta = dict(checklist.safety_report_meta or {})

        created_date = (
            checklist.created_at.strftime("%d-%m-%Y") if checklist.created_at else ""
        )

        resolved_fields = []

        for field in schema:
            key = field.get("key")
            source = field.get("source")
            system_key = field.get("system_key")
            default_value = str(field.get("default_value") or "").strip()

            value = ""

            if source == "TEMPLATE_FIXED":
                value = default_value

            elif source == "MAKER_INPUT":
                value = str(saved_meta.get(key) or default_value or "").strip()

            elif source == "SYSTEM_GENERATED":
                if system_key == "report_no" or key == "inspection_report_no":
                    value = checklist.safety_report_no or ""

                elif system_key == "inspection_date" or key == "date_of_inspection":
                    value = str(
                        saved_meta.get(key) or default_value or created_date
                    ).strip()

                elif system_key == "created_date":
                    value = created_date

                else:
                    value = str(saved_meta.get(key) or default_value or "").strip()

            elif source == "PROJECT_CONTEXT":
                if system_key == "project_name" or key == "project":
                    value = default_value or cls._resolve_project_name(
                        checklist, request
                    )
                else:
                    value = str(saved_meta.get(key) or default_value or "").strip()

            else:
                value = str(saved_meta.get(key) or default_value or "").strip()

            display_value = cls._format_header_value(field, value)

            resolved_fields.append(
                {
                    **field,
                    "value": display_value,
                }
            )


        visible_fields = [
            field for field in resolved_fields if field.get("visible_in_report", True)
        ]

        grouped_rows = defaultdict(list)

        for field in visible_fields:
            grouped_rows[int(field.get("row_index") or 1)].append(field)

        rows = []

        for row_index in sorted(grouped_rows.keys()):
            row = sorted(
                grouped_rows[row_index],
                key=lambda field: (
                    int(field.get("column_index") or 1),
                    int(field.get("order_index") or 0),
                ),
            )
            rows.append(row)

        meta = {field["key"]: field.get("value", "") for field in resolved_fields}

        return {
            "meta": meta,
            "fields": resolved_fields,
            "rows": rows,
        }

    @classmethod
    def _get_report_prefix_and_padding(cls, checklist):
        default_prefix = "SAFETY-TEMPLATE"
        default_padding = 2

        template = SafetyChecklistTemplate.objects.filter(
            id=checklist.safety_template_id
        ).first()

        if not template:
            return default_prefix, default_padding

        config = template.report_number_config or {}
        legacy_meta = template.report_header_meta or {}

        prefix = (
            config.get("prefix")
            or legacy_meta.get("inspection_report_prefix")
            or legacy_meta.get("inspection_report_no")
            or default_prefix
        )

        prefix = str(prefix or "").strip().rstrip("-").strip()

        try:
            padding = int(config.get("padding") or default_padding)
        except (TypeError, ValueError):
            padding = default_padding

        if padding < 1:
            padding = default_padding

        return prefix or default_prefix, padding


    @classmethod
    def uses_auto_report_number(cls, checklist):
        schema = cls.get_checklist_schema(checklist)

        return any(
            field.get("source") == "SYSTEM_GENERATED"
            and field.get("system_key") == "report_no"
            for field in schema
        )


    @classmethod
    def assign_report_number(cls, checklist):
        """
        Assign once only. Safe for concurrent requests.
        Call this when checklist instance is created, not while downloading PDF.
        """

        if not cls.uses_auto_report_number(checklist):
            return ""

        with transaction.atomic():
            locked_checklist = Checklist.objects.select_for_update().get(
                id=checklist.id
            )

            if locked_checklist.safety_report_no:
                checklist.safety_report_no = locked_checklist.safety_report_no
                return locked_checklist.safety_report_no

            prefix, padding = cls._get_report_prefix_and_padding(locked_checklist)

            (
                sequence,
                _,
            ) = SafetyReportNumberSequence.objects.select_for_update().get_or_create(
                template_id=locked_checklist.safety_template_id or 0,
                prefix=prefix,
                defaults={"last_number": 0},
            )

            sequence.last_number += 1
            sequence.save(update_fields=["last_number", "updated_at"])

            report_no = f"{prefix}-{sequence.last_number:0{padding}d}"

            locked_checklist.safety_report_no = report_no
            locked_checklist.save(update_fields=["safety_report_no"])

            checklist.safety_report_no = report_no

            return report_no
