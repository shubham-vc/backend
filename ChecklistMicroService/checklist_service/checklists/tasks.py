# checklists/tasks.py
from celery import shared_task
from django.conf import settings
import logging
import requests
import json

from .fcm import send_to_token

log = logging.getLogger(__name__)


# -------------------------------------------------------------------
# Helpers: service auth + device tokens
# -------------------------------------------------------------------
def _bearer_headers() -> dict:
    """
    Shared bearer header for internal service-to-service calls.
    Uses USERS_SERVICE_TOKEN from checklist_service settings / .env
    """
    token = getattr(settings, "USERS_SERVICE_TOKEN", "") or ""
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _get_tokens_for_user(user_id: int) -> list[str]:
    """
    Fetch FCM tokens for a user from User service /users/devices.json.

    Expected responses:
      A) { "user_id": ..., "count": N, "tokens": ["t1","t2"], "fcm": [...] }
      B) OR legacy: [ { "gcm_key": "..."} , {"token": "..."} ]

    Returns [] on failure (no crash).
    """
    tokens: list[str] = []
    base_url = getattr(settings, "USER_DEVICES_URL", "") or ""
    if not base_url:
        # Not configured yet
        return tokens

    try:
        # User service side: /users/devices.json?user_id=<id>
        # You can set in .env:
        #   USER_DEVICES_URL=https://konstruct.world/users/devices.json?user_id=
        url = f"{base_url}{user_id}"
        resp = requests.get(url, headers=_bearer_headers(), timeout=5)

        if resp.status_code != 200:
            log.warning("Device lookup %s returned %s", resp.url, resp.status_code)
            return tokens

        data = resp.json()

        # New shape: dict with 'tokens' or 'fcm'
        if isinstance(data, dict):
            if isinstance(data.get("tokens"), list):
                tokens.extend([t for t in data["tokens"] if t])
            elif isinstance(data.get("fcm"), list):
                tokens.extend([t for t in data["fcm"] if t])
            return tokens

        # Legacy shape: list of dicts with 'gcm_key' / 'token'
        if isinstance(data, list):
            for row in data:
                if not isinstance(row, dict):
                    continue
                t = row.get("gcm_key") or row.get("token")
                if t:
                    tokens.append(t)

    except Exception as e:
        log.warning("Device lookup failed for user=%s: %s", user_id, e)

    return tokens


# -------------------------------------------------------------------
# Helpers: flat metadata (for showing "Flat 101 • Tower 1 • Floor 1")
# -------------------------------------------------------------------
def _get_flat_meta(flat_id: int | None) -> dict | None:
    """
    Optionally fetch full flat details from another service.

    You can configure in checklist_service/.env:
      FLAT_DETAIL_URL=https://konstruct.world/projects/flats/

    Then this will GET:
      https://konstruct.world/projects/flats/<flat_id>/
    and expect a JSON like either:
      { "flat": { ... } }  or directly { ... }

    If FLAT_DETAIL_URL is not set, this returns None safely.
    """
    if not flat_id:
        return None

    base = getattr(settings, "FLAT_DETAIL_URL", "") or ""
    if not base:
        # Not configured: skip silently
        return None

    try:
        # normalize trailing slash
        if not base.endswith("/"):
            base = base + "/"
        url = f"{base}{flat_id}/"
        resp = requests.get(url, headers=_bearer_headers(), timeout=5)
        if resp.status_code != 200:
            log.warning("Flat meta lookup %s returned %s", resp.url, resp.status_code)
            return None

        data = resp.json() or {}
        # Many APIs wrap under "flat"
        if isinstance(data, dict) and "flat" in data and isinstance(data["flat"], dict):
            return data["flat"]
        if isinstance(data, dict):
            return data
        return None
    except Exception as e:
        log.warning("Flat meta lookup failed for flat=%s: %s", flat_id, e)
        return None


def _flat_label(flat: dict | None, flat_id: int | None) -> str:
    """
    Build a human-readable label from flat details, e.g.
      "mul • Tower 1 • Floor 1 • Flat 101"
    If nothing is available, falls back to "Flat #<id>".
    """
    if not flat and not flat_id:
        return ""

    num = None
    if isinstance(flat, dict):
        num = (
            flat.get("number")
            or flat.get("name")
            or flat.get("flat_no")
            or flat.get("flat_number")
        )

    project_name = (flat or {}).get("project_name")
    building_name = (flat or {}).get("building_name")
    level_name = (flat or {}).get("level_name")
    flattype_name = (flat or {}).get("flattype_name")

    parts: list[str] = []
    if project_name:
        parts.append(str(project_name))
    if building_name:
        parts.append(str(building_name))
    if level_name:
        parts.append(str(level_name))
    if flattype_name:
        parts.append(str(flattype_name))
    if num:
        parts.append(f"Flat {num}")
    elif flat_id:
        parts.append(f"Flat #{flat_id}")

    if not parts and flat_id:
        return f"Flat #{flat_id}"
    return " • ".join(parts)


def _augment_data_with_flat(
    data: dict,
    *,
    flat_id: int | None,
    flat_meta: dict | None,
) -> None:
    """
    Add flat-related info into FCM 'data' payload.

    - data["flat_id"]       -> "<id>"
    - data["flat_label"]    -> "mul • Tower 1 • Floor 1 • Flat 101"
    - data["flat"]          -> JSON string of the full flat object
    """
    if flat_id is not None:
        data["flat_id"] = str(flat_id)

    label = _flat_label(flat_meta, flat_id)
    if label:
        data["flat_label"] = label

    if flat_meta:
        try:
            data["flat"] = json.dumps(flat_meta)
        except Exception:
            # Fallback: best-effort string
            data["flat"] = json.dumps(dict(flat_meta))


# -------------------------------------------------------------------
# Low-level FCM senders (to user / to token)
# -------------------------------------------------------------------
@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def push_to_user_async(
    self,
    user_id: int,
    title: str,
    body: str,
    data: dict | None = None,
) -> dict:
    """
    Look up all device tokens for a user and send FCM.
    Safe if no tokens found.
    """
    toks = _get_tokens_for_user(int(user_id))
    if not toks:
        log.info("No tokens for user_id=%s", user_id)
        return {"result": "no_tokens"}

    results = []
    for t in toks:
        results.append(send_to_token(t, title, body, data or {}))
    return {"sent": results}


@shared_task(bind=True)
def push_to_token_async(
    self,
    token: str,
    title: str,
    body: str,
    data: dict | None = None,
) -> dict:
    return send_to_token(token, title, body, data or {})


# -------------------------------------------------------------------
# (Optional) generic payload helper – kept for future use
# -------------------------------------------------------------------
def _payload(
    ntype: str,
    user_id: int,
    project_id: int,
    record_id: int,
    message: str,
    title: str,
    flat_id: int | None = None,
    flat_meta: dict | None = None,
) -> dict:
    """
    Generic payload builder if you want to re-use later.
    Currently not called by tasks below, but safe to use.
    """
    data = {
        "ntype": ntype,
        "user_id": str(user_id),
        "project_id": str(project_id),
        "record_id": str(record_id),
        "message": message,
    }
    _augment_data_with_flat(data, flat_id=flat_id, flat_meta=flat_meta)
    return {
        "title": title,
        "body": message,
        "data": data,
    }


# -------------------------------------------------------------------
# HIGH-LEVEL TASKS USED BY YOUR FLOW
# -------------------------------------------------------------------

@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def notify_next_role_on_maker_submit(
    self,
    *,
    project_id: int,
    item_id: int,
    submission_id: int,
    next_role: str,
    target_user_id: int | None,
    flat_id: int | None = None,
) -> dict:
    """
    Called after Maker "Done".
    - If supervisor flow ON   -> notify supervisor
    - If skip_super / maker_to_checker -> notify checker

    Now also includes flat info (if flat_id passed).
    """
    flat_meta = _get_flat_meta(flat_id) if flat_id else None

    base_body = f"Item #{item_id} moved to {next_role.title()} review"
    label = _flat_label(flat_meta, flat_id)
    body = f"{label} • {base_body}" if label else base_body

    title = "Checklist Update"

    data: dict = {
        "ntype": "checklist",
        "event": "maker_submit",
        "submission_id": str(submission_id),
        "project_id": str(project_id),
        "item_id": str(item_id),
        "next_role": str(next_role),
    }
    _augment_data_with_flat(data, flat_id=flat_id, flat_meta=flat_meta)

    if target_user_id:
        return push_to_user_async.delay(int(target_user_id), title, body, data)

    # no target id yet — safe no-op (no blast). You can fan-out by role in view if needed.
    return {"result": "no_target_user"}


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def notify_on_checker_decision(
    self,
    *,
    project_id: int,
    item_id: int,
    submission_id: int,
    approved: bool,
    maker_user_id: int | None,
    flat_id: int | None = None,
) -> dict:
    """
    Called after CHECKER decision.
    - If rejected & maker exists -> notify maker
    - If approved              -> (currently no push; can extend later)
    """
    flat_meta = _get_flat_meta(flat_id) if flat_id else None

    base_body = f"Item #{item_id} {'approved' if approved else 'sent back to Maker'}"
    label = _flat_label(flat_meta, flat_id)
    body = f"{label} • {base_body}" if label else base_body

    title = "Checklist Checked"
    data: dict = {
        "ntype": "checklist",
        "event": "checker_decision",
        "approved": str(approved).lower(),
        "submission_id": str(submission_id),
        "project_id": str(project_id),
        "item_id": str(item_id),
    }
    _augment_data_with_flat(data, flat_id=flat_id, flat_meta=flat_meta)

    if not approved and maker_user_id:
        return push_to_user_async.delay(int(maker_user_id), title, body, data)

    return {"result": "no_target_needed"}


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def notify_on_supervisor_decision(
    self,
    *,
    project_id: int,
    item_id: int,
    submission_id: int,
    approved: bool,
    checker_user_id: int | None,
    maker_user_id: int | None,
    flat_id: int | None = None,
) -> dict:
    """
    Called after SUPERVISOR decision.
      - If approved and checker_user_id  -> notify Checker (ready for inspection)
      - If rejected and maker_user_id    -> notify Maker
    """
    flat_meta = _get_flat_meta(flat_id) if flat_id else None

    title = "Supervisor Decision"
    if approved:
        base_body = f"Item #{item_id} ready for Inspection (Checker)"
        event = "supervisor_ok"
    else:
        base_body = f"Item #{item_id} needs rework (Maker)"
        event = "supervisor_reject"

    label = _flat_label(flat_meta, flat_id)
    body = f"{label} • {base_body}" if label else base_body

    data: dict = {
        "ntype": "checklist",
        "event": event,
        "submission_id": str(submission_id),
        "project_id": str(project_id),
        "item_id": str(item_id),
        "approved": str(approved).lower(),
    }
    _augment_data_with_flat(data, flat_id=flat_id, flat_meta=flat_meta)

    if approved and checker_user_id:
        return push_to_user_async.delay(int(checker_user_id), title, body, data)
    if (not approved) and maker_user_id:
        return push_to_user_async.delay(int(maker_user_id), title, body, data)

    return {"result": "no_target"}


# -------------------------------------------------------------------
# NEW: Initializer notification when checklist is started for a FLAT
# -------------------------------------------------------------------
@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def notify_on_checklist_initialized(
    self,
    *,
    project_id: int,
    checklist_id: int,
    flat_id: int | None = None,
    target_user_id: int | None = None,
    initializer_user_id: int | None = None,
) -> dict:
    """
    Use this when INITIALIZER starts a checklist for a flat.

    You can call this once per target user (initializer/maker/checker/supervisor).
    Flat info will be included in:
      - notification body
      - data.flat_id
      - data.flat_label
      - data.flat (JSON string)
    """
    flat_meta = _get_flat_meta(flat_id) if flat_id else None

    title = "Checklist Started"
    base_body = f"Checklist #{checklist_id} has been initialized"
    label = _flat_label(flat_meta, flat_id)
    body = f"{label} • {base_body}" if label else base_body

    data: dict = {
        "ntype": "checklist",
        "event": "initialized",
        "checklist_id": str(checklist_id),
        "project_id": str(project_id),
    }
    if initializer_user_id:
        data["initializer_user_id"] = str(initializer_user_id)

    _augment_data_with_flat(data, flat_id=flat_id, flat_meta=flat_meta)

    if target_user_id:
        return push_to_user_async.delay(int(target_user_id), title, body, data)

    return {"result": "no_target_user"}
