# Generated manually for folder sequence ordering support.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0018_box_file_register_models"),
    ]

    operations = [
        migrations.AddField(
            model_name="folder",
            name="sequence_no",
            field=models.PositiveIntegerField(
                db_index=True,
                default=0,
                help_text="Controls folder display order among sibling folders; lower numbers appear first.",
            ),
        ),
        migrations.AlterModelOptions(
            name="folder",
            options={"ordering": ["sequence_no", "name"]},
        ),
        migrations.AddIndex(
            model_name="folder",
            index=models.Index(fields=["parent", "sequence_no", "name"], name="dms_folder_parent__f638aa_idx"),
        ),
        migrations.AddIndex(
            model_name="folder",
            index=models.Index(
                fields=["created_by", "parent", "sequence_no", "name"],
                name="dms_folder_created_10c6d1_idx",
            ),
        ),
    ]
