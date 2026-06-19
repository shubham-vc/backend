import os
import re
import openpyxl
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
    help = "Seed idempotent PTW configuration data dynamically from Excel files."

    def safe_write(self, msg, style_func=None):
        safe_msg = msg.encode("ascii", "replace").decode("ascii")
        if style_func:
            self.stdout.write(style_func(safe_msg))
        else:
            self.stdout.write(safe_msg)

    def handle(self, *args, **options):
        counters = {"created": 0, "updated": 0}

        excel_files, permit_dir = self._get_permit_excel_files()
        if not excel_files:
            self.safe_write(f"No Excel permit templates found in {permit_dir}", self.style.ERROR)
            return

        self.safe_write(f"Found {len(excel_files)} Excel permit templates in {permit_dir}")

        templates_data = []
        for path in excel_files:
            try:
                t_data = self._parse_excel_permit(path)
                templates_data.append(t_data)
                self.safe_write(f"Parsed `{os.path.basename(path)}` -> `{t_data['code']}` with {len(t_data['questions'])} questions")
            except Exception as e:
                self.safe_write(f"Failed to parse {os.path.basename(path)}: {e}", self.style.ERROR)

        with transaction.atomic():
            field_map = self._seed_field_definitions(counters)
            checklist_map = self._seed_checklists(counters, templates_data)
            flow_map = self._seed_approval_flows(counters)
            report_map = self._seed_report_templates(counters, templates_data)
            self._seed_form_templates(
                counters=counters,
                field_map=field_map,
                checklist_map=checklist_map,
                flow_map=flow_map,
                report_map=report_map,
                templates_data=templates_data,
            )

        self.safe_write("")
        self.safe_write("PTW seed complete.", self.style.SUCCESS)
        self.safe_write(f"Created: {counters['created']}")
        self.safe_write(f"Updated: {counters['updated']}")
        self.safe_write("Command is idempotent and safe to re-run.")

    def _bump(self, counters, created):
        if created:
            counters["created"] += 1
            return "created"
        counters["updated"] += 1
        return "updated"

    def _get_permit_excel_files(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        permit_dir = os.path.abspath(os.path.join(current_dir, "..", "..", "..", "..", "..", "Work Permits"))
        
        if not os.path.exists(permit_dir):
            permit_dir = r"D:\KONSTJRUCT\BE-konstruct\Work Permits"
            
        if not os.path.exists(permit_dir):
            return [], permit_dir
            
        files = []
        for fname in os.listdir(permit_dir):
            if fname.endswith(".xlsx") and not fname.startswith("~$"):
                files.append(os.path.join(permit_dir, fname))
        # Sort alphabetically for consistency
        files.sort()
        return files, permit_dir

    def _parse_excel_permit(self, path):
        filename = os.path.basename(path)
        fname_clean = filename.replace(".xlsx", "").strip()
        fname_clean = fname_clean.replace("WOKR", "WORK")
        
        words = [w.capitalize() for w in fname_clean.split()]
        name = " ".join(words)
        if not name.endswith("Permit"):
            name = f"{name} Permit"
            
        code_base = fname_clean.lower().replace(" ", "_")
        if code_base.endswith("_permit"):
            code_base = code_base[:-7]
            
        code_map = {
            "confined_space_work": "ptw_confined_space",
            "hot_work": "ptw_hot_work",
            "blasting_work": "ptw_blasting_work",
            "electrical_work": "ptw_electrical_work",
            "excavation_work": "ptw_excavation_work",
            "general_work": "ptw_general_work",
            "height_work": "ptw_height_work",
            "lifting": "ptw_lifting",
            "night_work": "ptw_night_work",
            "open_manhole_cutout": "ptw_open_manhole_cutout",
        }
        clean_key = code_base
        if clean_key in code_map:
            code = code_map[clean_key]
        else:
            code = f"ptw_{clean_key}"
            
        checklist_name = name.replace(" Permit", " checklist")
        report_name = name.replace(" Permit", " PTW Report")
        
        questions = []
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        
        in_checklist = False
        seen_keys = set()
        
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() if c is not None else "" for c in row]
            non_empty = [c for c in cells if c]
            if not non_empty:
                continue
            
            row_str = " | ".join(non_empty)
            if any(term in row_str.lower() for term in ["check points", "check-points", "sr. no", "measure"]):
                in_checklist = True
                continue
                
            if in_checklist:
                if any(term in row_str.lower() for term in ["performance of work", "authorized applicant", "ehs measure", "work authorization", "loto / shut-down"]):
                    in_checklist = False
                    continue
                    
                first_val = cells[0]
                second_val = cells[1] if len(cells) > 1 else ""
                
                is_num = False
                q_text = ""
                
                try:
                    float(first_val)
                    is_num = True
                    q_text = second_val
                except ValueError:
                    try:
                        float(second_val)
                        is_num = True
                        q_text = cells[2] if len(cells) > 2 else ""
                    except ValueError:
                        pass
                        
                if is_num and q_text:
                    q_text = re.sub(r'\s+', ' ', q_text).strip()
                    opts = [{"value": "Yes", "submission": "P"}, {"value": "No", "submission": "F"}, {"value": "NA", "submission": "NA"}]
                    
                    # Restrict key characters to ASCII standard alphanumeric
                    slug_words = re.findall(r'[a-z0-9]+', q_text.lower())
                    key = "_".join(slug_words[:4])
                    if not key:
                        key = "question"
                    
                    orig_key = key
                    idx = 1
                    while key in seen_keys:
                        key = f"{orig_key}_{idx}"
                        idx += 1
                    seen_keys.add(key)
                    
                    photo_required = "photo" in q_text.lower() or "attach" in q_text.lower() or "oxygen" in q_text.lower() or "combustible" in q_text.lower()
                    
                    questions.append({
                        "key": key,
                        "question": q_text,
                        "options": opts,
                        "photo_required": photo_required,
                    })
                    
        return {
            "code": code,
            "name": name,
            "checklist_name": checklist_name,
            "report_name": report_name,
            "description": f"Permit template for {name.lower()}.",
            "questions": questions
        }

    def _seed_field_definitions(self, counters):
        self.safe_write("Seeding PTW field definitions...")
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
                "key": "no_of_workmen",
                "label": "Number of Workmen",
                "field_type": "number",
                "required_default": False,
                "default_value": None,
                "validation_rules": {},
                "help_text": "Number of workmen engaged in the activity.",
            },
            {
                "key": "permit_validity",
                "label": "Permit Validity",
                "field_type": "text",
                "required_default": False,
                "default_value": "1 day",
                "validation_rules": {"max_length": 64},
                "help_text": "Work permit validity description (e.g. 1 day).",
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
                "field_type": "multi_select",
                "required_default": False,
                "default_value": [],
                "validation_rules": {
                    "options": [
                        "Hand Tools",
                        "Power Tools",
                        "Ladders",
                        "Scaffolding",
                        "Gas Detector",
                        "Welding Machine",
                        "Fire Extinguisher",
                        "Lockout Tagout (LOTO) Kit",
                    ]
                },
                "help_text": "Required tools/equipment checklist.",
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
                        "Safety Goggles/Face Shield",
                        "Ear plug/Ear Muff",
                        "Dust Mask/Cansiter Mask",
                        "Shoulder Pad",
                        "Hand Gloves",
                        "High Visibilty Reflective Jack",
                        "Apron/Boiler Suit",
                        "Safety Shoes",
                        "Full Body Harness",
                        "Fall Arrestor",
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
            self.safe_write(f"  - {state}: field `{key}`")
            result[key] = obj
        return result

    def _seed_checklists(self, counters, templates_data):
        self.safe_write("Seeding PTW checklist templates and questions...")
        checklist_map = {}
        for t_data in templates_data:
            checklist_obj, created = PTWChecklistTemplate.objects.update_or_create(
                name=t_data["checklist_name"],
                defaults={"description": f"Checklist for {t_data['name'].lower()}.", "is_active": True},
            )
            state = self._bump(counters, created)
            self.safe_write(f"  - {state}: checklist template `{t_data['checklist_name']}`")
            checklist_map[t_data["checklist_name"]] = checklist_obj

            # Clear old questions to avoid unique constraints conflicts
            PTWChecklistQuestion.objects.filter(template=checklist_obj).delete()

            for idx, q in enumerate(t_data["questions"], start=1):
                question_obj, question_created = PTWChecklistQuestion.objects.update_or_create(
                    template=checklist_obj,
                    key=q["key"],
                    defaults={
                        "question": q["question"],
                        "options": q["options"],
                        "photo_required": q["photo_required"],
                        "sort_order": idx,
                        "is_active": True,
                    },
                )
                q_state = self._bump(counters, question_created)
                self.safe_write(f"    - {q_state}: question `{question_obj.key}`")

        return checklist_map

    def _seed_approval_flows(self, counters):
        self.safe_write("Seeding PTW approval flows and stages...")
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
            self.safe_write(f"  - {state}: flow `{flow['code']}`")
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
                self.safe_write(f"    - {s_state}: stage `{stage_obj.stage_key}`")

        return flow_map

    def _seed_report_templates(self, counters, templates_data):
        self.safe_write("Seeding PTW report templates...")
        report_map = {}
        for t_data in templates_data:
            obj, created = PTWReportTemplate.objects.update_or_create(
                name=t_data["report_name"],
                defaults={
                    "description": f"Default report layout for {t_data['name'].lower()}.",
                    "html_template": "",
                    "placeholder_config": {},
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.safe_write(f"  - {state}: report template `{t_data['report_name']}`")
            report_map[t_data["report_name"]] = obj
        return report_map

    def _seed_form_templates(self, *, counters, field_map, checklist_map, flow_map, report_map, templates_data):
        self.safe_write("Seeding PTW form templates, flow links, and field mappings...")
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

        field_order = [
            "work_permit_number",
            "applicant_name",
            "contractor_name",
            "no_of_workmen",
            "permit_validity",
            "work_location",
            "work_description",
            "start_datetime",
            "end_datetime",
            "tools_required",
            "ppe_required",
            "emergency_contact",
            "hazard_notes",
        ]

        for t_data in templates_data:
            checklist_obj = checklist_map[t_data["checklist_name"]]
            report_obj = report_map[t_data["report_name"]]
            form_obj, created = PTWFormTemplate.objects.update_or_create(
                code=t_data["code"],
                version=1,
                defaults={
                    "name": t_data["name"],
                    "description": t_data["description"],
                    "checklist_template": checklist_obj,
                    "report_template": report_obj,
                    "is_active": True,
                },
            )
            state = self._bump(counters, created)
            self.safe_write(f"  - {state}: form template `{t_data['code']}` v1")

            is_confined = t_data["code"] == "ptw_confined_space"
            flow_links = [
                ("ptw_flow_checker_supervisor_checker", not is_confined),
                ("ptw_flow_supervisor_checker", is_confined),
            ]

            for flow_code, is_default in flow_links:
                flow_obj = flow_map[flow_code]
                link_obj, link_created = PTWFormTemplateFlow.objects.update_or_create(
                    template=form_obj,
                    approval_flow=flow_obj,
                    defaults={"is_default": is_default},
                )
                self._bump(counters, link_created)
                if is_default:
                    PTWFormTemplateFlow.objects.filter(template=form_obj).exclude(pk=link_obj.pk).update(is_default=False)
                self.safe_write(
                    f"    - {'created' if link_created else 'updated'}: flow link `{flow_code}` (default={is_default})"
                )

            # Clear old field mappings to avoid unique constraint violations on sort_order
            PTWFormTemplateField.objects.filter(template=form_obj).delete()

            for order, key in enumerate(field_order, start=1):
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
                self.safe_write(
                    f"    - {'created' if map_created else 'updated'}: field mapping `{key}` order={order}"
                )
