from django.conf import settings
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import AdminProfile, Profile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    """Every new account (including superusers) gets a Profile automatically."""
    if kwargs.get("raw"):      # loaddata is restoring rows itself; don't create duplicates
        return
    if created:
        Profile.objects.get_or_create(
            user=instance,
            defaults={"role": Profile.LAB_ADMIN if instance.is_superuser else Profile.STUDENT},
        )


@receiver(post_delete, sender=Profile)
def delete_id_card_file(sender, instance, **kwargs):
    """Remove the ID card image from disk when the account/profile is deleted."""
    if instance.id_card_photo:
        instance.id_card_photo.delete(save=False)


@receiver(post_save, sender=Profile)
def create_admin_profile(sender, instance, **kwargs):
    """Lab administrators (and superusers) automatically get an AdminProfile row."""
    if kwargs.get("raw"):
        return
    if instance.role == Profile.LAB_ADMIN or instance.user.is_superuser:
        AdminProfile.objects.get_or_create(user=instance.user)
