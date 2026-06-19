import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'checklist_service.settings')
django.setup()

from checklists.permit_models import PermitToWork, PermitWorkflowLog, PermitStageAssignment

print("\n" + "="*140)
print(" WORK PERMIT TABLE (checklists_permitttowork) - Latest 15 Records")
print("="*140)
print(f"{'ID':<5} | {'Template':<32} | {'Status':<12} | {'Stage':<25} | {'Contractor':<20} | {'Location':<25} | {'Created':<18}")
print("-"*140)

permits = PermitToWork.objects.all().order_by('-created_at')[:15]
for p in permits:
    fd = p.form_data or {}
    template_name = (p.template.name if p.template else "N/A")[:30]
    status = str(p.current_status or "-")[:12]
    stage = str(p.current_stage or "-")[:25]
    contractor = str(fd.get("nameOfContractor") or "-")[:20]
    location = str(fd.get("workLocation") or "-")[:25]
    created = p.created_at.strftime("%d-%m-%Y %H:%M") if p.created_at else "-"
    print(f"{p.id:<5} | {template_name:<32} | {status:<12} | {stage:<25} | {contractor:<20} | {location:<25} | {created:<18}")

print("="*140)
print(f"Total Permits: {PermitToWork.objects.count()}")

# ---- FORM DATA TABLE for latest permit ----
latest = PermitToWork.objects.order_by('-created_at').first()
if latest:
    fd = latest.form_data or {}
    print(f"\n\n{'='*80}")
    print(f" FORM DATA of Permit ID #{latest.id} ({latest.template.name if latest.template else 'N/A'})")
    print(f"{'='*80}")
    print(f"{'Field':<35} | {'Value'}")
    print("-"*80)
    simple_keys = ['workLocationWing','workLocationFloor','workLocationFlat','workLocation',
                   'typeAndScopeOfWork','numberOfWorkmen','nameOfContractor','otherPpeText',
                   'tbtTopic','selectedPermit','applicant_name','contractor_name',
                   'no_of_workmen','work_location','work_description','emergency_contact','work_permit_number']
    for k in simple_keys:
        v = fd.get(k, "-")
        print(f"  {k:<33} | {str(v)[:80]}")

    print(f"\n  {'providedPPEs':<33} |")
    for k, v in (fd.get('providedPPEs') or {}).items():
        if v:
            print(f"    {'':>4}{k:<29} | {v}")

    print(f"\n  {'checklist (answers)':<33} |")
    cl = fd.get('checklist') or {}
    for idx, ans in list(cl.items())[:10]:
        print(f"    {'':>4}Question {idx:<25} | {ans}")

    print(f"\n  {'attendees':<33} |")
    for att in (fd.get('attendees') or [])[:5]:
        print(f"    Name: {att.get('name','-'):<20} | Contractor: {att.get('contractorName','-'):<18} | Designation: {att.get('designation','-')}")

    print(f"\n  {'approvalData':<33} |")
    for k, v in (fd.get('approvalData') or {}).items():
        print(f"    {k:<33} | {str(v)[:60]}")

# ---- WORKFLOW LOG TABLE ----
print(f"\n\n{'='*120}")
print(f" WORKFLOW LOG TABLE (checklists_permitworkflowlog) - Latest 15 Actions")
print(f"{'='*120}")
print(f"{'ID':<5} | {'Permit ID':<10} | {'Action':<10} | {'From Stage':<25} | {'To Stage':<25} | {'By User':<10} | {'At':<20} | Remarks")
print("-"*120)
logs = PermitWorkflowLog.objects.all().order_by('-performed_at')[:15]
for log in logs:
    print(f"{log.id:<5} | {log.permit_id:<10} | {log.action:<10} | {str(log.from_stage or '-'):<25} | {str(log.to_stage or '-'):<25} | {str(log.performed_by_id or '-'):<10} | {log.performed_at.strftime('%d-%m-%Y %H:%M'):<20} | {str(log.remarks or '-')[:40]}")

# ---- STAGE ASSIGNMENT TABLE ----
print(f"\n\n{'='*110}")
print(f" STAGE ASSIGNMENT TABLE (checklists_permitstageassignment) - Latest 15")
print(f"{'='*110}")
print(f"{'ID':<5} | {'Permit ID':<10} | {'Stage':<25} | {'Assigned To':<30} | {'Role':<20} | {'Current':<8} | Acted At")
print("-"*110)
assignments = PermitStageAssignment.objects.all().order_by('-id')[:15]
for a in assignments:
    stage_key = a.flow_stage.stage_key if a.flow_stage else "-"
    print(f"{a.id:<5} | {a.permit_id:<10} | {stage_key:<25} | {a.assigned_user_name:<30} | {a.assigned_role_name:<20} | {str(a.is_current):<8} | {a.acted_at.strftime('%d-%m-%Y %H:%M') if a.acted_at else '-'}")

print("\nDone.")
