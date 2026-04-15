"""
Load global QC lab + survey instrument rows into ``QCAssetMaster`` (system catalog).

Usage::

    python manage.py seed_qc_assets

Duplicates are avoided via ``update_or_create`` on (system-global) name.
"""

from django.core.management.base import BaseCommand

from dms.qc_asset_models import QCAssetCategory, QCAssetMaster, QCAssetType, QCAssetUnit


# Curated list: aligns with typical construction QC registers + survey kit.
GLOBAL_QC_CATALOG = [
    # QC Lab
    {
        "name": "Compression testing machine",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Universal testing machine (UTM)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Slump cone apparatus",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "Vibrating table (cube mould)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Concrete cube moulds (150 mm)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.TOOL,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Weigh batcher / electronic balance",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Oven (hot air)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Sieve shaker set",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "Aggregate impact value apparatus",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "CBR apparatus",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "Field density apparatus (sand replacement)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "Rebound hammer (Schmidt)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Ultrasonic pulse velocity tester",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Cover meter (rebar locator)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Cube curing tank",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Measuring cylinder (graduated)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.TOOL,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Thermometer (digital infrared)",
        "category": QCAssetCategory.QC_LAB,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    # Survey instruments
    {
        "name": "Total station",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Auto level",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Theodolite",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "GPS rover & base",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.EQUIPMENT,
        "unit": QCAssetUnit.SET,
        "calibration_required": True,
    },
    {
        "name": "Laser scanner (3D)",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.INSTRUMENT,
        "unit": QCAssetUnit.NOS,
        "calibration_required": True,
    },
    {
        "name": "Measuring tape (30 m / 50 m)",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.TOOL,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
    {
        "name": "Prism set & pole",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.ACCESSORY,
        "unit": QCAssetUnit.SET,
        "calibration_required": False,
    },
    {
        "name": "Tripod (survey)",
        "category": QCAssetCategory.SURVEY_INSTRUMENT,
        "asset_type": QCAssetType.ACCESSORY,
        "unit": QCAssetUnit.NOS,
        "calibration_required": False,
    },
]


class Command(BaseCommand):
    help = "Seed global QC asset master catalog (no org/project)."

    def handle(self, *args, **options):
        created = 0
        updated = 0
        for sort_order, row in enumerate(GLOBAL_QC_CATALOG):
            name = row["name"].strip()
            obj, was_created = QCAssetMaster.objects.update_or_create(
                name=name,
                org_id=None,
                project_id=None,
                is_global=True,
                is_deleted=False,
                defaults={
                    "category": row["category"],
                    "asset_type": row.get("asset_type", QCAssetType.INSTRUMENT),
                    "unit": row.get("unit", QCAssetUnit.NOS),
                    "description": row.get("description", ""),
                    "is_active": True,
                    "sort_order": sort_order,
                    "calibration_required": row.get("calibration_required", False),
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
            if not (obj.code and str(obj.code).strip()):
                obj.save()
        self.stdout.write(
            self.style.SUCCESS(
                f"QC catalog: {created} created, {updated} updated (total {len(GLOBAL_QC_CATALOG)} definitions)."
            )
        )
