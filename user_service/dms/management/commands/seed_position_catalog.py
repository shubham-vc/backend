"""Load system-wide global position titles (no org / no project)."""

from django.core.management.base import BaseCommand

from dms.manpower_models import PositionMaster

# Default catalog for minimum manpower and similar UIs (is_global, system-wide).
CATALOG_NAMES = [
    "Sr. Project Manager",
    "Construction Manager",
    "Document Controller",
    "Planning Engineer",
    "Site Engineers",
    "Site Supervisors/Foremen",
    "Accounts & Admin officer",
    "Stores officer",
    "Billing /QS Engineer",
    "Surveyor",
    "HSE officer",
    "HSE Steward",
    "Nurse/First Aider",
    "QA/QC Manager",
    "QA Engineer",
    "QC Engineer",
    "QC Lab/Concrete-Technicians",
    "PMV In-charge",
    "Plumber",
    "Electrician",
    "Mechanic",
]


class Command(BaseCommand):
    help = "Create or update system-wide PositionMaster rows (org_id empty, is_global=True)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print actions without writing to the database.",
        )

    def handle(self, *args, **options):
        dry = options["dry_run"]
        created = 0
        updated = 0
        for name in CATALOG_NAMES:
            name = (name or "").strip()
            if not name:
                continue
            if dry:
                self.stdout.write(f"[dry-run] would upsert: {name}")
                continue
            obj, was_created = PositionMaster.objects.update_or_create(
                name=name,
                org_id=None,
                project_id=None,
                defaults={
                    "is_global": True,
                    "is_active": True,
                    "description": "",
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
            if not (obj.code and str(obj.code).strip()):
                obj.save()
        if dry:
            self.stdout.write(self.style.WARNING(f"Dry run: {len(CATALOG_NAMES)} titles."))
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Position catalog: {created} created, {updated} updated (system-wide)."
                )
            )
