from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from dms.models import Folder


KEEP_USERNAME = "AGadmin"
TARGET_ORG_ID = "188"
TARGET_PROJECT_ID = "145"

# First run True. After output check, change to False.
DRY_RUN = False


User = get_user_model()

try:
    user = User.objects.get(username=KEEP_USERNAME)
except User.DoesNotExist:
    raise SystemExit(f"User '{KEEP_USERNAME}' not found.")


qs = Folder.objects.filter(created_by=user).filter(
    Q(org_id="")
    | Q(org_id__isnull=True)
    | Q(project_id="")
    | Q(project_id__isnull=True)
)

total = qs.count()

root_count = qs.filter(parent__isnull=True).count()
child_count = qs.filter(parent__isnull=False).count()

print("DMS Folder Project Mapping")
print("-" * 80)
print(f"User: {user.username}")
print(f"User ID: {user.id}")
print(f"Target org_id: {TARGET_ORG_ID}")
print(f"Target project_id: {TARGET_PROJECT_ID}")
print(f"Folders to update: {total}")
print(f"Root folders: {root_count}")
print(f"Child folders: {child_count}")
print("-" * 80)

if DRY_RUN:
    print("DRY_RUN=True, so nothing was updated.")
    print("If output looks correct, set DRY_RUN=False and run again.")
else:
    with transaction.atomic():
        updated = qs.update(
            org_id=TARGET_ORG_ID,
            project_id=TARGET_PROJECT_ID,
        )

    print(f"Updated folders: {updated}")
    print("Mapping completed successfully.")
