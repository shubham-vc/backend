from rest_framework.routers import DefaultRouter
from .views import (
    UserViewSet,
    UsersByProjectView,
    UserAccessViewSet,
    ProjectDeepDeleteInUserServiceAPIView,
    UserAccessRoleViewSet,
    UserAccessFullCreateView,
    UserAccessRoleDeleteView,
    UserAccessListByUserView,
    UserAccessListAPIView,
    ProjectCategoryUserAccessAPIView,
    UsersWithAccessesAndRolesByCreatorAPIView,
    UserDashboardAPIView,
    ClientUserListAPIView,
    UserRoleForProjectAPIView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
)
from .views import UserAccessFullPatchView
from django.urls import path
from .views import UsersByProjectWithRolesAPIView
from .views import (
    PasswordResetRequestView,
    PasswordResetConfirmView,
    PasswordChangeView,
    UsersByOrganizationAPIView,
)
from .views_attendance import (
    StaffOnboardAPIView,
    AttendanceMarkAPIView,
    AttendanceListByUserAPIView,
    FaceTemplateEnrollAPIView,
    AttendanceListByProjectAPIView,
)
from .views_attendance import StaffByProjectAPIView
from .device_views import (
    DeviceRegisterAPIView,
    DeviceUnregisterAPIView,
    DeviceListAPIView,
)
from .views_access_roles import (
    InternalUserAccessByRoleAPIView,
    MyAccessRolesView,
    UserAccessRoleDetailView,
    UserStageAccessMultiProjectView,
    InternalUserSafetyStatusAPIView,
    ContractorNameListAPIView,
)

router = DefaultRouter()


router.register(r"users", UserViewSet)
router.register(r"accesses", UserAccessViewSet)
router.register(r"roles", UserAccessRoleViewSet)

urlpatterns = [
    path("v2/staff/", StaffByProjectAPIView.as_view(), name="staff-by-project"),
    path("v2/face/enroll/", FaceTemplateEnrollAPIView.as_view()),
    path("v2/staffs/onboard/", StaffOnboardAPIView.as_view(), name="staff-onboard"),
    path(
        "v2/attendance/mark/", AttendanceMarkAPIView.as_view(), name="attendance-mark"
    ),
    path(
        "v2/attendance/", AttendanceListByUserAPIView.as_view(), name="attendance-list"
    ),
    path(
        "v2/attendance/project/",
        AttendanceListByProjectAPIView.as_view(),
        name="attendance-list-project",
    ),
    path(
        "internal/projects/<int:project_id>/deep-delete/",
        ProjectDeepDeleteInUserServiceAPIView.as_view(),
        name="user-project-deep-delete",
    ),
    path("by-project/", UsersByProjectView.as_view(), name="users-by-project"),
    path("by-organization/", UsersByOrganizationAPIView.as_view()),
    path(
        "access-stage-tree/",
        UserStageAccessMultiProjectView.as_view(),
        name="user-access-stage-tree",
    ),
    path(
        "internal/user-access-by-role/",
        InternalUserAccessByRoleAPIView.as_view(),
        name="internal-user-access-by-role",
    ),
    path(
        "my-access-roles/",
        MyAccessRolesView.as_view(),
        name="my-access-roles",
    ),
    path(
        "access-roles/<int:pk>/",
        UserAccessRoleDetailView.as_view(),
        name="user-access-role-detail",
    ),
    path(
        "password-reset/",
        PasswordResetRequestView.as_view(),
        name="password_reset_request",
    ),
    path(
        "password-reset-confirm/",
        PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("password-change/", PasswordChangeView.as_view(), name="password_change"),
    path("user-access-full/", UserAccessFullCreateView.as_view()),
    path(
        "user/<int:user_id>/role/<int:role_id>/delete/",
        UserAccessRoleDeleteView.as_view(),
        name="useraccessrole-delete",
    ),
    path(
        "users/access-full-patch/<int:user_id>/",
        UserAccessFullPatchView.as_view(),
        name="user-access-full-patch",
    ),
    path(
        "user/<int:user_id>/accesses/",
        UserAccessListByUserView.as_view(),
        name="useraccess-list-by-user",
    ),
    path(
        "user-access-role/", UserAccessFullCreateView.as_view(), name="User_name_role"
    ),
    path("user-access/", UserAccessListAPIView.as_view(), name="user-access-list"),
    path("project-category-user-access/", ProjectCategoryUserAccessAPIView.as_view()),
    path(
        "users-by-creator/",
        UsersWithAccessesAndRolesByCreatorAPIView.as_view(),
        name="users-by-creator",
    ),
    path("user-dashboard/", UserDashboardAPIView.as_view(), name="user-dashboard"),
    path("clients/", ClientUserListAPIView.as_view(), name="client-user-list"),
    path(
        "user-role-for-project/",
        UserRoleForProjectAPIView.as_view(),
        name="user-role-for-project",
    ),
    path(
        "v2/users/by-project/",
        UsersByProjectWithRolesAPIView.as_view(),
        name="users-by-project-roles",
    ),
    path("devices/register/", DeviceRegisterAPIView.as_view(), name="device-register"),
    path(
        "devices/unregister/",
        DeviceUnregisterAPIView.as_view(),
        name="device-unregister",
    ),
    path("devices.json", DeviceListAPIView.as_view(), name="device-list-json"),
    path(
        "internal/user-safety-status/",
        InternalUserSafetyStatusAPIView.as_view(),
        name="internal-user-safety-status",
    ),
    path(
        "contractors/",
        ContractorNameListAPIView.as_view(),
        name="contractor-name-list",
    ),
]


urlpatterns += router.urls
