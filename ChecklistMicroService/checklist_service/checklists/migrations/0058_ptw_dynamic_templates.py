import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("checklists", "0057_permit_to_work"),
    ]

    operations = [
        migrations.CreateModel(
            name="PTWApprovalFlow",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(db_index=True, max_length=64, unique=True)),
                ("name", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PTWChecklistTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255, unique=True)),
                ("description", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PTWFieldDefinition",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(db_index=True, max_length=128, unique=True)),
                ("label", models.CharField(max_length=255)),
                (
                    "field_type",
                    models.CharField(
                        choices=[
                            ("text", "Text"),
                            ("textarea", "Textarea"),
                            ("date", "Date"),
                            ("datetime", "Datetime"),
                            ("time", "Time"),
                            ("number", "Number"),
                            ("boolean", "Boolean"),
                            ("select", "Select"),
                            ("array", "Array"),
                            ("json", "JSON"),
                        ],
                        default="text",
                        max_length=32,
                    ),
                ),
                ("required_default", models.BooleanField(default=False)),
                ("default_value", models.JSONField(blank=True, default=dict)),
                ("validation_rules", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["key"]},
        ),
        migrations.CreateModel(
            name="PTWReportTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255, unique=True)),
                ("description", models.TextField(blank=True, default="")),
                ("file", models.FileField(blank=True, null=True, upload_to="ptw/report_templates/")),
                ("html_template", models.TextField(blank=True, default="")),
                ("placeholder_config", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PTWApprovalFlowStage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("stage_key", models.CharField(max_length=64)),
                ("stage_label", models.CharField(max_length=255)),
                ("role_name", models.CharField(blank=True, default="", max_length=255)),
                ("sort_order", models.PositiveIntegerField(db_index=True, default=0)),
                ("requires_signature", models.BooleanField(default=False)),
                ("is_final_stage", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "flow",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="stages", to="checklists.ptwapprovalflow"),
                ),
            ],
            options={"ordering": ["sort_order", "id"]},
        ),
        migrations.CreateModel(
            name="PTWChecklistQuestion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("question_key", models.CharField(blank=True, default="", max_length=128)),
                ("question", models.TextField()),
                ("options", models.JSONField(blank=True, default=list)),
                ("photo_required", models.BooleanField(default=False)),
                ("sort_order", models.PositiveIntegerField(db_index=True, default=0)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "template",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="questions", to="checklists.ptwchecklisttemplate"),
                ),
            ],
            options={"ordering": ["sort_order", "id"]},
        ),
        migrations.CreateModel(
            name="PTWFormTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(db_index=True, max_length=64)),
                ("name", models.CharField(max_length=255)),
                ("version", models.PositiveIntegerField(default=1)),
                ("description", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "approval_flow",
                    models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="form_templates", to="checklists.ptwapprovalflow"),
                ),
                (
                    "checklist_template",
                    models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="form_templates", to="checklists.ptwchecklisttemplate"),
                ),
                (
                    "report_template",
                    models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="form_templates", to="checklists.ptwreporttemplate"),
                ),
            ],
            options={"ordering": ["code", "-version"]},
        ),
        migrations.CreateModel(
            name="PTWFormTemplateField",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("required_override", models.BooleanField(blank=True, null=True)),
                ("sort_order", models.PositiveIntegerField(db_index=True, default=0)),
                ("visibility_rules", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "field_definition",
                    models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="template_links", to="checklists.ptwfielddefinition"),
                ),
                (
                    "template",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="fields", to="checklists.ptwformtemplate"),
                ),
            ],
            options={"ordering": ["sort_order", "id"]},
        ),
        migrations.AddField(
            model_name="permittowork",
            name="checklist_response",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="permittowork",
            name="form_data",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="permittowork",
            name="template",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="permits", to="checklists.ptwformtemplate"),
        ),
        migrations.AddField(
            model_name="permittowork",
            name="template_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="permittowork",
            name="template_version",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="permittowork",
            name="current_stage_config",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="active_permits", to="checklists.ptwapprovalflowstage"),
        ),
        migrations.AddField(
            model_name="permitsignature",
            name="flow_stage",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="permit_signatures", to="checklists.ptwapprovalflowstage"),
        ),
        migrations.AddField(
            model_name="permitsignature",
            name="signed_by_id",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="permitsignature",
            name="signature_type",
            field=models.CharField(blank=True, choices=[("prepared_by", "Prepared by"), ("checked_by", "Checked by"), ("authorized_by", "Authorized by")], max_length=32, null=True),
        ),
        migrations.AlterField(
            model_name="permitworkflowlog",
            name="from_stage",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AlterField(
            model_name="permitworkflowlog",
            name="to_stage",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="ptwapprovalflowstage",
            constraint=models.UniqueConstraint(fields=("flow", "stage_key"), name="uniq_ptw_flow_stage_key"),
        ),
        migrations.AddConstraint(
            model_name="ptwapprovalflowstage",
            constraint=models.UniqueConstraint(fields=("flow", "sort_order"), name="uniq_ptw_flow_stage_order"),
        ),
        migrations.AddConstraint(
            model_name="ptwchecklistquestion",
            constraint=models.UniqueConstraint(fields=("template", "sort_order"), name="uniq_ptw_checklist_q_template_order"),
        ),
        migrations.AddConstraint(
            model_name="ptwformtemplate",
            constraint=models.UniqueConstraint(fields=("code", "version"), name="uniq_ptw_template_code_version"),
        ),
        migrations.AddConstraint(
            model_name="ptwformtemplatefield",
            constraint=models.UniqueConstraint(fields=("template", "field_definition"), name="uniq_ptw_template_field_link"),
        ),
        migrations.AddConstraint(
            model_name="ptwformtemplatefield",
            constraint=models.UniqueConstraint(fields=("template", "sort_order"), name="uniq_ptw_template_field_order"),
        ),
        migrations.RemoveConstraint(
            model_name="permitsignature",
            name="uniq_permit_signature_type",
        ),
        migrations.AddConstraint(
            model_name="permitsignature",
            constraint=models.UniqueConstraint(condition=Q(signature_type__isnull=False), fields=("permit", "signature_type"), name="uniq_permit_signature_type"),
        ),
        migrations.AddConstraint(
            model_name="permitsignature",
            constraint=models.UniqueConstraint(condition=Q(flow_stage__isnull=False), fields=("permit", "flow_stage"), name="uniq_permit_signature_flow_stage"),
        ),
        migrations.AddIndex(
            model_name="permittowork",
            index=models.Index(fields=["template", "current_status", "created_at"], name="checklists_p_template_fa0497_idx"),
        ),
    ]
