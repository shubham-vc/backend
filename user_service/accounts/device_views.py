from django.conf import settings
from rest_framework import permissions, status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response


# accounts/views.py (append)
from .models import UserDevice
from .serializers import UserDeviceSerializer
"""

def _is_internal_service_call(request) -> bool:
    Allow the checklist service to call this endpoint using a shared bearer token,
    even if no Django user session/JWT.
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return False
    token = header.split(" ", 1)[1].strip()
    expected = getattr(settings, "INTERNAL_SERVICE_TOKEN", "")  # set in .env
    return expected and token == expected
"""



def _is_internal_service_call(request) -> bool:
    """
    Internal call ke liye hum ab alag header use kar rahe hain:
      X-Internal-Service-Token: <INTERNAL_SERVICE_TOKEN>

    Iss se JWTAuthentication Authorization header ko chhedhega hi nahi.
    """
    token = request.headers.get("X-Internal-Service-Token", "").strip()
    expected = getattr(settings, "INTERNAL_SERVICE_TOKEN", "")
    if not expected:
        return False
    return token == expected


class DeviceRegisterAPIView(APIView):
    """
    POST /users/devices/register/
    body: { "token": "...", "platform": "android|ios|web", "device_id": "...", "app": "...", "meta": {...} }
    - Requires normal user auth (JWT).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("token")
        if not token:
            return Response({"detail": "token is required."}, status=400)

        payload = {
            "platform": (request.data.get("platform") or "android").lower(),
            "device_id": request.data.get("device_id"),
            "app": request.data.get("app"),
            "meta": request.data.get("meta") or {},
            "is_active": True,
        }
        obj, created = UserDevice.objects.update_or_create(
            user=request.user,
            token=token,
            defaults=payload
        )
        ser = UserDeviceSerializer(obj)
        return Response({"created": created, "device": ser.data}, status=201 if created else 200)


class DeviceUnregisterAPIView(APIView):
    """
    POST /users/devices/unregister/
    body: { "token": "..." }
    - Requires normal user auth (JWT).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("token")
        if not token:
            return Response({"detail": "token is required."}, status=400)
        UserDevice.objects.filter(user=request.user, token=token).update(is_active=False)
        return Response({"detail": "unregistered"}, status=200)


class DeviceListAPIView(APIView):
    """
    GET /users/devices.json?user_id=<id>
    Returns: { "user_id": <int>, "count": N, "tokens": [...], "fcm": [...] }

    - Allows either:
      a) authenticated user (can only see their own tokens if no user_id given), OR
      b) internal service call using INTERNAL_SERVICE_TOKEN (can fetch any user_id).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        # internal or user-authenticated
        user_id = request.query_params.get("user_id")
        internal_ok = _is_internal_service_call(request)

        if not internal_ok:
            if not request.user.is_authenticated:
                return Response({"detail": "Unauthorized."}, status=401)
            # default to current user if not specified
            user_id = user_id or str(request.user.id)
            # only allow fetching your own tokens unless internal token is used
            if str(request.user.id) != str(user_id):
                return Response({"detail": "Forbidden."}, status=403)

        if not user_id:
            return Response({"detail": "user_id is required."}, status=400)

        qs = UserDevice.objects.filter(user_id=user_id, is_active=True).values_list("token", flat=True)
        tokens = list(qs)
        return Response({"user_id": int(user_id), "count": len(tokens), "tokens": tokens, "fcm": tokens}, status=200)

