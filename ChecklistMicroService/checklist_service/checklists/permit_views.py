"""
DRF viewsets for the dynamic Permit To Work (PTW) API.

Business rules live in permit_services; serializers in permit_serializers.
"""

from django.db.models import Prefetch
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.decorators import action

from . import permit_services
from .permit_models import (
    PermitSignature,
    PermitStageAssignment,
    PermitStatus,
    PermitToWork,
    PermitWorkflowLog,
    PTWApprovalFlow,
    PTWApprovalFlowStage,
    PTWChecklistQuestion,
    PTWChecklistTemplate,
    PTWFormTemplate,
    PTWFormTemplateField,
    PTWFormTemplateFlow,
)

from .permit_serializers import (
    PTWApprovalFlowSerializer,
    PTWChecklistTemplateSerializer,
    PTWChecklistTemplateWriteSerializer,
    PTWFormTemplateDetailSerializer,
    PTWFormTemplateListSerializer,
    PermitCreateSerializer,
    PermitDetailSerializer,
    PermitDraftUpdateSerializer,
    PermitListSerializer,
    PermitWorkflowLogSerializer,
)


class PTWChecklistTemplateViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    queryset = PTWChecklistTemplate.objects.filter(is_active=True).order_by("name")

    def get_serializer_class(self):
        if self.action in ("create", "partial_update", "update"):
            return PTWChecklistTemplateWriteSerializer
        return PTWChecklistTemplateSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    "questions",
                    queryset=PTWChecklistQuestion.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            )
        )

    def perform_destroy(self, instance):
        instance.delete()


class PTWFormTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = PTWFormTemplate.objects.filter(is_active=True).order_by(
        "code", "-version"
    )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return PTWFormTemplateDetailSerializer
        return PTWFormTemplateListSerializer

    def get_queryset(self):
        flow_links = Prefetch(
            "flow_links",
            queryset=PTWFormTemplateFlow.objects.select_related(
                "approval_flow"
            ).prefetch_related(
                Prefetch(
                    "approval_flow__stages",
                    queryset=PTWApprovalFlowStage.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            ),
        )
        qs = (
            super()
            .get_queryset()
            .select_related("checklist_template", "report_template")
            .prefetch_related(flow_links)
        )
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                Prefetch(
                    "fields",
                    queryset=PTWFormTemplateField.objects.select_related(
                        "field_definition"
                    )
                    .filter(field_definition__is_active=True)
                    .order_by("sort_order", "id"),
                ),
                Prefetch(
                    "checklist_template__questions",
                    queryset=PTWChecklistQuestion.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                ),
            )
        code = self.request.query_params.get("code")
        if code:
            qs = qs.filter(code=code)
        return qs


class PTWApprovalFlowViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = PTWApprovalFlowSerializer
    queryset = PTWApprovalFlow.objects.filter(is_active=True)

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    "stages",
                    queryset=PTWApprovalFlowStage.objects.filter(
                        is_active=True
                    ).order_by("sort_order", "id"),
                )
            )
        )


class PermitViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return PermitCreateSerializer
        if self.action == "partial_update":
            return PermitDraftUpdateSerializer
        if self.action == "retrieve":
            return PermitDetailSerializer
        return PermitListSerializer

    def get_queryset(self):
        prefetches = [
            Prefetch(
                "stage_assignments",
                queryset=PermitStageAssignment.objects.select_related("flow_stage"),
            ),
            Prefetch(
                "workflow_logs",
                queryset=PermitWorkflowLog.objects.order_by("id"),
            ),
        ]

        if self.action in (
            "retrieve",
            "partial_update",
            "submit",
            "workflow_action",
        ):
            prefetches.append(
                Prefetch(
                    "signatures",
                    queryset=PermitSignature.objects.select_related("flow_stage"),
                )
            )

        qs = (
            PermitToWork.objects.select_related(
                "template",
                "selected_flow",
                "current_stage_config",
            )
            .prefetch_related(*prefetches)
            .order_by("-created_at")
        )

        if self.action != "list":
            return qs

        p = self.request.query_params
        tid = p.get("template_id") or p.get("template")
        if tid:
            qs = qs.filter(template_id=tid)
        fid = p.get("selected_flow_id") or p.get("selected_flow")
        if fid:
            qs = qs.filter(selected_flow_id=fid)
        st = p.get("current_status")
        if st:
            qs = qs.filter(current_status=st)
        stage = p.get("current_stage")
        if stage:
            qs = qs.filter(current_stage=stage)
        pid = p.get("project_id")
        if pid is not None and pid != "":
            qs = qs.filter(project_id=pid)
        oid = p.get("organization_id")
        if oid is not None and oid != "":
            qs = qs.filter(organization_id=oid)
        cid = p.get("created_by_id")
        if cid is not None and cid != "":
            qs = qs.filter(created_by_id=cid)

        assigned_to_me = p.get("assigned_to_me")
        if assigned_to_me in ("1", "true", "True", "yes"):
            qs = qs.filter(
                stage_assignments__assigned_user_id=getattr(
                    self.request.user, "id", None
                ),
                stage_assignments__is_current=True,
            ).distinct()

        created_by_me = p.get("created_by_me")
        if created_by_me in ("1", "true", "True", "yes"):
            qs = qs.filter(created_by_id=getattr(self.request.user, "id", None))

        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        submit_now = bool(serializer.validated_data.get("submit_now", False))
        permit = serializer.save()

        if submit_now:
            permit = permit_services.submit_permit(
                permit=permit,
                user_id=getattr(request.user, "id", None),
            )

        permit.refresh_from_db()

        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data,
            status=201,
        )

    def partial_update(self, request, *args, **kwargs):
        permit = self.get_object()
        serializer = self.get_serializer(
            permit,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        permit = serializer.save()
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        permit = self.get_object()
        permit = permit_services.submit_permit(
            permit=permit,
            user_id=getattr(request.user, "id", None),
        )
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="action")
    def workflow_action(self, request, pk=None):
        permit = self.get_object()
        action_name = (request.data.get("action") or "").lower()
        remarks = request.data.get("remarks") or ""
        permit = permit_services.act_on_permit(
            permit=permit,
            action=action_name,
            remarks=remarks,
            next_assignee=request.data.get("next_assignee") or None,
            # question_reviews=request.data.get("question_reviews") or [],
            user_id=getattr(request.user, "id", None),
            step_index=request.data.get("step_index"),
        )
        permit.refresh_from_db()
        return Response(
            PermitDetailSerializer(permit, context={"request": request}).data
        )

    @action(detail=True, methods=["get"], url_path="workflow-logs")
    def workflow_logs(self, request, pk=None):
        permit = self.get_object()
        logs = permit.workflow_logs.all().order_by("id")
        return Response(PermitWorkflowLogSerializer(logs, many=True).data)


    @action(detail=True, methods=["get"], url_path="download-pdf")
    def download_pdf(self, request, pk=None):
        from django.http import HttpResponse
        from django.contrib.auth import get_user_model
        from .util.pdf import render_html_to_pdf
        import re

        permit = self.get_object()
        fd = permit.form_data or {}
        permit_name = permit.template.name if permit.template else "General Work Permit (v1)"

        # Determine status
        is_closed = str(permit.current_status).lower() in ("approved", "closed")

        # Hardcoded metadata mapping from permitData in frontend
        metadata_map = {
            "General Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P001",
                "ref": "ADL-OH&S-SOP-04",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance).",
                    "Notification to other likely affected contractor / personnel.",
                    "All activities shall be carried out under proper supervision.",
                    "Workers are fit to work and medically screened.",
                    "Illumination of min 50LUX maintained at the work place.",
                    "Safety and legal local norms strictly followed (Disturbance to local community).",
                    "All power tools are inspected and tagged.",
                    "Any unfavourable weather condition like heavy rain, wind / thunder.",
                    "All electrically operated tools used with due care only by skilled workers with appropriate PPEs.",
                    "Separate work permit obtained for Hot work, Height Work, Excavation, and confined space etc..",
                    "Ventilation arrangements made to clear dust , foul smell etc",
                    "Slip / trip / fall hazards at workplace is eliminated.",
                    "Proper communication system in place to inform emergency situation to project manager / safety engineer.",
                    "All emergency numbers displayed at site and known to night supervisor.",
                    "Emergency vehicle and first- aider with first-aid facility available at site during night work.",
                    "Mandatory and job specific PPEs are issued and usage ensured."
                ]
            },
            "Confined Space Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P002",
                "ref": "ADL-OH&S-SOP-05",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Notification to other likely affected contractor / personnel.",
                    "Escape routes to be provided and kept clear.",
                    "The vessel / equipment /Space been cleaned, purged, isolated",
                    "All electrical / air/ hydraulic equipment / drives been disconnected and checked.",
                    "The gate watcher / constant supervisor at the place (gate) at all time.",
                    "Rescue team equipped with emergency rescue devices like life line, ladder, rescue stature etc… put on standby",
                    "24V hand lamp been provided.",
                    "Exhaust / fresh - air - flow fan been provided.",
                    "Tanks/ confined space well ventilated for about 6 - 7hrs before entry of person.",
                    "Appropriate PPE's provided to the all workers.",
                    "Isolation of energy sources (LOTO)"
                ]
            },
            "Blasting Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P003",
                "ref": "ADL-OH&S-SOP-06",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Explosive have been stored in approved magazines.",
                    "Head counts matched after crosschecking with respective access controller",
                    "Isolation device removed & re-energization done: (Yes/No/NA)",
                    "Suitable warning boards displayed at site.",
                    "Lead / leg wires healthiness check.",
                    "Danger zone suitably cordoned and flagmen posted at important points.",
                    "Local authority has been informed about the blasting time.",
                    "Approved quality explosive and detonators used.",
                    "All electronic items/ radios, mobile phones, pagers electric power circuits and lights in the vicinity within 70m of loading points are switched off",
                    "All detonators from same manufacturer.",
                    "Notification to other likely affected contractor / personnel.",
                    "Is the LOTO process followed, if applicable?",
                    "Ambulance / Emergency van kept ready.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Wooden tamping sticks used for stemming holes.",
                    "Blaster shelter available and in good condition",
                    "Personnel are taken to respective ' SHELTER ZONE' and area been cordoned off and all persons maintained to a safe distance",
                    "Alert siren blown 3 times before blasting.",
                    "Detonators checked individually for continuity & resistance",
                    "Deployed only authorized license holder blaster.",
                    "Weather any mis fire detected",
                    "Ensure respective shelter zone fan put 'ON' first",
                    "Remaining Explosive & Detonators are cleared from the area.",
                    "All clear siren / signal blown or conveyed.",
                    "Gas testing carried out & ensure the gas limits",
                    "Aafter 5 minutes of blast, a careful inspection of the face is made by the expert to.",
                    "Explosive reconciliation records are maintained.",
                    "Send information to access controller after defuming is completed."
                ]
            },
            "Electrical Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P004",
                "ref": "ADL-OH&S-SOP-07",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Equipment isolated from all source of supply.",
                    "Double insulated / wooden handled tools used.",
                    "Permission for the intended work been confirmed from project manager / concern.",
                    "Working area has been barricaded/ isolated.",
                    "Tagout or warning tag is secured onto the energy isolating point",
                    "Safety lock fixed to secure temporary earth or Isolated.",
                    "Lockout device fixed at all point of isolation.",
                    "Equipment / Electrical panel/DB's been proved dead by competent electrician.",
                    "Where the work involves a cable has it been identified with certainty.",
                    "Caution / danger sign fixed at all points of isolation.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Lockout key handed over to the responsible person.",
                    "Notification to other likely affected contractor / personnel.",
                    "Mandatory PPE's like rubber gloves, electrical safety shoes, emergency light etc provided."
                ]
            },
            "Excavation Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P005",
                "ref": "ADL-OH&S-SOP-08",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Removed soil should be deposited at least 1.5 M from edge of trench / pit.",
                    "Is the LOTO process followed, if applicable?",
                    "Relevant personal protective equipment available",
                    "Access ramp with not more than 15° gradient.",
                    "Dewatering pumps available and working.",
                    "Shoring / Strutting provided as recommended by consultant.",
                    "Access ladder / Doka stair provided.",
                    "Excavation / digging area demarcated.",
                    "Existence of underground utilities and overhead utilities checked. ( gas line, electrical cable, water / sewer line, HT/LT lines etc…)",
                    "Danger to structures/ building in the proximity checked.",
                    "Barrication & Signages provided.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Angle of repose/ bench cut/ slope provided and maintained as per soil strata.",
                    "Separate routes for man and material entry to be provided and kept clear.",
                    "Notification to other likely affected contractor / personnel."
                ]
            },
            "Height Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P006",
                "ref": "ADL-OH&S-SOP-09",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Supervision available at the place at all time.",
                    "Is the LOTO process followed, if applicable?",
                    "Ladder and scaffold secured and supported propely.",
                    "All tools are fit and properly anchored and carried in bags / tool kit.",
                    "Working area below safely barricaded.",
                    "Whether illumination of mim 50LUX maintained at the work location.",
                    "Weather condition normal and no wind pressure observed during the height work",
                    "Working platform with full decking, double railing, access ladder, bracing, toe board, base plate/wheel lock etc…. Provided.",
                    "Personnel provided with full body harness, fall arrestor & life line.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Area around the workplace cleared and all scraps removed after completion of work.",
                    "Verticle and catch net provided below progress floor.",
                    "Height pass issued to all the workers working at height.",
                    "Notification to other likely affected contractor / personnel."
                ]
            },
            "Hot Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P007",
                "ref": "ADL-OH&S-SOP-10",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Is the LOTO process followed, if applicable?",
                    "Tin sheet / wet gunny bags/ fire retardant cloth/ sheet provided to contain hot spatters of welding / gas cutting.",
                    "All electrical connection checked & routed through 30mA RCCB",
                    "Face shield, leather hand gloves, welding suit /apron etc provided.",
                    "Earth protection and earthing holder for welding machine checked.",
                    "Wheel guard provided over rotating wheel & checked.",
                    "The area immediately below the workplace has been cleared / removed of oil, grease & waste cotton etc…and precautionary measures were taken like fire blanket.",
                    "Combustible material to be removed / covered in the vicinity.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Fire extinguisher, sand/water been kept handy at site.",
                    "Welding machine checked for fitness and gas cutting set for flash back arrestor and NRV.",
                    "Notification to other likely affected contractor / personnel.",
                    "Water hose connection has been made for continuous water spray, if required."
                ]
            },
            "Lifting Permit (v1)": {
                "formatNo": "ADL-OH&S-P008",
                "ref": "ADL-OH&S-SOP-11",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Is proper site clearance available?",
                    "Is Competent Rigger and Signalman available ?",
                    "Operator & banks man provided with Walky Talkie?",
                    "Are all lifitng tools tackles are third party certified and tagged? (Wire rope sling, buckets, D shackles, web slings etc.",
                    "Is trained Crane Operator available ?",
                    "Valid Third Party Inspection (TPI) Certificate for Crane/ Equipment available?",
                    "Is Anti Collision Device operational & tested ?",
                    "Are lifting appliances in good condition ?",
                    "Is qualified Lifting Supervisor available ?",
                    "Are all Legal documents regarding lifting activity available ? (Attach hard copies)",
                    "Notification to other likely affected contractor / personnel.",
                    "Are limit switches in good condition ?",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Are appropriate warning signage & barrication available at location ?",
                    "Lift plan available and known to Crane operator and Banks man/ Rigger?",
                    "Is lifting machine in good condition ?",
                    "Is ASLI of lifting machine in working condition ?",
                    "Are warning light & horn in good condition ?"
                ]
            },
            "Night Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P009",
                "ref": "ADL-OH&S-SOP-12",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Is the LOTO process followed, if applicable?",
                    "Illumination of min 50LUX maintained at the work place.",
                    "Any unfavorable weather condition like heavy rain, wind / thunder.",
                    "All electrically operated tools used with due care only by skilled workers.",
                    "ll emergency No's displayed at site and known to night supervisor .",
                    "Emergency vehical and first- aider with first-aid facility available at site during night work.",
                    "All activities shall be carried out under proper supervision",
                    "High visibility cloth provided and used by workers during night work",
                    "Separate work permit obtained for Hot work, Height Work, Excavation, and confined space etc..",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Workers are tired and unfit for work due to continues work.",
                    "Safety and legal local norms strictly followed. (Distrubance to local community) The work will not produce High noise level (Above 45 decibels)",
                    "Proper communication system in place to inform emergency situation to project manager / safety engineer.",
                    "Notification to other likely affected contractor / personnel."
                ]
            },
            "Permit To Open Manhole Cover / Cut-outs (v1)": {
                "formatNo": "ADL-OH&S-P010",
                "ref": "ADL-OH&S-SOP-13",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Supervision available at the place at all time.",
                    "Existing safety measures removed and reinstall appropriate measures at the time of work.",
                    "Caution signages, red light / reflectors/ red flags been displayed at the location ( Specially at night)",
                    "Installations like gas, electrical supply, water line, chemical line etc.. Disconnected in existing structure.",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Area bellow been fenced/ barricaded",
                    "Separate routes for man and material entry to be provided and kept clear bellow Grill/ Guardrail to be removed.",
                    "Fall protection PPE provided ( Fall grab arrestor & safety net etc..)",
                    "Notification to other likely affected contractor / personnel."
                ]
            },
            "Pilling Work Permit (v1)": {
                "formatNo": "ADL-OH&S-P011",
                "ref": "ADL-OH&S-SOP-14",
                "issuedDate": "1st September 25",
                "revNo": "R0",
                "questions": [
                    "Underground utilities are checked before starting activities",
                    "Reninforcement cage lifitng point is checked for its welding strength",
                    "Needle vibrator is inspected and fit to use",
                    "Pilling area - radius is barricaded with crash barriers and warning signages displayed",
                    "A lifting point is made on the MS tube for lifting purpose",
                    "Lifting appliance like wire rope sling, d schakle are inspected and fit to use ( with valid TPI certificate)",
                    "Mandatory PPEs are used (Safety Helmet, Reflective Jacket, Gum Boots, Ear Plugs, Rubber Hand Gloves, Dust Mask, Safety Goggles, Harness Belt)",
                    "Experienced and competent pilling rig operator engaged",
                    "Pile hole is covered with steel mesh when not in use",
                    "Pilling rig fit to use with valid TPI certificate (Attach inspection checklist)",
                    "Banksman is available for the pilling rig",
                    "Safe wokrking platfrom/access is provided over pile hole",
                    "Generated soil is being disposed frequently by back hoe loader or wheel loader",
                    "Wheel stopper is placed for the tranist mixer during concrete pouring",
                    "TBT to workmen regarding hazards and working procedure conducted (Attach Attendance)",
                    "Notification to other likely affected contractor / personnel."
                ]
            }
        }

        # ── Normalise permit_name so metadata_map lookup always hits ──────────
        if permit_name not in metadata_map:
            candidate = permit_name + " (v1)"
            if candidate in metadata_map:
                permit_name = candidate
            else:
                fp_selected = fd.get("selectedPermit", "")
                if fp_selected in metadata_map:
                    permit_name = fp_selected

        metadata = metadata_map.get(permit_name, {
            "formatNo": "ADL-OH&S-F036",
            "ref": "",
            "issuedDate": "",
            "revNo": "R0",
            "questions": [],
        })

        # Serial number
        permit_no = f"AN-ADL-{str(permit_name).upper().replace(' (V1)', '').replace(' ', '-')}-{permit.id}"

        # ── Prepare questions & answers ───────────────────────────────────────
        questions_list = metadata.get("questions") or []
        ans_dict = fd.get("checklist") or {}
        questions_answers = []
        for idx, q in enumerate(questions_list):
            ans = ans_dict.get(str(idx)) or ans_dict.get(idx) or "NA"
            questions_answers.append({
                "question": q,
                "answer": ans
            })

        # ── Prepare PPE labels & Grid checks ──────────────────────────────────
        ppe_key_to_label = {
            "safetyHelmet":     "Safety Helmet",
            "safetyGoggles":    "Safety Goggles/Face Shield",
            "earPlugMuff":      "Ear plug/Ear Muff",
            "dustMask":         "Dust Mask/Cansiter Mask",
            "shoulderPad":      "Shoulder Pad",
            "handGloves":       "Hand Gloves",
            "highVisJacket":    "High Visibilty Reflective Jack",
            "apron":            "Apron/Boiler Suit",
            "safetyShoes":      "Safety Shoes",
            "fullBodyHarness":  "Full Body Harness",
            "fallArrestor":     "Fall Arrestor",
        }
        ppe_labels = []
        provided_ppes = fd.get("providedPPEs") or {}
        for ppe_key, ppe_val in provided_ppes.items():
            if ppe_val:
                if ppe_key == "other":
                    label = f"Other: {fd.get('otherPpeText', '')}" if fd.get("otherPpeText") else "Other"
                else:
                    label = ppe_key_to_label.get(ppe_key) or re.sub(r'([A-Z])', r' \1', ppe_key).strip().capitalize()
                ppe_labels.append(label)

        all_ppes = []
        for ppe_key, ppe_label in ppe_key_to_label.items():
            all_ppes.append({
                "label": ppe_label,
                "selected": bool(provided_ppes.get(ppe_key))
            })
        if provided_ppes.get("other"):
            other_text = fd.get("otherPpeText", "")
            all_ppes.append({
                "label": f"Other: {other_text}" if other_text else "Other",
                "selected": True
            })

        # ── Approval data (flat dict for easy template access) ────────────────
        approval_data = fd.get("approvalData") or {}

        # ── Performance of work ───────────────────────────────────────────────
        perf = fd.get("performanceOfWork") or {}

        # ── Attendees ─────────────────────────────────────────────────────────
        attendees = fd.get("attendees") or []
        for att in attendees:
            att_contractor = att.get("contractorName")
            if att_contractor == "Other":
                att["contractorName"] = att.get("otherContractorName") or "-"
            att["signature_url"] = att.get("signature") # base64 in form_data

        # ── Parse verification images ─────────────────────────────────────────
        uploaded_images = []
        for idx_str, img_obj in (fd.get("uploadedImages") or {}).items():
            try:
                idx = int(idx_str)
                q_text = questions_list[idx] if idx < len(questions_list) else "Verification Image"
                uploaded_images.append({
                    "index": idx + 1,
                    "question": q_text,
                    "url": img_obj.get("url")
                })
            except Exception:
                pass

        # ── Work location string ──────────────────────────────────────────────
        loc_parts = []
        if fd.get("workLocationWing"):
            loc_parts.append(f"Wing {fd['workLocationWing']}")
        if fd.get("workLocationFloor"):
            loc_parts.append(fd["workLocationFloor"])
        if fd.get("workLocationFlat"):
            loc_parts.append(f"Flat/Area {fd['workLocationFlat']}")
        work_location_str = ", ".join(loc_parts) if loc_parts else (fd.get("work_location") or fd.get("workLocation") or "-")

        # ── Creator and contractor name resolution ────────────────────────────
        creator_name = fd.get("applicant_name") or "-"
        contractor_name = fd.get("contractor_name") or fd.get("otherContractorName") or "-"

        # Resolve checker details from assignments/logs
        checker_name = "-"
        checker_date = "-"
        checker_mobile = "-"

        checker_assign = permit.stage_assignments.filter(flow_stage__stage_key__icontains="checker").first()
        if checker_assign:
            checker_name = checker_assign.assigned_user_name or "AG-Checker"
            if checker_assign.acted_at:
                checker_date = checker_assign.acted_at.strftime("%d-%m-%Y %H:%M")

        approve_log = permit.workflow_logs.filter(action="approve").order_by("-id").first()
        if approve_log:
            if checker_date == "-":
                checker_date = approve_log.performed_at.strftime("%d-%m-%Y %H:%M")

        checker_mobile = approval_data.get("verifyEhsMobile") or approval_data.get("ehsClosureMobile") or approval_data.get("ehsMeasureMobile") or "-"

        context = {
            "permit":            permit,
            "permit_name":       permit_name,
            "fd":                fd,
            "is_closed":         is_closed,
            "metadata":          metadata,
            "creator_name":      creator_name,
            "contractor_name":   contractor_name,
            "permit_no":         permit_no,
            "questions_answers": questions_answers,
            "ppe_labels":        ppe_labels,
            "all_ppes":          all_ppes,
            "attendees":         attendees,
            "uploaded_images":   uploaded_images,
            "approval_data":     approval_data,
            "perf":              perf,
            "work_location_str": work_location_str,
            "type_scope":        fd.get("typeAndScopeOfWork") or "-",
            "num_workmen":       fd.get("numberOfWorkmen") or "0",
            "tbt_topic":         fd.get("tbtTopic") or permit_name,
            "other_ppe_text":    fd.get("otherPpeText") or "",
            "rejection_desc":    fd.get("rejectionDescription") or "",
            "checker_name":      checker_name,
            "checker_date":      checker_date,
            "checker_mobile":    checker_mobile,
        }

        pdf_bytes = render_html_to_pdf("safety/ptw_report.html", context)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="permit-report-{permit.id}.pdf"'
        return response
