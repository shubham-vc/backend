from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from checklists import permit_services
from checklists.permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFieldDefinition,
    PTWFormTemplate,
    PTWFormTemplateField,
    PTWFormTemplateFlow,
    PTWReportTemplate,
    PermitSignature,
)


def create_test_user(username="ptw_user", password="testpass123"):
    return get_user_model().objects.create_user(username=username, password=password)


def create_authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def create_ptw_configuration():
    field_specs = [
        ("applicant_name", "Applicant Name", "text", True, {"min_length": 2}),
        ("contractor_name", "Contractor Name", "text", True, {"min_length": 2}),
        ("work_location", "Work Location", "text", True, {"min_length": 3}),
        ("work_description", "Work Description", "textarea", True, {"min_length": 5}),
        ("start_datetime", "Start Date Time", "datetime", True, {}),
        ("end_datetime", "End Date Time", "datetime", True, {}),
        ("tools_required", "Tools Required", "array", False, {"min_items": 0, "max_items": 10}),
        (
            "ppe_required",
            "PPE Required",
            "multi_select",
            True,
            {"choices": ["Helmet", "Gloves", "Safety Shoes"]},
        ),
        ("emergency_contact", "Emergency Contact", "text", True, {"min_length": 8}),
        ("hazard_notes", "Hazard Notes", "textarea", False, {"max_length": 500}),
    ]

    field_defs = []
    for key, label, field_type, required_default, validation_rules in field_specs:
        field_def, _ = PTWFieldDefinition.objects.update_or_create(
            key=key,
            defaults={
                "label": label,
                "field_type": field_type,
                "required_default": required_default,
                "default_value": [] if field_type in ("array", "multi_select") else "",
                "validation_rules": validation_rules,
                "help_text": f"Help for {key}",
                "is_active": True,
            },
        )
        field_defs.append(field_def)

    checklist, _ = PTWChecklistTemplate.objects.update_or_create(
        name="PTW Main Checklist",
        defaults={
            "description": "Checklist for PTW",
            "is_active": True,
        },
    )
    q1, _ = PTWChecklistQuestion.objects.update_or_create(
        template=checklist,
        key="fire_extinguisher",
        defaults={
            "question": "Fire extinguisher available?",
            "options": [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
            "photo_required": False,
            "sort_order": 1,
            "is_active": True,
        },
    )
    q2, _ = PTWChecklistQuestion.objects.update_or_create(
        template=checklist,
        key="area_isolated",
        defaults={
            "question": "Area properly isolated?",
            "options": [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
            "photo_required": True,
            "sort_order": 2,
            "is_active": True,
        },
    )

    report_template, _ = PTWReportTemplate.objects.update_or_create(
        name="PTW Report",
        defaults={
            "description": "Sample PTW report template",
            "html_template": "<html><body>PTW</body></html>",
            "placeholder_config": {},
            "is_active": True,
        },
    )

    flow_primary, _ = PTWApprovalFlow.objects.update_or_create(
        code="ptw_flow_primary",
        defaults={
            "name": "Primary PTW Flow",
            "description": "checker -> supervisor -> checker final",
            "is_active": True,
        },
    )
    stage1, _ = PTWApprovalFlowStage.objects.update_or_create(
        flow=flow_primary,
        stage_key="checker_review_1",
        defaults={
            "stage_label": "Checker Review 1",
            "role_name": "Checker",
            "sort_order": 1,
            "requires_signature": True,
            "is_final_stage": False,
            "is_active": True,
        },
    )
    stage2, _ = PTWApprovalFlowStage.objects.update_or_create(
        flow=flow_primary,
        stage_key="supervisor_review",
        defaults={
            "stage_label": "Supervisor Review",
            "role_name": "Supervisor",
            "sort_order": 2,
            "requires_signature": False,
            "is_final_stage": False,
            "is_active": True,
        },
    )
    stage3, _ = PTWApprovalFlowStage.objects.update_or_create(
        flow=flow_primary,
        stage_key="checker_review_final",
        defaults={
            "stage_label": "Checker Final Review",
            "role_name": "Checker",
            "sort_order": 3,
            "requires_signature": True,
            "is_final_stage": True,
            "is_active": True,
        },
    )

    flow_secondary, _ = PTWApprovalFlow.objects.update_or_create(
        code="ptw_flow_secondary",
        defaults={
            "name": "Secondary PTW Flow",
            "description": "supervisor -> checker final",
            "is_active": True,
        },
    )
    PTWApprovalFlowStage.objects.update_or_create(
        flow=flow_secondary,
        stage_key="supervisor_review",
        defaults={
            "stage_label": "Supervisor Review",
            "role_name": "Supervisor",
            "sort_order": 1,
            "requires_signature": False,
            "is_final_stage": False,
            "is_active": True,
        },
    )
    PTWApprovalFlowStage.objects.update_or_create(
        flow=flow_secondary,
        stage_key="checker_review_final",
        defaults={
            "stage_label": "Checker Final Review",
            "role_name": "Checker",
            "sort_order": 2,
            "requires_signature": True,
            "is_final_stage": True,
            "is_active": True,
        },
    )

    template, _ = PTWFormTemplate.objects.update_or_create(
        code="ptw_hot_work",
        version=1,
        defaults={
            "name": "Hot Work Permit",
            "description": "Hot work template",
            "checklist_template": checklist,
            "report_template": report_template,
            "is_active": True,
        },
    )
    PTWFormTemplateFlow.objects.update_or_create(
        template=template,
        approval_flow=flow_primary,
        defaults={"is_default": True},
    )
    PTWFormTemplateFlow.objects.update_or_create(
        template=template,
        approval_flow=flow_secondary,
        defaults={"is_default": False},
    )

    for idx, field_def in enumerate(field_defs, start=1):
        PTWFormTemplateField.objects.update_or_create(
            template=template,
            field_definition=field_def,
            defaults={
                "required_override": field_def.required_default,
                "sort_order": idx,
                "visibility_rules": {},
            },
        )

    return {
        "field_defs": field_defs,
        "checklist_template": checklist,
        "checklist_questions": [q1, q2],
        "report_template": report_template,
        "template": template,
        "flow_primary": flow_primary,
        "flow_secondary": flow_secondary,
        "flow_primary_stages": [stage1, stage2, stage3],
    }


def build_valid_permit_payload(config, include_stage_assignments=True):
    q1, q2 = config["checklist_questions"]
    payload = {
        "template_id": config["template"].id,
        "selected_flow_id": config["flow_primary"].id,
        "form_data": {
            "applicant_name": "John Doe",
            "contractor_name": "ABC Contractors",
            "work_location": "Plant 1 - Boiler Area",
            "work_description": "Pipe welding near boiler manifold",
            "start_datetime": "2026-04-15T09:00:00+05:30",
            "end_datetime": "2026-04-15T17:00:00+05:30",
            "tools_required": ["Welding Machine", "Grinder"],
            "ppe_required": ["Helmet", "Gloves"],
            "emergency_contact": "+91-9000000000",
            "hazard_notes": "Potential spark and burn risk",
        },
        "checklist_response": [
            {"question_id": q1.id, "answer": "Yes"},
            {"question_id": q2.id, "answer": "Yes", "photo_url": "https://example.com/photo.jpg"},
        ],
        "project_id": 101,
        "organization_id": 55,
    }
    if include_stage_assignments:
        payload["stage_assignments"] = [
            {
                "flow_stage_id": stage.id,
                "assigned_user_id": 1000 + idx,
                "assigned_user_name": f"Approver {idx}",
                "assigned_role_name": stage.role_name,
            }
            for idx, stage in enumerate(config["flow_primary_stages"], start=1)
        ]
    return payload


def build_create_payload_dataclass(config):
    payload = build_valid_permit_payload(config)
    return permit_services.PermitCreatePayload(
        template_id=payload["template_id"],
        selected_flow_id=payload["selected_flow_id"],
        form_data=payload["form_data"],
        checklist_response=payload["checklist_response"],
        stage_assignments=payload["stage_assignments"],
        project_id=payload["project_id"],
        organization_id=payload["organization_id"],
    )


def attach_signature_for_current_stage(permit, signed_by_id=999):
    return PermitSignature.objects.create(
        permit=permit,
        flow_stage=permit.current_stage_config,
        image=SimpleUploadedFile("sign.png", b"fake-image-bytes", content_type="image/png"),
        signed_by_id=signed_by_id,
    )
