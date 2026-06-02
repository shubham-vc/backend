import requests
from django.conf import settings
from django.core.cache import cache


def user_is_safety_officer(user_id):
    """
    Checks user_service for is_safetyOfficer.

    Used when JWT token does not contain is_safetyOfficer.
    Cached briefly to avoid repeated user-service calls.
    """
    if not user_id:
        return False

    cache_key = f"user_is_safety_officer:{user_id}"
    cached = cache.get(cache_key)

    if cached is not None:
        return bool(cached)

    base_url = getattr(
        settings,
        "USER_SERVICE_API_BASE",
        "http://127.0.0.1:8000/users",
    ).rstrip("/")

    internal_token = getattr(settings, "USERS_SERVICE_TOKEN", "").strip()

    if not internal_token:
        return False

    try:
        resp = requests.get(
            f"{base_url}/internal/user-safety-status/",
            params={"user_id": user_id},
            headers={"X-Internal-Service-Token": internal_token},
            timeout=3,
        )

        if resp.status_code != 200:
            cache.set(cache_key, False, 60)
            return False

        data = resp.json() or {}

        value = bool(data.get("is_safetyOfficer") or data.get("is_safety_officer"))

        cache.set(cache_key, value, 300)
        return value

    except Exception:
        cache.set(cache_key, False, 60)
        return False
