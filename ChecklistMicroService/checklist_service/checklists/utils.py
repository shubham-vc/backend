import base64
import json
import mimetypes
import re
import uuid
from io import BytesIO
from typing import Any, Dict, Iterable, List, Optional

import requests
from django.conf import settings
from django.core.files.base import ContentFile


# ---------------------------
# Generic helpers
# ---------------------------
def boolish(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return s in {"1", "true", "yes", "y", "on"}


def get_bearer_headers(auth_header: Optional[str] = None, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """
    Keep incoming Authorization if present; otherwise use USERS_SERVICE_TOKEN if set.
    """
    h = {}
    if auth_header:
        h["Authorization"] = auth_header
    elif getattr(settings, "USERS_SERVICE_TOKEN", ""):
        h["Authorization"] = f"Bearer {settings.USERS_SERVICE_TOKEN}"
    if extra:
        h.update(extra)
    return h


def _safe_json_loads(val: Any) -> Any:
    if isinstance(val, (list, dict)) or val is None:
        return val
    try:
        return json.loads(str(val))
    except Exception:
        return val


def _is_url(s: str) -> bool:
    return isinstance(s, str) and s.startswith(("http://", "https://"))


# ---------------------------
# Data URI / file helpers
# ---------------------------
_DATA_URI_RE = re.compile(r"^data:(?P<mime>[\w/+.-]+);base64,(?P<data>.+)$", re.IGNORECASE)


def _parse_data_uri(data_uri: str) -> Optional[tuple[str, bytes]]:
    """
    Returns (mime, bytes) from a data URI like: data:image/png;base64,AAAA...
    """
    m = _DATA_URI_RE.match(data_uri or "")
    if not m:
        return None
    mime = m.group("mime")
    b64 = m.group("data")
    try:
        raw = base64.b64decode(b64, validate=True)
        return mime, raw
    except Exception:
        return None


def _ext_from_mime(mime: Optional[str]) -> str:
    if not mime:
        return ""
    # Common image types
    if mime == "image/jpeg":
        return ".jpg"
    if mime == "image/png":
        return ".png"
    if mime == "image/webp":
        return ".webp"
    if mime in ("image/heic", "image/heif"):
        return ".heic"
    ext = mimetypes.guess_extension(mime) or ""
    return ext


# ---------------------------
# Public: files from JSON array
# ---------------------------
def _files_from_json_array(value: Any, filename_prefix: str = "upload") -> List[ContentFile]:
    """
    Accepts:
      - JSON string or Python list of:
        * data URIs ("data:image/png;base64,...")
        * raw base64 strings with optional 'mime' / 'name' dicts
        * HTTP/HTTPS URLs (optional; downloaded if settings.ALLOW_REMOTE_FILE_FETCH=True)
        * existing media paths (ignored gracefully)
    Returns list of ContentFile objects with a `.name` set.
    """
    out: List[ContentFile] = []

    if value in (None, "", [], {}):
        return out

    arr = _safe_json_loads(value)
    if not isinstance(arr, Iterable) or isinstance(arr, (str, bytes, dict)):
        arr = [arr]

    allow_remote = boolish(getattr(settings, "ALLOW_REMOTE_FILE_FETCH", False))

    for idx, entry in enumerate(arr):
        # Case 1: dict with hints
        if isinstance(entry, dict):
            # Priority: data/data_uri -> base64
            data_uri = entry.get("data_uri") or entry.get("data")
            b64_raw = entry.get("base64") or entry.get("b64")
            mime = entry.get("mime") or entry.get("content_type")
            name = entry.get("name")

            # a) Data URI
            if isinstance(data_uri, str) and data_uri.startswith("data:"):
                parsed = _parse_data_uri(data_uri)
                if not parsed:
                    continue
                pmime, raw = parsed
                ext = _ext_from_mime(pmime)
                fname = name or f"{filename_prefix}-{uuid.uuid4().hex[:8]}{ext or '.bin'}"
                cf = ContentFile(raw)
                cf.name = fname
                out.append(cf)
                continue

            # b) Raw base64
            if isinstance(b64_raw, str) and b64_raw:
                try:
                    raw = base64.b64decode(b64_raw, validate=True)
                except Exception:
                    continue
                ext = _ext_from_mime(mime) if mime else ""
                fname = name or f"{filename_prefix}-{uuid.uuid4().hex[:8]}{ext or '.bin'}"
                cf = ContentFile(raw)
                cf.name = fname
                out.append(cf)
                continue

            # c) URL
            url = entry.get("url") or entry.get("href")
            if isinstance(url, str) and _is_url(url) and allow_remote:
                try:
                    r = requests.get(url, timeout=5)
                    r.raise_for_status()
                    raw = r.content
                    # Try to guess extension by content-type header
                    ct = r.headers.get("Content-Type")
                    ext = _ext_from_mime(ct) if ct else ""
                    fname = name or f"{filename_prefix}-{uuid.uuid4().hex[:8]}{ext or '.bin'}"
                    cf = ContentFile(raw)
                    cf.name = fname
                    out.append(cf)
                except Exception:
                    pass
                continue

            # d) Existing path -> ignore (already stored)
            path = entry.get("path")
            if isinstance(path, str) and (path.startswith("/media/") or path.startswith("media/")):
                # It's already on disk / storage; nothing to upload.
                continue

            # Unknown dict shape — skip
            continue

        # Case 2: string
        if isinstance(entry, str):
            s = entry.strip()

            # a) Data URI
            if s.startswith("data:"):
                parsed = _parse_data_uri(s)
                if parsed:
                    pmime, raw = parsed
                    ext = _ext_from_mime(pmime)
                    fname = f"{filename_prefix}-{uuid.uuid4().hex[:8]}{ext or '.bin'}"
                    cf = ContentFile(raw)
                    cf.name = fname
                    out.append(cf)
                continue

            # b) URL
            if _is_url(s) and allow_remote:
                try:
                    r = requests.get(s, timeout=5)
                    r.raise_for_status()
                    raw = r.content
                    ct = r.headers.get("Content-Type")
                    ext = _ext_from_mime(ct) if ct else ""
                    fname = f"{filename_prefix}-{uuid.uuid4().hex[:8]}{ext or '.bin'}"
                    cf = ContentFile(raw)
                    cf.name = fname
                    out.append(cf)
                except Exception:
                    pass
                continue

            # c) Existing media path -> ignore
            if s.startswith("/media/") or s.startswith("media/"):
                continue

            # d) Plain base64 (best effort)
            try:
                raw = base64.b64decode(s, validate=True)
                fname = f"{filename_prefix}-{uuid.uuid4().hex[:8]}.bin"
                cf = ContentFile(raw)
                cf.name = fname
                out.append(cf)
            except Exception:
                # not valid base64 — skip
                pass

    return out


# Optional public alias without leading underscore, if you prefer:
def files_from_json_array(value: Any, filename_prefix: str = "upload") -> List[ContentFile]:
    return _files_from_json_array(value, filename_prefix=filename_prefix)


# ---------------------------
# Project feature flags
# ---------------------------
def get_project_flags(project_id: int, headers: Optional[Dict[str, str]] = None) -> Dict[str, bool]:
    """
    Tries to fetch project-level toggles from Projects service.
    Returns a dict with safe defaults if the request fails.

    Expected keys (any-casing supported):
      - skip_supervisory
      - maker_to_checker
      - checklist_repoetory
    """
    base_host = getattr(settings, "SERVICE_HOST", "konstruct.world")
    # Primary endpoint you control (adjust if your projects service differs)
    endpoints = [
        f"https://{base_host}/projects/flags/",
        # fallbacks (uncomment/adjust if needed)
        f"https://{base_host}/projects/project-flags/",
        f"https://{base_host}/projects/settings/",
    ]

    def _norm(d: Dict[str, Any]) -> Dict[str, bool]:
        # accept multiple spellings/cases
        kmap = {
            "skip_supervisory": ["skip_supervisory", "skip_supervisor", "skip_super"],
            "maker_to_checker": ["maker_to_checker", "maker2checker", "maker_checker"],
            "checklist_repoetory": ["checklist_repoetory", "checklist_repository", "repo_on", "repository_on"],
        }
        out = {"skip_supervisory": False, "maker_to_checker": False, "checklist_repoetory": False}
        low = {str(k).lower(): v for k, v in (d or {}).items()}
        for std, variants in kmap.items():
            for v in variants:
                if v in low:
                    out[std] = boolish(low[v])
                    break
        return out

    # Defaults from settings (optional)
    defaults = getattr(settings, "DEFAULT_PROJECT_FLAGS", {"skip_supervisory": False, "maker_to_checker": False, "checklist_repoetory": False})

    # Prepare headers (preserve Authorization if available)
    hdrs = {}
    if headers:
        hdrs.update(headers)

    for url in endpoints:
        try:
            r = requests.get(url, params={"project_id": project_id}, headers=hdrs, timeout=5)
            if r.status_code == 200:
                data = r.json()
                # If the API returns a list, take the first
                if isinstance(data, list) and data:
                    data = data[0]
                if isinstance(data, dict):
                    merged = defaults.copy()
                    merged.update(_norm(data))
                    return merged
        except Exception:
            continue

    # If all calls fail:
    return defaults.copy()
