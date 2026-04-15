# Custom (ad-hoc) register rows: nullable template + label fields on entry.

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0013_minimummanpowerentry_deployment_split"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="minimummanpowerentry",
            name="uq_dms_mmr_entry_project_template",
        ),
        migrations.AddField(
            model_name="minimummanpowerentry",
            name="min_experience_text",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Ad-hoc row: min experience when template is null.",
                max_length=128,
            ),
        ),
        migrations.AddField(
            model_name="minimummanpowerentry",
            name="position_label",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Ad-hoc row: position/title when template is null.",
                max_length=500,
            ),
        ),
        migrations.AddField(
            model_name="minimummanpowerentry",
            name="required_number_text",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Ad-hoc row: required headcount when template is null.",
                max_length=128,
            ),
        ),
        migrations.AlterField(
            model_name="minimummanpowerentry",
            name="template",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="entries",
                to="dms.minimummanpowertemplate",
            ),
        ),
        migrations.AddConstraint(
            model_name="minimummanpowerentry",
            constraint=models.UniqueConstraint(
                condition=Q(template__isnull=False),
                fields=("project_id", "template"),
                name="uq_dms_mmr_entry_project_template_when_set",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="qcassetentry",
            name="uq_dms_qc_entry_project_template",
        ),
        migrations.AddField(
            model_name="qcassetentry",
            name="description_label",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Ad-hoc row: description when template is null.",
                max_length=255,
            ),
        ),
        migrations.AddField(
            model_name="qcassetentry",
            name="minimum_number_text",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Ad-hoc row: minimum number text when template is null.",
                max_length=128,
            ),
        ),
        migrations.AlterField(
            model_name="qcassetentry",
            name="template",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="entries",
                to="dms.qcassettemplate",
            ),
        ),
        migrations.AddConstraint(
            model_name="qcassetentry",
            constraint=models.UniqueConstraint(
                condition=Q(template__isnull=False),
                fields=("project_id", "template"),
                name="uq_dms_qc_entry_project_template_when_set",
            ),
        ),
    ]
