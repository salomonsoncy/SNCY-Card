from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from cards.models import SiteAdministrator


User = get_user_model()


@receiver(post_save, sender=User)
def create_first_site_owner(sender, instance, created, **kwargs):
    if not created or not instance.is_superuser:
        return
    if SiteAdministrator.objects.filter(role=SiteAdministrator.Role.OWNER).exists():
        return
    SiteAdministrator.objects.get_or_create(
        user=instance,
        defaults={"role": SiteAdministrator.Role.OWNER},
    )
