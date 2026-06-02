# Generated for Safety Checklist workflow (Option A - extend Checklist)

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('checklists', '0051_alter_safetychecklisttemplate_status'),
    ]

    operations = [
        migrations.AddField(
            model_name='checklist',
            name='safety_template_id',
            field=models.IntegerField(blank=True, db_index=True, help_text='FK to SafetyChecklistTemplate. Set only for safety inspection checklists.', null=True),
        ),
        migrations.CreateModel(
            name='SafetyChecklistWorkflowAssignment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order_index', models.PositiveIntegerField(help_text='1 = first receiver, 2 = second, etc.')),
                ('role', models.CharField(choices=[('INITIALIZER', 'Initializer'), ('MAKER', 'Maker'), ('CHECKER', 'Checker'), ('SUPERVISOR', 'Supervisor')], max_length=32)),
                ('user_id', models.IntegerField(help_text='User ID from Users microservice')),
                ('user_name', models.CharField(blank=True, default='', max_length=255)),
                ('checklist', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='safety_workflow_assignments', to='checklists.checklist')),
            ],
            options={
                'ordering': ['order_index', 'id'],
            },
        ),
        migrations.CreateModel(
            name='SafetyChecklistCurrentAssignee',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('user_id', models.IntegerField()),
                ('user_name', models.CharField(blank=True, default='', max_length=255)),
                ('step_index', models.PositiveIntegerField(default=0)),
                ('assigned_at', models.DateTimeField(auto_now_add=True)),
                ('checklist', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='safety_current_assignee', to='checklists.checklist')),
            ],
        ),
        migrations.AddIndex(
            model_name='safetychecklistworkflowassignment',
            index=models.Index(fields=['checklist', 'order_index'], name='safety_wf_asgn_check_idx'),
        ),
    ]
