# checklists/user_access_helpers.py

import requests
from django.conf import settings
from rest_framework import exceptions


def _get_user_access_role_id_from_request(request) -> int:
    """
    user_access_role_id ko:
      - pehle query params se
      - fir header se read karne ki koshish karega.
    Header name: X-User-Access-Role (HTTP_X_USER_ACCESS_ROLE)
    """
    # ?user_access_role_id=486
    raw = request.query_params.get("user_access_role_id") or request.query_params.get("access_role_id")

    # Agar query param nahi, to header try karo
    if not raw:
        raw = request.META.get("HTTP_X_USER_ACCESS_ROLE")

    if not raw:
        raise exceptions.ValidationError(
            {"detail": "user_access_role_id is required (query param or X-User-Access-Role header)."}
        )

    try:
        return int(raw)
    except ValueError:
        raise exceptions.ValidationError(
            {"detail": "user_access_role_id must be an integer."}
        )


def _fetch_my_access_roles(request):
    """
    Users service ka /users/my-access-roles/ hit karega
    aur list of roles (dicts) return karega.
    """
    base = settings.USERS_BASE_URL.rstrip("/")
    url = f"{base}/my-access-roles/"

    headers = {}
    # Upstream JWT ko forward karo
    auth = request.META.get("HTTP_AUTHORIZATION")
    if auth:
        headers["Authorization"] = auth

    try:
        resp = requests.get(url, headers=headers, timeout=5)
    except requests.RequestException as e:
        raise exceptions.APIException(f"Failed to contact Users service: {e}")

    if resp.status_code != 200:
        raise exceptions.APIException(
            f"Users service /my-access-roles/ returned {resp.status_code}: {resp.text}"
        )

    try:
        data = resp.json()
    except ValueError:
        raise exceptions.APIException("Invalid JSON from Users service /my-access-roles/.")

    if not isinstance(data, list):
        raise exceptions.APIException("Unexpected response format from /my-access-roles/ (expected list).")

    return data


def get_user_access_role_scope(request, allowed_roles=None) -> dict:
    """
    Main helper:
      - user_access_role_id read karega
      - /my-access-roles/ se list fetch karega
      - matching row find karega
      - optionally allowed_roles check karega

    Return: dict jaisa tumko API se mil raha hai, e.g.:

    {
        "id": 486,
        "role": "MAKER",
        "user_id": 678,
        "project_id": 95,
        "building_id": null,
        "zone_id": null,
        "flat_id": 4638,
        "purpose_id": 78,
        "phase_id": 108,
        "stage_id": 151,
        "all_checklists": false,
        "all_cat": false,
        "category": null,
        "category_level1": null,
        ...
    }
    """
    role_id = _get_user_access_role_id_from_request(request)
    all_roles = _fetch_my_access_roles(request)

    row = next((r for r in all_roles if r.get("id") == role_id), None)
    if row is None:
        raise exceptions.PermissionDenied(
            {"detail": "Invalid user_access_role_id – not assigned to this user."}
        )

    if allowed_roles:
        # allowed_roles: list/tuple of strings, e.g. ["MAKER", "CHECKER"]
        if row.get("role") not in allowed_roles:
            raise exceptions.PermissionDenied(
                {"detail": f"This action is only allowed for roles: {', '.join(allowed_roles)}."}
            )

    return row
