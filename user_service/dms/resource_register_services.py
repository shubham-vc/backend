from collections import OrderedDict

from django.db import transaction
from django.db.models import Q

from .manpower_models import MinimumManpowerEntry, MinimumManpowerTemplate
from .qc_asset_models import QCAssetEntry, QCAssetTemplate


def _merge_by_code(global_rows, org_rows):
    merged = OrderedDict()
    for row in global_rows:
        merged[row.code] = row
    for row in org_rows:
        merged[row.code] = row
    rows = list(merged.values())
    rows.sort(key=lambda x: (x.display_order, x.serial_no, x.id))
    return rows


def get_merged_minimum_manpower_templates(org_id: str, scope: str):
    global_rows = MinimumManpowerTemplate.objects.filter(
        is_active=True,
        is_global=True,
        org_id__isnull=True,
        scope=scope,
    ).order_by("display_order", "serial_no", "id")
    org_rows = MinimumManpowerTemplate.objects.filter(
        is_active=True,
        is_global=False,
        org_id=str(org_id),
        scope=scope,
    ).order_by("display_order", "serial_no", "id")
    return _merge_by_code(global_rows, org_rows)


def get_merged_qc_asset_templates(org_id: str, scope: str):
    global_rows = QCAssetTemplate.objects.filter(
        is_active=True,
        is_global=True,
        org_id__isnull=True,
    ).filter(Q(scope__isnull=True) | Q(scope=scope)).order_by("display_order", "serial_no", "id")
    org_rows = QCAssetTemplate.objects.filter(
        is_active=True,
        is_global=False,
        org_id=str(org_id),
    ).filter(Q(scope__isnull=True) | Q(scope=scope)).order_by("display_order", "serial_no", "id")
    return _merge_by_code(global_rows, org_rows)


def build_minimum_manpower_register_payload(org_id: str, project_id: str, scope: str):
    manpower_templates = get_merged_minimum_manpower_templates(org_id=org_id, scope=scope)
    template_ids = [t.id for t in manpower_templates]
    mmr_entry_map = {
        e.template_id: e
        for e in MinimumManpowerEntry.objects.filter(
            org_id=str(org_id),
            project_id=str(project_id),
            template_id__in=template_ids,
        )
    }
    built = [
        {
            "template_id": t.id,
            "entry_id": (mmr_entry_map.get(t.id).id if mmr_entry_map.get(t.id) else None),
            "is_custom": False,
            "serial_no": t.serial_no,
            "position": t.position,
            "min_experience_years": t.min_experience_years,
            "required_number": t.required_number,
            "actual_deployment": (
                mmr_entry_map.get(t.id).actual_deployment if mmr_entry_map.get(t.id) else None
            ),
            "deployment": mmr_entry_map.get(t.id).deployment if mmr_entry_map.get(t.id) else None,
            "remark": mmr_entry_map.get(t.id).remark if mmr_entry_map.get(t.id) else "",
        }
        for t in manpower_templates
    ]
    custom = (
        MinimumManpowerEntry.objects.filter(
            org_id=str(org_id),
            project_id=str(project_id),
            template_id__isnull=True,
        )
        .order_by("id")
        .select_related("template")
    )
    for e in custom:
        built.append(
            {
                "template_id": None,
                "entry_id": e.id,
                "is_custom": True,
                "serial_no": None,
                "position": e.position_label,
                "min_experience_years": e.min_experience_text,
                "required_number": e.required_number_text,
                "actual_deployment": e.actual_deployment or "",
                "deployment": e.deployment or "",
                "remark": e.remark or "",
            }
        )
    return {
        "project_id": str(project_id),
        "org_id": str(org_id),
        "scope": scope,
        "minimum_manpower": built,
    }


def build_qc_assets_register_payload(org_id: str, project_id: str, scope: str):
    qc_templates = get_merged_qc_asset_templates(org_id=org_id, scope=scope)
    template_ids = [t.id for t in qc_templates]
    qc_entry_map = {
        e.template_id: e
        for e in QCAssetEntry.objects.filter(
            org_id=str(org_id),
            project_id=str(project_id),
            template_id__in=template_ids,
        )
    }
    built = [
        {
            "template_id": t.id,
            "entry_id": (qc_entry_map.get(t.id).id if qc_entry_map.get(t.id) else None),
            "is_custom": False,
            "serial_no": t.serial_no,
            "description": t.description,
            "minimum_number": t.minimum_number,
            "actual_count": qc_entry_map.get(t.id).actual_count if qc_entry_map.get(t.id) else None,
            "remark": qc_entry_map.get(t.id).remark if qc_entry_map.get(t.id) else "",
        }
        for t in qc_templates
    ]
    custom = (
        QCAssetEntry.objects.filter(
            org_id=str(org_id),
            project_id=str(project_id),
            template_id__isnull=True,
        )
        .order_by("id")
        .select_related("template")
    )
    for e in custom:
        built.append(
            {
                "template_id": None,
                "entry_id": e.id,
                "is_custom": True,
                "serial_no": None,
                "description": e.description_label,
                "minimum_number": e.minimum_number_text,
                "actual_count": e.actual_count,
                "remark": e.remark or "",
            }
        )
    return {
        "project_id": str(project_id),
        "org_id": str(org_id),
        "scope": scope,
        "qc_assets": built,
    }


def build_resource_register_payload(org_id: str, project_id: str, scope: str):
    mm = build_minimum_manpower_register_payload(org_id, project_id, scope)
    qc = build_qc_assets_register_payload(org_id, project_id, scope)
    return {
        "project_id": mm["project_id"],
        "org_id": mm["org_id"],
        "scope": mm["scope"],
        "minimum_manpower": mm["minimum_manpower"],
        "qc_assets": qc["qc_assets"],
    }


def _normalize_mmr_deployment(raw):
    deployment = raw
    if deployment in (None, ""):
        return ""
    deployment = str(deployment).strip().upper()[:1]
    if deployment not in ("B", "P", "S"):
        raise ValueError("Invalid deployment. Use B/P/S or empty.")
    return deployment


def save_minimum_manpower_entries(
    *,
    org_id: str,
    project_id: str,
    minimum_manpower,
    user,
    purge_ad_hoc_missing_from_payload: bool = True,
):
    org_id = str(org_id)
    project_id = str(project_id)
    valid_mmr_templates = set(
        MinimumManpowerTemplate.objects.filter(
            is_active=True,
        ).filter(
            Q(is_global=True, org_id__isnull=True) | Q(is_global=False, org_id=org_id)
        ).values_list("id", flat=True)
    )
    template_rows = []
    custom_rows = []
    for row in minimum_manpower:
        tid = row.get("template_id")
        if tid is None or tid == "":
            custom_rows.append(row)
        else:
            template_rows.append(row)

    for row in template_rows:
        template_id = int(row["template_id"])
        if template_id not in valid_mmr_templates:
            raise ValueError(f"Invalid minimum_manpower template_id: {template_id}")
        deployment = _normalize_mmr_deployment(row.get("deployment", ""))
        ad_raw = row.get("actual_deployment", "")
        if ad_raw in (None, ""):
            actual_deployment = ""
        else:
            actual_deployment = str(ad_raw).strip()[:255]
        defaults = {
            "deployment": deployment,
            "actual_deployment": actual_deployment,
            "remark": row.get("remark", ""),
            "updated_by": user,
            "position_label": "",
            "min_experience_text": "",
            "required_number_text": "",
        }
        obj, created = MinimumManpowerEntry.objects.update_or_create(
            org_id=org_id,
            project_id=project_id,
            template_id=template_id,
            defaults=defaults,
        )
        if created:
            obj.created_by = user
            obj.save(update_fields=["created_by"])

    kept_custom_ids = set()
    for row in custom_rows:
        deployment = _normalize_mmr_deployment(row.get("deployment", ""))
        ad_raw = row.get("actual_deployment", "")
        if ad_raw in (None, ""):
            actual_deployment = ""
        else:
            actual_deployment = str(ad_raw).strip()[:255]
        pos = str(row.get("position") or row.get("position_label") or "").strip()[:500]
        min_exp = str(row.get("min_experience_years") or "").strip()[:128]
        req_n = str(row.get("required_number") or "").strip()[:128]
        defaults = {
            "deployment": deployment,
            "actual_deployment": actual_deployment,
            "remark": str(row.get("remark") or ""),
            "position_label": pos,
            "min_experience_text": min_exp,
            "required_number_text": req_n,
            "updated_by": user,
        }
        eid = row.get("entry_id")
        if eid not in (None, ""):
            eid = int(eid)
            obj = (
                MinimumManpowerEntry.objects.filter(
                    id=eid,
                    org_id=org_id,
                    project_id=project_id,
                    template_id__isnull=True,
                )
                .first()
            )
            if not obj:
                raise ValueError(f"Invalid minimum_manpower entry_id for custom row: {eid}")
            for k, v in defaults.items():
                setattr(obj, k, v)
            obj.save()
            kept_custom_ids.add(obj.id)
        else:
            obj = MinimumManpowerEntry.objects.create(
                org_id=org_id,
                project_id=project_id,
                template_id=None,
                created_by=user,
                **defaults,
            )
            kept_custom_ids.add(obj.id)

    if purge_ad_hoc_missing_from_payload:
        MinimumManpowerEntry.objects.filter(
            org_id=org_id,
            project_id=project_id,
            template_id__isnull=True,
        ).exclude(id__in=kept_custom_ids).delete()


def save_qc_assets_entries(
    *,
    org_id: str,
    project_id: str,
    qc_assets,
    user,
    purge_ad_hoc_missing_from_payload: bool = True,
):
    org_id = str(org_id)
    project_id = str(project_id)
    valid_qc_templates = set(
        QCAssetTemplate.objects.filter(
            is_active=True,
        ).filter(
            Q(is_global=True, org_id__isnull=True) | Q(is_global=False, org_id=org_id)
        ).values_list("id", flat=True)
    )
    template_rows = []
    custom_rows = []
    for row in qc_assets:
        tid = row.get("template_id")
        if tid is None or tid == "":
            custom_rows.append(row)
        else:
            template_rows.append(row)

    for row in template_rows:
        template_id = int(row["template_id"])
        if template_id not in valid_qc_templates:
            raise ValueError(f"Invalid qc_assets template_id: {template_id}")
        defaults = {
            "actual_count": row.get("actual_count"),
            "remark": row.get("remark", ""),
            "updated_by": user,
            "description_label": "",
            "minimum_number_text": "",
        }
        obj, created = QCAssetEntry.objects.update_or_create(
            org_id=org_id,
            project_id=project_id,
            template_id=template_id,
            defaults=defaults,
        )
        if created:
            obj.created_by = user
            obj.save(update_fields=["created_by"])

    kept_custom_ids = set()
    for row in custom_rows:
        desc = str(row.get("description") or row.get("description_label") or "").strip()[:255]
        min_n = str(row.get("minimum_number") or "").strip()[:128]
        defaults = {
            "actual_count": row.get("actual_count"),
            "remark": str(row.get("remark") or ""),
            "description_label": desc,
            "minimum_number_text": min_n,
            "updated_by": user,
        }
        eid = row.get("entry_id")
        if eid not in (None, ""):
            eid = int(eid)
            obj = (
                QCAssetEntry.objects.filter(
                    id=eid,
                    org_id=org_id,
                    project_id=project_id,
                    template_id__isnull=True,
                )
                .first()
            )
            if not obj:
                raise ValueError(f"Invalid qc_assets entry_id for custom row: {eid}")
            for k, v in defaults.items():
                setattr(obj, k, v)
            obj.save()
            kept_custom_ids.add(obj.id)
        else:
            obj = QCAssetEntry.objects.create(
                org_id=org_id,
                project_id=project_id,
                template_id=None,
                created_by=user,
                **defaults,
            )
            kept_custom_ids.add(obj.id)

    if purge_ad_hoc_missing_from_payload:
        QCAssetEntry.objects.filter(
            org_id=org_id,
            project_id=project_id,
            template_id__isnull=True,
        ).exclude(id__in=kept_custom_ids).delete()


@transaction.atomic
def save_resource_register_entries(
    *,
    org_id: str,
    project_id: str,
    minimum_manpower,
    qc_assets,
    user,
    save_minimum_manpower: bool = True,
    save_qc_assets: bool = True,
):
    if save_minimum_manpower:
        save_minimum_manpower_entries(
            org_id=org_id,
            project_id=project_id,
            minimum_manpower=minimum_manpower,
            user=user,
            purge_ad_hoc_missing_from_payload=True,
        )
    if save_qc_assets:
        save_qc_assets_entries(
            org_id=org_id,
            project_id=project_id,
            qc_assets=qc_assets,
            user=user,
            purge_ad_hoc_missing_from_payload=True,
        )
