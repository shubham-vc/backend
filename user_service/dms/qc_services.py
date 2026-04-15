"""QC asset helpers (bulk create, master resolution)."""

from __future__ import annotations

import re
from typing import Any

from django.db import IntegrityError, transaction

from .qc_asset_models import (
    QCAssetApprovalStatus,
    QCAssetCategory,
    QCAssetMaster,
    QCAssetRequirement,
    QCAssetRequirementStatus,
    QCAssetType,
    QCAssetUnit,
)


def get_or_create_project_qc_asset_master(
    *,
    org_id: str,
    project_id: str,
    raw_name: str,
    user: Any,
) -> QCAssetMaster:
    """Project-scoped QCAssetMaster by case-insensitive name; creates if missing."""
    name = (raw_name or "").strip()[:255]
    if not name:
        raise ValueError("description is required")
    oid = str(org_id).strip()
    pid = str(project_id).strip()
    qs = QCAssetMaster.objects.filter(
        org_id=oid,
        project_id=pid,
        is_deleted=False,
        name__iexact=name,
    )
    existing = qs.first()
    if existing:
        return existing
    m = QCAssetMaster(
        name=name,
        description="",
        category=QCAssetCategory.QC_LAB,
        asset_type=QCAssetType.EQUIPMENT,
        unit=QCAssetUnit.NOS,
        org_id=oid,
        project_id=pid,
        is_global=False,
        is_active=True,
        created_by=user if getattr(user, "is_authenticated", False) else None,
        updated_by=user if getattr(user, "is_authenticated", False) else None,
    )
    m.full_clean()
    try:
        m.save()
    except IntegrityError:
        again = QCAssetMaster.objects.filter(
            org_id=oid,
            project_id=pid,
            is_deleted=False,
            name__iexact=name,
        ).first()
        if again:
            return again
        raise
    return m


def parse_minimum_fields(min_raw: str) -> tuple[int | None, str]:
    s = (min_raw or "").strip()
    if not s:
        return None, ""
    if re.fullmatch(r"\d+", s):
        return int(s), ""
    return None, s[:255]


def parse_actual_available(actual_raw: str) -> int:
    s = (actual_raw or "").strip()
    if s and re.fullmatch(r"\d+", s):
        return int(s)
    return 0


def bulk_create_qc_requirements_from_lines(
    *,
    org_id: str,
    project_id: str,
    scope: str,
    lines: list[dict[str, Any]],
    user: Any,
) -> int:
    """
    For each line: get_or_create QCAssetMaster, then create QCAssetRequirement.
    Raises ValueError on duplicate requirement (same org, project, scope, asset).
    """
    oid = str(org_id).strip()
    pid = str(project_id).strip()
    sc = str(scope).strip()
    created = 0
    with transaction.atomic():
        for line in lines:
            desc = (line.get("description") or "").strip()
            if not desc:
                continue
            master = get_or_create_project_qc_asset_master(
                org_id=oid,
                project_id=pid,
                raw_name=desc,
                user=user,
            )
            if QCAssetRequirement.objects.filter(
                org_id=oid,
                project_id=pid,
                scope=sc,
                asset=master,
                is_deleted=False,
            ).exists():
                raise ValueError(f"Duplicate requirement for: {desc}")
            min_req, min_text = parse_minimum_fields(line.get("minimum_no") or "")
            actual = parse_actual_available(line.get("actual") or "")
            remark = (line.get("remark") or "")[:5000]
            r = QCAssetRequirement(
                org_id=oid,
                project_id=pid,
                scope=sc,
                asset=master,
                minimum_required=min_req,
                minimum_required_text=min_text,
                actual_available=actual,
                remarks=remark,
                status=QCAssetRequirementStatus.OPEN,
                approval_status=QCAssetApprovalStatus.NOT_APPLICABLE,
                created_by=user if getattr(user, "is_authenticated", False) else None,
                updated_by=user if getattr(user, "is_authenticated", False) else None,
            )
            r.full_clean()
            r.save()
            created += 1
    return created
