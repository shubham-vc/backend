# checklists/notifications.py

import logging
import requests
from django.conf import settings
from django.apps import apps
from .fcm import send_to_token
from functools import lru_cache
from django.db.models import Min


log = logging.getLogger(__name__)








def _build_user_devices_url() -> str | None:
    """
    User ke FCM tokens lane ke liye URL banata hai.
    Priority:
      1) USER_DEVICES_URL (full URL)
      2) USERS_BASE_URL + /devices.json
    """
    # 1) Full URL from env (without query params)
    base = getattr(settings, "USER_DEVICES_URL", "").strip()
    if base:
        # agar kisi ne galti se ? ya & laga diya ho to hata do
        return base.rstrip("?&")

    # 2) Construct from USERS_BASE_URL
    base = getattr(settings, "USERS_BASE_URL", "").strip()
    if not base:
        return None

    return base.rstrip("/") + "/devices.json"



def _get_user_tokens(user_id: int) -> list[str]:
    """
    User service ko call karke active FCM tokens laata hai.

    Ab:
    - duplicate tokens hataate hain
    - optionally max N tokens per user rakhte hain (soft cap)
    """
    url = _build_user_devices_url()
    if not url:
        log.error("USER_DEVICES_URL/USERS_BASE_URL not configured in Checklist service.")
        return []

    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "")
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
    raw_tokens = data.get("tokens") or []

    # 1) duplicate tokens hatao (order preserve)
    seen = set()
    tokens = []
    for t in raw_tokens:
        if not t:
            continue
        if t in seen:
            continue
        seen.add(t)
        tokens.append(t)

    # 2) soft cap – ek user ke liye max 2 tokens (chaaho to 1 bhi kar sakte ho)
    MAX_TOKENS_PER_USER = 1  # <- yahan decide karo: 1, 2, 3 etc.
    if len(tokens) > MAX_TOKENS_PER_USER:
        log.warning(
            "User %s has %s FCM tokens, trimming to %s",
            user_id, len(tokens), MAX_TOKENS_PER_USER,
        )
        tokens = tokens[:MAX_TOKENS_PER_USER]

    log.warning(
        "User %s final token count=%s (raw=%s)",
        user_id, len(tokens), len(raw_tokens),
    )
    return tokens

#working user token
"""

def _get_user_tokens(user_id: int) -> list[str]:
    User service ko call karke active FCM tokens laata hai.
    url = _build_user_devices_url()
    if not url:
        log.error("USER_DEVICES_URL/USERS_BASE_URL not configured in Checklist service.")
        return []

    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "")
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
    return tokens


"""


@lru_cache(maxsize=512)
def _get_stage_name(project_id: int, stage_id: int) -> str | None:
    """
    Projects service se stage ka human-readable naam nikaalne ki koshish.
    GET {PROJECTS_BASE_URL}/stages/?project_id=<id>

    JSON shape jo bhi ho sakta hai:
      - simple list of stages
      - ya dict with "results"/"data"/"stages"
    Har stage me id/stage_id + name/stage_name/label type fields dhoondhenge.
    """
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    url = base.rstrip("/") + "/stages/"

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token
        headers["Authorization"] = f"Token {token}"

    try:
        log.warning(
            "Stage lookup call | url=%s project=%s stage_id=%s",
            url,
            project_id,
            stage_id,
        )
        resp = requests.get(
            url,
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

    # list ya dict dono handle karo
    if isinstance(raw, dict):
        stages = (
            raw.get("results")
            or raw.get("data")
            or raw.get("stages")
            or raw.get("items")
            or []
        )
    else:
        stages = raw

    target = int(stage_id)

    for s in stages:
        sid = s.get("id") or s.get("stage_id")
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            continue

        if sid != target:
            continue

        # jitne bhi possible label keys ho sakte hain unse naam nikaalo
        name = (
            s.get("name")
            or s.get("stage_name")
            or s.get("label")
            or s.get("title")
        )
        if name:
            log.warning(
                "Stage lookup OK: project=%s stage_id=%s name=%s",
                project_id,
                stage_id,
                name,
            )
            return str(name)

    log.warning("Stage id %s not found for project %s", stage_id, project_id)
    return None

"""

@lru_cache(maxsize=512)
def _get_stage_name(project_id: int, stage_id: int) -> str | None:
    Fetch stage name from Projects service for a given project & stage.
    Uses: GET {PROJECTS_BASE_URL}/stages/?project_id=<id>
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    url = base.rstrip("/") + "/stages/"

    # Optional internal token if your Projects service uses it
    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        resp = requests.get(
            url,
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
        stages = resp.json() or []
    except Exception:
        log.exception("Error parsing stages JSON")
        return None

    for s in stages:
        if s.get("id") == stage_id:
            name = s.get("name")
            log.warning(
                "Stage lookup: project=%s stage_id=%s name=%s",
                project_id,
                stage_id,
                name,
            )
            return name

    log.warning("Stage id %s not found for project %s", stage_id, project_id)
    return None

"""
"""

@lru_cache(maxsize=2048)
def _get_flat_number(project_id: int, flat_id: int) -> str | None:
    Fetch flat number from Projects service based on flat_id (and optionally project_id).

    Expected API (example):
      GET {PROJECTS_BASE_URL}/flats/<flat_id>/

    Adjust URL / field names according to your actual Projects service.
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    # 🔁 ADJUST THIS PATH IF NEEDED:
    #   e.g. "/project-flats/<id>/" or "/flats/<id>/" etc.
    url = f"{base.rstrip('/')}/flats/{flat_id}/"

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        resp = requests.get(
            url,
            headers=headers,
            timeout=5,
        )
    except Exception as e:
        log.exception("Error fetching flat detail from Projects service: %s", e)
        return None

    if resp.status_code != 200:
        log.error(
            "Flat detail failed: status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return None

    try:
        data = resp.json() or {}
    except Exception:
        log.exception("Error parsing flat detail JSON")
        return None

    # Optional sanity check: project match kare
    proj_in_resp = data.get("project") or data.get("project_id")
    if proj_in_resp and int(proj_in_resp) != int(project_id):
        log.warning(
            "Flat %s belongs to project %s (expected %s)",
            flat_id,
            proj_in_resp,
            project_id,
        )

    # Field name may be "number" or "flat_number" etc.
    flat_number = data.get("number") or data.get("flat_number")
    if not flat_number:
        log.warning("No flat number found in flat detail for id=%s", flat_id)
        return None

    log.warning("Flat lookup: project=%s flat_id=%s number=%s", project_id, flat_id, flat_number)
    return flat_number


"""
@lru_cache(maxsize=2048)
def _get_flat_number(project_id: int, flat_id: int) -> str | None:
    """
    Projects service se flat ka human-readable number / label nikaalne ki koshish.

    Expected API (example):
      GET {PROJECTS_BASE_URL}/flats/<flat_id>/

    JSON me kaafi naam ho sakte hain:
      - flat_number_display
      - flat_no
      - unit_number
      - number
      - name
      - label
    Sab check karke jo sabse readable lage wo return karenge.
    """
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    url = f"{base.rstrip('/')}/flats/{flat_id}/"

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token
        headers["Authorization"] = f"Token {token}"

    try:
        log.warning(
            "Flat detail call | url=%s project=%s flat_id=%s",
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
        log.exception("Error fetching flat detail from Projects service: %s", e)
        return None

    if resp.status_code != 200:
        log.error(
            "Flat detail failed: status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return None

    try:
        data = resp.json() or {}
    except Exception:
        log.exception("Error parsing flat detail JSON")
        return None

    # Agar response me list ya results aaye to bhi handle karlo
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        if data["results"]:
            data = data["results"][0]

    # optional sanity check: project
    proj_in_resp = data.get("project") or data.get("project_id")
    try:
        if proj_in_resp and int(proj_in_resp) != int(project_id):
            log.warning(
                "Flat %s belongs to project %s (expected %s)",
                flat_id,
                proj_in_resp,
                project_id,
            )
    except (TypeError, ValueError):
        pass

    # jitne bhi common key names ho sakte hain, sab try karo
    flat_number = (
        data.get("flat_number_display")
        or data.get("flat_no")
        or data.get("flat")
        or data.get("unit_number")
        or data.get("unit_name")
        or data.get("display_name")
        or data.get("label")
        or data.get("name")
        or data.get("number")
        or data.get("flat_number")
    )

    if not flat_number:
        log.warning("No flat number found in flat detail for id=%s", flat_id)
        return None

    flat_number = str(flat_number)
    log.warning(
        "Flat lookup OK: project=%s flat_id=%s number=%s (keys=%s)",
        project_id,
        flat_id,
        flat_number,
        list(data.keys()),
    )
    return flat_number


def notify_user(user_id: int, title: str, body: str, data: dict | None = None):
    """
    Ek user ke saare active devices par FCM push bhejta hai.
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

"""

def notify_user(user_id: int, title: str, body: str, data: dict | None = None):
    Ek user ke saare active devices par FCM push bhejta hai.
    tokens = _get_user_tokens(user_id)
    if not tokens:
        log.info("No active FCM tokens for user_id=%s", user_id)
        return

    payload = data or {}
    for t in tokens:
        result = send_to_token(t, title=title, body=body, data=payload)
        if "error" in result:
            log.warning("FCM error for user %s token %s: %s", user_id, t, result["error"])
        else:
            log.info("FCM ok for user %s token %s: %s", user_id, t, result["result"])

"""






# 👇 NEW: common helper – project/flat ke users nikalne ke liye
def _get_role_user_ids_for_location(project_id, flat_id=None, role_code="CHECKER"):
    """
    User service se diye gaye project + (optional) flat + role ke users ke IDs laata hai.
    """

    base = getattr(settings, "USERS_BASE_URL", "").strip()
    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
    if not base or not internal_token:
        log.error("USERS_BASE_URL/USERS_SERVICE_TOKEN not configured.")
        return []

    # ⚠️ URL ko apne User service ke pattern ke hisaab se rakho
    # abhi hum DRF router style assume kar rahe: /api/user-access-role/
    url = base.rstrip("/") + "/internal/user-access-by-role/"

    params = {
        "project_id": project_id,
        "role": role_code,   # e.g. "CHECKER", "INITIALIZER"
    }
    if flat_id:
        params["flat_id"] = flat_id

    # 👉 HEADER: yahan abhi wohi use kar rahe jo devices.json ke liye hai
    # agar tumhara /user-access-role/ TokenAuth pe hai to niche wali
    # Authorization line ko use kar sakte ho (aur X-Internal ko hata sakte ho).
    headers = {
        "X-Internal-Service-Token": internal_token,
         "Authorization": f"Token {internal_token}",  # <- agar DRF TokenAuth use ho raha ho to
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
        log.exception("Error calling user-access-role: %s", e)
        return []

    if resp.status_code != 200:
        log.error(
            "user-access-role failed: status=%s body=%s",
            resp.status_code,
            resp.text[:500],
        )
        return []

    data = resp.json() or []

    # Response list hai ya dict('results')? dono handle kar lete hain
    if isinstance(data, dict):
        rows = data.get("results") or data.get("data") or []
    else:
        rows = data

    user_ids = []
    for row in rows:
        # field ka naam user_id hai ya user? dono try karte hain
        uid = (
            row.get("user_id")
            or row.get("user")
            or row.get("id")
        )
        if uid:
            user_ids.append(uid)

    log.warning(
        "🔍 ROLE-LOOKUP | role=%s project=%s flat=%s → user_ids=%s",
        role_code,
        project_id,
        flat_id,
        user_ids,
    )
    return user_ids

"""

def _get_role_user_ids_for_location(project_id, flat_id=None, role_code="CHECKER"):
    Ab HTTP call nahi – direct Checklist table se user IDs nikaal rahe hain.

    CHECKER     -> Checklist.assigned_checker_id
    INITIALIZER -> Checklist.created_by_id

    Checklist = apps.get_model("checklists", "Checklist")

    qs = Checklist.objects.filter(project_id=project_id)

    if flat_id is not None:
        qs = qs.filter(flat_id=flat_id)

    user_ids_qs = []

    if role_code == "CHECKER":
        user_ids_qs = (
            qs.exclude(assigned_checker_id__isnull=True)
              .values_list("assigned_checker_id", flat=True)
              .distinct()
        )
    elif role_code == "INITIALIZER":
        user_ids_qs = (
            qs.exclude(created_by_id__isnull=True)
              .values_list("created_by_id", flat=True)
              .distinct()
        )
    else:
        log.warning("Unknown role_code=%s in _get_role_user_ids_for_location", role_code)
        return []

    user_ids = [uid for uid in user_ids_qs if uid]

    log.info(
        "Role lookup via Checklist | project=%s flat=%s role=%s => %s users",
        project_id, flat_id, role_code, len(user_ids)
    )

    return user_ids
"""

"""

def _get_role_user_ids_for_location(project_id, flat_id=None, role_code="CHECKER"):
    User service se diye gaye project + (optional) flat + role ke users ke IDs laata hai.
    Endpoint tumhare UserMicroService me jo bhi ho uske hisaab se adjust karna hai.
    Yaha maine ek generic example diya hai.
    base = getattr(settings, "USERS_BASE_URL", "").strip()
    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()
    if not base or not internal_token:
        log.error("USERS_BASE_URL/USERS_SERVICE_TOKEN not configured.")
        return []

    # ⚠️ is URL ko apne user service ke actual URL se match kara lena
    url = base.rstrip("/") + "/user-access-role/"

    params = {
        "project_id": project_id,
        "role": role_code,   # e.g. "CHECKER", "INITIALIZER"
    }
    if flat_id:
        params["flat_id"] = flat_id

    try:
        resp = requests.get(
            url,
            params=params,
            headers={"X-Internal-Service-Token": internal_token},
            timeout=5,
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
    # yaha assume kiya hai ki har row me "user_id" aa raha hoga
    user_ids = []
    for row in data:
        uid = row.get("user_id")
        if uid:
            user_ids.append(uid)
    return user_ids
"""

# 👇 1) INITIALIZER → CHECKER notification
def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    """
    When initializer changes one or more checklists from NOT_STARTED → IN_PROGRESS / WORK_IN_PROGRESS,
    we send ONLY ONE notification per (project, flat, stage) and include the total
    number of checklists for that combination.
    """

    # ------------------------------------------
    # 1) Kisi flat+stage ke saare checklist lao
    # ------------------------------------------
    Checklist = apps.get_model("checklists", "Checklist")

    loc_qs = Checklist.objects.filter(
        project_id=project_id,
        flat_id=flat_id,
        stage_id=stage_id,
    )

    if not loc_qs.exists():
        log.warning(
            "📣 NOTIFY CHECKERS | no checklists found for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ==========================================
    # 2) Sirf "earliest checklist" hi notify kare
    #    → sabhi ke liye 1 hi notification
    # ==========================================
    agg = loc_qs.aggregate(first_id=Min("id"))
    first_id = agg["first_id"]

    if checklist_id != first_id:
        # Baaki saare checklist ke liye notification skip
        log.warning(
            "📣 NOTIFY CHECKERS SKIP | checklist_id=%s (first_id=%s) project=%s flat=%s stage=%s",
            checklist_id,
            first_id,
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ------------------------------------------
    # 3) Total checklists count nikaalo
    #    (same project + flat + stage)
    # ------------------------------------------
    total_checklists = loc_qs.count()

    # Human readable labels
    flat_number = _get_flat_number(project_id, flat_id) or str(flat_id)
    stage_name = _get_stage_name(project_id, stage_id) or f"Stage {stage_id}"

    flat_label = f"Flat {flat_number}"
    stage_label = stage_name

    # ------------------------------------------
    # 4) Kaunse users ko bhejna hai? (CHECKER)
    # ------------------------------------------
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

    # ------------------------------------------
    # 5) Title / body with count
    # ------------------------------------------
    title = "New checklists started"
    body = (
        f"{flat_label} – {stage_label} has {total_checklists} "
        f"checklists to work on."
    )

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,
        "stage_id": stage_id,
        "stage_name": stage_name,
        "checklist_id": checklist_id,
        "total_checklists": total_checklists,
    }

    for uid in checker_ids:
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s total=%s",
            uid,
            flat_label,
            stage_label,
            total_checklists,
        )
        notify_user(uid, title, body, data)
"""

1~def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    When initializer changes one or more checklists from NOT_STARTED → IN_PROGRESS / WORK_IN_PROGRESS,
    we send ONLY ONE notification per (project, flat, stage) and include the total
    number of checklists for that combination.

    # ------------------------------------------
    # 1) Kisi flat+stage ke saare checklist lao
    # ------------------------------------------
    Checklist = apps.get_model("checklists", "Checklist")

    loc_qs = Checklist.objects.filter(
        project_id=project_id,
        flat_id=flat_id,
        stage_id=stage_id,
    )

    if not loc_qs.exists():
        log.warning(
            "📣 NOTIFY CHECKERS | no checklists found for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ==========================================
    # 2) Sirf "earliest checklist" hi notify kare
    #    → sabhi ke liye 1 hi notification
    # ==========================================
    agg = loc_qs.aggregate(first_id=Min("id"))
    first_id = agg["first_id"]

    if checklist_id != first_id:
        # Baaki saare checklist ke liye notification skip
        log.warning(
            "📣 NOTIFY CHECKERS SKIP | checklist_id=%s (first_id=%s) project=%s flat=%s stage=%s",
            checklist_id,
            first_id,
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ------------------------------------------
    # 3) Total checklists count nikaalo
    #    (same project + flat + stage)
    # ------------------------------------------
    total_checklists = loc_qs.count()

    # Human readable labels
    flat_number = _get_flat_number(project_id, flat_id) or str(flat_id)
    stage_name = _get_stage_name(project_id, stage_id) or f"Stage {stage_id}"

    flat_label = f"Flat {flat_number}"
    stage_label = stage_name

    # ------------------------------------------
    # 4) Kaunse users ko bhejna hai? (CHECKER)
    # ------------------------------------------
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

    # ------------------------------------------
    # 5) Title / body with count
    # ------------------------------------------
    title = "New checklists started"
    body = (
        f"{flat_label} – {stage_label} has {total_checklists} "
        f"checklists to work on."
    )

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,
        "stage_id": stage_id,
        "stage_name": stage_name,
        "checklist_id": checklist_id,
        "total_checklists": total_checklists,
    }

    for uid in checker_ids:
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s total=%s",
            uid,
            flat_label,
            stage_label,
            total_checklists,
def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    When initializer changes one or more checklists from NOT_STARTED → IN_PROGRESS / WORK_IN_PROGRESS,
    we send ONLY ONE notification per (project, flat, stage) and include the total
    number of checklists for that combination.

    # ------------------------------------------
    # 1) Kisi flat+stage ke saare checklist lao
    # ------------------------------------------
    Checklist = apps.get_model("checklists", "Checklist")

    loc_qs = Checklist.objects.filter(
        project_id=project_id,
        flat_id=flat_id,
        stage_id=stage_id,
    )

    if not loc_qs.exists():
        log.warning(
            "📣 NOTIFY CHECKERS | no checklists found for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ==========================================
    # 2) Sirf "earliest checklist" hi notify kare
    #    → sabhi ke liye 1 hi notification
    # ==========================================
    agg = loc_qs.aggregate(first_id=Min("id"))
    first_id = agg["first_id"]

    if checklist_id != first_id:
        # Baaki saare checklist ke liye notification skip
        log.warning(
            "📣 NOTIFY CHECKERS SKIP | checklist_id=%s (first_id=%s) project=%s flat=%s stage=%s",
            checklist_id,
            first_id,
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ------------------------------------------
    # 3) Total checklists count nikaalo
    #    (same project + flat + stage)
    # ------------------------------------------
    total_checklists = loc_qs.count()

    # Human readable labels
    flat_number = _get_flat_number(project_id, flat_id) or str(flat_id)
    stage_name = _get_stage_name(project_id, stage_id) or f"Stage {stage_id}"

    flat_label = f"Flat {flat_number}"
    stage_label = stage_name

    # ------------------------------------------
    # 4) Kaunse users ko bhejna hai? (CHECKER)
    # ------------------------------------------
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

    # ------------------------------------------
    # 5) Title / body with count
    # ------------------------------------------
    title = "New checklists started"
    body = (
        f"{flat_label} – {stage_label} has {total_checklists} "
        f"checklists to work on."
    )

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,
        "stage_id": stage_id,
        "stage_name": stage_name,
        "checklist_id": checklist_id,
        "total_checklists": total_checklists,
    }

    for uid in checker_ids:
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s total=%s",
            uid,
            flat_label,
            stage_label,
            total_checklists,
        )
        notify_user(uid, title, body, data)
        )
        notify_user(uid, title, body, data)

"""
"""


def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    When initializer changes checklist from NOT_STARTED → IN_PROGRESS
    this is called from the model signal.
    log.warning(
        "📣 NOTIFY CHECKERS ENTER | project=%s flat=%s stage=%s checklist=%s",
        project_id,
        flat_id,
        stage_id,
        checklist_id,
    )

    checker_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="CHECKER"
    )

    if not checker_ids:
        log.warning(
            "📣 NOTIFY CHECKERS | NO USERS FOUND for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # -------- Flat label ----------
    flat_number = None
    try:
        flat_number = _get_flat_number(project_id, flat_id)
    except Exception:
        log.exception("Flat label lookup failed")

    if flat_number:
        flat_label = f"Flat {flat_number}"
    else:
        # last fallback – internal id, lekin '#5715' nahi, sirf 'Flat 5715'
        flat_label = f"Flat {flat_id}"

    # -------- Stage label ----------
    stage_name = None
    try:
        stage_name = _get_stage_name(project_id, stage_id)
    except Exception:
        log.exception("Stage label lookup failed")

    title = "New checklist started"

    if stage_name:
        # full info
        body = f"{flat_label} – {stage_name} checklist has been started."
    else:
        # at least flat ka naam
        body = f"{flat_label} checklist has been started."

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
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s",
            uid,
            flat_label,
            stage_name or stage_id,
        )
        notify_user(uid, title, body, data)
"""

"""

def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    When initializer changes checklist from NOT_STARTED → IN_PROGRESS
    this is called from the model signal.
    log.warning(
        "📣 NOTIFY CHECKERS ENTER | project=%s flat=%s stage=%s checklist=%s",
        project_id,
        flat_id,
        stage_id,
        checklist_id,
    )

    checker_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="CHECKER"
    )

    if not checker_ids:
        log.warning(
            "📣 NOTIFY CHECKERS | NO USERS FOUND for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    # ---------- Flat label (ID ko pretty banado) ----------
    try:
        flat_number = _get_flat_number(project_id, flat_id)
    except Exception:
        flat_number = None

    if flat_number:
        flat_label = f"Flat {flat_number}"     # e.g. "Flat B-504"
    else:
        flat_label = f"Flat {flat_id}"         # fallback, but "#123" nahi

    # ---------- Stage label (ID text mat dikhana) ----------
    try:
        stage_name = _get_stage_name(project_id, stage_id)
    except Exception:
        stage_name = None

    title = "New checklist started"

    if stage_name:
        # ✅ Proper stage name mila to bas name dikhao
        body = f"{flat_label} – {stage_name} checklist has been started."
    else:
        # ❌ Stage name nahi mila -> ID show nahi karni
        body = f"{flat_label} checklist has been started."

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "flat_number": flat_number,   # FE ko still id/name milega
        "stage_id": stage_id,
        "stage_name": stage_name,
        "checklist_id": checklist_id,
    }

    for uid in checker_ids:
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s",
            uid,
            flat_label,
            stage_name or stage_id,
        )
        notify_user(uid, title, body, data)

"""

"""

def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    When initializer changes checklist from NOT_STARTED → IN_PROGRESS
    this is called from the model signal.
    log.warning(
        "📣 NOTIFY CHECKERS ENTER | project=%s flat=%s stage=%s checklist=%s",
        project_id,
        flat_id,
        stage_id,
        checklist_id,
    )

    checker_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="CHECKER"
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
        "flat_number": flat_number,    # 👈 for FE convenience
        "stage_id": stage_id,
        "stage_name": stage_name,      # 👈 for FE convenience
        "checklist_id": checklist_id,
    }

    for uid in checker_ids:
        log.warning(
            "📣 NOTIFY CHECKER | sending to user_id=%s flat=%s stage=%s",
            uid,
            flat_label,
            stage_label,
        )
        notify_user(uid, title, body, data)

"""
"""

def notify_checkers_on_checklist_initialized(
    *, project_id, flat_id, stage_id, checklist_id
):
    Jab initializer first time checklist ko NOT_STARTED → IN_PROGRESS kare,
    tab is function ko models.py ke signal se call karenge.
    log.warning(
        "📣 NOTIFY CHECKERS ENTER | project=%s flat=%s stage=%s checklist=%s",
        project_id,
        flat_id,
        stage_id,
        checklist_id,
    )

    checker_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="CHECKER"
    )

    if not checker_ids:
        log.warning(
            "📣 NOTIFY CHECKERS | NO USERS FOUND for project=%s flat=%s stage=%s",
            project_id,
            flat_id,
            stage_id,
        )
        return

    title = "New checklist initialized"
    body = f"Flat #{flat_id} ke stage ({stage_id}) ke liye checklist initialize ho gayi hai."

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "stage_id": stage_id,
        "checklist_id": checklist_id,
    }

    for uid in checker_ids:
        log.warning("📣 NOTIFY CHECKER | sending to user_id=%s", uid)
        notify_user(uid, title, body, data)
"""

"""

def notify_checkers_on_checklist_initialized(*, project_id, flat_id, stage_id, checklist_id):
    Jab initializer first time checklist ko NOT_STARTED → IN_PROGRESS kare,
    tab is function ko models.py ke signal se call karenge.
    checker_ids = _get_role_user_ids_for_location(project_id, flat_id, role_code="CHECKER")
    if not checker_ids:
        log.info(
            "No checker users found for project=%s flat=%s", project_id, flat_id
        )
        return

    title = "New checklist initialized"
    body = f"Flat #{flat_id} ke stage ({stage_id}) ke liye checklist initialize ho gayi hai."

    data = {
        "type": "checklist_initialized",
        "project_id": project_id,
        "flat_id": flat_id,
        "stage_id": stage_id,
        "checklist_id": checklist_id,
    }

    for uid in checker_ids:
        notify_user(uid, title, body, data)
"""


# 👇 2) NEW STAGE → INITIALIZER notification
def notify_initializers_on_new_stage_started(
    *, project_id, flat_id=None, zone_id=None, room_id=None, stage_id=None, phase_id=None
):
    """
    Called from StageHistory post_save when a new stage becomes current
    (status='started' & is_current=True). It notifies INITIALIZER users
    that they need to initialize the checklist for the next stage.
    """
    initializer_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="INITIALIZER"
    )
    if not initializer_ids:
        log.info(
            "No initializer users found for project=%s flat=%s", project_id, flat_id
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

"""

def notify_initializers_on_new_stage_started(
    *, project_id, flat_id=None, zone_id=None, room_id=None, stage_id=None, phase_id=None
):
    Jab StageHistory me NEXT stage ka naya row create ho (status='started' & is_current=True),
    tab StageHistory ke post_save signal se ye function call hoga.
    initializer_ids = _get_role_user_ids_for_location(
        project_id, flat_id, role_code="INITIALIZER"
    )
    if not initializer_ids:
        log.info(
            "No initializer users found for project=%s flat=%s", project_id, flat_id
        )
        return

    loc = []
    if flat_id:
        loc.append(f"Flat #{flat_id}")
    if room_id:
        loc.append(f"Room #{room_id}")
    if zone_id:
        loc.append(f"Zone #{zone_id}")
    loc_text = " - ".join(loc) if loc else f"Project #{project_id}"

    title = "Next stage checklist ready"
    body = f"{loc_text} ke liye next stage (ID {stage_id}) ki checklist initialize karni hai."

    data = {
        "type": "new_stage_checklist",
        "project_id": project_id,
        "flat_id": flat_id,
        "zone_id": zone_id,
        "room_id": room_id,
        "stage_id": stage_id,
        "phase_id": phase_id,
    }

    for uid in initializer_ids:
        notify_user(uid, title, body, data)
"""




"""


@lru_cache(maxsize=512)
def _get_stage_name(project_id: int, stage_id: int) -> str | None:
    Fetch stage name from Projects service for a given project & stage.
    Uses: GET {PROJECTS_BASE_URL}/stages/?project_id=<id>
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    url = base.rstrip("/") + "/stages/"

    # Optional internal token if your Projects service uses it
    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        resp = requests.get(
            url,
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
        stages = resp.json() or []
    except Exception:
        log.exception("Error parsing stages JSON")
        return None

    for s in stages:
        if s.get("id") == stage_id:
            name = s.get("name")
            log.warning(
                "Stage lookup: project=%s stage_id=%s name=%s",
                project_id,
                stage_id,
                name,
            )
            return name

    log.warning("Stage id %s not found for project %s", stage_id, project_id)
    return None

"""

"""



@lru_cache(maxsize=2048)
def _get_flat_number(project_id: int, flat_id: int) -> str | None:
    Fetch flat number from Projects service based on flat_id (and optionally project_id).

    Expected API (example):
      GET {PROJECTS_BASE_URL}/flats/<flat_id>/

    Adjust URL / field names according to your actual Projects service.
    base = getattr(settings, "PROJECTS_BASE_URL", "").strip()
    if not base:
        log.error("PROJECTS_BASE_URL not configured in Checklist service.")
        return None

    # 🔁 ADJUST THIS PATH IF NEEDED:
    #   e.g. "/project-flats/<id>/" or "/flats/<id>/" etc.
    url = f"{base.rstrip('/')}/flats/{flat_id}/"

    headers = {}
    token = getattr(settings, "PROJECTS_SERVICE_TOKEN", "").strip()
    if token:
        headers["X-Internal-Service-Token"] = token

    try:
        resp = requests.get(
            url,
            headers=headers,
            timeout=5,
        )
    except Exception as e:
        log.exception("Error fetching flat detail from Projects service: %s", e)
        return None

    if resp.status_code != 200:
        log.error(
            "Flat detail failed: status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return None

    try:
        data = resp.json() or {}
    except Exception:
        log.exception("Error parsing flat detail JSON")
        return None

    # Optional sanity check: project match kare
    proj_in_resp = data.get("project") or data.get("project_id")
"""


