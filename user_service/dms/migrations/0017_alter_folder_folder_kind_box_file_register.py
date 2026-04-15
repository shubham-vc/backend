from django.db import migrations, models


def normalize_root_folder_title(name):
    if not name:
        return ""
    return " ".join(str(name).lower().split())


def set_box_file_register_kind(apps, schema_editor):
    Folder = apps.get_model("dms", "Folder")
    for f in Folder.objects.filter(parent__isnull=True):
        n = normalize_root_folder_title(f.name)
        if "register" in n and "box" in n and "file" in n:
            f.folder_kind = "box_file_register"
            f.save(update_fields=["folder_kind"])


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0016_alter_minimummanpowerentry_options_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="folder",
            name="folder_kind",
            field=models.CharField(
                choices=[
                    ("generic", "Generic"),
                    ("minimum_manpower", "Minimum manpower"),
                    ("qc_assets", "QC assets"),
                    ("communication_matrix", "Communication matrix"),
                    ("box_file_register", "Registers & box files"),
                ],
                db_index=True,
                default="generic",
                help_text="Frontend rendering hint for special folder behavior.",
                max_length=48,
            ),
        ),
        migrations.RunPython(set_box_file_register_kind, migrations.RunPython.noop),
    ]
