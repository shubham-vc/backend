from decimal import Decimal
from django.db import transaction
from django.contrib.auth import get_user_model
from rest_framework import serializers

from accounts.models import UserAccess

from .models import (
    SafetySession,
    SafetySessionProject,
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
from .utils import get_user_org_id

User = get_user_model()


class UserMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name"]


# ---------------- Session ----------------


class SafetySessionProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetySessionProject
        fields = ["id", "project_id", "project_label"]


class SafetySessionAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetySessionAsset
        fields = ["id", "asset_type", "title", "file", "uploaded_at", "is_active"]
        read_only_fields = ["id", "uploaded_at"]


class SafetySessionAssetCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetySessionAsset
        fields = ["asset_type", "title", "file"]


class SafetySessionPhotoSerializer(serializers.ModelSerializer):
    uploaded_by = UserMiniSerializer(read_only=True)
    participant_user = UserMiniSerializer(read_only=True)
    participant_user_id = serializers.IntegerField(
        write_only=True, required=False, allow_null=True
    )

    class Meta:
        model = SafetySessionPhoto
        fields = [
            "id",
            "kind",
            "participant_user",
            "participant_user_id",
            "image",
            "caption",
            "uploaded_at",
            "is_active",
            "uploaded_by",
        ]
        read_only_fields = ["id", "uploaded_at", "uploaded_by", "participant_user"]


class SafetySessionPhotoCreateSerializer(serializers.ModelSerializer):
    participant_user_id = serializers.IntegerField(required=False, allow_null=True)
    kind = serializers.ChoiceField(
        choices=SafetySessionPhoto.PhotoKind.choices,
        required=False,
        default=SafetySessionPhoto.PhotoKind.GROUP,
    )

    class Meta:
        model = SafetySessionPhoto
        fields = ["image", "caption", "kind", "participant_user_id"]


class SafetySessionProgressSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetySessionProgress
        fields = [
            "id",
            "started_at",
            "viewed_at",
            "completed_at",
            "acknowledged",
            "acknowledgement_text",
            "last_position_seconds",
        ]


class SafetySessionSerializer(serializers.ModelSerializer):
    project_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=True
    )
    assignee_user_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False
    )

    # ✅ IN_PERSON leader (manager sets)
    leader_user_id = serializers.IntegerField(
        write_only=True, required=False, allow_null=True
    )

    projects = SafetySessionProjectSerializer(many=True, read_only=True)

    # read-only leader + report fields
    in_person_leader = UserMiniSerializer(read_only=True)
    report_submitted_by = UserMiniSerializer(read_only=True)
    leader_locked = serializers.SerializerMethodField()

    class Meta:
        model = SafetySession
        fields = [
            "id",
            "org_id",
            "mode",
            "status",
            "title",
            "description",
            "topics_discussed",
            "location",
            "scheduled_at",
            "due_at",
            "acknowledgement_text",
            "published_at",
            "archived_at",
            "created_at",
            "updated_at",
            # projects
            "projects",
            "project_ids",
            "assignee_user_ids",
            # ✅ in-person leader/report
            "leader_user_id",
            "in_person_leader",
            "report_submitted_at",
            "report_submitted_by",
            "leader_locked",
        ]
        read_only_fields = [
            "id",
            "org_id",
            "status",
            "published_at",
            "archived_at",
            "created_at",
            "updated_at",
            "projects",
            "in_person_leader",
            "report_submitted_at",
            "report_submitted_by",
        ]

    def get_leader_locked(self, obj):
        return bool(obj.report_submitted_at)

    def create(self, validated_data):
        request = self.context["request"]
        creator = request.user

        org_id = get_user_org_id(creator)
        if org_id is None:
            raise serializers.ValidationError(
                "User has no org. Cannot create safety session."
            )

        project_ids = list(dict.fromkeys(validated_data.pop("project_ids", []) or []))
        assignee_ids = list(
            dict.fromkeys(validated_data.pop("assignee_user_ids", []) or [])
        )

        leader_user_id = validated_data.pop("leader_user_id", None)

        if not project_ids:
            raise serializers.ValidationError(
                {"project_ids": "At least one project_id is required."}
            )

        self._skipped_assignees = []

        # ✅ FIX: for IN_PERSON, if leader_user_id provided, ensure leader is included in assignee_ids
        mode = validated_data.get("mode")
        if mode == SafetySession.Mode.IN_PERSON and leader_user_id:
            try:
                leader_user_id = int(leader_user_id)
            except Exception:
                raise serializers.ValidationError(
                    {"leader_user_id": "leader_user_id must be an integer."}
                )

            if leader_user_id not in assignee_ids:
                assignee_ids.append(leader_user_id)
                assignee_ids = list(dict.fromkeys(assignee_ids))

        with transaction.atomic():
            session = SafetySession.objects.create(
                org_id=int(org_id),
                created_by=creator,
                status=SafetySession.Status.DRAFT,
                **validated_data,
            )

            for pid in project_ids:
                SafetySessionProject.objects.create(
                    session=session, project_id=int(pid)
                )

            ok_user_ids = set()

            if assignee_ids:
                candidate_users = User.objects.filter(
                    id__in=assignee_ids,
                    org=int(org_id),
                    has_access=True,
                )
                candidate_user_ids = set(candidate_users.values_list("id", flat=True))

                ok_user_ids = set(
                    UserAccess.objects.filter(
                        user_id__in=candidate_user_ids,
                        active=True,
                        project_id__in=project_ids,
                    )
                    .values_list("user_id", flat=True)
                    .distinct()
                )

                # ✅ If IN_PERSON leader exists, enforce leader eligibility (no silent skip)
                if session.mode == SafetySession.Mode.IN_PERSON and leader_user_id:
                    if int(leader_user_id) not in ok_user_ids:
                        raise serializers.ValidationError(
                            {
                                "leader_user_id": "Leader is not eligible for this session projects."
                            }
                        )

                for uid in assignee_ids:
                    uid = int(uid)
                    if uid not in ok_user_ids:
                        self._skipped_assignees.append(uid)
                        continue

                    SafetySessionAssignment.objects.get_or_create(
                        session=session,
                        user_id=uid,
                        defaults={"assigned_by": creator},
                    )

                    if session.mode == SafetySession.Mode.IN_PERSON:
                        SafetySessionAttendance.objects.get_or_create(
                            session=session, user_id=uid
                        )

            # ✅ set leader (only if IN_PERSON)
            if session.mode == SafetySession.Mode.IN_PERSON and leader_user_id:
                session.in_person_leader_id = int(leader_user_id)
                session.save(update_fields=["in_person_leader", "updated_at"])

                # ensure attendance row exists
                SafetySessionAttendance.objects.get_or_create(
                    session=session, user_id=int(leader_user_id)
                )

        return session


class SafetySessionDetailSerializer(SafetySessionSerializer):
    assets = SafetySessionAssetSerializer(many=True, read_only=True)
    photos = SafetySessionPhotoSerializer(many=True, read_only=True)

    assigned_count = serializers.IntegerField(read_only=True)
    viewed_count = serializers.IntegerField(read_only=True)
    completed_count = serializers.IntegerField(read_only=True)

    class Meta(SafetySessionSerializer.Meta):
        fields = SafetySessionSerializer.Meta.fields + [
            "assets",
            "photos",
            "assigned_count",
            "viewed_count",
            "completed_count",
        ]


# ---------------- Quiz (Public vs Admin) ----------------


class SafetyQuizOptionPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyQuizOption
        fields = ["id", "order", "option_text"]  # ✅ hide is_correct


class SafetyQuizOptionAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyQuizOption
        fields = ["id", "order", "option_text", "is_correct", "is_active"]


class SafetyQuizQuestionPublicSerializer(serializers.ModelSerializer):
    options = SafetyQuizOptionPublicSerializer(many=True, read_only=True)

    class Meta:
        model = SafetyQuizQuestion
        fields = [
            "id",
            "order",
            "question_text",
            "question_type",
            "points",
            "options",
            "is_active",
        ]


class SafetyQuizQuestionAdminSerializer(serializers.ModelSerializer):
    options = SafetyQuizOptionAdminSerializer(many=True, read_only=True)

    class Meta:
        model = SafetyQuizQuestion
        fields = [
            "id",
            "order",
            "question_text",
            "question_type",
            "points",
            "options",
            "is_active",
        ]


class SafetyQuizPublicSerializer(serializers.ModelSerializer):
    questions = SafetyQuizQuestionPublicSerializer(many=True, read_only=True)

    total_questions = serializers.SerializerMethodField()
    max_score = serializers.SerializerMethodField()

    class Meta:
        model = SafetyQuiz
        fields = [
            "id",
            "pass_mark",
            "attempt_limit",
            "allow_retakes",
            "shuffle_questions",
            "shuffle_options",
            "is_active",
            "total_questions",
            "max_score",
            "questions",
        ]

    def get_total_questions(self, obj):
        return obj.questions.filter(is_active=True).count()

    def get_max_score(self, obj):
        total = 0
        for q in obj.questions.filter(is_active=True):
            try:
                total += int(q.points)
            except Exception:
                pass
        return total


class SafetyQuizAdminSerializer(serializers.ModelSerializer):
    questions = SafetyQuizQuestionAdminSerializer(many=True, read_only=True)

    total_questions = serializers.SerializerMethodField()
    max_score = serializers.SerializerMethodField()

    class Meta:
        model = SafetyQuiz
        fields = [
            "id",
            "pass_mark",
            "attempt_limit",
            "allow_retakes",
            "shuffle_questions",
            "shuffle_options",
            "is_active",
            "total_questions",
            "max_score",
            "questions",
        ]

    def get_total_questions(self, obj):
        return obj.questions.filter(is_active=True).count()

    def get_max_score(self, obj):
        total = 0
        for q in obj.questions.filter(is_active=True):
            try:
                total += int(q.points)
            except Exception:
                pass
        return total


class SafetyQuizUpsertSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyQuiz
        fields = [
            "pass_mark",
            "attempt_limit",
            "allow_retakes",
            "shuffle_questions",
            "shuffle_options",
            "is_active",
        ]


class SafetyQuizQuestionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyQuizQuestion
        fields = ["order", "question_text", "question_type", "points", "is_active"]


class SafetyQuizOptionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyQuizOption
        fields = ["order", "option_text", "is_correct", "is_active"]


class SafetyQuizSubmissionSerializer(serializers.ModelSerializer):
    time_spent_seconds = serializers.SerializerMethodField()

    class Meta:
        model = SafetyQuizSubmission
        fields = [
            "id",
            "quiz",
            "attempt_no",
            "status",
            "started_at",
            "submitted_at",
            "time_spent_seconds",
            "score",
            "max_score",
            "percentage",
            "passed",
        ]
        read_only_fields = fields

    def get_time_spent_seconds(self, obj):
        if obj.started_at and obj.submitted_at:
            try:
                return int((obj.submitted_at - obj.started_at).total_seconds())
            except Exception:
                return None
        return None


class QuizSubmitAnswerInputSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    selected_option_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False
    )


class QuizSubmitInputSerializer(serializers.Serializer):
    answers = QuizSubmitAnswerInputSerializer(many=True)


# ---------------- Bulk Quiz Upload (Manager) ----------------


class BulkQuizOptionInputSerializer(serializers.Serializer):
    order = serializers.IntegerField(required=False)
    option_text = serializers.CharField()
    is_correct = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)


class BulkQuizQuestionInputSerializer(serializers.Serializer):
    order = serializers.IntegerField(required=False)
    question_text = serializers.CharField()
    question_type = serializers.ChoiceField(
        choices=SafetyQuizQuestion.QuestionType.choices,
        required=False,
        default=SafetyQuizQuestion.QuestionType.SINGLE,
    )
    points = serializers.IntegerField(required=False, default=1, min_value=1)
    is_active = serializers.BooleanField(required=False, default=True)
    options = BulkQuizOptionInputSerializer(many=True)

    def validate_options(self, opts):
        if not isinstance(opts, list) or len(opts) < 2:
            raise serializers.ValidationError("At least 2 options are required.")
        return opts

    def validate(self, attrs):
        opts = attrs.get("options") or []
        correct_count = sum(1 for o in opts if o.get("is_correct"))
        if correct_count < 1:
            raise serializers.ValidationError("Mark at least 1 correct option.")
        if (
            attrs.get("question_type") == SafetyQuizQuestion.QuestionType.SINGLE
            and correct_count != 1
        ):
            raise serializers.ValidationError(
                "SINGLE requires exactly 1 correct option."
            )
        return attrs


class BulkQuizUploadSerializer(serializers.Serializer):
    questions = BulkQuizQuestionInputSerializer(many=True)


# ---------------- Attendance ----------------


class AttendanceItemSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    status = serializers.ChoiceField(
        choices=SafetySessionAttendance.AttendanceStatus.choices
    )
    note = serializers.CharField(required=False, allow_blank=True)


# ---------------- Safety Observation ----------------


class SafetyObservationMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafetyObservationMedia
        fields = ["id", "file", "caption", "uploaded_at"]
        read_only_fields = ["id", "uploaded_at"]


class SafetyObservationSerializer(serializers.ModelSerializer):
    media = SafetyObservationMediaSerializer(many=True, read_only=True)
    created_by_detail = UserMiniSerializer(source="created_by", read_only=True)
    assignee_detail = UserMiniSerializer(source="assignee", read_only=True)
    involved_person_detail = UserMiniSerializer(
        source="involved_person", read_only=True
    )

    class Meta:
        model = SafetyObservation
        fields = [
            "id",
            "org_id",
            "project_id",
            "created_by",
            "created_by_detail",
            "type",
            "category",
            "details",
            "recommendation",
            "location_of_breach",
            "risk_level",
            "turnaround_time",
            "source_of_observation",
            "area_of_observation",
            "assignee",
            "assignee_detail",
            "informed_people",
            "involved_person",
            "involved_person_detail",
            "media",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class SafetyObservationCreateSerializer(serializers.ModelSerializer):
    """For create: accept form fields; assignee/involved_person as IDs."""

    class Meta:
        model = SafetyObservation
        fields = [
            "project_id",
            "type",
            "category",
            "details",
            "recommendation",
            "location_of_breach",
            "risk_level",
            "turnaround_time",
            "source_of_observation",
            "area_of_observation",
            "assignee",
            "informed_people",
            "involved_person",
        ]

    def create(self, validated_data):
        request = self.context.get("request")
        org = get_user_org_id(request) if request else None
        validated_data["org_id"] = org
        if request and getattr(request, "user", None):
            validated_data["created_by"] = request.user
        return super().create(validated_data)
