from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("vendors", "0005_merge_20260411_0020"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendorinvitation",
            name="organization_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text="Owning org from project service; used to scope vendor data.",
                max_length=32,
                null=True,
            ),
        ),
    ]
