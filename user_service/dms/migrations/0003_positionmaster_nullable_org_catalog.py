# Generated manually — system-wide position catalog (nullable org_id).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0002_manpower_positions_and_requirements"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="positionmaster",
            name="uq_dms_position_org_name_global",
        ),
        migrations.AlterField(
            model_name="positionmaster",
            name="org_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text="Optional. Leave empty for system-wide catalog positions (is_global).",
                max_length=64,
                null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="positionmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    org_id__isnull=True,
                    project_id__isnull=True,
                    is_global=True,
                    is_deleted=False,
                ),
                fields=("name",),
                name="uq_dms_position_system_catalog_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="positionmaster",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    org_id__isnull=False,
                    project_id__isnull=True,
                    is_deleted=False,
                ),
                fields=("org_id", "name"),
                name="uq_dms_position_org_name_global_row",
            ),
        ),
    ]
