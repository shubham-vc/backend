# Initializer & Supervisor Backend – Structure & To-Do Plan

## 1. User Roles & Access Summary

| Role | Access | Flow Behavior |
|------|--------|---------------|
| **Initializer** | When first in safety checklist movement flow. Admin/Manager creates checklist. | Sees `not_started` checklists. Clicks "Initialize" → status `not_started` → `in_progress`, items `not_started` → `pending_for_inspector`. Can view checklist questions. Then goes to next defined user. |
| **Supervisor** | When in movement flow (after Maker, before Checker). | Same as Checker (approves items, answers Yes/No). **After Supervisor approves all** → always goes to **Checker** for final verification. Checker has higher priority. |
| **Checker** | Final verification step. | Approves/rejects. On approve → `completed`. |
| **Maker** | Fills items, submits. | Fills → Submit → Supervisor (if in flow) or Checker (if no supervisor). |

---

## 2. Flow Diagrams

### 2.1 Checklist Creation & Initial Status

```
Admin/Manager creates checklist with movement assignments
    │
    ├── If INITIALIZER is first in movement
    │       → checklist.status = "not_started"
    │       → items.status = "not_started"
    │       → Initializer sees it, clicks Initialize → in_progress
    │
    └── If INITIALIZER not in movement (or not first)
            → checklist.status = "in_progress"
            → items go to first assignee (Maker/Checker/etc.)
```

### 2.2 Item Flow (after checklist is in_progress)

```
Maker submits
    │
    ├── If Supervisor in flow
    │       → pending_for_supervisor → Supervisor
    │       → Supervisor approves all → pending_checker → Checker (final)
    │       → Checker approves → completed
    │
    └── If no Supervisor (skip_supervisory)
            → pending_checker → Checker
            → Checker approves → completed
```

---

## 3. Current Backend State

### 3.1 User Service (`user_service/accounts/`)

| Item | Location | Current State |
|------|----------|---------------|
| Role choices | `models.py` L10-21 | `USER_ROLE_CHOICES` has typo: `'Intializer'` (not `INITIALIZER`) |
| UserAccessRole | `models.py` | Links user_access to role |
| user-role-for-project API | `views.py` | Returns single role per user+project (used by Checklist service) |

### 3.2 Checklist Service – Initializer

| Item | Location | Current State |
|------|----------|---------------|
| Role routing | `views.py` L1351 | `role == "Intializer"` (case-sensitive, typo) |
| handle_intializer | `views.py` L1366-1428 | Filters `status=not_started`, uses user-access for location |
| IntializeChechklistView | `views.py` L14333 | POST `start-checklist/<id>/`: not_started → in_progress, items → pending_for_inspector |
| Duplicate logic | `roles_view.py`, `sexy.py` | Same handlers with same typo |

### 3.3 Checklist Service – Supervisor

| Item | Location | Current State |
|------|----------|---------------|
| handle_supervisor | `views.py` L1481-1533 | Uses `ROLE_STATUS_MAP["supervisor"]`, filters by `pending_for_supervisor` |
| VerifyChecklistItemForCheckerNSupervisorAPIView | `views.py`, `roles_view.py` | Shared Checker+Supervisor; on approve → `pending_checker` (Checker gets it) ✓ |
| skip_supervisory | Project flag | When true, supervisor sees empty; Maker goes straight to Checker |

### 3.4 Safety Checklist Creation

| Item | Location | Current State |
|------|----------|---------------|
| SafetyChecklistCreateSerializer.create | `serializers.py` L829-926 | **Always** sets `status="in_progress"` – does NOT check if INITIALIZER is first |
| SafetyChecklistWorkflowAssignment | Created from `movement_assignments` | Roles: INITIALIZER, MAKER, CHECKER, SUPERVISOR |
| First assignee | SafetyChecklistCurrentAssignee | First in sorted_assignments – no special handling for INITIALIZER |

---

## 4. Gaps & Required Changes

### 4.1 Role Case / Typo Consistency

- **User Service**: Uses `'Intializer'` in `USER_ROLE_CHOICES`.
- **Checklist Service**: Uses `role == "Intializer"` and `role_upper == "INTIALIZER"` in analytics.
- **Backend returns**: May send `"INTIALIZER"` (typo) in `USER_DATA.roles`.
- **Fix**: Normalize role comparison (case-insensitive, accept both `INITIALIZER` and `INTIALIZER`) in Checklist service. Optionally fix User Service typo with migration.

### 4.2 Safety Checklist Creation – Initial Status

- **Current**: `status="in_progress"` always.
- **Required**: If first role in `movement_assignments` is `INITIALIZER` → `status="not_started"`, items `status="not_started"`. Else → `status="in_progress"`.
- **File**: `serializers.py` → `SafetyChecklistCreateSerializer.create`.

### 4.3 Safety Checklist Creation – Item/Submission Status

- **Current**: Items created with `status="not_started"`, submissions `"Pending for Maker"`.
- **Required**: When INITIALIZER is first:
  - Items: `not_started` (correct).
  - Submissions: Either defer creation until after Initialize, or use a neutral status; on Initialize, items → `pending_for_inspector` (which creates/updates submissions for Maker flow).
- **Clarification**: `IntializeChechklistView` sets items to `pending_for_inspector`. If items start as `not_started` with no submissions, the Initialize view already handles this. Need to ensure safety creation does NOT create `"Pending for Maker"` submissions when first step is INITIALIZER (or ensure Initialize creates them correctly).

### 4.4 Initializer Visibility for Safety Checklists

- **Current**: `handle_intializer` uses `get_checklists_of_current_stage` and filters `status=not_started`.
- **Gap**: Confirm `get_checklists_of_current_stage` includes safety checklists (`safety_template_id` set). Some legacy code filters `safety_template_id__isnull=True` – ensure Initializer view does NOT exclude safety checklists.

### 4.5 Supervisor → Checker Flow

- **Status**: Already correct. Supervisor approve → `pending_checker` → Checker.
- **No backend change needed** for this flow.

---

## 5. To-Do Checklist

### Phase 1: Role & Typo Normalization

- [ ] **1.1** Add a shared `normalize_role()` helper in Checklist service (or a small utils module) that maps `INTIALIZER`/`Intializer`/`initializer` → `"initializer"`, `SUPERVISOR`/`supervisor` → `"supervisor"`, etc.
- [ ] **1.2** Update role routing in `views.py` (and `roles_view.py`, `sexy.py` if still used) to use normalized comparison: accept both `INITIALIZER` and `INTIALIZER`.
- [ ] **1.3** (Optional) User Service: Fix `USER_ROLE_CHOICES` typo `Intializer` → `INITIALIZER` with migration + update all references. Or keep typo and rely on normalization in Checklist service.

### Phase 2: Safety Checklist Creation

- [ ] **2.1** In `SafetyChecklistCreateSerializer.create`:
  - Check if first assignment role is `INITIALIZER` (case-insensitive).
  - If yes: `checklist.status = "not_started"`, create items with `status="not_started"`, and either:
    - Do NOT create submissions yet, OR
    - Create submissions with a neutral status that Initialize will overwrite.
  - If no: Keep current behavior (`status="in_progress"`, items + submissions as now).
- [ ] **2.2** Ensure `IntializeChechklistView` works for safety checklists (it uses `Checklist.objects.get(id=checklist_id, status="not_started")` – no `safety_template_id` filter, so it should work).
- [ ] **2.3** When first role is INITIALIZER, do NOT set `SafetyChecklistCurrentAssignee` to first user until after Initialize (or set it to initializer user – they "have" it until they initialize). Clarify product requirement.

### Phase 3: Initializer List Endpoint

- [ ] **3.1** Verify `get_checklists_of_current_stage` and `handle_intializer` include safety checklists (`safety_template_id` not null). Remove or adjust any `safety_template_id__isnull=True` filter in initializer path.
- [ ] **3.2** Ensure Initializer can view checklist questions (read-only) before Initialize. Check if `get_checklist` / detail endpoint allows Initializer role.

### Phase 4: Supervisor (Verification Only)

- [ ] **4.1** Confirm `VerifyChecklistItemForCheckerNSupervisorAPIView` correctly routes Supervisor-approve → `pending_checker` and Checker sees those items. (Already implemented per codebase.)
- [ ] **4.2** Document `skip_supervisory` behavior for projects that bypass supervisor.

### Phase 5: Testing & Edge Cases

- [ ] **5.1** Test: Create safety checklist with INITIALIZER first → status `not_started`, Initializer sees it, Initialize → `in_progress`.
- [ ] **5.2** Test: Create safety checklist without INITIALIZER → status `in_progress`, first assignee (Maker/Checker) sees it.
- [ ] **5.3** Test: Supervisor approve all → Checker gets for final verification → approve → completed.
- [ ] **5.4** Test: Roles `INTIALIZER`, `Intializer`, `intializer` all resolve to Initializer dashboard.

---

## 6. File Reference Summary

| Service | File | Purpose |
|---------|------|---------|
| user_service | `accounts/models.py` | USER_ROLE_CHOICES, UserAccessRole |
| user_service | `accounts/views.py` | user-role-for-project API |
| Checklist | `checklists/views.py` | Role routing, handle_intializer, handle_supervisor, IntializeChechklistView |
| Checklist | `checklists/roles_view.py` | Duplicate role handlers |
| Checklist | `checklists/sexy.py` | Alternate role handlers (safety?) |
| Checklist | `checklists/serializers.py` | SafetyChecklistCreateSerializer |
| Checklist | `checklists/models.py` | Checklist, ChecklistItem, ChecklistItemSubmission, SafetyWorkflowStep, SafetyChecklistWorkflowAssignment |

---

## 7. Suggested Implementation Order

1. **Phase 1** (role normalization) – avoids case/typo issues.
2. **Phase 2** (safety creation – initial status) – core behavior change.
3. **Phase 3** (initializer visibility) – ensures initializer sees safety checklists.
4. **Phase 4** – verification only.
5. **Phase 5** – end-to-end tests.
