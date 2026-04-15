from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dms", "0009_template_entry_registers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="minimummanpowerentry",
            name="actual_deployment",
            field=models.CharField(
                blank=True,
                choices=[("B", "From Beginning"), ("P", "Progressive"), ("S", "Shared Resource")],
                default="",
                help_text="Legend: B = From Beginning, P = Progressive, S = Shared Resource.",
                max_length=1,
            ),
        ),
    ]

