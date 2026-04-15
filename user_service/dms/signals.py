from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth import get_user_model

from .models import Folder
from .utils import DEFAULT_REFERENCE_CHILDREN


@receiver(post_save, sender=get_user_model())
def create_default_dms_folders_for_new_user(sender, instance, created, **kwargs):
    if not created:
        return

    references, _ = Folder.objects.get_or_create(
        created_by=instance,
        parent=None,
        name="References",
    )

    for child_name in DEFAULT_REFERENCE_CHILDREN:
        Folder.objects.get_or_create(
            created_by=instance,
            parent=references,
            name=child_name,
        )
