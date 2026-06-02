# Safety Checklist API (Create to Complete)

This document covers only the Safety Checklist workflow APIs exposed under `/api/`.

## Base Rules

- Base path: `/api`
- Auth: `Authorization: Bearer <token>`
- Content-Type: `application/json` (except report download which returns PDF bytes)
- Scope: endpoints from safety checklist creation through completion/report

---

## 1) Prerequisites (Template + Category)

### 1.1 List categories

- `GET /api/safety/categories/`

### 1.2 Create/Manage safety template

- `POST /api/safety/templates/`
- `GET /api/safety/templates/`
- `GET /api/safety/templates/{template_id}/`
- `PATCH /api/safety/templates/{template_id}/`
- `DELETE /api/safety/templates/{template_id}/`

Template must exist before creating a checklist instance.

---

## 2) Create Safety Checklist Instance

### Endpoint

- `POST /api/safety/checklists/`

### Request (example)

```json
{
  "template_id": 12,
  "project_id": 9,
  "org_id": 3,
  "title": "Tower A Scaffold Safety",
  "movement_assignments": [
    { "order_index": 1, "role": "INITIALIZER", "user_id": 101, "user_name": "Init User" },
    { "order_index": 2, "role": "MAKER", "user_id": 102, "user_name": "Maker User" },
    { "order_index": 3, "role": "SUPERVISOR", "user_id": 103, "user_name": "Supervisor User" },
    { "order_index": 4, "role": "CHECKER", "user_id": 104, "user_name": "Checker User" }
  ],
  "question_overrides": [
    { "template_question_id": 501, "photo_required": true }
  ]
}
```

### Behavior

- Creates checklist + items + one submission per item.
- If first movement role is `INITIALIZER`:
  - checklist status starts `not_started`
  - submissions start `created`
- Otherwise checklist starts `in_progress`, submissions in maker bucket.
- Sets first workflow assignee in `SafetyChecklistCurrentAssignee`.

### Response

- `201` with full safety checklist detail payload.

---

## 3) List / Retrieve Safety Checklists

### 3.1 List

- `GET /api/safety/checklists/`

### Query params

- `project_id`
- `org_id`
- `assigned_to_me=true|false`
- `status` (comma-separated accepted)

### List response key fields

- `id`, `name`, `status`
- `current_assignee_id`, `current_assignee_name`, `current_assignee_role`
- `assignment_count`, `items_count`, `maker_rejected_points`

### 3.2 Detail

- `GET /api/safety/checklists/{id}/`

### Detail response key fields

- workflow assignments (`workflow_assignments`)
- current assignee fields
- item rows with submissions and safety extras (`photo_url`, remarks fields when allowed)

---

## 4) Initialize (only when checklist is `not_started`)

### Endpoint

- `POST /api/safety/checklists/{id}/initialize/`

### Behavior

- Allowed only for safety checklists.
- Allowed only when status is `not_started`.
- Only current initializer can call.
- Moves checklist to `in_progress`.
- Advances current assignee to next role (typically Maker).

### Responses

- `200` detail payload on success
- `400` for wrong state / non-safety
- `403` if caller is not current assignee

---

## 5) Maker Submit

### Endpoint

- `POST /api/safety/checklists/{id}/submit/`

### Modes

1. **Bulk submit**: omit `submissions` (or send empty list)
2. **Partial submit**: send specific `submissions`

### Request body (partial example)

```json
{
  "submissions": [
    {
      "submission_id": 25348,
      "maker_remarks": "Rectified and rechecked",
      "maker_media_base64": "<base64_without_data_url>"
    }
  ]
}
```

### First full submit signature rule

`maker_signature_base64` is required only when all conditions are true:

- Maker is doing first full forward submit (no reject rework touched)
- No maker-pending rows remain after this submit
- Checklist has no existing maker signature

Example:

```json
{
  "submissions": [ ... ],
  "maker_signature_base64": "<base64_png>"
}
```

### Important validations

- Only current assignee can submit.
- For `photo_required` questions, maker photo is mandatory before forward move.
- Invalid signature/photo payload returns `400`.

### Result

- Submissions move to:
  - `pending_supervisor` (if next role is Supervisor), or
  - `pending_checker` (if next role is Checker)
- If maker queue is empty, current assignee advances.

---

## 6) Approve (Supervisor / Checker)

### Endpoint

- `POST /api/safety/checklists/{id}/approve/`

### Common rules

- Only current assignee can approve.
- Role is resolved from workflow assignment at current step.

### 6.1 Supervisor approve payload (example)

```json
{
  "submissions": [
    {
      "submission_id": 25348,
      "answer": "yes",
      "supervisor_remarks": "Checked",
      "inspector_media_base64": "<base64_png_optional>"
    }
  ]
}
```

- `answer` supported: `yes | no | na`
- `na` requires `supervisor_remarks`
- `no` marks row rejected and sends flow back to Maker

### 6.2 Checker approve payload (example)

```json
{
  "submissions": [
    {
      "submission_id": 25348,
      "answer": "yes",
      "checker_remarks": "Verified",
      "reviewer_media_base64": "<base64_png_optional>"
    }
  ],
  "checker_signature_base64": "<base64_png_when_final_completion>"
}
```

- `na` requires `checker_remarks`
- When all submissions become `completed`, checker signature is mandatory
- On final completion: checklist status becomes `completed`

---

## 7) Reject (Supervisor / Checker)

### Endpoint

- `POST /api/safety/checklists/{id}/reject/`

### Request format

Either provide:

- `submission_ids: [id1, id2]`

or:

- `rejections: [{submission_id, remarks, reviewer_media_base64?, inspector_media_base64?}]`

Example:

```json
{
  "remarks": "Needs correction",
  "submission_ids": [25348],
  "rejections": [
    {
      "submission_id": 25348,
      "remarks": "Wrong barricading",
      "reviewer_media_base64": "<base64_png_optional>"
    }
  ]
}
```

### Behavior

- If current role `SUPERVISOR`: rows set to `rejected_by_supervisor`
- If current role `CHECKER`: rows set to `rejected_by_checker`
- Current assignee is moved back to Maker.

---

## 8) Report Download (after completion)

### Endpoint

- `GET /api/safety/checklists/{id}/report/`

### Rules

- Allowed only when checklist status is `completed`.
- Returns `application/pdf`.
- Includes signatures:
  - left: Maker signature (`Checked By`)
  - right: Checker signature (`Verified By`)

---

## Status and Submission State Reference

### Checklist status

- `not_started`
- `in_progress`
- `completed`

### Submission statuses used in flow

- Maker bucket: `created`, `Pending for Maker`, `rejected_by_checker`, `rejected_by_supervisor`
- Forward buckets: `pending_supervisor`, `pending_checker`
- Final: `completed`

---

## Typical End-to-End API Sequence

1. Create template (once) -> `POST /safety/templates/`
2. Create checklist instance -> `POST /safety/checklists/`
3. Initializer starts checklist (if applicable) -> `POST /safety/checklists/{id}/initialize/`
4. Maker submits -> `POST /safety/checklists/{id}/submit/`
5. Supervisor approves/rejects -> `POST /safety/checklists/{id}/approve/` or `/reject/`
6. Checker approves/rejects -> `POST /safety/checklists/{id}/approve/` or `/reject/`
7. On final checker completion, checklist becomes `completed`
8. Download report -> `GET /safety/checklists/{id}/report/`

---

## Error Response Pattern

Common error shape:

```json
{
  "detail": "Human readable message"
}
```

Validation errors may return field-wise keys when applicable.

