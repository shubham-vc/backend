from django.db import migrations, models


def set_known_folder_kinds(apps, schema_editor):
    Folder = apps.get_model("dms", "Folder")
    Folder.objects.filter(name__iexact="Minimum Manpower").update(folder_kind="minimum_manpower")
    Folder.objects.filter(name__iexact="QC Assets").update(folder_kind="qc_assets")
    Folder.objects.filter(name__iexact="Communication Matrix").update(folder_kind="communication_matrix")


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0011_folder_can_upload_files"),
    ]

    operations = [
        migrations.AddField(
            model_name="folder",
            name="folder_kind",
            field=models.CharField(
                choices=[
                    ("generic", "Generic"),
                    ("minimum_manpower", "Minimum manpower"),
                    ("qc_assets", "QC assets"),
                    ("communication_matrix", "Communication matrix"),
                ],
                db_index=True,
                default="generic",
                help_text="Frontend rendering hint for special folder behavior.",
                max_length=48,
            ),
        ),
        migrations.RunPython(set_known_folder_kinds, migrations.RunPython.noop),
    ]

