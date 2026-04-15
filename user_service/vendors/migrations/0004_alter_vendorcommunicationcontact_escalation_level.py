from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("vendors", "0003_vendorcommunicationcontact_escalation"),
    ]

    operations = [
        migrations.AlterField(
            model_name="vendorcommunicationcontact",
            name="escalation_level",
            field=models.CharField(
                default="E2",
                help_text="E2–E5 for CC contacts; E1 is the invited vendor (Vendor record).",
                max_length=8,
            ),
        ),
    ]
