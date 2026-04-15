# Split MMR entry: B/P/S legend -> `deployment`; free text -> `actual_deployment`.

from django.db import migrations, models


def forwards_move_legend(apps, schema_editor):
    MinimumManpowerEntry = apps.get_model("dms", "MinimumManpowerEntry")
    for e in MinimumManpowerEntry.objects.all():
        ad = str(getattr(e, "actual_deployment", "") or "").strip().upper()
        if ad in ("B", "P", "S"):
            e.deployment = ad
            e.actual_deployment = ""
            e.save(update_fields=["deployment", "actual_deployment"])


def backwards_merge_legend(apps, schema_editor):
    MinimumManpowerEntry = apps.get_model("dms", "MinimumManpowerEntry")
    for e in MinimumManpowerEntry.objects.all():
        dep = str(getattr(e, "deployment", "") or "").strip().upper()
        cur = str(getattr(e, "actual_deployment", "") or "").strip()
        if dep in ("B", "P", "S") and not cur:
            e.actual_deployment = dep
            e.save(update_fields=["actual_deployment"])


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0012_folder_folder_kind"),
    ]

    operations = [
        migrations.AddField(
            model_name="minimummanpowerentry",
            name="deployment",
            field=models.CharField(
                blank=True,
                choices=[("B", "B"), ("P", "P"), ("S", "S")],
                default="",
                help_text="Legend: B = From Beginning, P = Progressive, S = Shared Resource.",
                max_length=1,
            ),
        ),
        migrations.RunPython(forwards_move_legend, backwards_merge_legend),
        migrations.AlterField(
            model_name="minimummanpowerentry",
            name="actual_deployment",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Free-text actual deployment (counts, notes, etc.).",
                max_length=255,
            ),
        ),
    ]
