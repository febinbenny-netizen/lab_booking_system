from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.lab_prac, name="lab_prac"),
    path("book/", views.lab_book, name="lab_book"),
    path("equipment/", views.lab_equip, name="lab_equip"),
    path("api/slots/", views.slot_availability, name="slot_availability"),   # AJAX (GET, JSON)
    path("rules/", views.lab_rules, name="lab_rules"),

    path("bookings/", views.booking_list, name="booking_list"),
    path("bookings/<int:id>/edit/", views.update_booking, name="update_booking"),
    path("bookings/<int:id>/delete/", views.delete_booking, name="delete_booking"),

    path("equipment-requests/", views.equipment_request_list, name="equipment_request_list"),
    path("equipment-requests/<int:id>/edit/", views.update_equipment_request, name="update_equipment_request"),
    path("equipment-requests/<int:id>/delete/", views.delete_equipment_request, name="delete_equipment_request"),

    # ID cards (compulsory upload; only lab administrators can list/download everyone's)
    path("id-card/upload/", views.upload_id_card, name="upload_id_card"),
    path("id-cards/", views.id_card_list, name="id_card_list"),
    path("id-cards/<int:id>/file/", views.id_card_file, name="id_card_file"),

    # Accounts
    path("profile/", views.profile_view, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("signup/", views.signup, name="signup"),
    path("login/", views.LabLoginView.as_view(), name="login"),
    path("logout/", views.user_logout, name="logout"),


path("previous-bookings/", views.previous_bookings, name="previous_bookings"),
path("equipment-returns/", views.equipment_returns, name="equipment_returns"),
path("equipment-returns/<int:id>/return/", views.return_equipment, name="return_equipment"),
   

 path("password-reset/", auth_views.PasswordResetView.as_view(
        template_name="djangoapp/password_reset.html"), name="password_reset"),
    path("password-reset/done/", auth_views.PasswordResetDoneView.as_view(
        template_name="djangoapp/password_reset_done.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="djangoapp/password_reset_confirm.html"), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="djangoapp/password_reset_complete.html"), name="password_reset_complete"),
]
