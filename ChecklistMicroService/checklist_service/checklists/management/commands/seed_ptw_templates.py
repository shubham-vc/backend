from django.core.management.base import BaseCommand

from checklists.permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFieldDefinition,
    PTWFormTemplate,
    PTWFormTemplateField,
)


class Command(BaseCommand):
    help = "Seed PTW approval flows, templates, field definitions, and checklist template."

    def handle(self, *args, **options):
        field_specs = [
            ("applicant", "Applicant", "text", True, {"min_length": 2, "max_length": 120}),
            ("contractor", "Contractor", "text", True, {"min_length": 2, "max_length": 120}),
            ("location", "Location", "text", True, {"min_length": 2, "max_length": 255}),
            ("date", "Date", "date", True, {}),
            ("workers", "Workers", "array", True, {"min": 1, "max": 200}),
        ]
        field_defs = {}
        for idx, (key, label, field_type, required_default, validation_rules) in enumerate(field_specs):
            obj, _ = PTWFieldDefinition.objects.update_or_create(
                key=key,
                defaults={
                    "label": label,
                    "field_type": field_type,
                    "required_default": required_default,
                    "default_value": {} if field_type != "array" else [],
                    "validation_rules": validation_rules,
                    "is_active": True,
                },
            )
            field_defs[key] = (obj, idx)

        checklist_template, _ = PTWChecklistTemplate.objects.update_or_create(
            name="PTW Standard Checklist",
            defaults={
                "description": "Common checklist for PTW templates",
                "is_active": True,
            },
        )
        checklist_questions = [
            ("site_clean", "Is work area cleaned and isolated?", False, [{"value": "Yes"}, {"value": "No"}, {"value": "NA"}]),
            ("ppe_ready", "Are all required PPE items available?", True, [{"value": "Yes"}, {"value": "No"}, {"value": "NA"}]),
            ("briefing_done", "Has toolbox talk been completed?", False, [{"value": "Yes"}, {"value": "No"}]),
        ]
        for sort_order, (qkey, question, photo_required, options) in enumerate(checklist_questions, start=1):
            PTWChecklistQuestion.objects.update_or_create(
                template=checklist_template,
                question_key=qkey,
                defaults={
                    "question": question,
                    "options": options,
                    "photo_required": photo_required,
                    "sort_order": sort_order,
                    "is_active": True,
                },
            )

        flow_3 = self._upsert_flow(
            code="ptw_flow_3sig",
            name="PTW Flow 3 Signature",
            stage_specs=[
                ("maker_review", "Maker Review", "Maker", 1, True, False),
                ("checker_review", "Checker Review", "Checker", 2, True, False),
                ("final_authority", "Final Authority", "Final Authority", 3, True, True),
            ],
        )
        flow_4 = self._upsert_flow(
            code="ptw_flow_4sig",
            name="PTW Flow 4 Signature",
            stage_specs=[
                ("maker_review", "Maker Review", "Maker", 1, True, False),
                ("contractor_safety", "Contractor Safety", "Contractor Safety", 2, True, False),
                ("checker_review", "Checker Review", "Checker", 3, True, False),
                ("final_authority", "Final Authority", "Final Authority", 4, True, True),
            ],
        )

        template_3, _ = PTWFormTemplate.objects.update_or_create(
            code="ptw_template_3sig",
            version=1,
            defaults={
                "name": "PTW Template - 3 Signature Flow",
                "description": "Example PTW template linked with 3-signature flow",
                "is_active": True,
                "approval_flow": flow_3,
                "checklist_template": checklist_template,
            },
        )
        template_4, _ = PTWFormTemplate.objects.update_or_create(
            code="ptw_template_4sig",
            version=1,
            defaults={
                "name": "PTW Template - 4 Signature Flow",
                "description": "Example PTW template linked with 4-signature flow",
                "is_active": True,
                "approval_flow": flow_4,
                "checklist_template": checklist_template,
            },
        )

        self._upsert_template_fields(template_3, field_defs)
        self._upsert_template_fields(template_4, field_defs)

        self.stdout.write(self.style.SUCCESS("PTW seed data created/updated successfully."))

    def _upsert_flow(self, *, code, name, stage_specs):
        flow, _ = PTWApprovalFlow.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "description": f"Seeded flow: {name}",
                "is_active": True,
            },
        )
        for stage_key, stage_label, role_name, sort_order, requires_signature, is_final_stage in stage_specs:
            PTWApprovalFlowStage.objects.update_or_create(
                flow=flow,
                stage_key=stage_key,
                defaults={
                    "stage_label": stage_label,
                    "role_name": role_name,
                    "sort_order": sort_order,
                    "requires_signature": requires_signature,
                    "is_final_stage": is_final_stage,
                    "is_active": True,
                },
            )
        return flow

    def _upsert_template_fields(self, template, field_defs):
        for key, (field_definition, sort_order) in field_defs.items():
            PTWFormTemplateField.objects.update_or_create(
                template=template,
                field_definition=field_definition,
                defaults={
                    "required_override": key in {"applicant", "contractor", "location", "date", "workers"},
                    "sort_order": sort_order + 1,
                    "visibility_rules": {},
                },
            )
