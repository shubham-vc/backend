from django.db import transaction
from rest_framework import serializers

from checklists.models import Checklist
from .models import Schedule, ScheduleChecklist, ScheduleAssignee, ScheduleTarget, ScheduleUserRole


class ScheduleTargetInputSerializer(serializers.Serializer):
    building_id = serializers.IntegerField(required=False, allow_null=True)
    level_id = serializers.IntegerField(required=False, allow_null=True)
    zone_id = serializers.IntegerField(required=False, allow_null=True)
    subzone_id = serializers.IntegerField(required=False, allow_null=True)
    flat_id = serializers.IntegerField(required=False, allow_null=True)
    room_id = serializers.IntegerField(required=False, allow_null=True)


class ScheduleCreateSerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    purpose_id = serializers.IntegerField()
    phase_id = serializers.IntegerField(required=False, allow_null=True)
    stage_id = serializers.IntegerField(required=False, allow_null=True)

    start_date = serializers.DateField()
    end_date = serializers.DateField()
    remind_before_days = serializers.IntegerField(required=False, default=0, min_value=0)

    direct_to_checkers = serializers.BooleanField(required=False, default=True)
    created_by_id = serializers.IntegerField(required=False, allow_null=True)

    checklist_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1)
    checker_user_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1)

    targets = ScheduleTargetInputSerializer(many=True, required=False, default=list)

    def validate(self, attrs):
        checklist_ids = list(dict.fromkeys(attrs["checklist_ids"]))  # de-dup preserve order
        attrs["checklist_ids"] = checklist_ids

        # Basic check: end_date >= start_date
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "end_date must be >= start_date"})

        # Validate checklists exist and match selected hierarchy
        qs = Checklist.objects.filter(
            id__in=checklist_ids,
            project_id=attrs["project_id"],
            purpose_id=attrs["purpose_id"],
        )

        if attrs.get("phase_id") is not None:
            qs = qs.filter(phase_id=attrs["phase_id"])
        if attrs.get("stage_id") is not None:
            qs = qs.filter(stage_id=attrs["stage_id"])

        found_ids = set(qs.values_list("id", flat=True))
        missing = [cid for cid in checklist_ids if cid not in found_ids]
        if missing:
            raise serializers.ValidationError({
                "checklist_ids": f"Some checklists not found / not matching scope: {missing}"
            })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        checklist_ids = validated_data.pop("checklist_ids")
        checker_user_ids = validated_data.pop("checker_user_ids")
        targets_data = validated_data.pop("targets", [])

        schedule = Schedule.objects.create(**validated_data)

        # link checklists
        ScheduleChecklist.objects.bulk_create([
            ScheduleChecklist(schedule=schedule, checklist_id=cid)
            for cid in checklist_ids
        ])

        # assignees (only checkers now)
        ScheduleAssignee.objects.bulk_create([
            ScheduleAssignee(
                schedule=schedule,
                user_id=uid,
                role=ScheduleUserRole.CHECKER
            )
            for uid in list(dict.fromkeys(checker_user_ids))
        ])

        # targets (tower/flats)
        if targets_data:
            ScheduleTarget.objects.bulk_create([
                ScheduleTarget(schedule=schedule, **t) for t in targets_data
            ])

        return schedule


class ScheduleResponseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Schedule
        fields = [
            "id",
            "project_id", "purpose_id", "phase_id", "stage_id",
            "start_date", "end_date", "remind_before_days",
            "direct_to_checkers", "status", "is_active",
            "created_by_id", "created_at", "updated_at",
        ]
