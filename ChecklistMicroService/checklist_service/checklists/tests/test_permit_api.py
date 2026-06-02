from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from checklists import permit_services
from checklists.permit_models import PermitStageAssignment, PermitStatus

from .helpers import (
    attach_signature_for_current_stage,
    build_create_payload_dataclass,
    build_valid_permit_payload,
    create_authenticated_client,
    create_ptw_configuration,
    create_test_user,
)


class PermitApiTests(APITestCase):
    def setUp(self):
        self.user = create_test_user()
        self.client = create_authenticated_client(self.user)
        self.config = create_ptw_configuration()
        self.payload = build_valid_permit_payload(self.config)

    def _create_permit_via_api(self):
        response = self.client.post(reverse("permit-list"), self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data

    def _create_permit_via_service(self):
        return permit_services.create_permit(
            payload=build_create_payload_dataclass(self.config),
            user_id=self.user.id,
        )

    def test_authentication_required(self):
        unauth_client = APIClient()
        response = unauth_client.get(reverse("ptw-template-list"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_get_templates_list(self):
        response = self.client.get(reverse("ptw-template-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 1)

    def test_get_template_retrieve(self):
        response = self.client.get(
            reverse("ptw-template-detail", kwargs={"pk": self.config["template"].id})
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], self.config["template"].id)

    def test_get_approval_flows_list(self):
        response = self.client.get(reverse("ptw-approval-flow-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 2)

    def test_create_permit_success(self):
        response = self.client.post(reverse("permit-list"), self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["current_status"], PermitStatus.DRAFT)

    def test_patch_draft_success(self):
        permit = self._create_permit_via_service()
        patch_payload = {"form_data": {"hazard_notes": "Updated from API"}}

        response = self.client.patch(
            reverse("permit-detail", kwargs={"pk": permit.id}),
            patch_payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["form_data"]["hazard_notes"], "Updated from API")

    def test_patch_non_draft_forbidden(self):
        permit = self._create_permit_via_service()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        response = self.client.patch(
            reverse("permit-detail", kwargs={"pk": permit.id}),
            {"form_data": {"hazard_notes": "Should fail"}},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_submit_success(self):
        permit_data = self._create_permit_via_api()

        response = self.client.post(
            reverse("permit-submit", kwargs={"pk": permit_data["id"]}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["current_status"], PermitStatus.IN_REVIEW)

    def test_submit_invalid_payload_fails(self):
        permit = self._create_permit_via_service()
        PermitStageAssignment.objects.filter(
            permit=permit,
            flow_stage_id=permit.current_stage_config_id,
        ).delete()

        response = self.client.post(
            reverse("permit-submit", kwargs={"pk": permit.id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_approve_success_for_valid_stage(self):
        permit = self._create_permit_via_service()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)
        attach_signature_for_current_stage(permit, signed_by_id=self.user.id)

        response = self.client.post(
            reverse("permit-workflow-action", kwargs={"pk": permit.id}),
            {"action": "approve", "remarks": "Approved by checker"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["current_stage"], "supervisor_review")
        self.assertEqual(response.data["current_status"], PermitStatus.IN_REVIEW)

    def test_reject_sends_back_to_draft(self):
        permit = self._create_permit_via_service()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)

        response = self.client.post(
            reverse("permit-workflow-action", kwargs={"pk": permit.id}),
            {"action": "reject", "remarks": "Please revise details"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["current_status"], PermitStatus.DRAFT)
        self.assertEqual(response.data["current_stage"], "checker_review_1")

    def test_workflow_logs_endpoint_returns_logs(self):
        permit = self._create_permit_via_service()
        permit_services.submit_permit(permit=permit, user_id=self.user.id)
        permit_services.act_on_permit(
            permit=permit,
            action="reject",
            user_id=self.user.id,
            remarks="Return for edits",
        )

        response = self.client.get(reverse("permit-workflow-logs", kwargs={"pk": permit.id}))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        self.assertEqual(response.data[0]["action"], "submit")
        self.assertEqual(response.data[1]["action"], "reject")
