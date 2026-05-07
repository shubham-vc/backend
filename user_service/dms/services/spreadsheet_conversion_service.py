import logging
import mimetypes
import os
import threading

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from dms.models import DocumentFile
from dms.services.google_drive_service import upload_and_convert_spreadsheet

logger = logging.getLogger(__name__)

SUPPORTED_SPREADSHEET_EXTENSIONS = {"xls", "xlsx", "xlsm", "xlsb", "csv"}


def normalize_extension(value):
    text = str(value or "").split("?")[0].split("#")[0]
    base = os.path.basename(text)

    if "." not in base:
        return ""

    return base.rsplit(".", 1)[-1].lower().strip()


def is_supported_spreadsheet_extension(extension):
    return str(extension or "").lower().strip() in SUPPORTED_SPREADSHEET_EXTENSIONS


def is_spreadsheet_document_file(document_file):
    extension = str(getattr(document_file, "extension", "") or "").lower().strip()

    if not extension:
        extension = normalize_extension(
            getattr(document_file, "name", "")
            or getattr(getattr(document_file, "file", None), "name", "")
        )

    return is_supported_spreadsheet_extension(extension)


def prepare_document_file_conversion_metadata(document_file):
    """
    Called immediately after upload save.
    It stores extension/mime_type and marks Excel/CSV as pending.
    """
    original_name = (
        getattr(document_file, "name", "")
        or getattr(getattr(document_file, "file", None), "name", "")
        or ""
    )

    extension = normalize_extension(original_name)

    mime_type = ""
    uploaded_file = getattr(document_file, "file", None)

    # DRF uploaded file content_type is not always available after model save,
    # so fallback to mimetypes.
    if uploaded_file:
        try:
            mime_type = getattr(uploaded_file.file, "content_type", "") or ""
        except Exception:
            mime_type = ""

    if not mime_type:
        mime_type = mimetypes.guess_type(original_name)[0] or ""

    if is_supported_spreadsheet_extension(extension):
        status = DocumentFile.ConversionStatus.PENDING
    else:
        status = DocumentFile.ConversionStatus.NOT_REQUIRED

    DocumentFile.objects.filter(pk=document_file.pk).update(
        extension=extension,
        mime_type=mime_type,
        conversion_status=status,
        conversion_error="",
    )

    document_file.extension = extension
    document_file.mime_type = mime_type
    document_file.conversion_status = status
    document_file.conversion_error = ""

    return status == DocumentFile.ConversionStatus.PENDING


def convert_document_file_to_google_sheet(document_file_id):
    """
    Idempotent conversion worker.
    Later you can call this from Celery without changing upload/open views.
    """
    document_file = DocumentFile.objects.get(pk=document_file_id)

    if not is_spreadsheet_document_file(document_file):
        DocumentFile.objects.filter(pk=document_file.pk).update(
            conversion_status=DocumentFile.ConversionStatus.NOT_REQUIRED,
            conversion_error="",
        )
        return

    if (
        document_file.conversion_status == DocumentFile.ConversionStatus.COMPLETED
        and document_file.google_sheet_url
    ):
        return

    DocumentFile.objects.filter(pk=document_file.pk).update(
        conversion_status=DocumentFile.ConversionStatus.PROCESSING,
        conversion_started_at=timezone.now(),
        conversion_attempts=F("conversion_attempts") + 1,
        conversion_error="",
    )

    document_file.refresh_from_db()

    try:
        try:
            local_file_path = document_file.file.path
        except NotImplementedError as exc:
            raise RuntimeError(
                "Current storage backend does not provide local file path. "
                "For S3/cloud storage, download to a temp file before conversion."
            ) from exc

        result = upload_and_convert_spreadsheet(
            local_file_path=local_file_path,
            original_name=document_file.name,
            source_mime_type=document_file.mime_type,
        )

        DocumentFile.objects.filter(pk=document_file.pk).update(
            google_drive_file_id=result.get("google_drive_file_id", ""),
            google_sheet_url=result.get("google_sheet_url", ""),
            google_mime_type=result.get("google_mime_type", ""),
            conversion_status=DocumentFile.ConversionStatus.COMPLETED,
            converted_at=timezone.now(),
            conversion_error="",
        )

        logger.info(
            "DMS spreadsheet converted successfully. file_id=%s google_file_id=%s",
            document_file.pk,
            result.get("google_drive_file_id", ""),
        )

    except Exception as exc:
        logger.exception(
            "DMS spreadsheet conversion failed. file_id=%s",
            document_file.pk,
        )

        DocumentFile.objects.filter(pk=document_file.pk).update(
            conversion_status=DocumentFile.ConversionStatus.FAILED,
            conversion_error=str(exc)[:5000],
        )


def enqueue_spreadsheet_conversion(document_file_id):
    """
    Production-ready boundary:
    - Local/dev can run sync.
    - Fallback can run thread.
    - Later Celery can call convert_document_file_to_google_sheet.delay(id).
    """
    if getattr(settings, "DMS_SPREADSHEET_CONVERSION_SYNC", False):
        convert_document_file_to_google_sheet(document_file_id)
        return

    if getattr(settings, "DMS_SPREADSHEET_CONVERSION_USE_THREAD", False):
        thread = threading.Thread(
            target=convert_document_file_to_google_sheet,
            args=(document_file_id,),
            daemon=True,
        )
        thread.start()
        return

    logger.warning(
        "Spreadsheet conversion queued but no worker configured. file_id=%s",
        document_file_id,
    )
