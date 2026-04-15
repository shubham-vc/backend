# ManpowerRequirement: min_experience, number_required, actual_deploy as free-text CharField.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0003_positionmaster_nullable_org_catalog"),
    ]

    operations = [
        migrations.AlterField(
            model_name="manpowerrequirement",
            name="min_experience",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Free text (e.g. '>3', '5 years', '3').",
                max_length=128,
            ),
        ),
        migrations.AlterField(
            model_name="manpowerrequirement",
            name="number_required",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Free text or digits (e.g. '2', 'As per BOQ').",
                max_length=128,
            ),
        ),
        migrations.AlterField(
            model_name="manpowerrequirement",
            name="actual_deploy",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Free text or digits.",
                max_length=128,
            ),
        ),
        migrations.AlterModelOptions(
            name="manpowerrequirement",
            options={
                "ordering": ["project_id", "scope", "created_at", "id"],
            },
        ),
    ]
