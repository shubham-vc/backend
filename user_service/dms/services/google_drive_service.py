import logging
import mimetypes
import os

from django.conf import settings
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger(__name__)

GOOGLE_SHEETS_MIME_TYPE = "application/vnd.google-apps.spreadsheet"

DRIVE_SCOPES = [
    # Least practical scope for app-created/managed files
    "https://www.googleapis.com/auth/drive",
]


class GoogleDriveConfigError(RuntimeError):
    pass


def get_drive_service():
    credentials_file = getattr(settings, "GOOGLE_SERVICE_ACCOUNT_FILE", "")

    if not credentials_file:
        raise GoogleDriveConfigError("GOOGLE_SERVICE_ACCOUNT_FILE is not configured.")

    if not os.path.exists(credentials_file):
        raise GoogleDriveConfigError(
            f"Google service account file not found: {credentials_file}"
        )

    credentials = service_account.Credentials.from_service_account_file(
        credentials_file,
        scopes=DRIVE_SCOPES,
    )

    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def _guess_mime_type(file_path, fallback="application/octet-stream"):
    guessed, _encoding = mimetypes.guess_type(file_path)
    return guessed or fallback


def maybe_share_with_domain(service, google_file_id):
    domain = str(getattr(settings, "GOOGLE_WORKSPACE_DOMAIN", "") or "").strip()
    if not domain:
        return

    role = str(
        getattr(settings, "GOOGLE_DRIVE_SHARE_ROLE", "writer") or "writer"
    ).strip()
    if role not in {"reader", "commenter", "writer"}:
        role = "writer"

    permission_body = {
        "type": "domain",
        "role": role,
        "domain": domain,
    }

    service.permissions().create(
        fileId=google_file_id,
        body=permission_body,
        fields="id",
        sendNotificationEmail=False,
        supportsAllDrives=True,
    ).execute()


def upload_and_convert_spreadsheet(
    *,
    local_file_path,
    original_name,
    source_mime_type="",
):
    parent_folder_id = str(
        getattr(settings, "GOOGLE_DRIVE_PARENT_FOLDER_ID", "") or ""
    ).strip()

    if not parent_folder_id:
        raise GoogleDriveConfigError("GOOGLE_DRIVE_PARENT_FOLDER_ID is not configured.")

    if not os.path.exists(local_file_path):
        raise FileNotFoundError(f"Original uploaded file not found: {local_file_path}")

    service = get_drive_service()

    clean_name = original_name or os.path.basename(local_file_path)
    sheet_name = os.path.splitext(clean_name)[0] or clean_name

    mime_type = source_mime_type or _guess_mime_type(local_file_path)

    media = MediaFileUpload(
        local_file_path,
        mimetype=mime_type,
        resumable=False,
    )

    body = {
        "name": sheet_name,
        "parents": [parent_folder_id],
        "mimeType": GOOGLE_SHEETS_MIME_TYPE,
    }

    logger.info("Uploading spreadsheet to Google Drive for conversion: %s", clean_name)

    created = (
        service.files()
        .create(
            body=body,
            media_body=media,
            fields="id, name, mimeType, webViewLink",
            supportsAllDrives=True,
        )
        .execute()
    )

    google_file_id = created.get("id")
    if not google_file_id:
        raise RuntimeError("Google Drive did not return a file ID.")

    maybe_share_with_domain(service, google_file_id)

    return {
        "google_drive_file_id": google_file_id,
        "google_sheet_url": created.get("webViewLink", ""),
        "google_mime_type": created.get("mimeType", GOOGLE_SHEETS_MIME_TYPE),
    }
