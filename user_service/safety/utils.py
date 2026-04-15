from accounts.models import UserAccess, UserAccessRole

# ✅ ONLY allowed managers for safety module
MANAGER_ACCESS_ROLES = {"ADMIN", "PROJECT_MANAGER", "PROJECT_HEAD"}


def get_user_org_id(user):
    return getattr(user, "org", None)


def get_user_manager_project_ids(user):
    return set(
        UserAccessRole.objects.filter(
            user_access__user=user,
            user_access__active=True,
            role__in=MANAGER_ACCESS_ROLES,
        )
        .exclude(user_access__project_id__isnull=True)
        .values_list("user_access__project_id", flat=True)
        .distinct()
    )


def is_manager_user(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if not getattr(user, "has_access", True):
        return False

    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return True

    # ✅ your direct flags
    if getattr(user, "is_manager", False):
        return True
    if getattr(user, "is_project_manager", False):
        return True
    if getattr(user, "is_project_head", False):
        return True

    # ✅ role based
    return bool(get_user_manager_project_ids(user))


def can_manage_session(user, session) -> bool:
    """
    Manage = can create/publish/assign/upload assets/photos/attendance/edit quiz, etc.
    """
    if not is_manager_user(user):
        return False

    # tenant org match
    uorg = get_user_org_id(user)
    if uorg is not None and session.org_id is not None and int(uorg) != int(session.org_id):
        return False

    # creator always
    if session.created_by_id == user.id:
        return True

    # OR manager for any project in session
    user_mgr_projects = get_user_manager_project_ids(user)
    session_projects = set(session.projects.values_list("project_id", flat=True))
    return bool(user_mgr_projects.intersection(session_projects))


def can_view_session(user, session) -> bool:
    """
    View rules:
      - Managers who can_manage_session can view drafts too
      - Normal users can view ONLY published + assigned
    """
    if not user or not user.is_authenticated or not getattr(user, "has_access", True):
        return False

    uorg = get_user_org_id(user)
    if uorg is not None and session.org_id is not None and int(uorg) != int(session.org_id):
        return False

    if can_manage_session(user, session):
        return True

    if session.status != session.Status.PUBLISHED:
        return False

    return session.assignments.filter(user_id=user.id).exists()

