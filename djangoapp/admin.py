import pprint

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.urls import reverse
from django.utils.html import format_html

from .models import Equipment, EquipmentRequest, LabBooking, Profile, TimetableEntry
from .models import BookingHistory

admin.site.register([TimetableEntry, Equipment, LabBooking, EquipmentRequest])


def id_card_actions(profile):
    """View / Download links shown in the admin lists."""
    if not (profile and profile.pk and profile.id_card_photo):
        return "Not uploaded"
    url = reverse("id_card_file", args=[profile.pk])
    return format_html(
        '<a href="{0}" target="_blank">View</a> &nbsp;|&nbsp; <a href="{0}?download=1">Download</a>', url
    )


@admin.register(Profile)
class IDCardAdmin(admin.ModelAdmin):
    """Admin > Profiles: every user's ID card with thumbnail, View and Download."""
    list_display = ("user", "role", "department", "id_card_thumb", "id_card_uploaded_at", "id_card_links")
    list_filter = ("role",)
    search_fields = ("user__username", "user__first_name", "user__email", "department")
    exclude = ("id_card_photo",)
    readonly_fields = ("id_card_preview", "id_card_links", "id_card_uploaded_at")

    def has_add_permission(self, request):
        return False        # profiles are created automatically with each account

    @admin.display(description="Photo")
    def id_card_thumb(self, obj):
        if not obj.id_card_photo:
            return "-"
        return format_html(
            '<a href="{0}" target="_blank"><img src="{0}" style="height:48px;border:1px solid #ccc"></a>',
            reverse("id_card_file", args=[obj.pk]),
        )

    @admin.display(description="ID card preview")
    def id_card_preview(self, obj):
        if not (obj.pk and obj.id_card_photo):
            return "Not uploaded yet"
        return format_html(
            '<img src="{}" style="max-height:300px;border:1px solid #ccc">',
            reverse("id_card_file", args=[obj.pk]),
        )

    @admin.display(description="ID card")
    def id_card_links(self, obj):
        return id_card_actions(obj)


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    # The image is private: show view/download links instead of the default file widget.
    exclude = ("id_card_photo",)
    readonly_fields = ("id_card_links", "id_card_uploaded_at")

    @admin.display(description="ID card")
    def id_card_links(self, obj):
        if obj.pk and obj.id_card_photo:
            url = reverse("id_card_file", args=[obj.pk])
            return format_html(
                '<a href="{0}" target="_blank">View</a> | <a href="{0}?download=1">Download</a>', url
            )
        return "Not uploaded yet"


class CustomUserAdmin(UserAdmin):
    inlines = [ProfileInline]
    list_display = ("username", "email", "first_name", "get_role", "get_id_card", "id_card_links", "is_active", "last_login")

    def get_inline_instances(self, request, obj=None):
        # Profile is created by a signal, so only show the inline when editing.
        if obj is None:
            return []
        return super().get_inline_instances(request, obj)

    @admin.display(description="ID card", boolean=True)
    def get_id_card(self, obj):
        profile = Profile.objects.filter(user=obj).first()
        return bool(profile and profile.id_card_photo)

    @admin.display(description="ID card photo")
    def id_card_links(self, obj):
        profile = Profile.objects.filter(user=obj).first()
        return id_card_actions(profile)

    @admin.display(description="Role")
    def get_role(self, obj):
        profile = Profile.objects.filter(user=obj).first()
        return profile.get_role_display() if profile else "-"


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    """Admin > Sessions: the data Django keeps on the SERVER for each browser (superusers only, read-only).
    Deleting a row logs that browser out."""
    list_display = ("short_key", "session_user", "expire_date", "is_active")
    ordering = ("-expire_date",)
    fields = ("short_key", "session_user", "expire_date", "is_active", "session_contents")
    readonly_fields = fields

    # ---- only superusers may see or delete sessions; nobody can add or edit them ----
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    # ---- columns ----
    @admin.display(description="Session key (start)")
    def short_key(self, obj):
        return obj.session_key[:8] + "..."          # the full key would let someone take over the login

    @admin.display(description="User")
    def session_user(self, obj):
        user_id = obj.get_decoded().get("_auth_user_id")
        if not user_id:
            return "Anonymous (not logged in)"
        user = User.objects.filter(pk=user_id).first()
        return user.get_username() if user else f"user id {user_id} (deleted)"

    @admin.display(description="Active", boolean=True)
    def is_active(self, obj):
        return obj.expire_date > timezone.now()

    @admin.display(description="Session data")
    def session_contents(self, obj):
        data = obj.get_decoded()
        data.pop("_auth_user_hash", None)           # password-derived value, never show it
        return format_html("<pre>{}</pre>", pprint.pformat(data) if data else "(empty)")



@admin.register(BookingHistory)
class BookingHistoryAdmin(admin.ModelAdmin):
    list_display = ("kind", "name", "date", "slots", "items", "reason", "archived_at")
    list_filter = ("kind", "reason")
    search_fields = ("name", "email", "department")
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False


from .models import AdminProfile, TimeSlot
admin.site.register([AdminProfile, TimeSlot])
