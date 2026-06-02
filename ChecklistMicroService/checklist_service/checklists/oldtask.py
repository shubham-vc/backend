# checklists/tasks.py
from celery import shared_task
from django.conf import settings
import logging, requests
from .fcm import send_to_token

log = logging.getLogger(__name__)

def _bearer_headers():
    h = {}
    if settings.USERS_SERVICE_TOKEN:
        h["Authorization"] = f"Bearer {settings.USERS_SERVICE_TOKEN}"
    return h

def _get_tokens_for_user(user_id: int) -> list[str]:
    """
    Fetch FCM tokens for a user from User service /users/devices.json.
    Expected responses:
      A) { "user_id": ..., "count": N, "tokens": ["t1","t2"], "fcm": [...] }
      B) OR legacy: [ { "gcm_key": "..."} , {"token": "..."} ]
    Returns [] on failure.
    """
    tokens: list[str] = []
    url = settings.USER_DEVICES_URL
    if not url:
        return tokens

    try:
        resp = requests.get(f"{url}{user_id}", headers=_bearer_headers(), timeout=5)
        if resp.status_code != 200:
            log.warning("Device lookup %s returned %s", resp.url, resp.status_code)
            return tokens

        data = resp.json()

        # New shape: dict with 'tokens' or 'fcm'
        if isinstance(data, dict):
            if "tokens" in data and isinstance(data["tokens"], list):
                tokens.extend([t for t in data["tokens"] if t])
            elif "fcm" in data and isinstance(data["fcm"], list):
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

@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def push_to_user_async(self, user_id: int, title: str, body: str, data: dict | None = None) -> dict:
    """
    Looks up all device tokens for user and sends FCM.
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
def push_to_token_async(self, token: str, title: str, body: str, data: dict | None = None) -> dict:
    return send_to_token(token, title, body, data or {})

# High-level helpers for your flow
#def _payload(ntype: str, user_id: int, project_id: int, record_id: int, message: str, title: str):
#    return {
#        "title": title,
#        "body": message,
#        "data": {
#            "ntype": ntype,
#            "user_id": str(user_id),
#            "project_id": str(project_id),
#            "record_id": str(record_id),
#           "message": message,
#        }
#   }

def _payload(
    ntype: str,
    user_id: int,
    project_id: int,
    record_id: int,
    message: str,
    title: str,
    flat_id: int | None = None,
):
    data = {
        "ntype": ntype,
        "user_id": str(user_id),
        "project_id": str(project_id),
        "record_id": str(record_id),
        "message": message,
    }
    if flat_id is not None:
        data["flat_id"] = str(flat_id)
    return {
        "title": title,
        "body": message,
        "data": data,
    }




@shared_task(bind=True)
def notify_next_role_on_maker_submit(self, *, project_id:int, item_id:int, submission_id:int,
                                     next_role:str, target_user_id:int | None):
    """
    Called after Maker Done. If supervisor flow ON -> notify supervisor,
    else (skip_super/maker_to_checker) -> notify checker.
    """
    role = (next_role or "").lower()
    title = "Checklist Update"
    body  = f"Item #{item_id} moved to {next_role.title()} review"
    data  = {"ntype":"checklist","event":"maker_submit","submission_id":str(submission_id)}

    if target_user_id:
        return push_to_user_async.delay(int(target_user_id), title, body, data)

    # no target id yet — safe no-op (no blast). You can enhance later to fanout by role.
    return {"result":"no_target_user"}

@shared_task(bind=True)
def notify_on_checker_decision(self, *, project_id:int, item_id:int, submission_id:int,
                               approved:bool, maker_user_id:int | None):
    title = "Checklist Checked"
    body  = f"Item #{item_id} {'approved' if approved else 'sent back to Maker'}"
    data  = {"ntype":"checklist","event":"checker_decision","approved":str(approved).lower(),
             "submission_id":str(submission_id)}
    if not approved and maker_user_id:
        return push_to_user_async.delay(int(maker_user_id), title, body, data)
    return {"result":"no_target_needed"}

@shared_task(bind=True)
def notify_on_supervisor_decision(self, *, project_id:int, item_id:int, submission_id:int,
                                  approved:bool, checker_user_id:int | None, maker_user_id:int | None):
    if approved and checker_user_id:
        title = "Supervisor Cleared"
        body  = f"Item #{item_id} ready for Inspection (Checker)"
        data  = {"ntype":"checklist","event":"supervisor_ok","submission_id":str(submission_id)}
        return push_to_user_async.delay(int(checker_user_id), title, body, data)
    if (not approved) and maker_user_id:
        title = "Supervisor Rejected"
        body  = f"Item #{item_id} needs rework (Maker)"
        data  = {"ntype":"checklist","event":"supervisor_reject","submission_id":str(submission_id)}
        return push_to_user_async.delay(int(maker_user_id), title, body, data)
    return {"result":"no_target"}
