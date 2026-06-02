# checklists/notifications.py

import logging
import requests
from functools import lru_cache

from django.conf import settings
from django.core.cache import cache  # 👈 for de-dup
from .fcm import send_to_token

log = logging.getLogger(__name__)


# -------------------------------------------------------------------
# USER SERVICE – DEVICES / TOKENS
# -------------------------------------------------------------------
def _build_user_devices_url() -> str | None:
    """
    Build URL to fetch FCM tokens for a user.

    Priority:
      1) USER_DEVICES_URL (full URL)
      2) USERS_BASE_URL + /devices.json
    """
    base = getattr(settings, "USER_DEVICES_URL", "").strip()
    if base:
        # remove trailing ? or & if accidentally added
        return base.rstrip("?&")

    base = getattr(settings, "USERS_BASE_URL", "").strip()
    if not base:
        return None

    return base.rstrip("/") + "/devices.json"


def _get_user_tokens(user_id: int) -> list[str]:
    """
    Call User service to get active FCM tokens for a user.
    """
    url = _build_user_devices_url()
    if not url:
        log.error("USER_DEVICES_URL/USERS_BASE_URL not configured in Checklist service.")
        return []

    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
    if not internal_token:
        log.error("USERS_SERVICE_TOKEN not configured in Checklist service.")
        return []

    try:
        resp = requests.get(
            url,
            params={"user_id": user_id},
            headers={"X-Internal-Service-Token": internal_token},
            timeout=5,
        )
    except Exception as e:
        log.exception("Error calling User service /devices.json: %s", e)
        return []

    if resp.status_code != 200:
        log.error(
            "DeviceList failed: status=%s body=%s",
            resp.status_code,
            resp.text[:500],
        )
        return []

    data = resp.json() or {}
    tokens = data.get("tokens") or []

    # De-duplicate tokens (same token baar-baar na jaye)
    tokens = list(dict.fromkeys(tokens))

    return tokens


def notify_user(user_id: int, title: str, body: str, data: dict | None = None):
    """
    Send FCM push to all active devices of a given user.
    """
    log.warning("📦 NOTIFY_USER ENTER | user_id=%s title=%s", user_id, title)

    tokens = _get_user_tokens(user_id)
    if not tokens:
        log.info("No active FCM tokens for user_id=%s", user_id)
        return

    payload = data or {}
    for t in tokens:
        log.warning("📦 NOTIFY_USER | sending to token=%s...", t[:15])
        result = send_to_token(t, title=title, body=body, data=payload)
        if "error" in result:
            log.warning("FCM error for user %s token %s: %s", user_id, t, result["error"])
        else:
            log.info("FCM ok for user %s token %s: %s", user_id, t, result["result"])


# -------------------------------------------------------------------
# PROJECTS SERVICE – URL HELPERS
# -------------------------------------------------------------------
def _build_projects_urls():
    """
    Normalize PROJECTS_BASE_URL and build concrete endpoints.

    Supported PROJECTS_BASE_URL examples:
      - https://konstruct.world
      - https://konstruct.world/
      - https://konstruct.world/projects
      - https://konstruct.world/projects/
      - https://konstruct.world/projects/stages
    """
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None, None, None

    base = base.rstrip("/")

    if base.endswith("/projects/stages"):
        # e.g. https://konstruct.world/projects/stages
        stages_url = base + "/"  # ensure trailing slash
        projects_root = base.rsplit("/stages", 1)[0]
    elif base.endswith("/projects"):
        # e.g. https://konstruct.world/projects
        projects_root = base
        stages_url = projects_root + "/stages/"
    else:
        # e.g. https://konstruct.world
        projects_root = base + "/projects"
        stages_url = projects_root + "/stages/"

    # For flat number we use levels-with-flats/<project_id>/
    levels_with_flats_root = projects_root + "/levels-with-flats/"

    return projects_root, stages_url, levels_with_flats_root


# -------------------------------------------------------------------
# PROJECTS SERVICE – STAGE NAME & FLAT NUMBER
# -------------------------------------------------------------------
@lru_cache(maxsize=512)
def _get_stage_name(project_id: int, stage_id: int) -> str | None:
    """
    Fetch stage name from Projects service for a given project & stage.

    Uses: GET {projects_root}/stages/?project_id=<id>
      Example: https://konstruct.world/projects/stages/?project_id=109
    """
    _, stages_url, _ = _build_projects_urls()
    if not stages_url:
        return None

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        log.warning(
            "Stage lookup call | url=%s project=%s stage=%s",
            stages_url,
            project_id,
            stage_id,
        )
        resp = requests.get(
            stages_url,
            params={"project_id": project_id},
            headers=headers,
            timeout=5,
        )
    except Exception as e:
        log.exception("Error fetching stages from Projects service: %s", e)
        return None

    if resp.status_code != 200:
        log.error(
            "Stage list failed: status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return None

    try:
        raw = resp.json() or []
    except Exception:
        log.exception("Error parsing stages JSON")
        return None

    # Handle both list and dict({"results": [...]}) style
    if isinstance(raw, dict):
        stages = (
            raw.get("results")
            or raw.get("data")
            or raw.get("stages")
            or []
        )
    else:
        stages = raw

    for s in stages:
        try:
            sid = int(s.get("id"))
        except (TypeError, ValueError):
            continue

        if sid == int(stage_id):
            name = s.get("name")
            log.warning(
                "Stage lookup OK: project=%s stage_id=%s name=%s",
                project_id,
                stage_id,
                name,
            )
            return name

    log.warning("Stage id %s not found for project %s", stage_id, project_id)
    return None


@lru_cache(maxsize=2048)
def _get_flat_number(project_id: int, flat_id: int) -> str | None:
    """
    Fetch flat number from Projects service based on flat_id.

    Here we call:
      GET {projects_root}/levels-with-flats/<project_id>/

    and then search inside the nested "flats" array to find matching flat_id.

    Example:
      GET https://konstruct.world/projects/levels-with-flats/109/
    """
    _, _, levels_root = _build_projects_urls()
    if not levels_root:
        return None

    url = f"{levels_root.rstrip('/')}/{project_id}/"

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        log.warning(
            "Flat lookup call | url=%s project=%s flat=%s",
            url,
            project_id,
            flat_id,
        )
        resp = requests.get(
            url,
            headers=headers,
            timeout=5,
        )
    except Exception as e:
        log.exception("Error fetching levels-with-flats from Projects service: %s", e)
        return None

    if resp.status_code != 200:
        log.error(
            "levels-with-flats failed: status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return None

    try:
        raw = resp.json() or []
    except Exception:
        log.exception("Error parsing levels-with-flats JSON")
        return None

    # Handle both list and dict({"results": [...]}) style
    if isinstance(raw, dict):
        levels = (
            raw.get("results")
            or raw.get("data")
            or raw.get("levels")
            or []
        )
    else:
        levels = raw

    target_flat_id = int(flat_id)
    for level in levels:
        for flat in level.get("flats") or []:
            try:
                fid = int(flat.get("id"))
            except (TypeError, ValueError):
                continue

            if fid == target_flat_id:
                flat_number = flat.get("number") or flat.get("flat_number")
                if flat_number:
                    log.warning(
                        "Flat lookup OK: project=%s flat_id=%s number=%s",
                        project_id,
                        flat_id,
                        flat_number,
                    )
                    return flat_number

    log.warning(
        "Flat id %s not found in levels-with-flats for project %s",
        flat_id,
        project_id,
    )
    return None


# -------------------------------------------------------------------
# USER SERVICE – ROLE LOOKUP
# -------------------------------------------------------------------
def _get_role_user_ids_for_location(project_id, flat_id=None, role_code="CHECKER"):
    """
    Ask User service for user IDs for a given project + (optional) flat + role.

    We call:
      GET {USERS_BASE_URL}/internal/user-access-by-role/
        ?project_id=...
        &flat_id=...
        &role=CHECKER / INITIALIZER / etc.
    """
    base = getattr(settings, "USERS_BASE_URL", "").strip()
    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
    if not base or not internal_token:
        log.error("USERS_BASE_URL/USERS_SERVICE_TOKEN not configured.")
        return []

    url = base.rstrip("/") + "/internal/user-access-by-role/"

    params = {
        "project_id": project_id,
        "role": role_code,
    }
    if flat_id:
        params["flat_id"] = flat_id

    headers = {
        "X-Internal-Service-Token": internal_token,
        "Authorization": f"Token {internal_token}",
    }

    try:
        log.warning("🔍 ROLE-LOOKUP | url=%s params=%s", url, params)
        resp = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=5,
        )
        log.warning(
            "🔍 ROLE-LOOKUP | status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
    except Exception as e:
        log.exception("Error calling user-access-by-role: %s", e)
        return []

    if resp.status_code != 200:
        log.error(
            "user-access-by-role failed: status=%s body=%s",
            resp.status_code,
            resp.text[:500],
        )
        return []

    data = resp.json() or []

    if isinstance(data, dict):
        rows = data.get("results") or data.get("data") or []
    else:
        rows = data

    user_ids = []
    for row in rows:
        uid = (
            row.get("user_id")
            or row.get("user")
            or row.get("id")
        )
        if uid:
            user_ids.append(uid)

    # De-duplicate user IDs (same user multiple rows → single notification)
    user_ids = list(dict.fromkeys(user_ids))

    log.warning(
        "🔍 ROLE-LOOKUP | role=%s project=%s flat=%s → user_ids=%s",
        role_code,
        project_id,
        flat_id,
        user_ids,
    )
    return user_ids


# -------------------------------------------------------------------
# DEDUP FOR CHECKLIST → CHECKER NOTIFICATIONS
# -------------------------------------------------------------------
CHECKLIST_INIT_DEDUP_TTL = 30  # seconds

def _should_send_checklist_init(project_id, flat_id, stage_id, user_id) -> bool:
    """
    Return True only the FIRST time within TTL for this
    (project, flat, stage, user) combination.

    Prevents spam when multiple checklists for same flat+stage are
    initialized together.
    """
    key = f"chkinit:{project_id}:{flat_id}:{stage_id}:{user_id}"
    try:
        # cache.add returns True only if key was NOT present before
        return cache.add(key, 1, CHECKLIST_INIT_DEDUP_TTL)
    except Exception:
        # Cache misconfigured? don't block notifications.
        return True


# -------------------------------------------------------------------
# 1) INITIALIZER → CHECKER notification
# -------------------------------------------------------------------
def notify_checkers_on_checklist_initialized(
    *,
    project_id,
    flat_id,
    stage_id,
    checklist_id,
):
    """
    When an INITIALIZER changes a checklist from NOT_STARTED → IN_PROGRESS,
    this function is called from the model signal and notifies all CHECKERs.
    """
    log.warning(
        "📣 NOTIFY CHECKERS ENTER | project=%s flat=%s stage=%s checklist=%s",
        project_id,
        flat_id,
        stage_id,
        checklist_id,
    )

    checker_ids = _get_role_user_ids_for_location(
        project_id,
        flat_id,
        role_code="CHECKER",
    )

    if not checker_ids:
        log.warning(
            "📣 NOTIFY CHECKERS | NO USERS FOUND for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # Human-readable labels
    flat_number = _get_flat_number(project_id, flat_id) or f"#{flat_id}"
    stage_name = _get_stage_name(project_id, stage_id) or f"Stage #{stage_id}"

    flat_label = f"Flat {flat_number}"
    stage_label = stage_name

    title = "New checklist started"
    body = f"{flat_label} – {stage_label} checklist has been started."

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,
        "stage_id": stage_id,
        "stage_name": stage_name,
        "checklist_id": checklist_id,
    }

    for uid in checker_ids:
        # 🔁 De-dup per user+flat+stage
        if not _should_send_checklist_init(project_id, flat_id, stage_id, uid):
            log.warning(
                "📣 SKIP DUP CHECKLIST_INIT | user_id=%s flat=%s stage=%s",
                uid,
                flat_label,
                stage_label,
            )
            continue

        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s",
            uid,
            flat_label,
            stage_label,
        )
        notify_user(uid, title, body, data)


# -------------------------------------------------------------------
# 2) NEW STAGE → INITIALIZER notification
# -------------------------------------------------------------------
def notify_initializers_on_new_stage_started(
    *,
    project_id,
    flat_id=None,
    zone_id=None,
    room_id=None,
    stage_id=None,
    phase_id=None,
):
    """
    Called from StageHistory.post_save when a new stage becomes current
    (status='started' & is_current=True).

    It notifies all INITIALIZER users that they need to initialize
    the checklist for the next stage.
    """
    initializer_ids = _get_role_user_ids_for_location(
        project_id,
        flat_id,
        role_code="INITIALIZER",
    )
    if not initializer_ids:
        log.info(
            "No initializer users found for project=%s flat=%s",
            project_id,
            flat_id,
        )
        return

    # Human readable location
    loc_parts = []

    flat_number = None
    if flat_id:
        flat_number = _get_flat_number(project_id, flat_id)
        if flat_number:
            loc_parts.append(f"Flat {flat_number}")
        else:
            loc_parts.append(f"Flat #{flat_id}")

    if room_id:
        loc_parts.append(f"Room #{room_id}")
    if zone_id:
        loc_parts.append(f"Zone #{zone_id}")

    loc_text = " – ".join(loc_parts) if loc_parts else f"Project #{project_id}"

    # Human readable stage
    stage_name = None
    if stage_id is not None:
        stage_name = _get_stage_name(project_id, stage_id)

    title = "Next stage checklist ready"

    if stage_name:
        body = f"Please initialize the checklist for {stage_name} at {loc_text}."
    else:
        body = f"Please initialize the checklist for stage ID {stage_id} at {loc_text}."

    data = {
        "type": "new_stage_checklist",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,
        "zone_id": zone_id,
        "room_id": room_id,
        "stage_id": stage_id,
        "stage_name": stage_name,
        "phase_id": phase_id,
    }

    for uid in initializer_ids:
        log.warning(
            "📣 NOTIFY INITIALIZER | sending to user_id=%s loc=%s stage=%s",
            uid,
            loc_text,
            stage_name or stage_id,
        )
        notify_user(uid, title, body, data)
