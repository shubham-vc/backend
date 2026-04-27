from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import RBACRoleViewSet


router = DefaultRouter()
router.register(r"roles", RBACRoleViewSet, basename="rbac-role")


urlpatterns = [
    path("", include(router.urls)),
]
