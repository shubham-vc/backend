# safety/urls.py

from rest_framework.routers import DefaultRouter
from .views import SafetySessionViewSet, SafetyQuizSubmissionViewSet, SafetyObservationViewSet

router = DefaultRouter()
router.register(r"sessions", SafetySessionViewSet, basename="safety-sessions")
router.register(r"quiz-submissions", SafetyQuizSubmissionViewSet, basename="safety-quiz-submissions")
router.register(r"observations", SafetyObservationViewSet, basename="safety-observations")

urlpatterns = router.urls
