from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from .permit_views import (
    PTWApprovalFlowViewSet,
    PTWFormTemplateViewSet,
    PermitViewSet,
    PTWChecklistTemplateViewSet,
)
from .views_stats import StatsViewSet,MiniDashboardAPIView,ProjectDeepStatsAPIView,QuestionHotspotStatsAPIView,ProjectWatcherDeepProgressAPIView,StatsFilterOptionsAPIView,SnagParetoStatsAPIView,FlatRoomStatsAPIView
from .views_dashboard import UnitChecklistReportAPIView,TowerSnagSummaryAPIView,UnitChecklistLogsExportExcelAPIView
from .views_dashboard import UnitStageRoleSummaryAPIView
from .views_dashboard import WorkInProgressUnitBreakdownAPIView
from .views_dashboard import UnitChecklistLogsAPIView,TowerUnitStageRoleSummaryChartAPIView,TowerUnitStageRoleSummaryChartExcelAPIView
from .views_stats import DashboardOverviewAPIView
from .views_dashboard import RoleUnitsDashboardAPIView,RoleTatAgingDashboardAPIView
from . import atharvaViews
from .roles_view import PendingForMakerItemsAPIView,PendingForSupervisorItemsAPIView,RoleBasedChecklistTRANSFERRULEAPIView,MAker_DOne_view,VerifyChecklistItemForCheckerNSupervisorAPIView
from .sexy import (
    RoleBasedChecklistTRANSFERRULEAPIView,VerifyChecklistItemForCheckerNSupervisorAPIView
)
from .sexy import MAker_DOne_view as MakerDoneView

router = DefaultRouter()
router.register(r"stats", StatsViewSet, basename="stats")
router.register(r'checklists', views.ChecklistViewSet)
router.register(r'items', views.ChecklistItemViewSet)
router.register(r'submissions', views.ChecklistItemSubmissionViewSet)
router.register(r'options', views.ChecklistItemOptionViewSet)
# router.register(r'checklist-access', views.ChecklistAccessViewSet)


#  ///////////////////////////////////// SAFETY URLS ///////////////////////////////////////////////
router.register(
    r"safety/categories",
    views.SafetyCategoryViewSet,
    basename="safety-category",
)
router.register(
    r"safety/templates",
    views.SafetyChecklistTemplateViewSet,
    basename="safety-template",
)
router.register(
    r"safety/checklists",
    views.SafetyChecklistViewSet,
    basename="safety-checklist",
)
# ----------------------------- PERMIT TO WORK (dynamic PTW) -----------------------------
router.register(r"ptw-checklists", PTWChecklistTemplateViewSet, basename="ptw-checklist")
router.register(r"templates", PTWFormTemplateViewSet, basename="ptw-template")
router.register(r"approval-flows", PTWApprovalFlowViewSet, basename="ptw-approval-flow")
router.register(r"permits", PermitViewSet, basename="permit")


urlpatterns = [



    path('', include(router.urls)),
        path("checklists/stagehistory/summary/", views.StageHistorySummaryAPIView.as_view()),
   
    path(
        "api/unit-work-in-progress-breakdown/",
        WorkInProgressUnitBreakdownAPIView.as_view(),
        name="work-in-progress-breakdown",
    ),

    path(
    "api/dashboard/unit-stage-role-summary/by-tower/",
    TowerUnitStageRoleSummaryChartAPIView.as_view(),
    name="unit-stage-role-summary-by-tower",
),


   path(
        "api/dashboard/unit-stage-role-summary/by-tower/export-excel/",
        TowerUnitStageRoleSummaryChartExcelAPIView.as_view(),
        name="tower_unit_stage_role_summary_by_tower_excel",
    ),
    


    path("api/checklists/dashboard/overview/", DashboardOverviewAPIView.as_view(), name="dashboard-overview"),
    path("dashboard/tat-aging/", RoleTatAgingDashboardAPIView.as_view(), name="tat-aging-dashboard"),

    path("dashboard/role-units/", RoleUnitsDashboardAPIView.as_view(), name="role-units-dashboard"),


    path("api/dashboard/unit-stage-role-summary/", UnitStageRoleSummaryAPIView.as_view(), name="unit-stage-role-summary"),

         path(
        "flat-overview/<int:flat_id>/",
        views.FlatOverviewAPIView.as_view(),
        name="flat-overview",
    ),

	path("unit-logs/", UnitChecklistLogsAPIView.as_view()),

           path("unit-logs/export-excel/", UnitChecklistLogsExportExcelAPIView.as_view(), name="unit-checklist-logs-export-excel"),

        path("stats/mini-dashboard/", MiniDashboardAPIView.as_view(), name="mini-dashboard"),


       path("unit-checklist-report/", UnitChecklistReportAPIView.as_view()),

           path("tower-snag-summary/", TowerSnagSummaryAPIView.as_view()),
#          path("dashboard-kpis/", ChecklistDashboardKPIAPIView.as_view()),
  
       



       path("stats/filter-options/", StatsFilterOptionsAPIView.as_view(), name="checklists-stats-filter-options"),
    path("stats/pareto/", SnagParetoStatsAPIView.as_view(), name="checklists-stats-pareto"),
    path("stats/flat-room/", FlatRoomStatsAPIView.as_view(), name="checklists-stats-flat-room"),





        path(
        "stats/watcher-deep/",
        ProjectWatcherDeepProgressAPIView.as_view(),
        name="project-watcher-deep",
    ),

       
         path("stats/deep/", ProjectDeepStatsAPIView.as_view(), name="project-deep-stats"),
       path(
        "internal/projects/<int:project_id>/deep-delete/",
        views.ChecklistProjectDeepDeleteAPIView.as_view(),
        name="checklist-project-deep-delete",
    ),

           path("stats/questions/", QuestionHotspotStatsAPIView.as_view(), name="question-hotspot-stats"),

      path(
        "started-per-flat/",
        views.ChecklistStartedPerFlatAPIView.as_view(),
        name="checklists-started-per-flat",
    ),

     path(
        "done-maker/",                       # 🔹 NEW URL
        views.MAker_DOne_view.as_view(),
        name="sexy-maker-done",             # 🔹 NEW NAME
    ),


    path(
        "Decsion-makeing-forSuer-Inspector/",   # 🔹 NEW URL
        VerifyChecklistItemForCheckerNSupervisorAPIView.as_view(),
        name="sexy-url-verify-checklist-item",   # 🔹 NEW NAME
    ),
    path(
        "transfer-getchchklist/",
        RoleBasedChecklistTRANSFERRULEAPIView.as_view(),
        name="sexy-url-get-checklist",
    ),

        path("checklists/stagehistory/crm-update/", views.StageHistoryCRMUpdateAPIView.as_view()),
    path("stage-history/",views.StageHistoryListView.as_view(), name="stage-history-list"),
    path('checklistitem/start/<int:user_id>/<int:item_id>/',
         views.StartChecklistItemAPIView.as_view()),
    path('checklistitems/inprogress/<int:user_id>/',
         views.ChecklistItemInProgressByUserView.as_view()),
    path('checklistitems/completed/<int:user_id>/',
         views.ChecklistItemCompletedByUserView.as_view()),
    path('checklistitems/by-category-status/<int:cat_or_subcat_id>/',
         views.ChecklistItemByCategoryStatusView.as_view()),
    path(
        'accessible-checklists/',
        views.AccessibleChecklistsAPIView.as_view(),
        name='accessible-checklists'),
    # path('accessible-checklists-In-progress/', views.AccessibleChecklistsInProgressAPIView.as_view(), name='accessible-checklists-in-progress'),
    # path('my-inprogress-checklistitem-submissions/',
    #      views.MyInProgressChecklistItemSubmissions.as_view()),
    path("flat-report/<int:flat_id>/", views.FlatReportAPIView.as_view(), name="flat-report"),
    path(
        "accessible-checklists-unreviewed/",
        views.AccessibleChecklistsWithPendingCheckerSubmissionsAPIView.as_view(),
        name="accessible-checklists-unreviewed"),

    path("create-checklistitemsubmissions-assign/",
         views.CreateSubmissionsForChecklistItemsAPIView.as_view(),
         name="bulk-create-checklistitemsubmissions"),
    path("patch-checklistitemsubmission/",
         views.PatchChecklistItemSubmissionAPIView.as_view(),
         name="patch-checklistitemsubmission"),
    path("my-hierarchical-verifications/",
         views.MyHierarchicalVerificationsAPIView.as_view(),
         name="my-hierarchical-verifications"),
    path(
        "bulk-verify-submissions/",
        views.BulkVerifyChecklistItemSubmissionsAPIView.as_view(),
        name="bulk-verify-submissions"),

    path("verify-checklist-item-submission/",
         views.VerifyChecklistItemSubmissionAPIView.as_view(),
         name="verify-checklist-item-submission"),
         
    path('checker-verified-inspector-pending/',
         views.VerifiedByCheckerPendingInspectorAPIView.as_view()),
    # added now
    path('my-submissions/', views.MyChecklistItemSubmissions.as_view()),
    # path('pending-checker/', views.PendingVerificationsForCheckerAPIView.as_view()),
    path(
        'pending-supervisor/',
        views.PendingVerificationsForSupervisorAPIView.as_view()),
    # path('<int:checklist_id>/patch-roles/', views.PatchChecklistRolesJsonAPIView.as_view(), name='patch-checklist-roles'),



    # for daaaashboard
    path(
        'checklist-analytics/',
        views.ChecklistRoleAnalyticsAPIView.as_view(),
        name='checklist-analytics'),

    # for all
    path('checklist-items/<int:checklist_id>/',
         views.ChecklistItemsByChecklistAPIView.as_view(),
         name='checklist-items-by-checklist'),
    path(
        'checklists/filter/',
        views.ChecklistByCreatorAndProjectAPIView.as_view(),
        name='checklist-filter'),

    # for intializer
    path(
        'start-checklist/<int:checklist_id>/',
        views.IntializeChechklistView.as_view(),
        name='start-checklist'),

    path(
        'Chechker-New-checklist/',
        views.CheckerInprogressAccessibleChecklists.as_view(),
        name='CHecker-View-checklist'),

    # supervisor
   path('Decsion-makeing-forSuer-Inspector/',views.VerifyChecklistItemForCheckerNSupervisorAPIView.as_view(), name='Decision_api'),
    path('Decsion-makeing-forSuer-Inspector-atharva/',VerifyChecklistItemForCheckerNSupervisorAPIView.as_view(),name='Decision_api'),
#    path('Decsion-makeing-forSuer-Inspector/',atharvaViews.VerifyChecklistItemForCheckerNSupervisorAPIView.as_view(), name='Decision_api'),

   # path(
       # 'pending-for-maker/',
       # views.PendingForMakerItemsAPIView.as_view(),
       # name='pending-for-maker-items'),

    path('pending-for-maker/',PendingForMakerItemsAPIView.as_view(),name='pending-for-maker-items'),




    path(
        'mark-as-done-maker/',
       views.MAker_DOne_view.as_view(),
name="MArker_save"),


   path('mark-as-done-maker-atharva/',atharvaViews.MAker_DOne_view.as_view(),name='mark_as_done_maker'),


# mainnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnn
    path(
        'Transafer-Rule-getchchklist/',
        views.RoleBasedChecklistTRANSFERRULEAPIView.as_view(),
        name="MArker_save"),


    path('Transafer-Rule-getchchklist-atharva/',RoleBasedChecklistTRANSFERRULEAPIView.as_view(),name='MArker_save'),









   # path(
  #      'Supervisor-Pending-work/',
 #       views.PendingForSupervisorItemsAPIView.as_view(),
#        name="pending-supervsiorr-view"),


    path('Supervisor-Pending-work/',PendingForSupervisorItemsAPIView.as_view(),name='pending-supervisorr-view'),

    path('create/unit-chechklist/',
         views.CreateChecklistforUnit.as_view(),
         name='create-checklist-for-unit'),

        path('user-generated-checklists/', views.UserGeneratedChecklist.as_view(), name='user-generated-checklist'),
]
