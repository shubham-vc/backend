from django.db import transaction

from dms.models import Folder, Document, DocumentFile, Draft
from dms.construction_programs_models import MinutesOfMeeting
from dms.box_file_models import BoxFileRegisterRow


TARGET_ORG_ID = "188"
DEFAULT_PROJECT_ID = "145"

DRY_RUN = False


def clean(v):
    return str(v or "").strip()


def folder_scope(folder):
    if not folder:
        return TARGET_ORG_ID, DEFAULT_PROJECT_ID

    org_id = clean(folder.org_id) or TARGET_ORG_ID
    project_id = clean(folder.project_id) or DEFAULT_PROJECT_ID

    return org_id, project_id


print("DMS migration to: Folder org-scoped + Content project-scoped")
print("-" * 80)
print(f"TARGET_ORG_ID={TARGET_ORG_ID}")
print(f"DEFAULT_PROJECT_ID={DEFAULT_PROJECT_ID}")
print(f"DRY_RUN={DRY_RUN}")
print("-" * 80)


docs = Document.objects.filter(org_id="", project_id="")
files = DocumentFile.objects.filter(org_id="", project_id="")
drafts = Draft.objects.filter(org_id="", project_id="")
moms = MinutesOfMeeting.objects.filter(org_id="", project_id="")
box_rows = BoxFileRegisterRow.objects.filter(org_id="")

print(f"Documents to update: {docs.count()}")
print(f"Files to update: {files.count()}")
print(f"Drafts to update: {drafts.count()}")
print(f"MOM rows to update: {moms.count()}")
print(f"Box rows to update org_id: {box_rows.count()}")

folders_to_make_org_level = Folder.objects.filter(org_id=TARGET_ORG_ID).exclude(
    project_id=""
)

print(
    f"Folders to convert to org-level project_id='': {folders_to_make_org_level.count()}"
)
print("-" * 80)

if DRY_RUN:
    print("DRY_RUN=True. Nothing updated.")
    print("If output looks correct, set DRY_RUN=False and run again.")
else:
    with transaction.atomic():
        for obj in docs.select_related("folder"):
            org_id, project_id = folder_scope(obj.folder)
            obj.org_id = org_id
            obj.project_id = project_id
            obj.save(update_fields=["org_id", "project_id"])

        for obj in files.select_related("folder"):
            org_id, project_id = folder_scope(obj.folder)
            obj.org_id = org_id
            obj.project_id = project_id
            obj.save(update_fields=["org_id", "project_id"])

        for obj in drafts.select_related("folder"):
            org_id, project_id = folder_scope(obj.folder)
            obj.org_id = org_id
            obj.project_id = project_id
            obj.save(update_fields=["org_id", "project_id"])

        for obj in moms.select_related("folder"):
            org_id, project_id = folder_scope(obj.folder)
            obj.org_id = org_id
            obj.project_id = project_id
            obj.save(update_fields=["org_id", "project_id"])

        for obj in box_rows.select_related("folder"):
            org_id, _project_id = folder_scope(obj.folder)
            obj.org_id = org_id
            obj.save(update_fields=["org_id"])

        updated_folders = folders_to_make_org_level.update(project_id="")

    print("Migration completed successfully.")
