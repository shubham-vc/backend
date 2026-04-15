# Generated manually for QC asset catalog + requirements.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0006_merge_20260404_1237"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="QCAssetMaster",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("code", models.CharField(blank=True, db_index=True, max_length=64)),
                ("description", models.TextField(blank=True, default="")),
                (
                    "category",
                    models.CharField(
                        choices=[
                            ("qc_lab", "QC Lab"),
                            ("survey_instrument", "Survey instrument"),
                        ],
                        db_index=True,
                        max_length=32,
                    ),
                ),
                (
                    "asset_type",
                    models.CharField(
                        choices=[
                            ("instrument", "Instrument"),
                            ("equipment", "Equipment"),
                            ("tool", "Tool"),
                            ("accessory", "Accessory"),
                            ("consumable", "Consumable"),
                        ],
                        default="instrument",
                        max_length=32,
                    ),
                ),
                (
                    "unit",
                    models.CharField(
                        choices=[
                            ("nos", "Nos"),
                            ("each", "Each"),
                            ("set", "Set"),
                            ("kg", "Kg"),
                            ("ltr", "Ltr"),
                            ("na", "N/A"),
                        ],
                        default="nos",
                        max_length=16,
                    ),
                ),
                (
                    "org_id",
                    models.CharField(
                        blank=True, db_index=True, max_length=64, null=True
                    ),
                ),
                (
                    "project_id",
                    models.CharField(
                        blank=True, db_index=True, max_length=64, null=True
                    ),
                ),
                (
                    "is_global",
                    models.BooleanField(
                        default=False,
                        help_text="If true, asset is not tied to a single project (system or org-wide).",
                    ),
                ),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("sort_order", models.IntegerField(default=0)),
                ("calibration_required", models.BooleanField(default=False)),
                ("calibration_due_date", models.DateField(blank=True, null=True)),
                ("is_deleted", models.BooleanField(db_index=True, default=False)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="dms_qc_asset_masters_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="dms_qc_asset_masters_updated",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "dms_qc_asset_master",
                "ordering": ["category", "sort_order", "name", "id"],
            },
        ),
        migrations.CreateModel(
            name="QCAssetRequirement",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("org_id", models.CharField(db_index=True, max_length=64)),
                ("project_id", models.CharField(db_index=True, max_length=64)),
                (
                    "scope",
                    models.CharField(
                        choices=[
                            ("Civil", "Civil"),
                            ("Structure", "Structure"),
                            ("MEP", "MEP"),
                            ("Finishing", "Finishing"),
                            ("External works", "External works"),
                            ("General", "General"),
                        ],
                        db_index=True,
                        max_length=64,
                    ),
                ),
                (
                    "minimum_required",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Numeric minimum when known (e.g. 3).",
                        null=True,
                    ),
                ),
                (
                    "minimum_required_text",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text='Non-numeric minima (e.g. "AS REQUIRED", "1 SET").',
                        max_length=255,
                    ),
                ),
                ("actual_available", models.PositiveIntegerField(default=0)),
                ("remarks", models.TextField(blank=True, default="")),
                ("required_date", models.DateField(blank=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("draft", "Draft"),
                            ("open", "Open"),
                            ("available", "Available"),
                            ("partial", "Partial"),
                            ("closed", "Closed"),
                        ],
                        db_index=True,
                        default="draft",
                        max_length=32,
                    ),
                ),
                (
                    "approval_status",
                    models.CharField(
                        choices=[
                            ("not_applicable", "Not applicable"),
                            ("pending", "Pending"),
                            ("approved", "Approved"),
                            ("rejected", "Rejected"),
                        ],
                        db_index=True,
                        default="not_applicable",
                        max_length=32,
                    ),
                ),
                ("is_deleted", models.BooleanField(db_index=True, default=False)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="dms_qc_asset_requirements_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="dms_qc_asset_requirements_updated",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "asset",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="qc_requirements",
                        to="dms.qcassetmaster",
                    ),
                ),
            ],
            options={
                "db_table": "dms_qc_asset_requirement",
                "ordering": ["project_id", "scope", "created_at", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="qcassetmaster",
            index=models.Index(
                fields=["org_id", "project_id"],
                name="dms_qc_asse_org_id_proj_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="qcassetmaster",
            index=models.Index(
                fields=["category", "is_active"],
                name="dms_qc_asse_cat_active_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="qcassetmaster",
            constraint=models.UniqueConstraint(
                condition=(
                    (
                        models.Q(org_id__isnull=True)
                        | models.Q(org_id="")
                    )
                    & (
                        models.Q(project_id__isnull=True)
                        | models.Q(project_id="")
                    )
                    & models.Q(is_global=True, is_deleted=False)
                ),
                fields=("name",),
                name="uq_dms_qc_asset_system_catalog_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="qcassetmaster",
            constraint=models.UniqueConstraint(
                condition=(
                    models.Q(org_id__isnull=False)
                    & ~models.Q(org_id="")
                    & (
                        models.Q(project_id__isnull=True)
                        | models.Q(project_id="")
                    )
                    & models.Q(is_deleted=False)
                ),
                fields=("org_id", "name"),
                name="uq_dms_qc_asset_org_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="qcassetmaster",
            constraint=models.UniqueConstraint(
                condition=(
                    models.Q(project_id__isnull=False)
                    & ~models.Q(project_id="")
                    & models.Q(is_deleted=False)
                ),
                fields=("org_id", "project_id", "name"),
                name="uq_dms_qc_asset_org_project_name",
            ),
        ),
        migrations.AddIndex(
            model_name="qcassetrequirement",
            index=models.Index(
                fields=["org_id", "project_id"],
                name="dms_qc_asse_req_org_proj_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="qcassetrequirement",
            index=models.Index(
                fields=["org_id", "project_id", "scope"],
                name="dms_qc_asse_req_org_proj_sco_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="qcassetrequirement",
            index=models.Index(
                fields=["project_id", "status"],
                name="dms_qc_asse_req_proj_stat_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="qcassetrequirement",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_deleted=False),
                fields=("org_id", "project_id", "scope", "asset"),
                name="uq_dms_qc_req_org_project_scope_asset_active",
            ),
        ),
    ]
