"""Seed MinimumManpowerTemplate rows from approved baseline list."""

import re

from django.core.management.base import BaseCommand

from dms.manpower_models import ManpowerScope, MinimumManpowerTemplate


BASELINE_ROWS = [
    # serial_no, position, min_experience_years, required_number, remarks_hint
    (1, "Sr. Project Manager", "15", "1", ""),
    (2, "Construction Manager", "10", "1", ""),
    (3, "Document Controller", "2", "1", ""),
    (4, "Planning Engineer", "5", "1", ""),
    (5, "Site Engineers", "3-5", "2", ""),
    (6, "Site Supervisors/Foremen", "2-5", "2", ""),
    (7, "Accounts & Admin officer", "3", "1", ""),
    (8, "Stores officer", "3", "1", ""),
    (9, "Billing /QS Engineer", "5", "1", ""),
    (10, "Surveyor", "5", "1", ""),
    (11, "HSE officer", "7", "1", ""),
    (12, "HSE Steward", "3-5", "1", "1 additional for every 50 Labours"),
    (13, "Nurse/First Aider", "3", "1", ""),
    (14, "QA/QC Manager", "6", "1", ""),
    (15, "QA Engineer", "3-5", "1", ""),
    (16, "QC Engineer", "3-5", "1", "1 additional for every 100 Labours"),
    (17, "QC Lab/Concrete-Technicians", "3-5", "1", ""),
    (18, "PMV In-charge", "5", "1", ""),
    (19, "Plumber", "", "1", ""),
    (20, "Electrician", "", "1", ""),
    (21, "Mechanic", "", "1", ""),
]


def _to_code(position: str) -> str:
    txt = (position or "").upper().strip()
    txt = re.sub(r"[^A-Z0-9]+", "_", txt).strip("_")
    return txt[:64] or "POSITION"


class Command(BaseCommand):
    help = "Create/update baseline global MinimumManpowerTemplate rows."

    def add_arguments(self, parser):
        parser.add_argument(
            "--scope",
            default=ManpowerScope.CIVIL,
            choices=[c[0] for c in ManpowerScope.choices],
            help="Scope to seed against (default: Civil).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print planned upserts only.",
        )

    def handle(self, *args, **options):
        scope = options["scope"]
        dry_run = options["dry_run"]
        created = 0
        updated = 0

        for serial_no, position, min_exp, required_no, remarks_hint in BASELINE_ROWS:
            code = _to_code(position)
            defaults = {
                "serial_no": serial_no,
                "position": position,
                "min_experience_years": min_exp or "",
                "required_number": required_no or "",
                "remarks_hint": remarks_hint or "",
                "display_order": serial_no,
                "is_active": True,
                "is_global": True,
                "org_id": None,
            }
            if dry_run:
                self.stdout.write(
                    f"[dry-run] upsert scope={scope} code={code} position={position}"
                )
                continue

            obj, was_created = MinimumManpowerTemplate.objects.update_or_create(
                scope=scope,
                code=code,
                is_global=True,
                org_id=None,
                defaults=defaults,
            )
            created += int(was_created)
            updated += int(not was_created)
            self.stdout.write(f"ok: {obj.scope} #{obj.serial_no} {obj.position}")

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run complete."))
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"MinimumManpowerTemplate seeded: {created} created, {updated} updated."
                )
            )

