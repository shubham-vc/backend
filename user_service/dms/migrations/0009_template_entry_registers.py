from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0008_remove_positionmaster_uq_dms_position_org_project_name_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MinimumManpowerTemplate",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("org_id", models.CharField(blank=True, db_index=True, max_length=64, null=True)),
                ("is_global", models.BooleanField(db_index=True, default=True)),
                ("scope", models.CharField(choices=[("Civil", "Civil"), ("Structure", "Structure"), ("MEP", "MEP"), ("Finishing", "Finishing"), ("External works", "External works"), ("General", "General")], db_index=True, default="General", max_length=64)),
                ("code", models.CharField(help_text="Unique business key for global/org override (e.g. SR_PROJECT_MANAGER).", max_length=64)),
                ("serial_no", models.PositiveIntegerField(default=1)),
                ("position", models.CharField(max_length=255)),
                ("min_experience_years", models.CharField(blank=True, default="", max_length=128)),
                ("required_number", models.CharField(blank=True, default="", max_length=128)),
                ("remarks_hint", models.CharField(blank=True, default="", max_length=255)),
                ("display_order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_minimum_manpower_templates_created", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_minimum_manpower_templates_updated", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "dms_minimum_manpower_template",
                "ordering": ["display_order", "serial_no", "id"],
            },
        ),
        migrations.CreateModel(
            name="QCAssetTemplate",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("org_id", models.CharField(blank=True, db_index=True, max_length=64, null=True)),
                ("is_global", models.BooleanField(db_index=True, default=True)),
                ("scope", models.CharField(blank=True, choices=[("Civil", "Civil"), ("Structure", "Structure"), ("MEP", "MEP"), ("Finishing", "Finishing"), ("External works", "External works"), ("General", "General")], db_index=True, help_text="Optional scope filter; blank means all scopes.", max_length=64, null=True)),
                ("code", models.CharField(max_length=64)),
                ("serial_no", models.PositiveIntegerField(default=1)),
                ("description", models.CharField(max_length=255)),
                ("minimum_number", models.CharField(blank=True, default="", max_length=128)),
                ("remarks_hint", models.CharField(blank=True, default="", max_length=255)),
                ("display_order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_qc_asset_templates_created", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_qc_asset_templates_updated", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "dms_qc_asset_template",
                "ordering": ["display_order", "serial_no", "id"],
            },
        ),
        migrations.CreateModel(
            name="MinimumManpowerEntry",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("org_id", models.CharField(db_index=True, max_length=64)),
                ("project_id", models.CharField(db_index=True, max_length=64)),
                ("actual_deployment", models.IntegerField(blank=True, null=True)),
                ("remark", models.TextField(blank=True, default="")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_minimum_manpower_entries_created", to=settings.AUTH_USER_MODEL)),
                ("template", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entries", to="dms.minimummanpowertemplate")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_minimum_manpower_entries_updated", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "dms_minimum_manpower_entry",
                "ordering": ["project_id", "template__display_order", "template__serial_no", "id"],
            },
        ),
        migrations.CreateModel(
            name="QCAssetEntry",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("org_id", models.CharField(db_index=True, max_length=64)),
                ("project_id", models.CharField(db_index=True, max_length=64)),
                ("actual_count", models.IntegerField(blank=True, null=True)),
                ("remark", models.TextField(blank=True, default="")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_qc_asset_entries_created", to=settings.AUTH_USER_MODEL)),
                ("template", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entries", to="dms.qcassettemplate")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="dms_qc_asset_entries_updated", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "dms_qc_asset_entry",
                "ordering": ["project_id", "template__display_order", "template__serial_no", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="minimummanpowertemplate",
            index=models.Index(fields=["scope", "is_active", "display_order"], name="dms_minimum_scope_3f85f4_idx"),
        ),
        migrations.AddIndex(
            model_name="minimummanpowertemplate",
            index=models.Index(fields=["org_id", "scope", "is_active"], name="dms_minimum_org_id_8d43f2_idx"),
        ),
        migrations.AddConstraint(
            model_name="minimummanpowertemplate",
            constraint=models.UniqueConstraint(condition=models.Q(("is_global", True), ("org_id__isnull", True)), fields=("scope", "code"), name="uq_dms_mmr_template_global_scope_code"),
        ),
        migrations.AddConstraint(
            model_name="minimummanpowertemplate",
            constraint=models.UniqueConstraint(condition=models.Q(("is_global", False), ("org_id__isnull", False)), fields=("org_id", "scope", "code"), name="uq_dms_mmr_template_org_scope_code"),
        ),
        migrations.AddIndex(
            model_name="qcassettemplate",
            index=models.Index(fields=["scope", "is_active", "display_order"], name="dms_qcasset_scope_f998f8_idx"),
        ),
        migrations.AddIndex(
            model_name="qcassettemplate",
            index=models.Index(fields=["org_id", "scope", "is_active"], name="dms_qcasset_org_id_28263b_idx"),
        ),
        migrations.AddConstraint(
            model_name="qcassettemplate",
            constraint=models.UniqueConstraint(condition=models.Q(("is_global", True), ("org_id__isnull", True)), fields=("scope", "code"), name="uq_dms_qc_template_global_scope_code"),
        ),
        migrations.AddConstraint(
            model_name="qcassettemplate",
            constraint=models.UniqueConstraint(condition=models.Q(("is_global", False), ("org_id__isnull", False)), fields=("org_id", "scope", "code"), name="uq_dms_qc_template_org_scope_code"),
        ),
        migrations.AddIndex(
            model_name="minimummanpowerentry",
            index=models.Index(fields=["org_id", "project_id"], name="dms_minimum_org_id_4b3d7a_idx"),
        ),
        migrations.AddConstraint(
            model_name="minimummanpowerentry",
            constraint=models.UniqueConstraint(fields=("project_id", "template"), name="uq_dms_mmr_entry_project_template"),
        ),
        migrations.AddIndex(
            model_name="qcassetentry",
            index=models.Index(fields=["org_id", "project_id"], name="dms_qcasset_org_id_027f4a_idx"),
        ),
        migrations.AddConstraint(
            model_name="qcassetentry",
            constraint=models.UniqueConstraint(fields=("project_id", "template"), name="uq_dms_qc_entry_project_template"),
        ),
    ]

