from django.core.management.base import BaseCommand
from django.db import transaction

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
)


class Command(BaseCommand):
    help = "Seed idempotent PTW configuration data (fields, checklists, flows, templates)."

    def handle(self, *args, **options):
        counters = {"created": 0, "updated": 0}

        with transaction.atomic():
            field_map = self._seed_field_definitions(counters)
            checklist_map = self._seed_checklists(counters)
            flow_map = self._seed_approval_flows(counters)
            report_map = self._seed_report_templates(counters)
            self._seed_form_templates(
                counters=counters,
                field_map=field_map,
                checklist_map=checklist_map,
                flow_map=flow_map,
                report_map=report_map,
            )

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("PTW seed complete."))
        self.stdout.write(f"Created: {counters['created']}")
        self.stdout.write(f"Updated: {counters['updated']}")
        self.stdout.write("Command is idempotent and safe to re-run.")

    def _bump(self, counters, created):
        if created:
            counters["created"] += 1
            return "created"
        counters["updated"] += 1
        return "updated"

    def _seed_field_definitions(self, counters):
        self.stdout.write("Seeding PTW field definitions...")
        specs = [
            {
                "key": "applicant_name",
                "label": "Applicant Name",
                "field_type": "text",
                "required_default": True,
                "default_value": "",
                "validation_rules": {"min_length": 2, "max_length": 120},
                "help_text": "Person requesting permit.",
            },
            {
                "key": "contractor_name",
                "label": "Contractor Name",
                "field_type": "text",
                "required_default": True,
                "default_value": "",
                "validation_rules": {"min_length": 2, "max_length": 120},
                "help_text": "Agency or contractor company name.",
            },
            {
                "key": "work_location",
                "label": "Work Location",
                "field_type": "text",
                "required_default": True,
                "default_value": "",
                "validation_rules": {"min_length": 3, "max_length": 255},
                "help_text": "Building, floor, area, or asset location.",
            },
            {
                "key": "work_description",
                "label": "Work Description",
                "field_type": "textarea",
                "required_default": True,
                "default_value": "",
                "validation_rules": {"min_length": 10, "max_length": 2000},
                "help_text": "Brief but clear scope of work.",
            },
            {
                "key": "start_datetime",
                "label": "Planned Start",
                "field_type": "datetime",
                "required_default": True,
                "default_value": None,
                "validation_rules": {},
                "help_text": "Expected work start timestamp.",
            },
            {
                "key": "end_datetime",
                "label": "Planned End",
                "field_type": "datetime",
                "required_default": True,
                "default_value": None,
                "validation_rules": {},
                "help_text": "Expected work end timestamp.",
            },
            {
                "key": "work_permit_number",
                "label": "Permit Number",
                "field_type": "text",
                "required_default": False,
                "default_value": "",
                "validation_rules": {"max_length": 64},
                "help_text": "Optional external/internal permit reference number.",
            },
            {
                "key": "tools_required",
                "label": "Tools Required",
                "field_type": "array",
                "required_default": False,
                "default_value": [],
                "validation_rules": {"min_items": 0, "max_items": 50},
                "help_text": "List of tools/equipment to be used.",
            },
            {
                "key": "ppe_required",
                "label": "PPE Required",
                "field_type": "multi_select",
                "required_default": True,
                "default_value": [],
                "validation_rules": {
                    "options": [
                        "Safety Helmet",
                        "Safety Shoes",
                        "Face Shield",
                        "Hand Gloves",
                        "Harness",
                        "Respirator",
                    ]
                },
                "help_text": "Required PPE checklist.",
            },
            {
                "key": "emergency_contact",
                "label": "Emergency Contact",
                "field_type": "text",
                "required_default": True,
                "default_value": "",
                "validation_rules": {"min_length": 8, "max_length": 64},
                "help_text": "Emergency point-of-contact with phone number.",
            },
            {
                "key": "hazard_notes",
                "label": "Hazard Notes",
                "field_type": "textarea",
                "required_default": False,
                "default_value": "",
                "validation_rules": {"max_length": 4000},
                "help_text": "Known hazards and mitigation notes.",
            },
        ]

        result = {}
        for spec in specs:
            key = spec["key"]
            obj, created = PTWFieldDefinition.objects.update_or_create(
                key=key,
                defaults={
                    "label": spec["label"],
                    "field_type": spec["field_type"],
                    "required_default": spec["required_default"],
                    "default_value": spec["default_value"],
                    "validation_rules": spec["validation_rules"],
                    "help_text": spec["help_text"],
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.stdout.write(f"  - {state}: field `{key}`")
            result[key] = obj
        return result

    def _seed_checklists(self, counters):
        self.stdout.write("Seeding PTW checklist templates and questions...")
        templates = [
            {
                "name": "Hot Work checklist",
                "description": "Checklist for welding, cutting, grinding, and spark-producing activities.",
                "questions": [
                    (
                        "fire_extinguisher_ready",
                        "Fire extinguisher available, charged, and near worksite?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        False,
                        1,
                    ),
                    (
                        "combustible_removed",
                        "Combustible materials removed or protected from sparks?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        True,
                        2,
                    ),
                    (
                        "gas_test_done",
                        "Gas test completed before starting hot work?",
                        [
                            {"value": "Yes", "submission": "P"},
                            {"value": "No", "submission": "F"},
                            {"value": "NA", "submission": "NA"},
                        ],
                        False,
                        3,
                    ),
                    (
                        "fire_watch_assigned",
                        "Dedicated fire watch assigned during and after activity?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        False,
                        4,
                    ),
                ],
            },
            {
                "name": "Confined Space checklist",
                "description": "Checklist for confined area entry, monitoring, and rescue readiness.",
                "questions": [
                    (
                        "entry_permit_displayed",
                        "Confined space entry permit displayed at entry point?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        False,
                        1,
                    ),
                    (
                        "oxygen_level_checked",
                        "Oxygen level tested and within acceptable limits?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        True,
                        2,
                    ),
                    (
                        "continuous_monitoring",
                        "Continuous atmospheric monitoring available during work?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        False,
                        3,
                    ),
                    (
                        "rescue_plan_ready",
                        "Rescue and retrieval plan briefed and equipment available?",
                        [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}],
                        False,
                        4,
                    ),
                ],
            },
        ]

        checklist_map = {}
        for template in templates:
            checklist_obj, created = PTWChecklistTemplate.objects.update_or_create(
                name=template["name"],
                defaults={"description": template["description"], "is_active": True},
            )
            state = self._bump(counters, created)
            self.stdout.write(f"  - {state}: checklist template `{template['name']}`")
            checklist_map[template["name"]] = checklist_obj

            for key, question, options, photo_required, sort_order in template["questions"]:
                question_obj, question_created = PTWChecklistQuestion.objects.update_or_create(
                    template=checklist_obj,
                    key=key,
                    defaults={
                        "question": question,
                        "options": options,
                        "photo_required": photo_required,
                        "sort_order": sort_order,
                        "is_active": True,
                    },
                )
                q_state = self._bump(counters, question_created)
                self.stdout.write(f"    - {q_state}: question `{question_obj.key}`")

        return checklist_map

    def _seed_approval_flows(self, counters):
        self.stdout.write("Seeding PTW approval flows and stages...")
        flows = [
            {
                "code": "ptw_flow_checker_supervisor_checker",
                "name": "Checker -> Supervisor -> Checker Final",
                "description": "Standard 3-stage review for higher-risk permits.",
                "stages": [
                    ("checker_review_1", "Checker Review 1", "Checker", 1, True, False),
                    ("supervisor_review", "Supervisor Review", "Supervisor", 2, True, False),
                    ("checker_review_final", "Checker Final Review", "Checker", 3, True, True),
                ],
            },
            {
                "code": "ptw_flow_supervisor_checker",
                "name": "Supervisor -> Checker Final",
                "description": "Lean 2-stage review for controlled permit categories.",
                "stages": [
                    ("supervisor_review", "Supervisor Review", "Supervisor", 1, True, False),
                    ("checker_review_final", "Checker Final Review", "Checker", 2, True, True),
                ],
            },
        ]

        flow_map = {}
        for flow in flows:
            flow_obj, created = PTWApprovalFlow.objects.update_or_create(
                code=flow["code"],
                defaults={
                    "name": flow["name"],
                    "description": flow["description"],
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.stdout.write(f"  - {state}: flow `{flow['code']}`")
            flow_map[flow["code"]] = flow_obj

            for stage_key, stage_label, role_name, sort_order, requires_signature, is_final_stage in flow["stages"]:
                stage_obj, stage_created = PTWApprovalFlowStage.objects.update_or_create(
                    flow=flow_obj,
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
                s_state = self._bump(counters, stage_created)
                self.stdout.write(f"    - {s_state}: stage `{stage_obj.stage_key}`")

        return flow_map

    def _seed_report_templates(self, counters):
        self.stdout.write("Seeding PTW report templates...")
        templates = [
            {
                "name": "Hot Work PTW Report",
                "description": "Default report layout for hot work permits.",
            },
            {
                "name": "Confined Space PTW Report",
                "description": "Default report layout for confined space permits.",
            },
        ]

        report_map = {}
        for item in templates:
            obj, created = PTWReportTemplate.objects.update_or_create(
                name=item["name"],
                defaults={
                    "description": item["description"],
                    "html_template": "",
                    "placeholder_config": {},
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.stdout.write(f"  - {state}: report template `{item['name']}`")
            report_map[item["name"]] = obj
        return report_map

    def _seed_form_templates(self, *, counters, field_map, checklist_map, flow_map, report_map):
        self.stdout.write("Seeding PTW form templates, flow links, and field mappings...")
        forms = [
            {
                "code": "ptw_hot_work",
                "version": 1,
                "name": "Hot Work Permit",
                "description": "Permit template for welding, cutting, and grinding operations.",
                "checklist_name": "Hot Work checklist",
                "report_name": "Hot Work PTW Report",
                "flow_links": [
                    ("ptw_flow_checker_supervisor_checker", True),
                    ("ptw_flow_supervisor_checker", False),
                ],
                "field_order": [
                    "work_permit_number",
                    "applicant_name",
                    "contractor_name",
                    "work_location",
                    "work_description",
                    "start_datetime",
                    "end_datetime",
                    "tools_required",
                    "ppe_required",
                    "emergency_contact",
                    "hazard_notes",
                ],
            },
            {
                "code": "ptw_confined_space",
                "version": 1,
                "name": "Confined Space Permit",
                "description": "Permit template for confined space entry and related controls.",
                "checklist_name": "Confined Space checklist",
                "report_name": "Confined Space PTW Report",
                "flow_links": [
                    ("ptw_flow_supervisor_checker", True),
                    ("ptw_flow_checker_supervisor_checker", False),
                ],
                "field_order": [
                    "work_permit_number",
                    "applicant_name",
                    "contractor_name",
                    "work_location",
                    "work_description",
                    "start_datetime",
                    "end_datetime",
                    "ppe_required",
                    "emergency_contact",
                    "hazard_notes",
                    "tools_required",
                ],
            },
        ]

        required_keys = {
            "applicant_name",
            "contractor_name",
            "work_location",
            "work_description",
            "start_datetime",
            "end_datetime",
            "ppe_required",
            "emergency_contact",
        }

        for item in forms:
            checklist_obj = checklist_map[item["checklist_name"]]
            report_obj = report_map[item["report_name"]]
            form_obj, created = PTWFormTemplate.objects.update_or_create(
                code=item["code"],
                version=item["version"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "checklist_template": checklist_obj,
                    "report_template": report_obj,
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.stdout.write(f"  - {state}: form template `{item['code']}` v{item['version']}")

            for flow_code, is_default in item["flow_links"]:
                flow_obj = flow_map[flow_code]
                link_obj, link_created = PTWFormTemplateFlow.objects.update_or_create(
                    template=form_obj,
                    approval_flow=flow_obj,
                    defaults={"is_default": is_default},
                )
                self._bump(counters, link_created)
                if is_default:
                    PTWFormTemplateFlow.objects.filter(template=form_obj).exclude(pk=link_obj.pk).update(is_default=False)
                self.stdout.write(
                    f"    - {'created' if link_created else 'updated'}: flow link `{flow_code}` (default={is_default})"
                )

            for order, key in enumerate(item["field_order"], start=1):
                field_def = field_map[key]
                _, map_created = PTWFormTemplateField.objects.update_or_create(
                    template=form_obj,
                    field_definition=field_def,
                    defaults={
                        "required_override": key in required_keys,
                        "sort_order": order,
                        "visibility_rules": {},
                    },
                )
                self._bump(counters, map_created)
                self.stdout.write(
                    f"    - {'created' if map_created else 'updated'}: field mapping `{key}` order={order}"
                )
