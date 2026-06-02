# serializers_stats.py
from rest_framework import serializers

class CountPercentSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    percent = serializers.FloatField()

class InspectedSerializer(CountPercentSerializer):
    mode = serializers.ChoiceField(choices=["strict", "status"])

class SnagStatusBucketSerializer(serializers.Serializer):
    repair_in_progress = CountPercentSerializer()
    repaired = CountPercentSerializer()
    reviewed = CountPercentSerializer()
    closed = CountPercentSerializer()

class StageStatusRowSerializer(serializers.Serializer):
    stage_id = serializers.IntegerField()
    pending = serializers.IntegerField()
    work_in_progress = serializers.IntegerField()
    completed = serializers.IntegerField()

# serializers_stats.py
from rest_framework import serializers

class KpiSerializer(serializers.Serializer):
    # canonical name (typo-free)
    desnag_by_repairer_count = serializers.IntegerField(required=False, default=0)
    checked_by_reviewer_count = serializers.IntegerField(required=False, default=0)
    resnagged_times_by_inspector = serializers.IntegerField(required=False, default=0)
    reviewer_rejected_times = serializers.IntegerField(required=False, default=0)
    offered_for_snagging_count = serializers.IntegerField(required=False, default=0)
    offered_but_rejected_count = serializers.IntegerField(required=False, default=0)
    snag_per_sqft = serializers.FloatField(required=False, allow_null=True)
    area_total_sqft_used = serializers.FloatField(required=False, allow_null=True)


class CategoryTotalSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    count = serializers.IntegerField()

class Top5EntrySerializer(serializers.Serializer):
    subcategory_id = serializers.IntegerField()
    count = serializers.IntegerField()

class CategoryTop5ByCategorySerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    level_used = serializers.IntegerField()
    top5 = Top5EntrySerializer(many=True)

class CategoryMultiSubmissionsSerializer(serializers.Serializer):
    level_used = serializers.IntegerField()
    totals = CategoryTotalSerializer(many=True)
    top5_by_category = CategoryTop5ByCategorySerializer(many=True)

class MultiSubmissionByUserSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    items_count = serializers.IntegerField()

class CategoryWiseEntrySerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    snags = serializers.IntegerField()
    subcategories = serializers.DictField(child=serializers.ListField(child=serializers.DictField()))

class UnitsProgressSerializer(serializers.Serializer):
    raised_by_inspector = serializers.IntegerField()
    verification_completed = serializers.IntegerField()
    handover_given = serializers.IntegerField()

class ProjectStatsSerializer(serializers.Serializer):
    project_id = serializers.IntegerField()

    snags_raised = serializers.IntegerField()
    snags_inspected = InspectedSerializer()
    snags_not_inspected = CountPercentSerializer()
    snags_status = SnagStatusBucketSerializer()

    category_wise = CategoryWiseEntrySerializer(many=True)
    category_multi_submissions = CategoryMultiSubmissionsSerializer()

    inspector_stage_unit_status = StageStatusRowSerializer(many=True)
    maker_stage_unit_status = StageStatusRowSerializer(many=True)
    supervisor_stage_unit_status = StageStatusRowSerializer(many=True)

    kpis = KpiSerializer()
    units_progress = UnitsProgressSerializer()

    multi_submission_items_by_user = MultiSubmissionByUserSerializer(many=True)











# serializers_stats.py
from rest_framework import serializers


class QuestionRepeatLocationSerializer(serializers.Serializer):
    """
    Ek question kis-kis jagah aaya hai –
    checklist + location + count
    """
    checklist_id = serializers.IntegerField()
    checklist_name = serializers.CharField()

    building_id = serializers.IntegerField(required=False, allow_null=True)
    level_id = serializers.IntegerField(required=False, allow_null=True)
    flat_id = serializers.IntegerField(required=False, allow_null=True)
    room_id = serializers.IntegerField(required=False, allow_null=True)
    zone_id = serializers.IntegerField(required=False, allow_null=True)

    # is checklist + location combination me ye question kitni baar aaya
    count = serializers.IntegerField()


class QuestionRepeatSerializer(serializers.Serializer):
    """
    Ek question (ChecklistItem.title) ka project-level summary.
    """
    question = serializers.CharField()
    total_count = serializers.IntegerField()
    locations = QuestionRepeatLocationSerializer(many=True)


class StageLocationRowSerializer(serializers.Serializer):
    """
    Har location (flat/room/zone/level) ka current stage kya hai.
    """
    stage_id = serializers.IntegerField()
    status = serializers.CharField()

    flat_id = serializers.IntegerField(required=False, allow_null=True)
    room_id = serializers.IntegerField(required=False, allow_null=True)
    zone_id = serializers.IntegerField(required=False, allow_null=True)
    level_id = serializers.IntegerField(required=False, allow_null=True)

    started_at = serializers.DateTimeField(required=False, allow_null=True)
    completed_at = serializers.DateTimeField(required=False, allow_null=True)


class ProjectDeepStatsSerializer(serializers.Serializer):
    """
    Naya deep stats payload – sirf manager / analytics ke liye.
    """
    project_id = serializers.IntegerField()
    question_repeats = QuestionRepeatSerializer(many=True)
    stage_location_matrix = StageLocationRowSerializer(many=True)










from rest_framework import serializers


class IdLabelSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    label = serializers.CharField(required=False, allow_null=True, allow_blank=True)


class StatsFilterOptionsSerializer(serializers.Serializer):
    """
    Stats filters ke liye master lists – building, flat, room, stage, category etc.
    """
    project_ids = serializers.ListField(child=serializers.IntegerField())

    buildings = IdLabelSerializer(many=True)
    levels = IdLabelSerializer(many=True)
    flats = IdLabelSerializer(many=True)
    rooms = IdLabelSerializer(many=True)
    zones = IdLabelSerializer(many=True)
    subzones = IdLabelSerializer(many=True)

    stages = IdLabelSerializer(many=True)
    purposes = IdLabelSerializer(many=True)
    phases = IdLabelSerializer(many=True)

    categories = IdLabelSerializer(many=True)
    category_level1 = IdLabelSerializer(many=True)
    category_level2 = IdLabelSerializer(many=True)
    category_level3 = IdLabelSerializer(many=True)
    category_level4 = IdLabelSerializer(many=True)
    category_level5 = IdLabelSerializer(many=True)
    category_level6 = IdLabelSerializer(many=True)






class ParetoRowSerializer(serializers.Serializer):
    value = serializers.CharField()   # actual grouping value (e.g. category_id, room_id, question text)
    label = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    count = serializers.IntegerField()
    percent = serializers.FloatField()
    cumulative_percent = serializers.FloatField()


class ParetoStatsSerializer(serializers.Serializer):
    """
    Generic Pareto payload – kisi bhi dimension pe (category, stage, room, question).
    """
    project_ids = serializers.ListField(child=serializers.IntegerField())
    dimension = serializers.CharField()
    metric = serializers.ChoiceField(choices=["items", "submissions"])
    status_bucket = serializers.CharField()
    total = serializers.IntegerField()
    rows = ParetoRowSerializer(many=True)








class FlatRoomQuestionSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    item_title = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    item_status = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    checklist_id = serializers.IntegerField(required=False, allow_null=True)

    latest_submission_id = serializers.IntegerField(required=False, allow_null=True)
    latest_submission_status = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    latest_attempt = serializers.IntegerField(required=False, allow_null=True)






class RoomCategoryCountSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    category_label = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    count = serializers.IntegerField()
    questions = FlatRoomQuestionSerializer(many=True, required=False)

class FlatRoomRowSerializer(serializers.Serializer):
    room_id = serializers.IntegerField()
    room_label = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    total = serializers.IntegerField()
    open = serializers.IntegerField()
    closed = serializers.IntegerField()
    by_category = RoomCategoryCountSerializer(many=True)


class FlatRoomStatsSerializer(serializers.Serializer):
    """
    Flat-wise → room-wise stats (flat report ke liye).
    """
    project_id = serializers.IntegerField()
    flat_id = serializers.IntegerField()
    filters = serializers.DictField()
    rooms = FlatRoomRowSerializer(many=True)









from rest_framework import serializers


class MiniDashboardSummarySerializer(serializers.Serializer):
    total_units = serializers.IntegerField()
    pending = serializers.IntegerField()
    in_progress = serializers.IntegerField()
    work_done = serializers.IntegerField()
    completed = serializers.IntegerField()


class MiniDashboardUnitSerializer(serializers.Serializer):
    unit_id = serializers.IntegerField()                 # flat_id
    unit_label = serializers.CharField()                 # for now str(flat_id) / later project-service se actual unit_no
    status = serializers.ChoiceField(choices=["pending", "in_progress", "work_done", "completed"])
    has_alert = serializers.BooleanField()


class MiniDashboardFloorSerializer(serializers.Serializer):
    floor_id = serializers.IntegerField(required=False, allow_null=True)      # level_id
    floor_label = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    units = MiniDashboardUnitSerializer(many=True)


class MiniDashboardSerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    filters = serializers.DictField()
    summary = MiniDashboardSummarySerializer()
    floors = MiniDashboardFloorSerializer(many=True)
    stage_unlock = serializers.JSONField(required=False)
