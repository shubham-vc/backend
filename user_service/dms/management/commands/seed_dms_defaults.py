from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model

from dms.models import Folder
from dms.utils import DEFAULT_REFERENCE_CHILDREN


class Command(BaseCommand):
    help = "Seed default DMS folder structure for all users."

    def handle(self, *args, **options):
        User = get_user_model()
        users = User.objects.all()
        total = 0

        for user in users:
            references, _ = Folder.objects.get_or_create(
                created_by=user,
                parent=None,
                name="References",
            )

            for child_name in DEFAULT_REFERENCE_CHILDREN:
                Folder.objects.get_or_create(
                    created_by=user,
                    parent=references,
                    name=child_name,
                )
            total += 1

        self.stdout.write(self.style.SUCCESS(f"Seeded DMS defaults for {total} users."))
