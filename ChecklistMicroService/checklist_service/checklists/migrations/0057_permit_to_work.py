import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("checklists", "0056_checklist_maker_signature"),
    ]

    operations = [
        migrations.CreateModel(
            name="PermitToWork",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "permit_type",
                    models.CharField(
                        choices=[
                            ("blasting_work", "Blasting Work"),
                            ("confined_space_work", "Confined Space Work"),
                            ("electrical_work", "Electrical Work"),
                            ("excavation_work", "Excavation Work"),
                            ("general_work", "General Work"),
                            ("height_work", "Height Work"),
                            ("hot_work", "Hot Work"),
                            ("lifting_permit", "Lifting permit"),
                            ("night_work", "Night work"),
                            ("open_manhole_cutout", "Open manhole cutout"),
                        ],
                        db_index=True,
                        max_length=64,
                    ),
                ),
                ("applicant", models.CharField(max_length=512)),
                ("contractor", models.CharField(max_length=512)),
                ("authority", models.CharField(blank=True, max_length=512)),
                ("location", models.CharField(blank=True, max_length=1024)),
                ("type_and_scope", models.TextField(blank=True)),
                ("start_datetime", models.DateTimeField(blank=True, null=True)),
                ("validity_date", models.DateField(blank=True, null=True)),
                ("desired_datetime", models.DateTimeField(blank=True, null=True)),
                ("expiry_datetime", models.DateTimeField(blank=True, null=True)),
                ("no_workmens", models.PositiveIntegerField(blank=True, null=True)),
                ("worker_id", models.CharField(blank=True, max_length=255)),
                ("activity", models.TextField(blank=True)),
                ("activity_date", models.DateField(blank=True, null=True)),
                ("activity_start_time", models.TimeField(blank=True, null=True)),
                ("activity_end_time", models.TimeField(blank=True, null=True)),
                ("extension", models.TextField(blank=True)),
                ("remarks", models.TextField(blank=True)),
                (
                    "current_status",
                    models.CharField(
                        choices=[
                            ("draft", "Draft"),
                            ("submitted", "Submitted"),
                            ("contractor_safety_review", "Contractor safety review"),
                            ("supervisor_review", "Supervisor review"),
                            ("safety_review", "Safety review"),
                            ("approved", "Approved"),
                            ("rejected", "Rejected"),
                            ("hold", "Hold"),
                            ("stopped", "Stopped"),
                        ],
                        db_index=True,
                        default="draft",
                        max_length=64,
                    ),
                ),
                (
                    "current_stage",
                    models.CharField(
                        choices=[
                            ("maker", "Maker"),
                            ("contractor_safety", "Contractor safety"),
                            ("supervisor", "Supervisor"),
                            ("checker", "Checker"),
                            ("final_authority", "Final authority"),
                        ],
                        db_index=True,
                        default="maker",
                        max_length=64,
                    ),
                ),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("project_id", models.IntegerField(blank=True, db_index=True, null=True)),
                ("organization_id", models.IntegerField(blank=True, null=True)),
                ("created_by_id", models.IntegerField(blank=True, null=True)),
                ("updated_by_id", models.IntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="PermitChecklistQuestion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("question", models.TextField()),
                ("photo_required", models.BooleanField(default=False)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "permit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="checklist_questions",
                        to="checklists.permittowork",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.CreateModel(
            name="PermitWorker",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=512)),
                ("designation", models.CharField(blank=True, max_length=512)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "permit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="workers",
                        to="checklists.permittowork",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.CreateModel(
            name="PermitWorkflowLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "from_stage",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("maker", "Maker"),
                            ("contractor_safety", "Contractor safety"),
                            ("supervisor", "Supervisor"),
                            ("checker", "Checker"),
                            ("final_authority", "Final authority"),
                        ],
                        max_length=64,
                    ),
                ),
                (
                    "to_stage",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("maker", "Maker"),
                            ("contractor_safety", "Contractor safety"),
                            ("supervisor", "Supervisor"),
                            ("checker", "Checker"),
                            ("final_authority", "Final authority"),
                        ],
                        max_length=64,
                    ),
                ),
                (
                    "action",
                    models.CharField(
                        choices=[
                            ("submit", "Submit"),
                            ("approve", "Approve"),
                            ("reject", "Reject"),
                            ("hold", "Hold"),
                            ("stop", "Stop"),
                            ("reset", "Reset"),
                        ],
                        max_length=32,
                    ),
                ),
                ("remarks", models.TextField(blank=True)),
                ("performed_by_id", models.IntegerField(blank=True, null=True)),
                ("performed_at", models.DateTimeField(auto_now_add=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "permit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="workflow_logs",
                        to="checklists.permittowork",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="PermitSignature",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "signature_type",
                    models.CharField(
                        choices=[
                            ("prepared_by", "Prepared by"),
                            ("checked_by", "Checked by"),
                            ("authorized_by", "Authorized by"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "image",
                    models.ImageField(blank=True, null=True, upload_to="permit_signatures/"),
                ),
                ("signed_date", models.DateField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "permit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="signatures",
                        to="checklists.permittowork",
                    ),
                ),
            ],
            options={
                "ordering": ["signature_type"],
            },
        ),
        migrations.CreateModel(
            name="PermitEquipment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("equipment_name", models.CharField(max_length=512)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "permit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="equipments",
                        to="checklists.permittowork",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.CreateModel(
            name="PermitChecklistOption",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("value", models.CharField(max_length=512)),
                (
                    "submission",
                    models.CharField(choices=[("P", "Pass"), ("N", "Fail"), ("NA", "Not applicable")], max_length=8),
                ),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "question",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="options",
                        to="checklists.permitchecklistquestion",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="permitsignature",
            constraint=models.UniqueConstraint(fields=("permit", "signature_type"), name="uniq_permit_signature_type"),
        ),
        migrations.AddIndex(
            model_name="permittowork",
            index=models.Index(fields=["permit_type", "current_status", "created_at"], name="checklists_p_permit__5181b6_idx"),
        ),
    ]
