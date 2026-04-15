from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("vendors", "0002_vendorcommunicationcontact_position"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendorcommunicationcontact",
            name="escalation_level",
            field=models.CharField(
                default="E1",
                help_text="E1–E5; primary contact is E1.",
                max_length=8,
            ),
        ),
        migrations.AddField(
            model_name="vendorcommunicationcontact",
            name="escalation_trigger",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Per-contact trigger (same scale as vendor escalation trigger).",
                max_length=255,
            ),
        ),
    ]
