"""Transactional sync for box-file register rows."""

from __future__ import annotations

import uuid
from typing import Any

from django.db import transaction

from .box_file_models import BoxFileRegisterRow, BoxFileRegisterType


def _normalize_volumes(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for v in raw:
        if isinstance(v, dict):
            out.append(str(v.get("volume", "") or "")[:64])
        else:
            out.append(str(v or "")[:64])
    return out


def _parse_uuid(val: Any) -> uuid.UUID | None:
    if val is None or val == "":
        return None
    try:
        return uuid.UUID(str(val))
    except (ValueError, TypeError, AttributeError):
        return None


@transaction.atomic
def sync_box_file_register_rows(
    *,
    user,
    folder,
    project_id: str,
    quality_rows: list[dict],
    hse_rows: list[dict],
) -> None:
    """Upsert rows per register type; delete DB rows not present in payload (by id)."""
    pid = str(project_id).strip()[:64]
    for register_type, rows_data in (
        (BoxFileRegisterType.QUALITY, quality_rows),
        (BoxFileRegisterType.HSE, hse_rows),
    ):
        if not isinstance(rows_data, list):
            rows_data = []
        _sync_rows_for_type(user, folder, pid, register_type, rows_data)


def _sync_rows_for_type(
    user,
    folder,
    project_id: str,
    register_type: str,
    rows_data: list[dict],
) -> None:
    qs = BoxFileRegisterRow.objects.filter(
        folder=folder,
        project_id=project_id,
        register_type=register_type,
        created_by=user,
    )

    kept_ids: set[uuid.UUID] = set()
    for item in rows_data:
        uid = _parse_uuid(item.get("id"))
        if uid:
            kept_ids.add(uid)

    qs.exclude(pk__in=kept_ids).delete()

    for idx, item in enumerate(rows_data):
        if not isinstance(item, dict):
            continue
        sort_order = item.get("sort_order", idx)
        try:
            sort_order = int(sort_order)
        except (TypeError, ValueError):
            sort_order = idx
        if sort_order < 0:
            sort_order = idx

        file_name = str(item.get("file_name", "") or "")[:500]
        file_no = str(item.get("file_no", "") or "")[:128]
        remarks = str(item.get("remarks", "") or "")[:5000]
        volumes = _normalize_volumes(item.get("volumes"))

        rid = _parse_uuid(item.get("id"))
        obj = None
        if rid:
            obj = BoxFileRegisterRow.objects.filter(
                pk=rid,
                folder=folder,
                project_id=project_id,
                register_type=register_type,
                created_by=user,
            ).first()

        if obj:
            obj.sort_order = sort_order
            obj.file_name = file_name
            obj.file_no = file_no
            obj.remarks = remarks
            obj.volumes = volumes
            obj.updated_by = user
            obj.save(
                update_fields=[
                    "sort_order",
                    "file_name",
                    "file_no",
                    "remarks",
                    "volumes",
                    "updated_by",
                    "updated_at",
                ]
            )
        else:
            new_id = rid if rid and not BoxFileRegisterRow.objects.filter(pk=rid).exists() else uuid.uuid4()
            BoxFileRegisterRow.objects.create(
                id=new_id,
                created_by=user,
                updated_by=user,
                folder=folder,
                project_id=project_id,
                register_type=register_type,
                sort_order=sort_order,
                file_name=file_name,
                file_no=file_no,
                remarks=remarks,
                volumes=volumes,
            )


def build_box_file_register_payload(*, user, folder, project_id: str, request=None) -> dict:
    pid = str(project_id).strip()[:64]
    qs = (
        BoxFileRegisterRow.objects.filter(
            folder=folder,
            project_id=pid,
            created_by=user,
        )
        .prefetch_related("attachments")
        .order_by("register_type", "sort_order", "created_at", "id")
    )
    quality_rows = []
    hse_rows = []
    for row in qs:
        payload = _row_to_dict(row, request)
        if row.register_type == BoxFileRegisterType.HSE:
            hse_rows.append(payload)
        else:
            quality_rows.append(payload)
    return {
        "folder": str(folder.id),
        "project_id": pid,
        "quality_rows": quality_rows,
        "hse_rows": hse_rows,
    }


def _attachment_to_dict(att, request) -> dict:
    file_url = None
    if att.file:
        url = att.file.url
        file_url = request.build_absolute_uri(url) if request else url
    return {
        "id": str(att.id),
        "original_filename": att.original_filename,
        "size": att.size,
        "content_type": att.content_type,
        "file_url": file_url,
        "created_at": att.created_at.isoformat() if att.created_at else None,
    }


def _row_to_dict(row: BoxFileRegisterRow, request) -> dict:
    atts = [_attachment_to_dict(a, request) for a in row.attachments.all()]
    return {
        "id": str(row.id),
        "sort_order": row.sort_order,
        "file_name": row.file_name,
        "file_no": row.file_no,
        "remarks": row.remarks,
        "volumes": row.volumes if isinstance(row.volumes, list) else [],
        "attachments": atts,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
