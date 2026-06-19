"""Dynamic PTW service layer."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWFormTemplate,
    PTWFormTemplateFlow,
    PermitStageAssignment,
    PermitSignature,
    PermitStatus,
    PermitToWork,
    PermitWorkflowAction,
    PermitWorkflowLog,
)


@dataclass
class PermitCreatePayload:
    template_id: int
    selected_flow_id: int
    form_data: Dict[str, Any]
    checklist_response: List[Dict[str, Any]]
    stage_assignments: List[Dict[str, Any]]
    project_id: Optional[int] = None
    organization_id: Optional[int] = None


@dataclass
class PermitDraftUpdatePayload:
    template_id: Optional[int] = None
    selected_flow_id: Optional[int] = None
    form_data: Optional[Dict[str, Any]] = None
    checklist_response: Optional[List[Dict[str, Any]]] = None
    stage_assignments: Optional[List[Dict[str, Any]]] = None
    project_id: Optional[int] = None
    organization_id: Optional[int] = None


def _get_template(template_id: int) -> PTWFormTemplate:
    try:
        return PTWFormTemplate.objects.get(id=template_id, is_active=True)
    except PTWFormTemplate.DoesNotExist as exc:
        raise ValidationError(
            {"template_id": "Template not found or inactive."}
        ) from exc


def _get_flow(flow_id: int) -> PTWApprovalFlow:
    try:
        return PTWApprovalFlow.objects.get(id=flow_id, is_active=True)
    except PTWApprovalFlow.DoesNotExist as exc:
        raise ValidationError(
            {"selected_flow_id": "Flow not found or inactive."}
        ) from exc


def validate_template_flow_link(
    *, template: PTWFormTemplate, selected_flow: PTWApprovalFlow
) -> None:
    linked = PTWFormTemplateFlow.objects.filter(
        template=template,
        approval_flow=selected_flow,
    ).exists()
    if not linked:
        raise ValidationError(
            {
                "selected_flow_id": "Selected flow is not linked to the selected template."
            }
        )


def build_template_snapshot(
    *, template: PTWFormTemplate, selected_flow: PTWApprovalFlow
) -> Dict[str, Any]:
    validate_template_flow_link(template=template, selected_flow=selected_flow)

    field_rows = []
    t_fields = template.fields.select_related("field_definition").order_by(
        "sort_order", "id"
    )
    for tf in t_fields:
        fd = tf.field_definition
        field_rows.append(
            {
                "key": fd.key,
                "label": fd.label,
                "field_type": fd.field_type,
                "required": (
                    tf.required_override
                    if tf.required_override is not None
                    else fd.required_default
                ),
                "default_value": fd.default_value,
                "validation_rules": fd.validation_rules or {},
                "visibility_rules": tf.visibility_rules or {},
                "sort_order": tf.sort_order,
            }
        )

    checklist_rows = []
    if template.checklist_template_id:
        questions = template.checklist_template.questions.filter(
            is_active=True
        ).order_by("sort_order", "id")
        for q in questions:
            checklist_rows.append(
                {
                    "id": q.id,
                    "key": q.key,
                    "question": q.question,
                    "options": q.options or [],
                    "photo_required": q.photo_required,
                    "sort_order": q.sort_order,
                }
            )

    stage_rows = []
    stages = selected_flow.stages.filter(is_active=True).order_by("sort_order", "id")
    for st in stages:
        stage_rows.append(
            {
                "id": st.id,
                "stage_key": st.stage_key,
                "stage_label": st.stage_label,
                "role_name": st.role_name,
                "sort_order": st.sort_order,
                "requires_signature": st.requires_signature,
                "is_final_stage": st.is_final_stage,
            }
        )

    return {
        "template_id": template.id,
        "template_code": template.code,
        "template_name": template.name,
        "template_version": template.version,
        "selected_flow_id": selected_flow.id,
        "selected_flow_code": selected_flow.code,
        "selected_flow_name": selected_flow.name,
        "field_definitions": field_rows,
        "checklist_template_id": template.checklist_template_id,
        "report_template_id": template.report_template_id,
        "report_template_name": (
            template.report_template.name if template.report_template_id else ""
        ),
        "checklist_questions": checklist_rows,
        "approval_stages": stage_rows,
    }


def _normalize_choices(raw_choices: Any) -> List[Any]:
    out = []
    for choice in raw_choices or []:
        if isinstance(choice, dict):
            out.append(choice.get("value"))
            if choice.get("submission") is not None:
                out.append(choice.get("submission"))
        else:
            out.append(choice)
    return [x for x in out if x is not None]


def validate_form_data(*, snapshot: Dict[str, Any], form_data: Dict[str, Any]) -> None:
    errors: Dict[str, str] = {}
    for fd in snapshot.get("field_definitions", []):
        key = fd.get("key")
        required = bool(fd.get("required"))
        field_type = fd.get("field_type")
        value = form_data.get(key)
        rules = fd.get("validation_rules") or {}

        if required and value in (None, "", [], {}):
            errors[key] = "This field is required."
            continue
        if value in (None, "", [], {}):
            continue

        if field_type == "array" and not isinstance(value, list):
            errors[key] = "Expected array."
            continue
        if field_type == "json" and not isinstance(value, (dict, list)):
            errors[key] = "Expected JSON object/list."
            continue
        if field_type == "number" and not isinstance(value, (int, float)):
            errors[key] = "Expected number."
            continue
        if field_type == "boolean" and not isinstance(value, bool):
            errors[key] = "Expected boolean."
            continue
        if field_type in {"select", "multi_select"}:
            choices = _normalize_choices(
                rules.get("choices") or rules.get("select_options") or []
            )
            if field_type == "select":
                if isinstance(value, list):
                    errors[key] = "Expected a single selection."
                    continue
                if choices and value not in choices:
                    errors[key] = "Invalid selection."
                    continue
            else:
                if not isinstance(value, list):
                    errors[key] = "Expected multiple selections as list."
                    continue
                if choices:
                    bad = [v for v in value if v not in choices]
                    if bad:
                        errors[key] = f"Invalid selection(s): {bad}"
                        continue
                min_items = rules.get("min_items")
                max_items = rules.get("max_items")
                if min_items is not None and len(value) < min_items:
                    errors[key] = f"Select at least {min_items} item(s)."
                    continue
                if max_items is not None and len(value) > max_items:
                    errors[key] = f"Select at most {max_items} item(s)."
                    continue

        if field_type == "array":
            min_items = rules.get("min_items")
            max_items = rules.get("max_items")
            if min_items is not None and len(value) < min_items:
                errors[key] = f"Must contain at least {min_items} item(s)."
                continue
            if max_items is not None and len(value) > max_items:
                errors[key] = f"Must contain at most {max_items} item(s)."
                continue

        min_value = rules.get("min")
        max_value = rules.get("max")
        if isinstance(value, (int, float)):
            if min_value is not None and value < min_value:
                errors[key] = f"Must be >= {min_value}."
                continue
            if max_value is not None and value > max_value:
                errors[key] = f"Must be <= {max_value}."
                continue

        min_len = rules.get("min_length")
        max_len = rules.get("max_length")
        if isinstance(value, str):
            if min_len is not None and len(value) < min_len:
                errors[key] = f"Must have at least {min_len} characters."
                continue
            if max_len is not None and len(value) > max_len:
                errors[key] = f"Must have at most {max_len} characters."
                continue
            pattern = rules.get("regex")
            if pattern:
                try:
                    if not re.fullmatch(pattern, value):
                        errors[key] = "Invalid format."
                        continue
                except re.error:
                    errors[key] = "Invalid regex rule."
                    continue

    if errors:
        raise ValidationError({"form_data": errors})


def validate_checklist_response(
    *,
    snapshot: Dict[str, Any],
    checklist_response: List[Dict[str, Any]],
    require_complete: bool = False,
) -> None:
    expected = snapshot.get("checklist_questions", [])
    if not expected:
        return
    if not checklist_response:
        if not require_complete:
            return
        raise ValidationError({"checklist_response": "Checklist response is required."})

    expected_by_id = {q["id"]: q for q in expected}
    expected_ids = set(expected_by_id.keys())
    seen_ids = set()
    errors: Dict[str, str] = {}

    for i, row in enumerate(checklist_response):
        qid = row.get("question_id")
        if qid not in expected_ids:
            errors[f"{i}.question_id"] = "Unknown checklist question."
            continue
        if qid in seen_ids:
            errors[f"{i}.question_id"] = "Duplicate checklist question entry."
            continue
        seen_ids.add(qid)
        q_cfg = expected_by_id[qid]
        answer = row.get("answer")
        if answer in (None, "", []):
            errors[f"{i}.answer"] = "Answer is required."
            continue

        allowed = _normalize_choices(q_cfg.get("options") or [])
        answers = answer if isinstance(answer, list) else [answer]
        if allowed:
            invalid = [a for a in answers if a not in allowed]
            if invalid:
                errors[f"{i}.answer"] = f"Invalid answer(s): {invalid}"

        if q_cfg.get("photo_required"):
            has_photo = bool(
                row.get("photo")
                or row.get("photo_url")
                or row.get("photo_file")
                or row.get("attachment")
                or row.get("attachments")
            )
            # Make photo optional as per user request
            # if not has_photo:
            #     errors[f"{i}.photo"] = "Photo is required for this question."

    if require_complete:
        missing = expected_ids - seen_ids
        if missing:
            errors["missing_question_ids"] = (
                f"Missing answers for question ids: {sorted(missing)}"
            )

    if errors:
        raise ValidationError({"checklist_response": errors})


def sync_current_stage_from_config(permit: PermitToWork) -> None:
    permit.current_stage = (
        permit.current_stage_config.stage_key if permit.current_stage_config_id else ""
    )


def _assert_stage_belongs_to_selected_flow(*, permit: PermitToWork) -> None:
    if not permit.current_stage_config_id:
        return
    if permit.current_stage_config.flow_id != permit.selected_flow_id:
        raise ValidationError(
            {"detail": "current_stage_config does not belong to selected_flow."}
        )


def validate_stage_assignments(
    *,
    selected_flow: PTWApprovalFlow,
    stage_assignments: List[Dict[str, Any]],
    require_all: bool = False,
    required_stage_id: Optional[int] = None,
) -> None:
    """
    New rule:
    - Create/submit time: only first/current stage assignment required.
    - Old compatibility: if frontend sends all stages, allow it.
    - require_all=True only if future admin setup needs all-stage assignment.
    """
    if not isinstance(stage_assignments, list) or not stage_assignments:
        raise ValidationError(
            {"stage_assignments": "At least one stage assignment is required."}
        )

    flow_stages = list(
        selected_flow.stages.filter(is_active=True).order_by("sort_order", "id")
    )
    flow_stage_ids = {s.id for s in flow_stages}
    provided_ids = []
    errors: Dict[str, str] = {}

    for idx, row in enumerate(stage_assignments):
        stage_id = row.get("flow_stage_id")

        if not stage_id:
            errors[f"{idx}.flow_stage_id"] = "flow_stage_id is required."
            continue

        try:
            stage_id = int(stage_id)
        except (TypeError, ValueError):
            errors[f"{idx}.flow_stage_id"] = "flow_stage_id must be a number."
            continue

        if stage_id not in flow_stage_ids:
            errors[f"{idx}.flow_stage_id"] = (
                "flow_stage_id does not belong to selected_flow."
            )
            continue

        if stage_id in provided_ids:
            errors[f"{idx}.flow_stage_id"] = "Duplicate flow_stage_id."
            continue

        provided_ids.append(stage_id)

        assigned_user_id = row.get("assigned_user_id")
        if assigned_user_id in (None, ""):
            errors[f"{idx}.assigned_user_id"] = "assigned_user_id is required."
        else:
            try:
                int(assigned_user_id)
            except (TypeError, ValueError):
                errors[f"{idx}.assigned_user_id"] = "assigned_user_id must be a number."

        role_name = (row.get("assigned_role_name") or "").strip()
        stage_obj = next((s for s in flow_stages if s.id == stage_id), None)

        if role_name and stage_obj and stage_obj.role_name:
            if role_name.lower() != stage_obj.role_name.lower():
                errors[f"{idx}.assigned_role_name"] = (
                    f"assigned_role_name must match stage role_name "
                    f"'{stage_obj.role_name}'."
                )

    if required_stage_id and int(required_stage_id) not in set(provided_ids):
        errors["required_stage_id"] = (
            f"Assignment is required for current/first stage id: {required_stage_id}"
        )

    if require_all:
        missing_stage_ids = sorted(flow_stage_ids - set(provided_ids))
        if missing_stage_ids:
            errors["missing_flow_stage_ids"] = (
                f"Assignments are required for all active stages. Missing: {missing_stage_ids}"
            )

    if errors:
        raise ValidationError({"stage_assignments": errors})


def replace_stage_assignments(
    *,
    permit: PermitToWork,
    selected_flow: PTWApprovalFlow,
    stage_assignments: List[Dict[str, Any]],
    current_stage_id: Optional[int],
) -> None:
    PermitStageAssignment.objects.filter(permit=permit).delete()
    rows = []
    for row in stage_assignments:
        stage_id = row["flow_stage_id"]
        rows.append(
            PermitStageAssignment(
                permit=permit,
                flow_stage_id=stage_id,
                assigned_user_id=row["assigned_user_id"],
                assigned_user_name=row.get("assigned_user_name") or "",
                assigned_role_name=row.get("assigned_role_name") or "",
                is_current=bool(current_stage_id and stage_id == current_stage_id),
            )
        )
    PermitStageAssignment.objects.bulk_create(rows)


def set_current_stage_assignment(
    *, permit: PermitToWork, current_stage_id: Optional[int]
) -> None:
    PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)
    if current_stage_id:
        updated = PermitStageAssignment.objects.filter(
            permit=permit,
            flow_stage_id=current_stage_id,
        ).update(is_current=True)
        if updated == 0:
            raise ValidationError(
                {"stage_assignments": "No assignment found for current stage."}
            )


def mark_stage_assignment_acted(*, permit: PermitToWork, stage_id: int) -> None:
    updated = PermitStageAssignment.objects.filter(
        permit=permit,
        flow_stage_id=stage_id,
    ).update(is_current=False, acted_at=timezone.now())
    if updated == 0:
        raise ValidationError(
            {"stage_assignments": "No assignment found for current stage."}
        )


def get_current_stage_assignment(*, permit: PermitToWork) -> PermitStageAssignment:
    if not permit.current_stage_config_id:
        raise ValidationError({"detail": "Permit has no current stage."})

    assignment = (
        PermitStageAssignment.objects.filter(
            permit=permit,
            flow_stage_id=permit.current_stage_config_id,
            is_current=True,
        )
        .select_related("flow_stage")
        .first()
    )

    if not assignment:
        raise ValidationError(
            {"detail": "No current assignment found for this permit stage."}
        )

    return assignment


def assert_user_can_act_on_current_stage(
    *,
    permit: PermitToWork,
    user_id: Optional[int],
) -> PermitStageAssignment:
    if not user_id:
        raise ValidationError({"detail": "Authenticated user id not found."})

    assignment = get_current_stage_assignment(permit=permit)

    if int(assignment.assigned_user_id) != int(user_id):
        raise ValidationError(
            {"detail": "You are not assigned to the current PTW stage."}
        )

    return assignment


def assign_stage_user(
    *,
    permit: PermitToWork,
    stage: PTWApprovalFlowStage,
    assigned_user_id: int,
    assigned_user_name: str = "",
    assigned_role_name: str = "",
    is_current: bool = False,
) -> PermitStageAssignment:
    if assigned_user_id in (None, ""):
        raise ValidationError(
            {"next_assignee": "assigned_user_id is required for next stage."}
        )

    try:
        assigned_user_id = int(assigned_user_id)
    except (TypeError, ValueError):
        raise ValidationError({"next_assignee": "assigned_user_id must be a number."})

    if is_current:
        PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)

    assignment, _ = PermitStageAssignment.objects.update_or_create(
        permit=permit,
        flow_stage=stage,
        defaults={
            "assigned_user_id": assigned_user_id,
            "assigned_user_name": assigned_user_name or "",
            "assigned_role_name": assigned_role_name or stage.role_name or "",
            "is_current": is_current,
            "acted_at": None,
        },
    )
    return assignment


def _get_first_stage(
    *, selected_flow: PTWApprovalFlow
) -> Optional[PTWApprovalFlowStage]:
    return (
        selected_flow.stages.filter(is_active=True).order_by("sort_order", "id").first()
    )


def _get_next_stage(
    *, current_stage: PTWApprovalFlowStage
) -> Optional[PTWApprovalFlowStage]:
    return (
        PTWApprovalFlowStage.objects.filter(
            flow_id=current_stage.flow_id,
            is_active=True,
            sort_order__gt=current_stage.sort_order,
        )
        .order_by("sort_order", "id")
        .first()
    )


def _log_action(
    *,
    permit: PermitToWork,
    from_stage: str,
    to_stage: str,
    action: str,
    performed_by_id: Optional[int],
    remarks: str = "",
) -> None:
    PermitWorkflowLog.objects.create(
        permit=permit,
        from_stage=from_stage or "",
        to_stage=to_stage or "",
        action=action,
        remarks=remarks or "",
        performed_by_id=performed_by_id,
    )


def enforce_stage_signature_if_required(*, permit: PermitToWork) -> None:
    stage = permit.current_stage_config
    if not stage or not stage.requires_signature:
        return
    has_signature = PermitSignature.objects.filter(
        permit=permit,
        flow_stage=stage,
        image__isnull=False,
    ).exists()
    if not has_signature:
        raise ValidationError(
            {
                "detail": f"Signature required before approving stage '{stage.stage_label}'."
            }
        )


def create_permit(
    *, payload: PermitCreatePayload, user_id: Optional[int]
) -> PermitToWork:
    template = _get_template(payload.template_id)
    selected_flow = _get_flow(payload.selected_flow_id)

    validate_template_flow_link(template=template, selected_flow=selected_flow)

    first_stage = _get_first_stage(selected_flow=selected_flow)
    if not first_stage:
        raise ValidationError(
            {"selected_flow_id": "Selected flow has no active stages."}
        )

    snapshot = build_template_snapshot(template=template, selected_flow=selected_flow)

    validate_form_data(snapshot=snapshot, form_data=payload.form_data or {})
    validate_checklist_response(
        snapshot=snapshot,
        checklist_response=payload.checklist_response or [],
        require_complete=False,
    )

    # New rule: only first stage assignment is mandatory.
    validate_stage_assignments(
        selected_flow=selected_flow,
        stage_assignments=payload.stage_assignments or [],
        required_stage_id=first_stage.id,
        require_all=False,
    )

    with transaction.atomic():
        permit = PermitToWork.objects.create(
            template=template,
            selected_flow=selected_flow,
            template_version=template.version,
            template_snapshot=snapshot,
            form_data=payload.form_data or {},
            checklist_response=payload.checklist_response or [],
            current_status=PermitStatus.DRAFT,
            current_stage_config=first_stage,
            current_stage=first_stage.stage_key,
            project_id=payload.project_id,
            organization_id=payload.organization_id,
            created_by_id=user_id,
            updated_by_id=user_id,
        )

        replace_stage_assignments(
            permit=permit,
            selected_flow=selected_flow,
            stage_assignments=payload.stage_assignments or [],
            current_stage_id=first_stage.id,
        )

        return permit


def update_permit_draft(
    *, permit: PermitToWork, payload: PermitDraftUpdatePayload, user_id: Optional[int]
) -> PermitToWork:
    if permit.current_status not in (PermitStatus.DRAFT, PermitStatus.REJECTED, PermitStatus.IN_REVIEW, PermitStatus.APPROVED):
        raise ValidationError({"detail": "Only draft/rejected/in_review/approved permits can be updated."})

    if permit.current_status in (PermitStatus.DRAFT, PermitStatus.REJECTED):
        is_closure_update = permit.workflow_logs.filter(action="approve").exists()
        if not is_closure_update:
            if permit.created_by_id and user_id and int(permit.created_by_id) != int(user_id):
                raise ValidationError(
                    {"detail": "Only permit creator can edit draft/rejected permit."}
                )
    elif permit.current_status == PermitStatus.IN_REVIEW:
        is_creator = permit.created_by_id and user_id and int(permit.created_by_id) == int(user_id)
        fd = permit.form_data or {}
        app_data = fd.get("approvalData") or {}
        has_closure_data = any(k in app_data for k in (
            "notificationApplicantName", "notificationSiteName", "ehsClosureName",
            "notificationApplicantMobile", "notificationSiteMobile", "ehsClosureMobile",
            "notificationApplicantDate", "notificationSiteDate", "ehsClosureDate"
        ))
        is_closure_update = permit.workflow_logs.filter(action="approve").exists() or has_closure_data
        if not is_creator and not is_closure_update:
            assert_user_can_act_on_current_stage(permit=permit, user_id=user_id)

    template = permit.template
    selected_flow = permit.selected_flow
    template_changed = False
    flow_changed = False

    if payload.template_id is not None and payload.template_id != permit.template_id:
        template = _get_template(payload.template_id)
        template_changed = True
    if (
        payload.selected_flow_id is not None
        and payload.selected_flow_id != permit.selected_flow_id
    ):
        selected_flow = _get_flow(payload.selected_flow_id)
        flow_changed = True

    validate_template_flow_link(template=template, selected_flow=selected_flow)
    snapshot = (
        build_template_snapshot(template=template, selected_flow=selected_flow)
        if template_changed or flow_changed
        else (
            permit.template_snapshot
            or build_template_snapshot(template=template, selected_flow=selected_flow)
        )
    )

    snapshot_keys = {
        f.get("key") for f in snapshot.get("field_definitions", []) if f.get("key")
    }
    if template_changed:
        merged_form_data = {}
    else:
        merged_form_data = dict(permit.form_data or {})
    if payload.form_data is not None:
        merged_form_data.update(payload.form_data)

    if template_changed:
        merged_checklist = []
    elif payload.checklist_response is not None:
        merged_checklist = payload.checklist_response
    else:
        merged_checklist = permit.checklist_response or []

    validate_form_data(snapshot=snapshot, form_data=merged_form_data)
    if not template_changed:
        validate_checklist_response(
            snapshot=snapshot,
            checklist_response=merged_checklist,
            require_complete=False,
        )
    first_stage = _get_first_stage(selected_flow=selected_flow)

    if not first_stage:
        raise ValidationError(
            {"selected_flow_id": "Selected flow has no active stages."}
        )

    if payload.stage_assignments is not None:
        validate_stage_assignments(
            selected_flow=selected_flow,
            stage_assignments=payload.stage_assignments,
            required_stage_id=first_stage.id,
            require_all=False,
        )
    elif template_changed or flow_changed:
        raise ValidationError(
            {
                "stage_assignments": (
                    "First stage assignment is required when template/flow changes."
                )
            }
        )

    with transaction.atomic():
        if template_changed:
            permit.template = template
            permit.template_version = template.version
        if flow_changed:
            permit.selected_flow = selected_flow
        if template_changed or flow_changed:
            permit.template_snapshot = snapshot
            permit.current_stage_config = _get_first_stage(selected_flow=selected_flow)
            sync_current_stage_from_config(permit)
            permit.checklist_response = []
        if payload.form_data is not None or template_changed:
            permit.form_data = merged_form_data
        if payload.checklist_response is not None and not template_changed:
            permit.checklist_response = merged_checklist
        if payload.project_id is not None:
            permit.project_id = payload.project_id
        if payload.organization_id is not None:
            permit.organization_id = payload.organization_id
        permit.updated_by_id = user_id
        permit.save()
        if payload.stage_assignments is not None:
            replace_stage_assignments(
                permit=permit,
                selected_flow=selected_flow,
                stage_assignments=payload.stage_assignments,
                current_stage_id=permit.current_stage_config_id,
            )
        elif template_changed or flow_changed:
            # flow/template changed and no explicit assignments supplied; reset old assignments
            PermitStageAssignment.objects.filter(permit=permit).delete()
        return permit


def submit_permit(*, permit: PermitToWork, user_id: Optional[int]) -> PermitToWork:
    if permit.current_status not in (PermitStatus.DRAFT, PermitStatus.REJECTED):
        raise ValidationError(
            {"detail": "Only draft/rejected permits can be submitted."}
        )

    if permit.created_by_id and user_id and int(permit.created_by_id) != int(user_id):
        raise ValidationError({"detail": "Only permit creator can submit/resubmit."})

    snapshot = permit.template_snapshot or build_template_snapshot(
        template=permit.template,
        selected_flow=permit.selected_flow,
    )

    validate_form_data(snapshot=snapshot, form_data=permit.form_data or {})
    validate_checklist_response(
        snapshot=snapshot,
        checklist_response=permit.checklist_response or [],
        require_complete=False,
    )

    first_stage = _get_first_stage(selected_flow=permit.selected_flow)
    if not first_stage:
        raise ValidationError(
            {"selected_flow_id": "Selected flow has no active stages."}
        )

    with transaction.atomic():
        old_stage = permit.current_stage

        # Resubmit always starts again from first stage of selected flow.
        permit.current_stage_config = first_stage
        sync_current_stage_from_config(permit)
        _assert_stage_belongs_to_selected_flow(permit=permit)

        set_current_stage_assignment(
            permit=permit,
            current_stage_id=first_stage.id,
        )

        permit.current_status = PermitStatus.IN_REVIEW
        permit.submitted_at = timezone.now()
        permit.updated_by_id = user_id
        permit.save(
            update_fields=[
                "current_stage_config",
                "current_stage",
                "current_status",
                "submitted_at",
                "updated_by_id",
                "updated_at",
            ]
        )

        _log_action(
            permit=permit,
            from_stage=old_stage,
            to_stage=permit.current_stage,
            action=PermitWorkflowAction.SUBMIT,
            performed_by_id=user_id,
        )

        return permit


def act_on_permit(
    *,
    permit: PermitToWork,
    action: str,
    user_id: Optional[int],
    remarks: str = "",
    next_assignee: Optional[Dict[str, Any]] = None,
    step_index: Optional[int] = None,
) -> PermitToWork:
    action = (action or "").lower()

    allowed = {
        PermitWorkflowAction.APPROVE,
        PermitWorkflowAction.REJECT,
        PermitWorkflowAction.HOLD,
        PermitWorkflowAction.STOP,
        "close",
    }

    if action not in allowed:
        raise ValidationError({"action": "Invalid action."})

    if permit.current_status in (PermitStatus.DRAFT, PermitStatus.REJECTED):
        raise ValidationError(
            {
                "detail": "Permit is not in review. Submit/resubmit before workflow action."
            }
        )

    if permit.current_status == PermitStatus.HOLD:
        raise ValidationError(
            {
                "detail": "Permit is on hold. Resume/reset path is required before further actions."
            }
        )

    if permit.current_status == PermitStatus.STOPPED:
        raise ValidationError({"detail": "Permit is stopped."})

    if permit.current_status == PermitStatus.APPROVED:
        # Check if the permit was already closed via the closure loop
        has_current_assignment = PermitStageAssignment.objects.filter(permit=permit, is_current=True).exists()
        is_already_closed = not has_current_assignment and permit.workflow_logs.filter(action=PermitWorkflowAction.APPROVE, to_stage="closed").exists()
        if is_already_closed:
            raise ValidationError({"detail": "Permit is already closed."})
        if action not in (PermitWorkflowAction.REJECT, PermitWorkflowAction.STOP, "close"):
            raise ValidationError({"detail": "Permit is already approved/closed."})

    with transaction.atomic():
        old_stage = permit.current_stage

        if not permit.current_stage_config_id:
            permit.current_stage_config = _get_first_stage(
                selected_flow=permit.selected_flow
            )
            sync_current_stage_from_config(permit)
            permit.save(
                update_fields=[
                    "current_stage_config",
                    "current_stage",
                    "updated_at",
                ]
            )

        _assert_stage_belongs_to_selected_flow(permit=permit)

        # Only current assigned user can act (except for STOP action which can also be done by creator).
        is_creator = permit.created_by_id and user_id and int(permit.created_by_id) == int(user_id)
        fd = permit.form_data or {}
        app_data = fd.get("approvalData") or {}
        has_closure_data = any(
            (app_data.get(k) and str(app_data.get(k)).strip() not in ("", "David Wilson (Task Incharge)", "Sarah Davis (ADL Site Team)", "Chris Evans (Safety Officer)"))
            for k in (
                "notificationApplicantName", "notificationSiteName", "ehsClosureName",
                "notificationApplicantMobile", "notificationSiteMobile", "ehsClosureMobile",
                "notificationApplicantDate", "notificationSiteDate", "ehsClosureDate"
            )
        )
        is_closure_step = (
            step_index in (5, 6, 7)
            or (step_index not in (1, 2, 3, 4) and (
                permit.current_status == PermitStatus.APPROVED
                or permit.workflow_logs.filter(action="approve").exists()
                or has_closure_data
            ))
        )
        if action in (PermitWorkflowAction.STOP, "close") or (is_closure_step and action == PermitWorkflowAction.REJECT):
            current_assignment = None
        else:
            current_assignment = assert_user_can_act_on_current_stage(
                permit=permit,
                user_id=user_id,
            )

        if action == PermitWorkflowAction.HOLD:
            permit.current_status = PermitStatus.HOLD
            permit.updated_by_id = user_id
            permit.save(
                update_fields=[
                    "current_status",
                    "updated_by_id",
                    "updated_at",
                ]
            )
            _log_action(
                permit=permit,
                from_stage=old_stage,
                to_stage=permit.current_stage,
                action=PermitWorkflowAction.HOLD,
                performed_by_id=user_id,
                remarks=remarks,
            )
            return permit

        if action == PermitWorkflowAction.STOP:
            permit.current_status = PermitStatus.STOPPED
            permit.updated_by_id = user_id
            permit.save(
                update_fields=[
                    "current_status",
                    "updated_by_id",
                    "updated_at",
                ]
            )
            _log_action(
                permit=permit,
                from_stage=old_stage,
                to_stage=permit.current_stage,
                action=PermitWorkflowAction.STOP,
                performed_by_id=user_id,
                remarks=remarks,
            )
            return permit

        if action == "close":
            permit.current_status = PermitStatus.APPROVED
            PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)
            permit.updated_by_id = user_id
            permit.save(
                update_fields=[
                    "current_status",
                    "updated_by_id",
                    "updated_at",
                ]
            )
            _log_action(
                permit=permit,
                from_stage=old_stage,
                to_stage="closed",
                action=PermitWorkflowAction.APPROVE,
                performed_by_id=user_id,
                remarks=remarks or "Force closed from frontend",
            )
            return permit

        if action == PermitWorkflowAction.REJECT:
            if not remarks or not str(remarks).strip():
                raise ValidationError(
                    {"remarks": "Remarks are required when rejecting PTW."}
                )

            first_stage = _get_first_stage(selected_flow=permit.selected_flow)

            # Current approver has acted by rejecting.
            if current_assignment:
                PermitStageAssignment.objects.filter(id=current_assignment.id).update(
                    is_current=False, acted_at=timezone.now()
                )
            if step_index in (1, 2, 3, 4):
                is_closure_loop = False
            else:
                is_closure_loop = (
                    old_stage in ("takeover", "closure", "notification-takeover", "ehs-closure", "handover", "notification-handover")
                    or permit.current_status == PermitStatus.APPROVED
                    or has_closure_data
                )

            if is_closure_loop:
                if step_index == 5:
                    # Revert to Work Completion stage: status remains APPROVED, clear assignments, log and return
                    permit.current_status = PermitStatus.APPROVED
                    PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)
                    permit.updated_by_id = user_id
                    permit.save(
                        update_fields=[
                            "current_status",
                            "updated_by_id",
                            "updated_at",
                        ]
                    )
                    _log_action(
                        permit=permit,
                        from_stage=old_stage,
                        to_stage="work_completion",
                        action=PermitWorkflowAction.REJECT,
                        performed_by_id=user_id,
                        remarks=remarks,
                    )
                    return permit

                permit.current_status = PermitStatus.IN_REVIEW
                
                handover_stage = permit.selected_flow.stages.filter(
                    stage_key__in=["handover", "notification-handover"]
                ).first()
                
                if not handover_stage:
                    permit.current_stage_config = None
                    permit.current_stage = "handover"
                else:
                    permit.current_stage_config = handover_stage
                    sync_current_stage_from_config(permit)
                permit.updated_by_id = user_id
                permit.save(
                    update_fields=[
                        "current_status",
                        "current_stage_config",
                        "current_stage",
                        "updated_by_id",
                        "updated_at",
                    ]
                )

                if handover_stage:
                    prev_assignment = PermitStageAssignment.objects.filter(
                        permit=permit, flow_stage=handover_stage
                    ).order_by("id").first()

                    if prev_assignment:
                        assign_stage_user(
                            permit=permit,
                            stage=handover_stage,
                            assigned_user_id=prev_assignment.assigned_user_id,
                            assigned_user_name=prev_assignment.assigned_user_name,
                            assigned_role_name=prev_assignment.assigned_role_name,
                            is_current=True,
                        )
                    else:
                        assign_stage_user(
                            permit=permit,
                            stage=handover_stage,
                            assigned_user_id=permit.created_by_id,
                            assigned_user_name="Creator",
                            assigned_role_name="Creator",
                            is_current=True,
                        )

                _log_action(
                    permit=permit,
                    from_stage=old_stage,
                    to_stage=permit.current_stage,
                    action=PermitWorkflowAction.REJECT,
                    performed_by_id=user_id,
                    remarks=remarks,
                )
                return permit

            permit.current_status = PermitStatus.REJECTED
            permit.current_stage_config = first_stage
            sync_current_stage_from_config(permit)
            permit.updated_by_id = user_id
            permit.save(
                update_fields=[
                    "current_status",
                    "current_stage_config",
                    "current_stage",
                    "updated_by_id",
                    "updated_at",
                ]
            )

            # No active approver after rejection. Creator will edit/resubmit.
            PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)

            _log_action(
                permit=permit,
                from_stage=old_stage,
                to_stage="creator_correction",
                action=PermitWorkflowAction.REJECT,
                performed_by_id=user_id,
                remarks=remarks,
            )
            return permit

        # APPROVE
        enforce_stage_signature_if_required(permit=permit)

        next_stage = _get_next_stage(current_stage=permit.current_stage_config)

        mark_stage_assignment_acted(
            permit=permit,
            stage_id=permit.current_stage_config_id,
        )

        if next_stage:
            next_assignee = next_assignee or {}

            assigned_user_id = next_assignee.get("assigned_user_id")
            assigned_user_name = next_assignee.get("assigned_user_name") or ""
            assigned_role_name = (
                next_assignee.get("assigned_role_name") or next_stage.role_name or ""
            )

            assign_stage_user(
                permit=permit,
                stage=next_stage,
                assigned_user_id=assigned_user_id,
                assigned_user_name=assigned_user_name,
                assigned_role_name=assigned_role_name,
                is_current=True,
            )

            permit.current_stage_config = next_stage
            sync_current_stage_from_config(permit)
            permit.current_status = PermitStatus.IN_REVIEW

        else:
            permit.current_status = PermitStatus.APPROVED
            PermitStageAssignment.objects.filter(permit=permit).update(is_current=False)

        permit.updated_by_id = user_id
        permit.save(
            update_fields=[
                "current_stage_config",
                "current_stage",
                "current_status",
                "updated_by_id",
                "updated_at",
            ]
        )

        _log_action(
            permit=permit,
            from_stage=old_stage,
            to_stage=permit.current_stage,
            action=PermitWorkflowAction.APPROVE,
            performed_by_id=user_id,
            remarks=remarks,
        )

        return permit
