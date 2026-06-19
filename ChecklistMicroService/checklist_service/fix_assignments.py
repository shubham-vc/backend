import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'checklist_service.settings')
django.setup()

from checklists.models import PermitToWork, PermitStageAssignment

permits = PermitToWork.objects.filter(current_status='in_review')
count = 0
for p in permits:
    if not p.current_stage_config:
        continue
    assignment = PermitStageAssignment.objects.filter(
        permit=p, 
        flow_stage=p.current_stage_config
    ).order_by('-id').first()
    
    if assignment and not assignment.is_current:
        assignment.is_current = True
        assignment.save()
        count += 1

print(f"Fixed {count} assignments")
