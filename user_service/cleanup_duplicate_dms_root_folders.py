from django.db import transaction

from dms.models import Folder, Document, DocumentFile, Draft
from dms.construction_programs_models import MinutesOfMeeting
from dms.box_file_models import BoxFileRegisterRow


TARGET_ORG_ID = "188"
TARGET_PROJECT_ID = "155"

ROOT_NAMES = ["Resources"]

DRY_RUN = False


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


def related_counts(folder_ids):
    counts = {
        "documents": Document.objects.filter(folder_id__in=folder_ids).count(),
        "files": DocumentFile.objects.filter(folder_id__in=folder_ids).count(),
        "drafts": Draft.objects.filter(folder_id__in=folder_ids).count(),
        "mom": MinutesOfMeeting.objects.filter(folder_id__in=folder_ids).count(),
        "box_rows": BoxFileRegisterRow.objects.filter(folder_id__in=folder_ids).count(),
    }
    return counts, sum(counts.values())


print("DMS duplicate root cleanup")
print("-" * 80)
print(f"org_id={TARGET_ORG_ID}, project_id={TARGET_PROJECT_ID}")
print(f"DRY_RUN={DRY_RUN}")
print("-" * 80)

with transaction.atomic():
    for root_name in ROOT_NAMES:
        roots = list(
            Folder.objects.filter(
                org_id=TARGET_ORG_ID,
                project_id=TARGET_PROJECT_ID,
                parent__isnull=True,
                name=root_name,
            ).order_by("created_at", "id")
        )

        if not roots:
            print(f"{root_name}: no roots found")
            continue

        both_root = next(
            (r for r in roots if r.project_category == Folder.ProjectCategory.BOTH),
            None,
        )
        keep = both_root or roots[0]

        print(f"\n{root_name}: found {len(roots)} root(s)")
        print(f"Keeping: {keep.id} category={keep.project_category}")

        if keep.project_category != Folder.ProjectCategory.BOTH:
            print(f"Will update kept {root_name} to BOTH")
            if not DRY_RUN:
                keep.project_category = Folder.ProjectCategory.BOTH
                keep.save(update_fields=["project_category"])

        duplicates = [r for r in roots if r.id != keep.id]

        for dup in duplicates:
            folder_ids = collect_descendant_ids(dup)
            counts, total = related_counts(folder_ids)

            print(
                f"Duplicate: {dup.id} category={dup.project_category} "
                f"folders={len(folder_ids)} related={counts}"
            )

            if total == 0:
                print(f"Safe to delete duplicate tree: {dup.id}")
                if not DRY_RUN:
                    dup.delete()
            else:
                print(f"BLOCKED: related data exists, not deleting {dup.id}")

print("-" * 80)
if DRY_RUN:
    print("Dry run only. Set DRY_RUN=False after checking output.")
else:
    print("Cleanup completed.")
