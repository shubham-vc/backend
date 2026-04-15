# Generated manually for Registers & Box Files register.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import dms.models


class Migration(migrations.Migration):

    dependencies = [
        ("dms", "0017_alter_folder_folder_kind_box_file_register"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="BoxFileRegisterRow",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("project_id", models.CharField(db_index=True, help_text="Project UUID string from the projects service (same as other DMS registers).", max_length=64)),
                ("register_type", models.CharField(choices=[("quality", "Quality"), ("hse", "HSE")], db_index=True, max_length=16)),
                ("sort_order", models.PositiveIntegerField(db_index=True, default=0)),
                ("file_name", models.CharField(blank=True, default="", max_length=500)),
                ("file_no", models.CharField(blank=True, default="", max_length=128)),
                ("remarks", models.TextField(blank=True, default="")),
                ("volumes", models.JSONField(default=list, help_text='List of volume labels, e.g. ["1","2"].')),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="box_file_register_rows_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "folder",
                    models.ForeignKey(
                        help_text="Must be a folder with folder_kind=box_file_register.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="box_file_register_rows",
                        to="dms.folder",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="box_file_register_rows_updated",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["register_type", "sort_order", "created_at", "id"],
            },
        ),
        migrations.CreateModel(
            name="BoxFileRowAttachment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                (
                    "file",
                    models.FileField(
                        upload_to="dms/box_file_attachments/%Y/%m/%d/",
                        validators=[dms.models.validate_file_size_10mb],
                    ),
                ),
                ("original_filename", models.CharField(max_length=255)),
                ("size", models.BigIntegerField()),
                ("content_type", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="box_file_row_attachments_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "row",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attachments",
                        to="dms.boxfileregisterrow",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="boxfileregisterrow",
            index=models.Index(
                fields=["folder", "project_id", "register_type", "sort_order"],
                name="dms_bfr_fldr_prj_reg_so",
            ),
        ),
        migrations.AddIndex(
            model_name="boxfileregisterrow",
            index=models.Index(
                fields=["created_by", "folder", "project_id"],
                name="dms_bfr_cb_fldr_prj",
            ),
        ),
        migrations.AddIndex(
            model_name="boxfilerowattachment",
            index=models.Index(fields=["row"], name="dms_bfa_row"),
        ),
        migrations.AddIndex(
            model_name="boxfilerowattachment",
            index=models.Index(fields=["created_by", "row"], name="dms_bfa_cb_row"),
        ),
    ]
