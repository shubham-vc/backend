# checklists/fcm.py
from django.conf import settings
import logging

log = logging.getLogger(__name__)

firebase_ready = False
messaging = None

def init_firebase_once():
    global firebase_ready, messaging
    if firebase_ready:
        return True
    try:
        import firebase_admin
        from firebase_admin import credentials, messaging as _messaging

        if not settings.FIREBASE_CRED_PATH:
            log.warning("FCM disabled: FIREBASE_CRED_PATH empty")
            return False

        try:
            firebase_admin.get_app()
        except ValueError:
            cred = credentials.Certificate(settings.FIREBASE_CRED_PATH)
            firebase_admin.initialize_app(cred)

        messaging = _messaging
        firebase_ready = True
        log.info("Firebase initialized")
        return True
    except Exception as e:
        log.exception("Firebase init failed: %s", e)
        return False


def send_to_token(token: str, title: str, body: str, data: dict | None = None) -> dict:
    """
    Low-level FCM by token. Returns dict(result=..., error=...)
    Safe no-op if disabled.
    """
    if not settings.NOTIFY_ENABLED:
        return {"result": "notifications off"}
    if not init_firebase_once():
        return {"error": "firebase not ready"}

    try:
        notif = messaging.Notification(title=title, body=body)
        message = messaging.Message(
            notification=notif,
            token=token,
            data={k: str(v) for k, v in (data or {}).items()},
            android=messaging.AndroidConfig(priority="high"),
        )
        resp = messaging.send(message)
        return {"result": resp}
    except Exception as e:
        log.exception("FCM send error")
        return {"error": str(e)}
