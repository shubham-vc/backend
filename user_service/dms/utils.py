from django.db.models import Prefetch

from .models import Folder


DEFAULT_REFERENCE_CHILDREN = [
    "Work Order",
    "BOQ",
    "Specification",
    "Approved make lists",
    "key plans & All Blocks plans",
]


def build_folder_tree(folders):
    """
    Build nested folder tree from queryset/list of Folder.
    """
    by_id = {}
    roots = []

    for f in folders:
        by_id[str(f.id)] = {
            "id": str(f.id),
            "name": f.name,
            "parent": str(f.parent_id) if f.parent_id else None,
            "sequence_no": f.sequence_no,
            "created_at": f.created_at,
            "children": [],
        }

    for f in folders:
        node = by_id[str(f.id)]
        if f.parent_id and str(f.parent_id) in by_id:
            by_id[str(f.parent_id)]["children"].append(node)
        else:
            roots.append(node)

    return roots

    
def get_user_folder_descendants(user, folder):
    """
    Returns queryset containing folder + all descendants for this user.
    """
    # BFS with IDs (safe, explicit)
    all_ids = [folder.id]
    idx = 0
    while idx < len(all_ids):
        current = all_ids[idx]
        child_ids = list(
            Folder.objects.filter(created_by=user, parent_id=current).values_list(
                "id", flat=True
            )
        )
        all_ids.extend(child_ids)
        idx += 1

    return Folder.objects.filter(created_by=user, id__in=all_ids)
