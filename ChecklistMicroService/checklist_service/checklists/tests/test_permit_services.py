from django.test import TestCase
from rest_framework.exceptions import ValidationError

from checklists import permit_services
from checklists.permit_models import (
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PermitStageAssignment,
    PermitStatus,
    PermitToWork,
    PermitWorkflowLog,
)

from .helpers import (
    attach_signature_for_current_stage,
    build_create_payload_dataclass,
    build_valid_permit_payload,
    create_ptw_configuration,
    create_test_user,
)


class PermitServiceTests(TestCase):
    def setUp(self):
        self.user = create_test_user()
        self.config = create_ptw_configuration()
        self.base_payload = build_valid_permit_payload(self.config)

    def _create_draft_permit(self):
        payload = build_create_payload_dataclass(self.config)
        return permit_services.create_permit(payload=payload, user_id=self.user.id)

    def test_create_permit_success(self):
        permit = self._create_draft_permit()

        self.assertEqual(PermitToWork.objects.count(), 1)
        self.assertEqual(permit.current_status, PermitStatus.DRAFT)
        self.assertEqual(permit.current_stage, "checker_review_1")
        self.assertEqual(permit.stage_assignments.count(), 3)

    def test_create_permit_rejects_invalid_selected_flow_for_template(self):
        unrelated_flow = PTWApprovalFlow.objects.create(
            code="ptw_flow_unrelated",
            name="Unrelated Flow",
            description="Not linked to template",
            is_active=True,
        )
        PTWApprovalFlowStage.objects.create(
            flow=unrelated_flow,
            stage_key="single_stage",
            stage_label="Single Stage",
            role_name="Checker",
            sort_order=1,
            requires_signature=False,
            is_final_stage=True,
            is_active=True,
        )
        payload = self.base_payload.copy()
        payload["selected_flow_id"] = unrelated_flow.id
        payload["stage_assignments"] = [
            {
                "flow_stage_id": unrelated_flow.stages.first().id,
                "assigned_user_id": 987,
                "assigned_user_name": "Unrelated Approver",
                "assigned_role_name": "Checker",
            }
        ]

        with self.assertRaises(ValidationError):
            permit_services.create_permit(
                payload=permit_services.PermitCreatePayload(**payload),
                user_id=self.user.id,
            )

    def test_create_permit_rejects_invalid_checklist_answers(self):
        payload = self.base_payload.copy()
        payload["checklist_response"] = [
            {"question_id": self.config["checklist_questions"][0].id, "answer": "Maybe"},
            {
                "question_id": self.config["checklist_questions"][1].id,
                "answer": "Yes",
                "photo_url": "https://example.com/photo.jpg",
            },
        ]

        with self.assertRaises(ValidationError):
            permit_services.create_permit(
                payload=permit_services.PermitCreatePayload(**payload),
                user_id=self.user.id,
            )

    def test_create_permit_rejects_invalid_stage_assignments(self):
        payload = self.base_payload.copy()
        payload["stage_assignments"] = payload["stage_assignments"][:2]

        with self.assertRaises(ValidationError):
            permit_services.create_permit(
                payload=permit_services.PermitCreatePayload(**payload),
                user_id=self.user.id,
            )

    def test_update_permit_draft_works_for_draft(self):
        permit = self._create_draft_permit()
        update_payload = permit_services.PermitDraftUpdatePayload(
            form_data={"hazard_notes": "Updated risk note"},
            project_id=202,
        )

        updated = permit_services.update_permit_draft(
            permit=permit,
            payload=update_payload,
            user_id=self.user.id,
        )

        self.assertEqual(updated.current_status, PermitStatus.DRAFT)
        self.assertEqual(updated.form_data["hazard_notes"], "Updated risk note")
        self.assertEqual(updated.project_id, 202)

    def test_update_permit_draft_rejects_non_draft(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        with self.assertRaises(ValidationError):
            permit_services.update_permit_draft(
                permit=permit,
                payload=permit_services.PermitDraftUpdatePayload(form_data={"hazard_notes": "x"}),
                user_id=self.user.id,
            )

    def test_submit_permit_moves_to_in_review(self):
        permit = self._create_draft_permit()

        submitted = permit_services.submit_permit(permit=permit, user_id=self.user.id)

        self.assertEqual(submitted.current_status, PermitStatus.IN_REVIEW)
        self.assertEqual(submitted.current_stage, "checker_review_1")
        self.assertIsNotNone(submitted.submitted_at)

    def test_submit_permit_fails_when_required_stage_assignment_is_missing(self):
        permit = self._create_draft_permit()
        PermitStageAssignment.objects.filter(
            permit=permit,
            flow_stage_id=permit.current_stage_config_id,
        ).delete()

        with self.assertRaises(ValidationError):
            permit_services.submit_permit(permit=permit, user_id=self.user.id)

    def test_act_on_permit_approve_moves_to_next_stage(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)
        attach_signature_for_current_stage(permit, signed_by_id=self.user.id)

        updated = permit_services.act_on_permit(
            permit=permit,
            action="approve",
            user_id=self.user.id,
            remarks="Looks good",
        )

        self.assertEqual(updated.current_status, PermitStatus.IN_REVIEW)
        self.assertEqual(updated.current_stage, "supervisor_review")

    def test_act_on_permit_reject_returns_to_draft(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        updated = permit_services.act_on_permit(
            permit=permit,
            action="reject",
            user_id=self.user.id,
            remarks="Need rework",
        )

        self.assertEqual(updated.current_status, PermitStatus.DRAFT)
        self.assertEqual(updated.current_stage, "checker_review_1")
        self.assertIsNone(updated.submitted_at)

    def test_act_on_permit_enforces_signature_when_required(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        with self.assertRaises(ValidationError):
            permit_services.act_on_permit(
                permit=permit,
                action="approve",
                user_id=self.user.id,
                remarks="No signature",
            )

    def test_final_approval_sets_status_to_approved(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        attach_signature_for_current_stage(permit, signed_by_id=self.user.id)
        permit_services.act_on_permit(permit=permit, action="approve", user_id=self.user.id, remarks="Stage 1")
        permit_services.act_on_permit(permit=permit, action="approve", user_id=self.user.id, remarks="Stage 2")
        attach_signature_for_current_stage(permit, signed_by_id=self.user.id)
        final = permit_services.act_on_permit(
            permit=permit,
            action="approve",
            user_id=self.user.id,
            remarks="Final stage",
        )

        self.assertEqual(final.current_status, PermitStatus.APPROVED)
        self.assertFalse(PermitStageAssignment.objects.filter(permit=permit, is_current=True).exists())

    def test_workflow_logs_are_created_correctly(self):
        permit = self._create_draft_permit()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)
        attach_signature_for_current_stage(permit, signed_by_id=self.user.id)
        permit_services.act_on_permit(
            permit=permit,
            action="approve",
            user_id=self.user.id,
            remarks="Approved checker stage",
        )

        logs = PermitWorkflowLog.objects.filter(permit=permit).order_by("id")
        self.assertEqual(logs.count(), 2)
        self.assertEqual(logs[0].action, "submit")
        self.assertEqual(logs[1].action, "approve")
        self.assertEqual(logs[1].from_stage, "checker_review_1")
        self.assertEqual(logs[1].to_stage, "supervisor_review")
