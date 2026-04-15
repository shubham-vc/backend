# One active ManpowerRequirement per (org, project, position). Dedupe existing rows first.

from django.db import migrations, models
from django.utils import timezone


def soft_delete_duplicate_positions(apps, schema_editor):
    Mr = apps.get_model("dms", "ManpowerRequirement")
    active = Mr.objects.filter(is_deleted=False).order_by("org_id", "project_id", "position_id", "id")
    seen = set()
    dup_pks = []
    for row in active:
        key = (str(row.org_id), str(row.project_id), row.position_id)
        if key in seen:
            dup_pks.append(row.pk)
        else:
            seen.add(key)
    if dup_pks:
        now = timezone.now()
        Mr.objects.filter(pk__in=dup_pks).update(is_deleted=True, deleted_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0004_manpower_requirement_text_fields"),
    ]

    operations = [
        migrations.RunPython(soft_delete_duplicate_positions, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="manpowerrequirement",
            name="uq_dms_manpower_org_project_scope_position_active",
        ),
        migrations.AddConstraint(
            model_name="manpowerrequirement",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_deleted=False),
                fields=("org_id", "project_id", "position"),
                name="uq_dms_manpower_org_project_position_active",
            ),
        ),
    ]
