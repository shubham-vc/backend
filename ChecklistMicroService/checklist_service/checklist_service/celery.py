# checklist_service/celery.py
import os
from celery import Celery

# Django settings module
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "checklist_service.settings")

app = Celery("checklist_service")
# Broker/Backend from settings (CELERY_*)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.task_default_queue = "default"   # <- add this
# Auto-discover tasks.py in installed apps
app.autodiscover_tasks()

@app.task(bind=True)
def health(self):
    return "ok"
