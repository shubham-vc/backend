from django.shortcuts import render

from decimal import Decimal
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.contrib.auth import get_user_model

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.models import UserAccess

from .models import (
    SafetySession,
    SafetySessionAssignment,
    SafetySessionAsset,
    SafetySessionProgress,
    SafetyQuiz,
    SafetyQuizQuestion,
    SafetyQuizOption,
    SafetyQuizSubmission,
    SafetyQuizAnswer,
    SafetySessionPhoto,
    SafetySessionAttendance,
    SafetyObservation,
    SafetyObservationMedia,
)
from .serializers import (
    SafetySessionSerializer,
    SafetySessionDetailSerializer,
    SafetySessionAssetCreateSerializer,
    SafetySessionPhotoCreateSerializer,
    SafetySessionProgressSerializer,
    SafetyQuizPublicSerializer,
    SafetyQuizAdminSerializer,
    SafetyQuizUpsertSerializer,
    SafetyQuizQuestionCreateSerializer,
    SafetyQuizOptionCreateSerializer,
    SafetyQuizSubmissionSerializer,
    QuizSubmitInputSerializer,
    AttendanceItemSerializer,
    BulkQuizUploadSerializer,
    SafetySessionPhotoSerializer,
    UserMiniSerializer,
    SafetyObservationSerializer,
    SafetyObservationMediaSerializer,
    SafetyObservationCreateSerializer,
)
from .utils import (
    get_user_org_id,
    is_manager_user,
    can_manage_session,
    can_view_session,
    get_user_manager_project_ids,
)

User = get_user_model()


def is_leader_for_session(user, session: SafetySession) -> bool:
    return bool(
        session.mode == SafetySession.Mode.IN_PERSON
        and session.in_person_leader_id
        and session.in_person_leader_id == user.id
    )


def leader_is_locked(session: SafetySession) -> bool:
    return bool(session.report_submitted_at)


class SafetySessionViewSet(viewsets.ModelViewSet):
    """
    Managers can:
      - create/draft/publish/archive/assign/assets/photos/attendance/quiz management/report
    Users can:
      - list/view assigned + published
      - mark_viewed
      - quiz_start, quiz (GET)

    IN_PERSON Leader can:
      - roster (see assigned users)
      - mark attendance (until submitted)
      - upload group photos + participant photos (until submitted)
      - submit_report (locks leader edits)
    """

    permission_classes = [IsAuthenticated]
    queryset = SafetySession.objects.all().order_by("-created_at")

    def get_queryset(self):
        user = self.request.user
        org_id = get_user_org_id(user)

        qs = super().get_queryset()
        if org_id is not None:
            qs = qs.filter(org_id=int(org_id))

        p = self.request.query_params
        project_id = p.get("project_id")
        mode = p.get("mode")
        status_q = p.get("status")

        if project_id:
            qs = qs.filter(projects__project_id=int(project_id))
        if mode:
            qs = qs.filter(mode=mode)
        if status_q:
            qs = qs.filter(status=status_q)

        if is_manager_user(user):
            mgr_projects = get_user_manager_project_ids(user)
            qs = qs.filter(
                Q(created_by=user) | Q(projects__project_id__in=list(mgr_projects))
            )
        else:
            # ✅ FIX: include leader sessions too (for older data where leader not assigned)
            qs = qs.filter(status=SafetySession.Status.PUBLISHED).filter(
                Q(assignments__user=user) | Q(in_person_leader_id=user.id)
            )

        qs = qs.annotate(
            assigned_count=Count("assignments", distinct=True),
            viewed_count=Count(
                "progress", filter=Q(progress__viewed_at__isnull=False), distinct=True
            ),
            completed_count=Count(
                "progress",
                filter=Q(progress__completed_at__isnull=False),
                distinct=True,
            ),
        ).distinct()

        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return SafetySessionDetailSerializer
        return SafetySessionSerializer

    def create(self, request, *args, **kwargs):
        if not is_manager_user(request.user):
            return Response(
                {
                    "detail": "Only Manager/Admin/ProjectHead/ProjectManager can create sessions."
                },
                status=403,
            )

        serializer = self.get_serializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        session = serializer.save()

        out = SafetySessionDetailSerializer(session, context={"request": request}).data
        out["skipped_assignee_user_ids"] = getattr(serializer, "_skipped_assignees", [])
        return Response(out, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        return super().destroy(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        session = self.get_object()

        # ✅ FIX: allow leader to view session even if can_view_session() fails due to missing assignment in old data
        if not (
            can_view_session(request.user, session)
            or can_manage_session(request.user, session)
            or is_leader_for_session(request.user, session)
        ):
            return Response({"detail": "Not allowed"}, status=403)

        data = super().retrieve(request, *args, **kwargs).data

        # ✅ additive flags for FE
        data["is_leader"] = is_leader_for_session(request.user, session)
        data["leader_locked"] = leader_is_locked(session)
        data["can_leader_edit"] = bool(data["is_leader"] and not data["leader_locked"])

        return Response(data)

    # -------- manager actions --------

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        session.publish()
        return Response(
            {"ok": True, "status": session.status, "published_at": session.published_at}
        )

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        session.archive()
        return Response(
            {"ok": True, "status": session.status, "archived_at": session.archived_at}
        )

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        user_ids = request.data.get("user_ids") or []
        if not isinstance(user_ids, list):
            return Response({"detail": "user_ids must be a list"}, status=400)

        # ✅ optional leader_user_id can be set here too
        leader_user_id = request.data.get("leader_user_id", None)
        if leader_user_id in ("", "null", None):
            leader_user_id = None
        else:
            try:
                leader_user_id = int(leader_user_id)
            except Exception:
                return Response(
                    {"detail": "leader_user_id must be an integer"}, status=400
                )

        session_project_ids = list(
            session.projects.values_list("project_id", flat=True)
        )
        org_id = session.org_id

        candidate_users = User.objects.filter(
            id__in=user_ids, org=int(org_id), has_access=True
        )
        candidate_user_ids = set(candidate_users.values_list("id", flat=True))

        ok_user_ids = set(
            UserAccess.objects.filter(
                user_id__in=candidate_user_ids,
                active=True,
                project_id__in=session_project_ids,
            )
            .values_list("user_id", flat=True)
            .distinct()
        )

        created = 0
        skipped = []

        with transaction.atomic():
            for uid in user_ids:
                uid = int(uid)
                if uid not in ok_user_ids:
                    skipped.append(uid)
                    continue

                _, was_created = SafetySessionAssignment.objects.get_or_create(
                    session=session,
                    user_id=uid,
                    defaults={"assigned_by": request.user},
                )
                if was_created:
                    created += 1

                if session.mode == SafetySession.Mode.IN_PERSON:
                    SafetySessionAttendance.objects.get_or_create(
                        session=session, user_id=uid
                    )

            # ✅ set leader if provided (only for IN_PERSON)
            if session.mode == SafetySession.Mode.IN_PERSON and leader_user_id:
                if leader_user_id not in ok_user_ids:
                    return Response(
                        {
                            "detail": "leader_user_id is not eligible for this session projects."
                        },
                        status=400,
                    )

                # leader should be among assigned users (either already assigned or in this request list)
                if not SafetySessionAssignment.objects.filter(
                    session=session, user_id=leader_user_id
                ).exists():
                    return Response(
                        {"detail": "Leader must be assigned to the session."},
                        status=400,
                    )

                session.in_person_leader_id = leader_user_id
                session.save(update_fields=["in_person_leader", "updated_at"])

                SafetySessionAttendance.objects.get_or_create(
                    session=session, user_id=leader_user_id
                )

        return Response(
            {
                "ok": True,
                "created": created,
                "skipped_user_ids": skipped,
                "total_assigned": session.assignments.count(),
                "leader_user_id": session.in_person_leader_id,
            }
        )

    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def assets(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        s = SafetySessionAssetCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        SafetySessionAsset.objects.create(
            session=session,
            uploaded_by=request.user,
            asset_type=s.validated_data["asset_type"],
            title=s.validated_data.get("title", ""),
            file=s.validated_data["file"],
        )
        return Response({"ok": True})

    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def photos(self, request, pk=None):
        """
        Manager photo upload (group + participant).
        Body (multipart):
          - image: file (required)
          - caption: str (optional)
          - kind: GROUP|PARTICIPANT (optional)
          - participant_user_id: int (optional; required for PARTICIPANT)
        """
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response(
                {"detail": "Photos only for IN_PERSON sessions."}, status=400
            )

        s = SafetySessionPhotoCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        kind = s.validated_data.get("kind") or SafetySessionPhoto.PhotoKind.GROUP
        participant_user_id = s.validated_data.get("participant_user_id")

        if kind == SafetySessionPhoto.PhotoKind.PARTICIPANT and not participant_user_id:
            return Response(
                {"detail": "participant_user_id is required for PARTICIPANT photos"},
                status=400,
            )

        if participant_user_id:
            if not SafetySessionAssignment.objects.filter(
                session=session, user_id=int(participant_user_id)
            ).exists():
                return Response(
                    {"detail": "participant_user_id is not assigned to this session."},
                    status=400,
                )

        photo = SafetySessionPhoto.objects.create(
            session=session,
            uploaded_by=request.user,
            kind=kind,
            participant_user_id=(
                int(participant_user_id) if participant_user_id else None
            ),
            image=s.validated_data["image"],
            caption=s.validated_data.get("caption", ""),
        )
        return Response(
            {
                "ok": True,
                "photo": SafetySessionPhotoSerializer(
                    photo, context={"request": request}
                ).data,
            }
        )

    @action(detail=True, methods=["patch"])
    def attendance(self, request, pk=None):
        """
        Manager attendance edit (ALWAYS allowed, even after leader report submit).
        """
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response(
                {"detail": "Attendance only for IN_PERSON sessions."}, status=400
            )

        items = request.data.get("items") or []
        if not isinstance(items, list):
            return Response({"detail": "items must be a list"}, status=400)

        updated = 0
        for raw in items:
            s = AttendanceItemSerializer(data=raw)
            s.is_valid(raise_exception=True)
            uid = int(s.validated_data["user_id"])

            if not SafetySessionAssignment.objects.filter(
                session=session, user_id=uid
            ).exists():
                continue

            obj, _ = SafetySessionAttendance.objects.get_or_create(
                session=session, user_id=uid
            )
            obj.status = s.validated_data["status"]
            obj.note = s.validated_data.get("note", "")
            obj.marked_by = request.user
            obj.marked_at = timezone.now()
            obj.save()
            updated += 1

        return Response({"ok": True, "updated": updated})

    @action(detail=True, methods=["get"])
    def report(self, request, pk=None):
        """
        Manager report + (also leader can view report of his session).
        """
        session = self.get_object()
        if not can_manage_session(request.user, session) and not is_leader_for_session(
            request.user, session
        ):
            return Response({"detail": "Not allowed"}, status=403)

        assigned_qs = session.assignments.select_related("user").all()
        progress_map = {p.user_id: p for p in session.progress.all()}
        attendance_map = {
            a.user_id: a for a in session.attendance.select_related("marked_by").all()
        }

        all_photos = list(
            session.photos.filter(is_active=True).select_related(
                "uploaded_by", "participant_user"
            )
        )
        group_photos = [
            p
            for p in all_photos
            if p.kind == SafetySessionPhoto.PhotoKind.GROUP or not p.participant_user_id
        ]
        by_user_photos = {}
        for p in all_photos:
            if p.participant_user_id:
                by_user_photos.setdefault(p.participant_user_id, []).append(p)

        group_photos_data = SafetySessionPhotoSerializer(
            group_photos, many=True, context={"request": request}
        ).data
        user_photos_data = {
            uid: SafetySessionPhotoSerializer(
                plist, many=True, context={"request": request}
            ).data
            for uid, plist in by_user_photos.items()
        }

        quiz = getattr(session, "quiz", None)
        latest_sub_map = {}

        if quiz:
            subs = SafetyQuizSubmission.objects.filter(
                quiz=quiz, status=SafetyQuizSubmission.Status.SUBMITTED
            ).order_by("user_id", "-attempt_no", "-submitted_at")
            for sub in subs:
                if sub.user_id not in latest_sub_map:
                    latest_sub_map[sub.user_id] = sub

        quiz_meta = None
        if quiz:
            total_questions = quiz.questions.filter(is_active=True).count()
            max_score = 0
            for q in quiz.questions.filter(is_active=True):
                try:
                    max_score += int(q.points)
                except Exception:
                    pass

            quiz_meta = {
                "quiz_id": quiz.id,
                "attempt_limit": quiz.attempt_limit,
                "pass_mark": quiz.pass_mark,
                "total_questions": total_questions,
                "max_score": max_score,
            }

        users = []
        for a in assigned_qs:
            u = a.user
            p = progress_map.get(u.id)
            att = attendance_map.get(u.id)
            sub = latest_sub_map.get(u.id)

            quiz_obj = None
            if sub:
                time_spent = None
                if sub.started_at and sub.submitted_at:
                    try:
                        time_spent = int(
                            (sub.submitted_at - sub.started_at).total_seconds()
                        )
                    except Exception:
                        time_spent = None

                quiz_obj = {
                    "attempt_no": sub.attempt_no,
                    "score": sub.score,
                    "max_score": sub.max_score,
                    "percentage": str(sub.percentage),
                    "passed": sub.passed,
                    "submitted_at": sub.submitted_at,
                    "status": sub.status,
                    "started_at": sub.started_at,
                    "time_spent_seconds": time_spent,
                }

            users.append(
                {
                    "user": UserMiniSerializer(u).data,
                    "viewed_at": getattr(p, "viewed_at", None),
                    "completed_at": getattr(p, "completed_at", None),
                    "quiz": quiz_obj,
                    "attendance": (
                        None
                        if session.mode != SafetySession.Mode.IN_PERSON
                        else {
                            "status": getattr(att, "status", "UNKNOWN"),
                            "marked_at": getattr(att, "marked_at", None),
                            "note": getattr(att, "note", ""),
                            "marked_by": (
                                UserMiniSerializer(att.marked_by).data
                                if getattr(att, "marked_by", None)
                                else None
                            ),
                        }
                    ),
                    "participant_photos": user_photos_data.get(u.id, []),
                }
            )

        summary = {
            "assigned": len(users),
            "viewed": sum(1 for x in users if x["viewed_at"]),
            "completed": sum(1 for x in users if x["completed_at"]),
        }

        if quiz:
            summary["quiz_submitted"] = sum(1 for x in users if x["quiz"] is not None)
            summary["quiz_passed"] = sum(
                1 for x in users if x["quiz"] and x["quiz"]["passed"]
            )

        if session.mode == SafetySession.Mode.IN_PERSON:
            summary["present"] = sum(
                1
                for x in users
                if x["attendance"] and x["attendance"]["status"] == "PRESENT"
            )
            summary["absent"] = sum(
                1
                for x in users
                if x["attendance"] and x["attendance"]["status"] == "ABSENT"
            )

        report_meta = {
            "leader": (
                UserMiniSerializer(session.in_person_leader).data
                if session.in_person_leader_id
                else None
            ),
            "report_submitted_at": session.report_submitted_at,
            "report_submitted_by": (
                UserMiniSerializer(session.report_submitted_by).data
                if session.report_submitted_by_id
                else None
            ),
            "leader_locked": leader_is_locked(session),
            # ✅ NEW
            "topics_discussed": session.topics_discussed,
        }

        return Response(
            {
                "session_id": session.id,
                "summary": summary,
                "quiz_meta": quiz_meta,
                "report_meta": report_meta,
                "group_photos": group_photos_data,
                "users": users,
            }
        )

    # -------- leader actions (IN_PERSON) --------

    @action(detail=True, methods=["get"])
    def in_person_roster(self, request, pk=None):
        """
        Leader sees all assigned users + current attendance + existing photos.
        """
        session = self.get_object()
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response({"detail": "Only for IN_PERSON sessions."}, status=400)

        if not can_manage_session(request.user, session) and not is_leader_for_session(
            request.user, session
        ):
            return Response({"detail": "Not allowed"}, status=403)

        assigned = session.assignments.select_related("user").all()
        attendance_map = {a.user_id: a for a in session.attendance.all()}

        all_photos = list(
            session.photos.filter(is_active=True).select_related(
                "uploaded_by", "participant_user"
            )
        )
        group_photos = [
            p
            for p in all_photos
            if p.kind == SafetySessionPhoto.PhotoKind.GROUP or not p.participant_user_id
        ]
        by_user_photos = {}
        for p in all_photos:
            if p.participant_user_id:
                by_user_photos.setdefault(p.participant_user_id, []).append(p)

        users = []
        for a in assigned:
            u = a.user
            att = attendance_map.get(u.id)
            users.append(
                {
                    "user": UserMiniSerializer(u).data,
                    "attendance": {
                        "status": getattr(att, "status", "UNKNOWN"),
                        "note": getattr(att, "note", ""),
                        "marked_at": getattr(att, "marked_at", None),
                    },
                    "participant_photos": SafetySessionPhotoSerializer(
                        by_user_photos.get(u.id, []),
                        many=True,
                        context={"request": request},
                    ).data,
                }
            )

        return Response(
            {
                "session_id": session.id,
                "location": session.location,
                "scheduled_at": session.scheduled_at,
                # ✅ NEW
                "topics_discussed": session.topics_discussed,
                "leader_locked": leader_is_locked(session),
                "is_leader": is_leader_for_session(request.user, session),
                "group_photos": SafetySessionPhotoSerializer(
                    group_photos, many=True, context={"request": request}
                ).data,
                "users": users,
            }
        )

    # ✅ NEW: leader updates topics discussed (locked after submit)
    @action(detail=True, methods=["patch"])
    def leader_topics(self, request, pk=None):
        """
        Leader saves topics discussed for IN_PERSON session.
        Blocked after leader_submit_report (leader locked).
        Body:
          { "topics_discussed": "point1\npoint2" }   OR
          { "topics_discussed": ["point1", "point2"] }
        """
        session = self.get_object()

        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response({"detail": "Only for IN_PERSON sessions."}, status=400)

        if not is_leader_for_session(request.user, session):
            return Response(
                {"detail": "Only session leader can update topics."}, status=403
            )

        if leader_is_locked(session):
            return Response(
                {"detail": "Report already submitted. Topics are locked for leader."},
                status=400,
            )

        raw = request.data.get("topics_discussed", "")
        if isinstance(raw, list):
            cleaned = [str(x).strip() for x in raw if str(x).strip()]
            topics = "\n".join(cleaned)
        else:
            topics = str(raw or "").strip()

        session.topics_discussed = topics
        session.save(update_fields=["topics_discussed", "updated_at"])

        return Response({"ok": True, "topics_discussed": session.topics_discussed})

    @action(detail=True, methods=["patch"])
    def leader_attendance(self, request, pk=None):
        """
        Leader marks attendance (blocked after leader_submit_report).
        Body: { items: [ {user_id, status, note?}, ... ] }
        """
        session = self.get_object()
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response(
                {"detail": "Attendance only for IN_PERSON sessions."}, status=400
            )

        if not is_leader_for_session(request.user, session):
            return Response(
                {"detail": "Only session leader can mark attendance."}, status=403
            )

        if leader_is_locked(session):
            return Response(
                {
                    "detail": "Report already submitted. Attendance is locked for leader."
                },
                status=400,
            )

        items = request.data.get("items") or []
        if not isinstance(items, list):
            return Response({"detail": "items must be a list"}, status=400)

        updated = 0
        for raw in items:
            s = AttendanceItemSerializer(data=raw)
            s.is_valid(raise_exception=True)
            uid = int(s.validated_data["user_id"])

            if not SafetySessionAssignment.objects.filter(
                session=session, user_id=uid
            ).exists():
                continue

            obj, _ = SafetySessionAttendance.objects.get_or_create(
                session=session, user_id=uid
            )
            obj.status = s.validated_data["status"]
            obj.note = s.validated_data.get("note", "")
            obj.marked_by = request.user
            obj.marked_at = timezone.now()
            obj.save()
            updated += 1

        return Response({"ok": True, "updated": updated})

    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def leader_photos(self, request, pk=None):
        """
        Leader uploads:
          - group photo: participant_user_id omitted
          - participant photo: participant_user_id provided
        """
        session = self.get_object()
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response(
                {"detail": "Photos only for IN_PERSON sessions."}, status=400
            )

        if not is_leader_for_session(request.user, session):
            return Response(
                {"detail": "Only session leader can upload photos here."}, status=403
            )

        if leader_is_locked(session):
            return Response(
                {
                    "detail": "Report already submitted. Photo upload is locked for leader."
                },
                status=400,
            )

        s = SafetySessionPhotoCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        participant_user_id = s.validated_data.get("participant_user_id")

        if participant_user_id:
            if not SafetySessionAssignment.objects.filter(
                session=session, user_id=int(participant_user_id)
            ).exists():
                return Response(
                    {"detail": "participant_user_id is not assigned to this session."},
                    status=400,
                )
            kind = SafetySessionPhoto.PhotoKind.PARTICIPANT
        else:
            kind = SafetySessionPhoto.PhotoKind.GROUP

        photo = SafetySessionPhoto.objects.create(
            session=session,
            uploaded_by=request.user,
            kind=kind,
            participant_user_id=(
                int(participant_user_id) if participant_user_id else None
            ),
            image=s.validated_data["image"],
            caption=s.validated_data.get("caption", ""),
        )

        return Response(
            {
                "ok": True,
                "photo": SafetySessionPhotoSerializer(
                    photo, context={"request": request}
                ).data,
            },
            status=201,
        )

    @action(detail=True, methods=["post"])
    def leader_submit_report(self, request, pk=None):
        """
        Leader submits report => locks leader attendance/photos.
        Manager can still edit via /attendance/ and /photos/.
        """
        session = self.get_object()
        if session.mode != SafetySession.Mode.IN_PERSON:
            return Response({"detail": "Only for IN_PERSON sessions."}, status=400)

        if not is_leader_for_session(request.user, session):
            return Response(
                {"detail": "Only session leader can submit report."}, status=403
            )

        if leader_is_locked(session):
            return Response({"detail": "Already submitted."}, status=400)

        session.report_submitted_at = timezone.now()
        session.report_submitted_by = request.user
        session.save(
            update_fields=["report_submitted_at", "report_submitted_by", "updated_at"]
        )

        return Response(
            {
                "ok": True,
                "leader_locked": True,
                "report_submitted_at": session.report_submitted_at,
                "report_submitted_by": UserMiniSerializer(request.user).data,
            }
        )

    # -------- user actions --------

    @action(detail=True, methods=["post"])
    def mark_viewed(self, request, pk=None):
        session = self.get_object()

        # ✅ FIX: allow leader too (old records might miss assignment)
        if not (
            can_view_session(request.user, session)
            or can_manage_session(request.user, session)
            or is_leader_for_session(request.user, session)
        ):
            return Response({"detail": "Not allowed"}, status=403)

        progress, _ = SafetySessionProgress.objects.get_or_create(
            session=session, user=request.user
        )
        now = timezone.now()

        if not progress.started_at:
            progress.started_at = now
        if not progress.viewed_at:
            progress.viewed_at = now

        mark_complete = bool(request.data.get("complete", True))
        progress.acknowledged = bool(request.data.get("acknowledged", True))
        progress.acknowledgement_text = (
            request.data.get("acknowledgement_text", "") or ""
        )

        if mark_complete and not progress.completed_at:
            progress.completed_at = now

        progress.save()
        return Response(
            {"ok": True, "progress": SafetySessionProgressSerializer(progress).data}
        )

    @action(detail=True, methods=["get"])
    def quiz(self, request, pk=None):
        session = self.get_object()
        if not can_view_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz or not quiz.is_active:
            return Response({"detail": "No quiz for this session."}, status=404)

        return Response(SafetyQuizPublicSerializer(quiz).data)

    @action(detail=True, methods=["post"])
    def quiz_start(self, request, pk=None):
        session = self.get_object()
        if not can_view_session(request.user, session) and not can_manage_session(
            request.user, session
        ):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz or not quiz.is_active:
            return Response({"detail": "No quiz for this session."}, status=404)

        existing = quiz.submissions.filter(
            user=request.user, status=SafetyQuizSubmission.Status.IN_PROGRESS
        ).first()
        if existing:
            if not existing.started_at:
                existing.started_at = timezone.now()
                existing.save(update_fields=["started_at"])
            return Response(
                {"submission": SafetyQuizSubmissionSerializer(existing).data}
            )

        attempt_no = quiz.submissions.filter(user=request.user).count() + 1
        if attempt_no > quiz.attempt_limit and not quiz.allow_retakes:
            return Response({"detail": "Attempt limit reached."}, status=400)

        sub = SafetyQuizSubmission.objects.create(
            quiz=quiz,
            user=request.user,
            attempt_no=attempt_no,
            started_at=timezone.now(),
        )
        return Response(
            {"submission": SafetyQuizSubmissionSerializer(sub).data}, status=201
        )

    # -------- quiz management (manager-only) --------

    @action(detail=True, methods=["post"])
    def quiz_setup(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if quiz:
            s = SafetyQuizUpsertSerializer(quiz, data=request.data, partial=True)
            s.is_valid(raise_exception=True)
            s.save()
        else:
            s = SafetyQuizUpsertSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            quiz = SafetyQuiz.objects.create(session=session, **s.validated_data)

        return Response({"ok": True, "quiz": SafetyQuizAdminSerializer(quiz).data})

    @action(detail=True, methods=["post"])
    def quiz_add_question(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz:
            return Response(
                {"detail": "Create quiz first via /quiz_setup/"}, status=400
            )

        s = SafetyQuizQuestionCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        q = SafetyQuizQuestion.objects.create(quiz=quiz, **s.validated_data)

        return Response({"ok": True, "question_id": q.id})

    @action(detail=True, methods=["post"])
    def quiz_add_option(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz:
            return Response(
                {"detail": "Create quiz first via /quiz_setup/"}, status=400
            )

        question_id = request.data.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required"}, status=400)

        q = SafetyQuizQuestion.objects.filter(id=int(question_id), quiz=quiz).first()
        if not q:
            return Response({"detail": "Invalid question_id"}, status=404)

        s = SafetyQuizOptionCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        opt = SafetyQuizOption.objects.create(question=q, **s.validated_data)
        return Response({"ok": True, "option_id": opt.id})

    @action(detail=True, methods=["post"])
    def quiz_bulk_upload(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz:
            return Response(
                {"detail": "Create quiz first via /quiz_setup/"}, status=400
            )

        s = BulkQuizUploadSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        created_q = 0
        created_o = 0

        with transaction.atomic():
            for qi, qd in enumerate(s.validated_data["questions"]):
                q_order = qd.get("order")
                if q_order is None:
                    q_order = qi

                q = SafetyQuizQuestion.objects.create(
                    quiz=quiz,
                    order=int(q_order),
                    question_text=qd["question_text"],
                    question_type=qd.get("question_type")
                    or SafetyQuizQuestion.QuestionType.SINGLE,
                    points=qd.get("points") or 1,
                    is_active=qd.get("is_active", True),
                )
                created_q += 1

                for oi, od in enumerate(qd.get("options") or []):
                    o_order = od.get("order")
                    if o_order is None:
                        o_order = oi

                    SafetyQuizOption.objects.create(
                        question=q,
                        order=int(o_order),
                        option_text=od["option_text"],
                        is_correct=bool(od.get("is_correct")),
                        is_active=od.get("is_active", True),
                    )
                    created_o += 1

        return Response(
            {"ok": True, "created_questions": created_q, "created_options": created_o},
            status=201,
        )

    @action(detail=True, methods=["get"])
    def quiz_admin(self, request, pk=None):
        session = self.get_object()
        if not can_manage_session(request.user, session):
            return Response({"detail": "Not allowed"}, status=403)

        quiz = getattr(session, "quiz", None)
        if not quiz:
            return Response({"detail": "No quiz"}, status=404)

        return Response(SafetyQuizAdminSerializer(quiz).data)


class SafetyQuizSubmissionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Submit endpoint:
      POST /safety/quiz-submissions/{id}/submit/
    """

    queryset = SafetyQuizSubmission.objects.all()
    serializer_class = SafetyQuizSubmissionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        org_id = get_user_org_id(user)
        qs = super().get_queryset()
        if org_id is not None:
            qs = qs.filter(quiz__session__org_id=int(org_id))

        if is_manager_user(user):
            mgr_projects = get_user_manager_project_ids(user)
            return qs.filter(
                Q(quiz__session__created_by=user)
                | Q(quiz__session__projects__project_id__in=list(mgr_projects))
            ).distinct()

        return qs.filter(user=user)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        submission = self.get_object()
        session = submission.quiz.session

        if submission.user_id != request.user.id and not can_manage_session(
            request.user, session
        ):
            return Response({"detail": "Not allowed"}, status=403)

        if not can_view_session(submission.user, session) and not can_manage_session(
            request.user, session
        ):
            return Response({"detail": "Session not accessible"}, status=403)

        if submission.status == SafetyQuizSubmission.Status.SUBMITTED:
            return Response({"detail": "Already submitted"}, status=400)

        s = QuizSubmitInputSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        answers_payload = s.validated_data["answers"]

        quiz = submission.quiz
        questions = list(
            quiz.questions.filter(is_active=True).prefetch_related("options")
        )
        qmap = {q.id: q for q in questions}

        for item in answers_payload:
            qid = int(item["question_id"])
            selected_ids = item.get("selected_option_ids") or []
            q = qmap.get(qid)
            if not q:
                continue

            ans, _ = SafetyQuizAnswer.objects.get_or_create(
                submission=submission, question=q
            )
            ans.selected_options.clear()

            allowed = set(q.options.filter(is_active=True).values_list("id", flat=True))
            cleaned = [int(x) for x in selected_ids if int(x) in allowed]
            if cleaned:
                ans.selected_options.add(*cleaned)

        score = 0
        max_score = 0
        for q in questions:
            max_score += int(q.points)
            correct_ids = set(
                q.options.filter(is_active=True, is_correct=True).values_list(
                    "id", flat=True
                )
            )
            ans = submission.answers.filter(question=q).first()
            selected = (
                set(ans.selected_options.values_list("id", flat=True)) if ans else set()
            )

            if q.question_type == SafetyQuizQuestion.QuestionType.SINGLE:
                is_correct = len(selected) == 1 and selected == correct_ids
            else:
                is_correct = selected == correct_ids

            if is_correct:
                score += int(q.points)

        percentage = Decimal("0.00")
        if max_score > 0:
            percentage = (Decimal(score) / Decimal(max_score)) * Decimal("100.00")

        passed = percentage >= Decimal(str(quiz.pass_mark))

        if not submission.started_at:
            if hasattr(submission, "created_at") and submission.created_at:
                submission.started_at = submission.created_at
            else:
                submission.started_at = timezone.now()

        submission.score = score
        submission.max_score = max_score
        submission.percentage = percentage.quantize(Decimal("0.01"))
        submission.passed = passed
        submission.status = SafetyQuizSubmission.Status.SUBMITTED
        submission.submitted_at = timezone.now()
        submission.save()

        return Response(SafetyQuizSubmissionSerializer(submission).data)


class SafetyObservationViewSet(viewsets.ModelViewSet):
    """
    Safety observations (CreateSafetyObservation form).
    - list: GET /api/safety/observations/
    - create: POST /api/safety/observations/
    - retrieve: GET /api/safety/observations/{id}/
    - update/partial_update: PUT/PATCH /api/safety/observations/{id}/
    - destroy: DELETE /api/safety/observations/{id}/
    - upload media: POST /api/safety/observations/{id}/media/
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = (
        SafetyObservation.objects.all()
        .select_related("created_by", "assignee", "involved_person")
        .prefetch_related("media")
        .order_by("-created_at")
    )

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return SafetyObservationCreateSerializer
        return SafetyObservationSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        org = get_user_org_id(self.request)
        if org is not None:
            qs = qs.filter(org_id=org)
        project_id = self.request.query_params.get("project_id")
        if project_id:
            qs = qs.filter(project_id=int(project_id))
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(
        detail=True,
        methods=["post"],
        parser_classes=[MultiPartParser, FormParser],
        url_path="media",
    )
    def upload_media(self, request, pk=None):
        obs = self.get_object()
        files = request.FILES.getlist("files") or request.FILES.getlist("file")
        if not files:
            return Response(
                {"detail": "At least one file (files or file) required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        created = []
        for f in files:
            m = SafetyObservationMedia.objects.create(observation=obs, file=f)
            created.append(SafetyObservationMediaSerializer(m).data)
        return Response(created, status=status.HTTP_201_CREATED)
