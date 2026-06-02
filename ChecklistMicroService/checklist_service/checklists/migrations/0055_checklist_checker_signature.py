from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("checklists", "0054_add_safety_checklist_report_row"),
    ]

    operations = [
        migrations.AddField(
            model_name="checklist",
            name="checker_signature",
            field=models.ImageField(
                blank=True,
                help_text="Digital signature captured on final checker approval for safety report.",
                null=True,
                upload_to="checker_signatures/",
            ),
        ),
    ]

