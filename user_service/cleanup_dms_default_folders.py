from django.contrib.auth import get_user_model
from django.db import transaction

from dms.models import Folder, Document, DocumentFile, Draft

try:
    from dms.construction_programs_models import MinutesOfMeeting
except Exception:
    MinutesOfMeeting = None

try:
    from dms.box_file_models import BoxFileRegisterRow
except Exception:
    BoxFileRegisterRow = None


# Change this only if your current admin username is different
KEEP_USERNAME = "AGadmin"

# First run with True. After checking output, change to False.
DRY_RUN = False

DELETE_ROOT_NAMES = {"References", "Resources"}


def collect_descendant_ids(root_folder):
    ids = [root_folder.id]
    frontier = [root_folder.id]

    while frontier:
        children = list(
            Folder.objects.filter(parent_id__in=frontier).values_list("id", flat=True)
        )
        ids.extend(children)
        frontier = children

    return ids


def get_related_counts(folder_ids):
    counts = {
        "files": DocumentFile.objects.filter(folder_id__in=folder_ids).count(),
        "documents": Document.objects.filter(folder_id__in=folder_ids).count(),
        "drafts": Draft.objects.filter(folder_id__in=folder_ids).count(),
    }

    if MinutesOfMeeting is not None:
        counts["minutes_of_meeting"] = MinutesOfMeeting.objects.filter(
            folder_id__in=folder_ids
        ).count()

    if BoxFileRegisterRow is not None:
        counts["box_file_rows"] = BoxFileRegisterRow.objects.filter(
            folder_id__in=folder_ids
        ).count()

    total = sum(counts.values())
    return counts, total


User = get_user_model()

try:
    keep_user = User.objects.get(username=KEEP_USERNAME)
except User.DoesNotExist:
    raise SystemExit(f"User '{KEEP_USERNAME}' not found. Please correct KEEP_USERNAME.")

print("Keeping folders created by:")
print(f"User ID: {keep_user.id}")
print(f"Username: {keep_user.username}")
print("-" * 80)

candidate_roots = (
    Folder.objects.filter(
        parent__isnull=True,
        name__in=DELETE_ROOT_NAMES,
        org_id="",
        project_id="",
    )
    .exclude(created_by=keep_user)
    .select_related("created_by")
    .order_by("created_at")
)

safe_to_delete = []
blocked = []

for root in candidate_roots:
    folder_ids = collect_descendant_ids(root)
    counts, total_related = get_related_counts(folder_ids)

    item = {
        "root": root,
        "folder_ids": folder_ids,
        "folder_count": len(folder_ids),
        "counts": counts,
        "total_related": total_related,
    }

    if total_related == 0:
        safe_to_delete.append(item)
    else:
        blocked.append(item)

print(f"Candidate root folders found: {candidate_roots.count()}")
print(f"Safe root folders to delete: {len(safe_to_delete)}")
print(f"Blocked root folders because related data exists: {len(blocked)}")
print(
    f"Total folder rows that will be deleted: {sum(x['folder_count'] for x in safe_to_delete)}"
)
print("-" * 80)

if blocked:
    print("Blocked folders:")
    for item in blocked:
        root = item["root"]
        print(
            f"- {root.name} | id={root.id} | created_by={root.created_by_id} "
            f"| counts={item['counts']}"
        )

print("-" * 80)

if DRY_RUN:
    print("DRY_RUN=True, so nothing was deleted.")
    print("If output looks correct, set DRY_RUN=False and run again.")
else:
    with transaction.atomic():
        for item in safe_to_delete:
            root = item["root"]
            print(
                f"Deleting {root.name} | id={root.id} | created_by={root.created_by_id}"
            )
            root.delete()

    print("Cleanup completed successfully.")
