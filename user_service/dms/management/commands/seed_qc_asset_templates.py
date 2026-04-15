"""Seed QCAssetTemplate rows from baseline QC lab instruments sheet."""

import re

from django.core.management.base import BaseCommand

from dms.manpower_models import ManpowerScope
from dms.qc_asset_models import QCAssetTemplate


BASELINE_QC_ROWS = [
    # serial_no, description, minimum_number, remarks_hint
    (1, "COMPRESSION TESTING MACHINE", "1", ""),
    (2, "PAN MIXER (Plant Location) for Trail mixes", "1", ""),
    (3, "CUBE VIBRATING MACHINE ( Concrete & Mortar)", "1 EACH", ""),
    (4, "SIEVE SHAKER MACHINE", "1", ""),
    (5, "THEMOSTATIC HOT AIR OVEN RANGE :300 0C", "1", ""),
    (6, "HOT PLATE RANGE : 0-100 C", "1", ""),
    (7, "IVORY MECHANICAL PLATFORM WEIGHING SCALES-100 KG", "1", ""),
    (8, "ELECTRONIC WEIGH BALANCE 10 KG & 100 KG", "1", ""),
    (9, "ELCOMETER (Dry film thickness meter)", "1", ""),
    (10, "PH METER (DIGITAL)", "1", ""),
    (11, "LABROTARY DIGITAL THERMOMETERS", "1", ""),
    (12, "HUMIDITY METER (HYGROMETERHY)", "1", ""),
    (13, "DIGITAL VERNIER CALIPER", "1", ""),
    (14, "STANDARD WIRE GAUGE", "1", ""),
    (15, "STANDARD PLATE GAUGE", "1", ""),
    (16, "SLUMP CONES", "3", ""),
    (17, "CONCRETE CUBE MOULDS", "AS REQURED", "IS 456, IS 4926"),
    (18, "MORTAR CUBE MOULDS", "15", ""),
    (19, "PROCTOR MOULD", "1", ""),
    (20, "VICAT APPARATUS", "1", ""),
    (21, "LIQUID LIMIT DEVICE (CASSAGRANDES APPARATUS)", "1", ""),
    (22, "RAPID MOISTURE METER", "1", ""),
    (23, "CORE CUTTER AND STEEL DOLLY WITH RAMMER", "3", ""),
    (24, "SAND POURING CYLINDER (100 MM) & (150 MM )", "1 EACH", ""),
    (25, "CONCRETE FLOW TEST TABLE APPARATUS", "1", ""),
    (26, "PVC MEASURING JAR 250 ML & 1000 ML", "1 EACH", ""),
    (27, "SOIL CONE PENETROMETER", "1", ""),
    (28, "METAL MEASURE (10 LITTER)", "1", ""),
    (29, "MICROMETER SCREW GAUGE", "1", ""),
    (30, "WOODEN MOISTURE  METER", "1", ""),
    (31, "PH METER", "1", ""),
    (32, "AGGREGATE IMPACT VALUE APPARATUS", "1", ""),
    (33, "AGGREGATE CRUSHING VALUE APPARATUS", "1", ""),
    (34, "TEST SIEVES BRASS 200 MM DIA.  (75 µ, 150 µ, 300 µ, 600 µ, 1.18, 2.36, 4.75, 10MM ,  LID/PAN )", "1", ""),
    (35, "TEST SIEVES GI (10MM, 4.75MM, 2.36MM, 1.18MM, 600 micron, 300 micron, 150 micron, 75 micron and Pan)", "1", ""),
    (36, "TEST SIEVES GI 300 MM DIA. (40,25,20,16,12.5,10,4.75,2.36,1.18,600 micron,300 micron,150 micron,75 micron & LID/PAN", "1", ""),
    (37, "FINENESS TEST SEIVES (150, 90, 75, 45 µ)", "1 EACH", ""),
    (38, "BULK DENSITY CYLINDER (3 LR & 15 LTR)", "1 EACH", ""),
    (39, "ELONGATION INDEX GAUGE", "1", ""),
    (40, "FLAKINESS INDEX GAUGE", "1", ""),
    (41, "GLASS MEASURING CYLINDER (500ML) & (1000ML)", "1 EACH", ""),
    (42, "PYCNOMETER", "1", ""),
    (43, "DIGITAL MOISTURE METER", "1", ""),
    (44, "REBOUND HAMMER", "1", ""),
    (45, "CURING TANK TEMPERATURE CONTROLLER SYSTEM WITH THERMOSTATE (Automatic Cutoff After Achieve Set Point 27 ±2)", "1", ""),
    (46, "STEEL SCALE - 01 METER", "1", ""),
    (47, "GI TRAY - 01 FEET (FOR OVEN)", "1", ""),
    (48, "CRACKWIDTH MEASURING SCALE", "1 SET", ""),
    (49, "WATER CANS-5 LTR", "AS REQURED", ""),
    (50, "TROWELS", "AS REQURED", ""),
    (51, "GHAMELA", "AS REQURED", ""),
    (52, "STEEL SCOPES - 1 & 2LTR", "AS REQURED", ""),
    (53, "WHEEL BARROWS", "AS REQURED", ""),
    (54, "MAGNETS", "AS REQURED", ""),
    (55, "Test Tubes", "-", ""),
]


def _to_code(description: str) -> str:
    txt = (description or "").upper().strip()
    txt = re.sub(r"[^A-Z0-9]+", "_", txt).strip("_")
    return txt[:64] or "QC_ASSET"


class Command(BaseCommand):
    help = "Create/update baseline global QCAssetTemplate rows."

    def add_arguments(self, parser):
        parser.add_argument(
            "--scope",
            default=ManpowerScope.CIVIL,
            choices=[c[0] for c in ManpowerScope.choices],
            help="Scope to seed against (default: Civil).",
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        scope = options["scope"]
        dry_run = options["dry_run"]
        created = 0
        updated = 0
        for serial_no, description, minimum_number, remarks_hint in BASELINE_QC_ROWS:
            code = _to_code(description)
            defaults = {
                "serial_no": serial_no,
                "description": description,
                "minimum_number": minimum_number or "",
                "remarks_hint": remarks_hint or "",
                "display_order": serial_no,
                "is_active": True,
                "is_global": True,
                "org_id": None,
            }
            if dry_run:
                self.stdout.write(f"[dry-run] upsert scope={scope} code={code}")
                continue
            obj, was_created = QCAssetTemplate.objects.update_or_create(
                scope=scope,
                code=code,
                is_global=True,
                org_id=None,
                defaults=defaults,
            )
            created += int(was_created)
            updated += int(not was_created)
            self.stdout.write(f"ok: {obj.scope} #{obj.serial_no} {obj.description[:60]}")

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run complete."))
        else:
            self.stdout.write(self.style.SUCCESS(f"QCAssetTemplate seeded: {created} created, {updated} updated."))

