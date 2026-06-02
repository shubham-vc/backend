from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("checklists", "0055_checklist_checker_signature"),
    ]

    operations = [
        migrations.AddField(
            model_name="checklist",
            name="maker_signature",
            field=models.ImageField(
                blank=True,
                help_text="Digital signature captured on maker's first full forward submit (safety only).",
                null=True,
                upload_to="maker_signatures/",
            ),
        ),
    ]
