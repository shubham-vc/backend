from django.db import migrations, models


def mark_references_folder_upload_enabled(apps, schema_editor):
    Folder = apps.get_model("dms", "Folder")
    Folder.objects.filter(name__iexact="References").update(can_upload_files=True)


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0010_mmr_entry_actual_deployment_legend"),
    ]

    operations = [
        migrations.AddField(
            model_name="folder",
            name="can_upload_files",
            field=models.BooleanField(
                default=False,
                help_text="If enabled, folder view shows direct upload action in DMS UI.",
            ),
        ),
        migrations.RunPython(mark_references_folder_upload_enabled, migrations.RunPython.noop),
    ]

