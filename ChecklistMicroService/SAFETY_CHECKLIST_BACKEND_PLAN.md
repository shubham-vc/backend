# Safety Checklist – Backend Structure Plan

## Overview

| Actor | Action |
|-------|--------|
| **Admin** | Safety Setup – creates formats/templates (SafetyChecklistTemplate) via wizard |
| **Manager** | Creates live checklists from templates, assigns users, defines movement flow |
| **Initializer / Maker / Checker / Supervisor** | Execute checklist, submit, approve/reject |

---

## Current State (What Exists)

### 1. Safety Domain (Admin)

- **SafetyChecklistTemplate** – format with questions, report config, logo
- **SafetyTemplateQuestion** – questions blueprint
- **SafetyWorkflowTemplate** + **SafetyWorkflowStep** – role-based workflow (INITIALIZER, MAKER, CHECKER, SUPERVISOR) with `assignment_rules` JSON

### 2. Legacy Checklist Domain

- **Checklist** – live instance (project_id, flat_id, purpose_id, stage_id, category, assigned_checker_id)
- **ChecklistItem** – items with status (pending_for_maker, pending_checker, completed, etc.)
- **ChecklistItemSubmission** – maker_id, checker_id, status, maker_remarks, checker_remarks, etc.
- Role API: `user-role-for-project/?user_id=&project_id=` → Intializer, Supervisor, Checker, Maker, Manager, Client
- Endpoints: `Transafer-Rule-getchchklist/`, `create/unit-chechklist/`, `mark-as-done-maker/`, `Decsion-makeing-forSuer-Inspector/`

### 3. CreateSafetyInspection.jsx (Manager UI)

- Category, Format, Title
- Questions (with photo_required)
- **Checklist Movement** – Assign To 1, 2, 3… (user dropdowns); manager can add more
- Payload: `{ category, format, title, questions, movement_users: [user_id1, user_id2, ...] }`

---

## Proposed Backend Structure

### Option A: Extend Existing Checklist (Recommended for faster integration)

Use existing `Checklist` + `ChecklistItem` + `ChecklistItemSubmission`, add safety-specific fields and workflow tables.

### Option B: Dedicated Safety Checklist Instance

New `SafetyChecklistInstance` model for safety-only flow, cleaner separation but more duplication.

**Recommendation: Option A** – reuse Checklist ecosystem, add `safety_template_id` and workflow assignment tables.

---

## Models Plan (Option A)

### 1. Extend `Checklist` model

```python
# Add to Checklist
safety_template_id = models.IntegerField(null=True, blank=True)  # FK to SafetyChecklistTemplate
```

- If `safety_template_id` is set → safety checklist; else legacy checklist.
- Reuse `assigned_checker_id` for checker assignment (or extend via new assignment table).

### 2. New: `SafetyChecklistWorkflowAssignment`

Defines who receives the checklist at each step (manager-defined movement).

```python
class SafetyChecklistWorkflowAssignment(models.Model):
    checklist = models.ForeignKey(Checklist, on_delete=models.CASCADE, related_name="safety_workflow_assignments")
    order_index = models.PositiveIntegerField()  # 1 = first receiver, 2 = second, etc.
    role = models.CharField(max_length=32)  # INITIALIZER, MAKER, CHECKER, SUPERVISOR
    user_id = models.IntegerField()  # User from Users microservice
    user_name = models.CharField(max_length=255, blank=True)  # Cached for display
```

- Manager creates checklist and adds N assignments (Assign To 1, 2, 3…).
- Flow: Initializer → Assign 1 → Assign 2 → … (or role-based routing).

### 3. New: `SafetyChecklistCurrentAssignee` (optional, for simpler queries)

```python
class SafetyChecklistCurrentAssignee(models.Model):
    checklist = models.OneToOneField(Checklist, on_delete=models.CASCADE, related_name="safety_current_assignee")
    user_id = models.IntegerField()
    step_index = models.PositiveIntegerField()
    assigned_at = models.DateTimeField(auto_now_add=True)
```

- Tracks who currently “has” the checklist.
- Update on submit/approve/reject.

### 4. Reuse `ChecklistItemSubmission` statuses

- `pending_for_maker` – assigned to Maker
- `pending_checker` – assigned to Checker
- `rejected_by_checker` – back to Maker
- `rejected_by_supervisor` – back to Maker
- `completed` – done

---

## Serializers Plan

### 1. `SafetyChecklistCreateSerializer` (Manager creates)

```python
# Input
{
  "template_id": 1,
  "project_id": 145,
  "org_id": 188,
  "title": "Air Compressor Inspection",
  "movement_assignments": [
    {"order_index": 1, "role": "INITIALIZER", "user_id": 10},
    {"order_index": 2, "role": "MAKER", "user_id": 11},
    {"order_index": 3, "role": "CHECKER", "user_id": 12}
  ]
}
```

- Validates template exists, project/org match.
- Creates Checklist + ChecklistItems from SafetyTemplateQuestion.
- Creates SafetyChecklistWorkflowAssignment rows.
- Sets `assigned_checker_id` = first CHECKER in movement (or first assignee).

### 2. `SafetyChecklistListSerializer`

- List checklists for manager (by project/org) with template title, status, current assignee.

### 3. `SafetyChecklistDetailSerializer`

- Full checklist + items + submissions + workflow assignments + current assignee.

---

## Views / API Plan

### 1. Safety Checklist Creation (Manager only)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/safety/checklists/` | Create checklist from template, set movement |

- Permission: Manager role (from `user-role-for-project`).
- Creates Checklist, ChecklistItems, SafetyChecklistWorkflowAssignment.
- Optionally creates ChecklistItemSubmission for each item (status=created or pending_for_maker).

### 2. Safety Checklist Listing

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/safety/checklists/` | List safety checklists (manager: all in project; others: assigned to me) |

- Filters: `project_id`, `org_id`, `status`, `assigned_to_me`.

### 3. Checklist Movement (Submit / Approve / Reject)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/safety/checklists/{id}/submit/` | Maker submits items |
| POST | `/safety/checklists/{id}/approve/` | Checker approves |
| POST | `/safety/checklists/{id}/reject/` | Checker rejects (with remarks) |

- Logic:
  - On submit: move to next assignee in SafetyChecklistWorkflowAssignment (or Checker if maker done).
  - On approve: move to next step or mark completed.
  - On reject: set status `rejected_by_checker`, assign back to Maker (user_id from workflow).

### 4. Users by Role (for Manager dropdown)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/users/users-by-project-role/?project_id=&role=` | Users for project with given role |

- Use existing Users microservice or add proxy in ChecklistMicroService.
- Roles: INITIALIZER, MAKER, CHECKER, SUPERVISOR.

---

## Checklist Movement Flow (Logic)

1. **Manager creates checklist**
   - Defines movement: [Initializer, Maker1, Checker1] (or more users per step).
2. **Initializer** starts checklist
   - Status → in_progress.
   - First assignee (or Initializer) gets it.
3. **Maker** fills items, submits
   - Submissions status → `pending_checker`.
   - Current assignee → Checker.
   - Notify Checker.
4. **Checker** reviews
   - **Approve** → next step or completed; notify next assignee.
   - **Reject** → submissions status → `rejected_by_checker`; assign back to Maker; notify Maker.
5. **Supervisor** (if in flow)
   - Same approve/reject pattern.

---

## Migration Plan

1. **Migration 1**: Add `safety_template_id` to Checklist, create `SafetyChecklistWorkflowAssignment`.
2. **Migration 2** (optional): Create `SafetyChecklistCurrentAssignee` if needed for performance.
3. **API**: Implement POST `/safety/checklists/`, GET `/safety/checklists/`, submit/approve/reject endpoints.
4. **Integration**: Wire CreateSafetyInspection.jsx to new APIs; fetch users by role for movement dropdowns.

---

## Files to Modify / Create

| File | Action |
|------|--------|
| `checklists/models.py` | Add SafetyChecklistWorkflowAssignment; add safety_template_id to Checklist |
| `checklists/serializers.py` | Add SafetyChecklistCreateSerializer, SafetyChecklistListSerializer |
| `checklists/views.py` | Add SafetyChecklistViewSet, submit/approve/reject actions |
| `checklists/urls.py` | Register `safety/checklists/` routes |
| `checklists/migrations/` | New migration for new model and Checklist field |

---

## User Roles (from existing system)

- **Intializer** – starts checklist
- **Maker** – fills items, submits
- **Checker** – reviews, approves/rejects
- **Supervisor** – final review (optional)
- **Manager** – creates checklists, assigns users, defines flow
- **Client** – view-only (with Manager)

Role resolved via: `GET /users/user-role-for-project/?user_id=&project_id=`.

---

## Next Steps

1. Create migrations for new model and Checklist field.
2. Implement serializers and views.
3. Add users-by-role API (or integrate existing Users API).
4. Update CreateSafetyInspection.jsx to call new APIs with real users and movement data.
