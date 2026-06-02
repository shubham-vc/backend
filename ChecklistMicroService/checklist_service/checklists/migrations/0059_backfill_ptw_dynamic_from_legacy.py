import hashlib
import json
from collections import defaultdict

from django.db import migrations, transaction


LEGACY_FIELD_SPECS = {
    "applicant": ("Applicant", "text", True),
    "contractor": ("Contractor", "text", True),
    "authority": ("Authority", "text", False),
    "location": ("Location", "text", False),
    "type_and_scope": ("Type & Scope", "textarea", False),
    "start_datetime": ("Start Datetime", "datetime", False),
    "validity_date": ("Validity Date", "date", False),
    "desired_datetime": ("Desired Datetime", "datetime", False),
    "expiry_datetime": ("Expiry Datetime", "datetime", False),
    "no_workmens": ("No. of Workmens", "number", False),
    "worker_id": ("Worker ID", "text", False),
    "activity": ("Activity", "textarea", False),
    "activity_date": ("Activity Date", "date", False),
    "activity_start_time": ("Activity Start Time", "time", False),
    "activity_end_time": ("Activity End Time", "time", False),
    "extension": ("Extension", "textarea", False),
    "remarks": ("Remarks", "textarea", False),
}

LEGACY_VISIBLE_FIELDS = {
    "blasting_work": {"applicant", "contractor", "type_and_scope", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "confined_space_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "electrical_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "excavation_work": {"applicant", "contractor", "type_and_scope", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "no_workmens", "remarks"},
    "general_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "height_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "hot_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "lifting_permit": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "remarks"},
    "night_work": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "no_workmens", "remarks"},
    "open_manhole_cutout": {"applicant", "contractor", "type_and_scope", "location", "validity_date", "start_datetime", "desired_datetime", "expiry_datetime", "activity", "activity_date", "activity_start_time", "activity_end_time", "remarks"},
}

FIELD_ORDER = list(LEGACY_FIELD_SPECS.keys())
BASE_REQUIRED = {"applicant", "contractor"}
SIGNATURE_TO_STAGE = {
    "prepared_by": "contractor_safety",
    "checked_by": "checker",
    "authorized_by": "final_authority",
}


def _value(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _extract_legacy_questions(PermitChecklistQuestion, permit):
    out = []
    qs = PermitChecklistQuestion.objects.filter(permit_id=permit.id).order_by("sort_order", "id")
    for q in qs:
        opts = list(q.options.order_by("sort_order", "id").values("value", "submission"))
        out.append(
            {
                "legacy_question_id": q.id,
                "question_key": f"legacy_q_{q.id}",
                "question": q.question or "",
                "photo_required": bool(q.photo_required),
                "options": opts,
                "sort_order": q.sort_order,
            }
        )
    return out


def _extract_question_from_response(permit):
    rows = list(permit.checklist_response or [])
    out = []
    for idx, row in enumerate(rows):
        opts = row.get("options") or []
        norm_opts = []
        for opt in opts:
            if isinstance(opt, dict):
                norm_opts.append(
                    {
                        "value": opt.get("value"),
                        "submission": opt.get("submission"),
                    }
                )
            else:
                norm_opts.append({"value": opt, "submission": None})
        legacy_qid = row.get("legacy_question_id") or row.get("question_id")
        out.append(
            {
                "legacy_question_id": legacy_qid,
                "question_key": f"legacy_q_{legacy_qid or idx}",
                "question": row.get("question") or f"Legacy question {idx + 1}",
                "photo_required": bool(row.get("photo_required", False)),
                "options": norm_opts,
                "sort_order": idx,
            }
        )
    return out


def _checklist_signature(questions):
    normalized = []
    for q in sorted(questions, key=lambda x: (x.get("sort_order", 0), x.get("question") or "")):
        normalized.append(
            {
                "question": q.get("question") or "",
                "photo_required": bool(q.get("photo_required")),
                "options": sorted(
                    [
                        {"value": o.get("value"), "submission": o.get("submission")}
                        for o in (q.get("options") or [])
                    ],
                    key=lambda x: (str(x.get("value")), str(x.get("submission"))),
                ),
            }
        )
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _map_stage(stage_by_key, permit):
    status = permit.current_status or ""
    stage = permit.current_stage or ""
    if stage in stage_by_key:
        return stage_by_key[stage]
    status_to_stage = {
        "draft": "maker",
        "submitted": "contractor_safety",
        "contractor_safety_review": "contractor_safety",
        "supervisor_review": "supervisor",
        "safety_review": "checker",
        "approved": "final_authority",
        "rejected": "maker",
        "hold": "final_authority",
        "stopped": "final_authority",
    }
    return stage_by_key.get(status_to_stage.get(status, "maker"))


def forwards(apps, schema_editor):
    PTWApprovalFlow = apps.get_model("checklists", "PTWApprovalFlow")
    PTWApprovalFlowStage = apps.get_model("checklists", "PTWApprovalFlowStage")
    PTWFieldDefinition = apps.get_model("checklists", "PTWFieldDefinition")
    PTWFormTemplate = apps.get_model("checklists", "PTWFormTemplate")
    PTWFormTemplateField = apps.get_model("checklists", "PTWFormTemplateField")
    PTWChecklistTemplate = apps.get_model("checklists", "PTWChecklistTemplate")
    PTWChecklistQuestion = apps.get_model("checklists", "PTWChecklistQuestion")
    PermitToWork = apps.get_model("checklists", "PermitToWork")
    PermitChecklistQuestion = apps.get_model("checklists", "PermitChecklistQuestion")
    PermitSignature = apps.get_model("checklists", "PermitSignature")

    with transaction.atomic():
        field_defs = {}
        for key in FIELD_ORDER:
            label, field_type, required_default = LEGACY_FIELD_SPECS[key]
            fd, _ = PTWFieldDefinition.objects.get_or_create(
                key=key,
                defaults={
                    "label": label,
                    "field_type": field_type,
                    "required_default": required_default,
                    "default_value": {},
                    "validation_rules": {},
                    "is_active": True,
                },
            )
            field_defs[key] = fd

        flow, _ = PTWApprovalFlow.objects.get_or_create(
            code="legacy_default_flow",
            defaults={
                "name": "Legacy Default Flow",
                "description": "Backfilled flow for legacy permit data",
                "is_active": True,
            },
        )
        stage_specs = [
            ("maker", "Maker", "Maker", 0, False, False),
            ("contractor_safety", "Contractor Safety", "Contractor Safety", 1, True, False),
            ("supervisor", "Supervisor", "Supervisor", 2, True, False),
            ("checker", "Checker", "Checker", 3, True, False),
            ("final_authority", "Final Authority", "Final Authority", 4, True, True),
        ]
        stage_by_key = {}
        for stage_key, stage_label, role_name, sort_order, requires_signature, is_final_stage in stage_specs:
            st, _ = PTWApprovalFlowStage.objects.get_or_create(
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
            stage_by_key[stage_key] = st

        candidate_permits = (
            PermitToWork.objects.select_related("template")
            .all()
            .order_by("id")
        )

        groups = defaultdict(list)
        permit_questions_map = {}
        for permit in candidate_permits.iterator():
            # Do not overwrite previously migrated/customized permits.
            if permit.template_id or permit.template_snapshot or permit.form_data:
                continue
            legacy_questions = _extract_legacy_questions(PermitChecklistQuestion, permit)
            if not legacy_questions:
                legacy_questions = _extract_question_from_response(permit)
            signature = _checklist_signature(legacy_questions)
            key = (permit.permit_type, signature)
            groups[key].append(permit.id)
            permit_questions_map[permit.id] = legacy_questions

        template_cache = {}
        for (permit_type, signature), permit_ids in groups.items():
            suffix = signature[:8]
            checklist_template, _ = PTWChecklistTemplate.objects.get_or_create(
                name=f"Legacy Checklist - {permit_type} - {suffix}",
                defaults={
                    "description": (
                        f"Backfilled checklist template for permit_type={permit_type}; "
                        f"signature={signature}"
                    ),
                    "is_active": True,
                },
            )
            template, _ = PTWFormTemplate.objects.get_or_create(
                code=f"legacy_{permit_type}_{suffix}",
                version=1,
                defaults={
                    "name": f"Legacy {permit_type} ({suffix})",
                    "description": (
                        f"Backfilled template for permit_type={permit_type} "
                        f"with checklist signature {signature}"
                    ),
                    "approval_flow": flow,
                    "checklist_template": checklist_template,
                    "is_active": True,
                },
            )

            visible_fields = set(LEGACY_VISIBLE_FIELDS.get(permit_type, set())) | BASE_REQUIRED
            field_sort_order = 0
            for key in FIELD_ORDER:
                if key not in visible_fields:
                    continue
                fd = field_defs[key]
                PTWFormTemplateField.objects.get_or_create(
                    template=template,
                    field_definition=fd,
                    defaults={
                        "required_override": key in visible_fields,
                        "sort_order": field_sort_order,
                        "visibility_rules": {},
                    },
                )
                field_sort_order += 1

            canonical_questions = permit_questions_map.get(permit_ids[0], [])
            question_map = {}
            for idx, q in enumerate(canonical_questions):
                ptw_q, _ = PTWChecklistQuestion.objects.get_or_create(
                    template=checklist_template,
                    sort_order=idx,
                    defaults={
                        "question_key": q.get("question_key") or f"legacy_q_{idx}",
                        "question": q.get("question") or "",
                        "options": q.get("options") or [],
                        "photo_required": bool(q.get("photo_required")),
                        "is_active": True,
                    },
                )
                question_map[str(q.get("legacy_question_id"))] = ptw_q.id
                question_map[q.get("question_key") or ""] = ptw_q.id
                question_map[(q.get("question") or "").strip()] = ptw_q.id

            template_cache[(permit_type, signature)] = {
                "template": template,
                "checklist_template": checklist_template,
                "question_map": question_map,
                "visible_fields": visible_fields,
            }

        permits_by_id = {
            p.id: p for p in PermitToWork.objects.filter(id__in=permit_questions_map.keys())
        }
        for permit_id, legacy_questions in permit_questions_map.items():
            permit = permits_by_id[permit_id]
            signature = _checklist_signature(legacy_questions)
            conf = template_cache[(permit.permit_type, signature)]
            template = conf["template"]
            question_map = conf["question_map"]
            visible_fields = conf["visible_fields"]

            form_data = {}
            field_value_map = {
                "applicant": permit.applicant,
                "contractor": permit.contractor,
                "authority": permit.authority,
                "location": permit.location,
                "type_and_scope": permit.type_and_scope,
                "start_datetime": permit.start_datetime,
                "validity_date": permit.validity_date,
                "desired_datetime": permit.desired_datetime,
                "expiry_datetime": permit.expiry_datetime,
                "no_workmens": permit.no_workmens,
                "worker_id": permit.worker_id,
                "activity": permit.activity,
                "activity_date": permit.activity_date,
                "activity_start_time": permit.activity_start_time,
                "activity_end_time": permit.activity_end_time,
                "extension": permit.extension,
                "remarks": permit.remarks,
            }
            for key in FIELD_ORDER:
                if key in visible_fields:
                    form_data[key] = _value(field_value_map.get(key))

            legacy_response = list(permit.checklist_response or [])
            legacy_response_by_qid = {}
            for row in legacy_response:
                legacy_qid = row.get("legacy_question_id") or row.get("question_id")
                if legacy_qid is not None:
                    legacy_response_by_qid[str(legacy_qid)] = row

            checklist_response = []
            for idx, q in enumerate(legacy_questions):
                old_qid = q.get("legacy_question_id")
                new_qid = (
                    question_map.get(str(old_qid))
                    or question_map.get(q.get("question_key") or "")
                    or question_map.get((q.get("question") or "").strip())
                )
                response_row = legacy_response_by_qid.get(str(old_qid), {})
                checklist_response.append(
                    {
                        "question_id": new_qid,
                        "legacy_question_id": old_qid,
                        "question": q.get("question"),
                        "photo_required": q.get("photo_required"),
                        "options": q.get("options") or [],
                        "answer": response_row.get("answer", ""),
                        "photo": response_row.get("photo"),
                        "photo_url": response_row.get("photo_url"),
                    }
                )

            template_field_defs = []
            for tf in PTWFormTemplateField.objects.filter(template=template).select_related("field_definition").order_by("sort_order", "id"):
                fd = tf.field_definition
                template_field_defs.append(
                    {
                        "key": fd.key,
                        "label": fd.label,
                        "field_type": fd.field_type,
                        "required": bool(tf.required_override),
                        "validation_rules": fd.validation_rules or {},
                        "default_value": fd.default_value or {},
                        "visibility_rules": tf.visibility_rules or {},
                        "sort_order": tf.sort_order,
                    }
                )

            permit.template = template
            permit.template_version = template.version
            permit.template_snapshot = {
                "template_id": template.id,
                "template_code": template.code,
                "template_name": template.name,
                "template_version": template.version,
                "approval_flow_id": flow.id,
                "approval_stages": [
                    {
                        "id": st.id,
                        "stage_key": st.stage_key,
                        "stage_label": st.stage_label,
                        "role_name": st.role_name,
                        "sort_order": st.sort_order,
                        "requires_signature": st.requires_signature,
                        "is_final_stage": st.is_final_stage,
                    }
                    for st in PTWApprovalFlowStage.objects.filter(flow=flow).order_by("sort_order", "id")
                ],
                "field_definitions": template_field_defs,
                "checklist_template_id": conf["checklist_template"].id,
            }
            permit.form_data = form_data
            permit.checklist_response = checklist_response
            permit.current_stage_config = _map_stage(stage_by_key, permit)
            permit.save(
                update_fields=[
                    "template",
                    "template_version",
                    "template_snapshot",
                    "form_data",
                    "checklist_response",
                    "current_stage_config",
                    "updated_at",
                ]
            )

            for sig in PermitSignature.objects.filter(permit_id=permit.id):
                if sig.flow_stage_id:
                    continue
                stage_key = SIGNATURE_TO_STAGE.get(sig.signature_type or "")
                if not stage_key:
                    continue
                stage = stage_by_key.get(stage_key)
                if stage:
                    sig.flow_stage = stage
                    sig.save(update_fields=["flow_stage", "updated_at"])


def backwards(apps, schema_editor):
    # Keep backward migration non-destructive for production data safety.
    return


class Migration(migrations.Migration):

    dependencies = [
        ("checklists", "0058_ptw_dynamic_templates"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
