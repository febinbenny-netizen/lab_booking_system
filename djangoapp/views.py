import datetime
import os
from functools import wraps

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.utils import timezone
from .archive import archive_equipment_request, archive_finished_bookings, archive_lab_booking
from .decorators import role_required
from .forms import AdminProfileForm, IDCardForm, ProfileEditForm, SignupForm
from .models import (
    AdminProfile, BookingHistory, Equipment, EquipmentRequest, LabBooking, Profile, TimeSlot, TimetableEntry,
)
from .utils import (
    DEPARTMENT_COOKIE, DEPARTMENTS, EQUIP_DRAFT_KEY, HOME_VISITS_KEY, LAB_DRAFT_KEY,
    LAST_VISIT_COOKIE, PREFERENCE_COOKIE_AGE, PURPOSE_COOKIE, PURPOSES,
    USERNAME_COOKIE, USERNAME_COOKIE_AGE,
    cookie_choice, get_profile, is_manager, remember_preferences, visible_to,
)

DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]


def is_ajax(request):
    """True for requests sent by ajax.js (fetch). Normal browser form posts never send this header,
    so every page keeps working exactly as before when JavaScript is off."""
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def manager_only(redirect_to):
    """Only lab administrators (and superusers) may use the view. Everyone else is sent back
    to `redirect_to` with a message. Used to make editing admin-only."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not is_manager(request.user):
                messages.error(request, "Only the lab administrator can edit bookings.")
                return redirect(redirect_to)
            return view_func(request, *args, **kwargs)
        return login_required(wrapper)
    return decorator


def get_slots():
    """Labels of the bookable slots (e.g. "09:00"), in time order, read from the TimeSlot table.
    Add, rename or switch off slots in the admin site; no code change is needed."""
    return list(TimeSlot.objects.filter(is_active=True)
                .order_by("start_time").values_list("label", flat=True))


def taken_slots(d, exclude_id=None):
    """Slot labels already booked on date d, found through the real LabBooking <-> TimeSlot link."""
    qs = LabBooking.objects.filter(date=d)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    return set(qs.values_list("time_slots__label", flat=True)) - {None}


def build_timetable():
    busy = {(e.day, e.slot): e.course for e in TimetableEntry.objects.all()}
    rows = []
    for ts in TimeSlot.objects.filter(is_active=True).order_by("start_time")[:4]:
        rows.append({
            "label": f"{ts.start_time:%H:%M} - {ts.end_time:%H:%M}",
            "cells": [busy.get((d, ts.label)) for d in DAYS],
        })
    return rows

def busy_slots(d):
    """Slots taken by a regular class on the weekday of date d."""
    if d is None or d.weekday() == 6:          # no date, or Sunday
        return set()
    day = DAYS[d.weekday()]                    # Monday = 0 -> "MON"
    return set(TimetableEntry.objects.filter(day=day).values_list("slot", flat=True))


def lab_errors(d, slots, students, exclude_id):
    errors = []
    if d is None:
        return ["Enter a valid date."]
    if d < datetime.date.today():
        errors.append("The date is in the past.")
    if d.weekday() == 6:
        errors.append("The lab timetable covers Monday to Saturday.")
    if not slots:
        errors.append("Choose at least one booking slot.")
    if not (1 <= students <= 60):
        errors.append("Total students must be between 1 and 60.")

    busy = busy_slots(d)
    taken = taken_slots(d, exclude_id)
    valid = set(get_slots())

    for s in slots:
        if s not in valid:
            errors.append(f"{s} is not a valid slot.")
        elif s in busy:
            errors.append(f"{s} clashes with a regular class on {DAYS[d.weekday()]}.")
        elif s in taken:
            errors.append(f"{s} is already booked by someone else on that date.")
    return errors


def lab_prac(request):
    """Home page. For a logged-in user it shows a welcome line built from a SESSION value
    (how many times the home page was opened since logging in) and a COOKIE value (last visit)."""
    context = {}
    if request.user.is_authenticated:
        visits = request.session.get(HOME_VISITS_KEY, 0) + 1       # session: read ...
        request.session[HOME_VISITS_KEY] = visits                   # ... and write
        context["home_visits"] = visits

        try:                                                         # cookie: read (user-editable, so validate)
            context["last_visit"] = datetime.datetime.strptime(
                request.COOKIES.get(LAST_VISIT_COOKIE, ""), "%Y-%m-%dT%H:%M")
        except ValueError:
            context["last_visit"] = None

    response = render(request, "djangoapp/lab_prac.html", context)
    if request.user.is_authenticated:                                # cookie: write the time of this visit
        response.set_cookie(LAST_VISIT_COOKIE, timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
                            max_age=PREFERENCE_COOKIE_AGE, httponly=True, samesite="Lax")
    return response


def lab_rules(request):
    return render(request, "djangoapp/lab_rules.html")


@login_required
def lab_book(request):
    if request.method == "POST":
        data = {
            "name": request.POST.get("name", "").strip(),
            "email": request.POST.get("email", "").strip(),
            "role": request.POST.get("role", "").strip(),
            "purpose": request.POST.get("purpose", ""),
            "total_students": request.POST.get("total_students", "").strip(),
            "department": request.POST.get("department", ""),
            "date": request.POST.get("date", "").strip(),
            "slots": request.POST.getlist("slots"),
        }
        try:
            d = datetime.date.fromisoformat(data["date"])
        except ValueError:
            d = None
        try:
            students = int(data["total_students"])
        except ValueError:
            students = 0

        errors = lab_errors(d, data["slots"], students, None)
        if errors:
            # SESSION: keep what the user typed on the server, then show the form again (see below)
            request.session[LAB_DRAFT_KEY] = data
            if is_ajax(request):                          # AJAX: send the errors back as JSON (no flash message queued)
                return JsonResponse({"ok": False, "errors": errors}, status=400)
            for e in errors:
                messages.error(request, e)
            return redirect("lab_book")

        request.session.pop(LAB_DRAFT_KEY, None)          # saved successfully, the draft is not needed
        with transaction.atomic():
            booking = LabBooking.objects.create(
                user=request.user,
                name=data["name"],
                email=data["email"],
                role=data["role"],
                purpose=data["purpose"],
                total_students=students,
                department=data["department"],
                date=d,
                slots=",".join(data["slots"]),
            )
            booking.set_slots(data["slots"])             # real links to the TimeSlot table
        success = (f"Booking confirmed! Your lab booking for {d:%d %b %Y} ({', '.join(sorted(data['slots']))}) "
                   f"was submitted successfully.")
        if is_ajax(request):
            response = JsonResponse({"ok": True, "message": success,
                                     "redirect": reverse("booking_list")})
            return remember_preferences(response, data["purpose"], data["department"])   # COOKIE (same as before)
        messages.success(request, success)
        response = redirect("booking_list")
        # COOKIE: remember the purpose and department for the next booking on this browser
        return remember_preferences(response, data["purpose"], data["department"])

    # Values for the form: defaults, then the cookie preferences, then a draft saved in the session.
    values = {
        "name": request.user.get_full_name() or request.user.username,
        "email": request.user.email,
        "role": get_profile(request.user).get_role_display(),
        "purpose": cookie_choice(request, PURPOSE_COOKIE, PURPOSES),
        "department": cookie_choice(request, DEPARTMENT_COOKIE, DEPARTMENTS),
        "total_students": "",
        "date": "",
        "slots": [],
    }
    draft = request.session.pop(LAB_DRAFT_KEY, None) or {}   # pop = restore it once, then forget it
    values.update({k: v for k, v in draft.items() if k in values})

    return render(request, "djangoapp/lab_book.html", {
        "days": DAYS,
        "timetable": build_timetable(),
        "slots": get_slots(),
        "values": values,
        "purposes": PURPOSES,
        "departments": DEPARTMENTS,
    })


@login_required
def lab_equip(request):
    if request.method == "POST":
        ids = [i for i in request.POST.getlist("equipment") if i.isdigit()]
        data = {
            "name": request.POST.get("name", "").strip(),
            "email": request.POST.get("email", "").strip(),
            "role": request.POST.get("role", "").strip(),
            "purpose": request.POST.get("purpose", ""),
            "department": request.POST.get("department", ""),
            "date": request.POST.get("date", "").strip(),
            "equipment": ids,
            "qty": {i: request.POST.get(f"qty_{i}", "1") for i in ids},
        }
        chosen = Equipment.objects.filter(id__in=ids, available=True, stock__gt=0)

        errors = []
        try:
            request_date = datetime.date.fromisoformat(data["date"])
        except ValueError:
            request_date = None
            errors.append("Enter a valid date.")
        if not chosen:
            errors.append("Please select at least one equipment item.")

        if errors:
            # SESSION: keep the typed details so the user does not have to fill the form again
            request.session[EQUIP_DRAFT_KEY] = data
            if is_ajax(request):
                return JsonResponse({"ok": False, "errors": errors}, status=400)
            for e in errors:
                messages.error(request, e)
            return redirect("lab_equip")

        parts = []
        pairs = []
        for item in chosen:
            try:
                qty = int(request.POST.get(f"qty_{item.id}", 1))
            except ValueError:
                qty = 1
            qty = max(1, min(qty, item.stock))      # limited to inventory stock
            parts.append(f"{item.name} x{qty}")
            pairs.append((item, qty))

        request.session.pop(EQUIP_DRAFT_KEY, None)
        with transaction.atomic():
            equip_request = EquipmentRequest.objects.create(
                user=request.user,
                name=data["name"],
                email=data["email"],
                role=data["role"],
                purpose=data["purpose"],
                department=data["department"],
                date=data["date"],
                items=", ".join(parts),
            )
            equip_request.set_items(pairs)               # real links to the Equipment table
        success = (f"Request confirmed! Your equipment request for {request_date:%d %b %Y} "
                   f"({', '.join(parts)}) was submitted successfully.")
        if is_ajax(request):
            response = JsonResponse({"ok": True, "message": success,
                                     "redirect": reverse("equipment_request_list")})
            return remember_preferences(response, data["purpose"], data["department"])   # COOKIE (same as before)
        messages.success(request, success)
        response = redirect("equipment_request_list")
        return remember_preferences(response, data["purpose"], data["department"])   # COOKIE

    values = {
        "name": request.user.get_full_name() or request.user.username,
        "email": request.user.email,
        "role": get_profile(request.user).get_role_display(),
        "purpose": cookie_choice(request, PURPOSE_COOKIE, PURPOSES),
        "department": cookie_choice(request, DEPARTMENT_COOKIE, DEPARTMENTS),
        "date": "",
    }
    draft = request.session.pop(EQUIP_DRAFT_KEY, None) or {}
    values.update({k: v for k, v in draft.items() if k in values})

    picked = set(draft.get("equipment", []))
    quantities = draft.get("qty", {})
    equipment_list = list(Equipment.objects.filter(available=True, stock__gt=0).order_by("name"))
    for item in equipment_list:
        item.checked = str(item.id) in picked
        try:
            qty = int(quantities.get(str(item.id), 1))
        except (TypeError, ValueError):
            qty = 1
        item.qty = max(1, min(qty, item.stock))

    return render(request, "djangoapp/lab_equip_book.html", {
        "days": DAYS,
        "timetable": build_timetable(),
        "equipment_list": equipment_list,
        "values": values,
        "purposes": PURPOSES,
        "departments": DEPARTMENTS,
    })

@login_required
def slot_availability(request):
    """AJAX (GET): which lab slots are free on a date?  /api/slots/?date=2026-12-01
    Read-only. Uses the same rules as lab_errors(): regular classes and other people's bookings block a slot."""
    try:
        d = datetime.date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        return JsonResponse({"ok": False, "error": "Enter a valid date."}, status=400)

    exclude = request.GET.get("exclude", "")
    # used by the edit page: ignore the booking being edited
    taken = taken_slots(d, int(exclude) if exclude.isdigit() else None)

    busy = busy_slots(d)
    return JsonResponse({
        "ok": True,
        "date": d.isoformat(),
        "past": d < datetime.date.today(),
        "sunday": d.weekday() == 6,
        "slots": [
            {"slot": s,
             "status": "class" if s in busy else "booked" if s in taken else "free"}
            for s in get_slots()
        ],
    })


@login_required
def booking_list(request):
    archive_finished_bookings()          # bookings whose date and time are over move to Previous bookings
    bookings = visible_to(LabBooking.objects.all(), request.user).order_by("-date")
    return render(request, "djangoapp/booking_list.html", {"bookings": bookings})



@manager_only("booking_list")
def update_booking(request, id):
    booking = get_object_or_404(visible_to(LabBooking.objects.all(), request.user), id=id)
    selected = list(booking.time_slots.values_list("label", flat=True))

    if request.method == "POST":
        try:
            d = datetime.date.fromisoformat(request.POST.get("date", ""))
        except ValueError:
            d = None
        try:
            students = int(request.POST.get("total_students", 0))
        except ValueError:
            students = 0
        slots = request.POST.getlist("slots")

        errors = lab_errors(d, slots, students, booking.id)
        if not errors:
            booking.name = request.POST.get("name")
            booking.email = request.POST.get("email")
            booking.role = request.POST.get("role")
            booking.purpose = request.POST.get("purpose")
            booking.department = request.POST.get("department")
            booking.total_students = students
            booking.date = d
            with transaction.atomic():
                booking.save()
                booking.set_slots(slots)                 # real links + text copy
            messages.success(request, "Booking updated.")
            return redirect("booking_list")

        for e in errors:
            messages.error(request, e)
        # show what the user typed, without saving it
        booking.name = request.POST.get("name")
        booking.email = request.POST.get("email")
        booking.role = request.POST.get("role")
        booking.purpose = request.POST.get("purpose")
        booking.department = request.POST.get("department")
        booking.total_students = students or booking.total_students
        if d:
            booking.date = d
        selected = slots

    return render(request, "djangoapp/update_booking.html", {
        "booking": booking,
        "days": DAYS,
        "timetable": build_timetable(),
        "slots": get_slots(),
        "selected": selected,
        "busy": busy_slots(booking.date),
    })


@role_required("lab_admin")          # students cannot delete; superusers always pass
def delete_booking(request, id):
    booking = get_object_or_404(visible_to(LabBooking.objects.all(), request.user), id=id)
    if request.method == "POST":
        archive_lab_booking(booking, BookingHistory.DELETED, by=request.user)   # kept in Previous bookings
        if is_ajax(request):
            return JsonResponse({"ok": True, "message": "Booking deleted.", "id": id})
        messages.success(request, "Booking deleted.")
    if is_ajax(request):
        return JsonResponse({"ok": False, "message": "POST required."}, status=405)
    return redirect("booking_list")

@login_required
def equipment_request_list(request):
    requests_ = visible_to(EquipmentRequest.objects.all(), request.user).order_by("-date")
    return render(request, "djangoapp/equipment_request_list.html", {"requests": requests_})


@manager_only("equipment_request_list")
def update_equipment_request(request, id):
    req = get_object_or_404(visible_to(EquipmentRequest.objects.all(), request.user), id=id)
    # {equipment id: quantity} read from the real link table
    current = {ri.equipment_id: ri.quantity for ri in req.request_items.all()}
    # units this request already holds out of the inventory (they can be kept when editing)
    held = {ri.equipment_id: ri.stock_taken for ri in req.request_items.all()}

    if request.method == "POST":
        ids = [i for i in request.POST.getlist("equipment") if i.isdigit()]
        chosen = Equipment.objects.filter(
            Q(available=True) | Q(id__in=current.keys()), id__in=ids
        )
        if not chosen:
            messages.error(request, "Please select at least one equipment item.")
        else:
            pairs = []
            for item in chosen:
                try:
                    qty = int(request.POST.get(f"qty_{item.id}", 1))
                except ValueError:
                    qty = 1
                cap = max(item.stock + held.get(item.id, 0), current.get(item.id, 0))
                qty = max(1, min(qty, max(cap, 1)))
                pairs.append((item, qty))

            req.name = request.POST.get("name")
            req.email = request.POST.get("email")
            req.role = request.POST.get("role")
            req.purpose = request.POST.get("purpose")
            req.department = request.POST.get("department")
            req.date = request.POST.get("date")
            with transaction.atomic():
                req.save()
                req.set_items(pairs)                     # real links + text copy
            messages.success(request, "Equipment request updated.")
            return redirect("equipment_request_list")

    inventory = Equipment.objects.filter(
        Q(available=True) | Q(id__in=current.keys())
    ).order_by("name")
    items = [{
        "id": e.id,
        "name": e.name,
        "checked": e.id in current,
        "qty": current.get(e.id, 1),
        "stock": max(e.stock + held.get(e.id, 0), current.get(e.id, 0), 1),
        "unavailable": not e.available,
    } for e in inventory]

    return render(request, "djangoapp/update_equipment_request.html", {
        "req": req,
        "days": DAYS,
        "timetable": build_timetable(),
        "items": items,
    })

@role_required("lab_admin")          # students cannot delete; superusers always pass
def delete_equipment_request(request, id):
    equip_request = get_object_or_404(visible_to(EquipmentRequest.objects.all(), request.user), id=id)
    if request.method == "POST":
        archive_equipment_request(equip_request, BookingHistory.DELETED, by=request.user)
        if is_ajax(request):
            return JsonResponse({"ok": True, "message": "Equipment request deleted.", "id": id})
        messages.success(request, "Equipment request deleted.")
    if is_ajax(request):
        return JsonResponse({"ok": False, "message": "POST required."}, status=405)
    return redirect("equipment_request_list")


# ---------------- Equipment returns (lab administrators) ----------------
@role_required("lab_admin")
def equipment_returns(request):
    """Every equipment request that is still out, with a tick box per item."""
    pending = (EquipmentRequest.objects.select_related("user")
               .prefetch_related("request_items__equipment").order_by("date", "id"))
    return render(request, "djangoapp/equipment_returns.html", {
        "requests": pending,
        "today": datetime.date.today(),
    })


@role_required("lab_admin")
def return_equipment(request, id):
    """Save the returned-ticks. When every item is back, the request is removed from the user's
    list and kept in Previous bookings as 'returned'."""
    equip_request = get_object_or_404(EquipmentRequest, id=id)
    if request.method != "POST":
        return redirect("equipment_returns")

    ticked = {int(i) for i in request.POST.getlist("returned") if i.isdigit()}
    now = timezone.now()
    with transaction.atomic():
        lines = list(equip_request.request_items.select_related("equipment"))
        for line in lines:
            back = line.id in ticked
            if back != line.returned:
                if back:
                    line.give_back_stock()          # returned: units go back into the inventory
                else:
                    line.take_stock()               # un-ticked by mistake: take them out again
                line.returned = back
                line.returned_at = now if back else None
                line.save(update_fields=["returned", "returned_at", "stock_taken"])

        if lines:
            all_back = all(line.returned for line in lines)
        else:                                  # old request with no item lines: one tick for everything
            all_back = bool(request.POST.get("returned_all"))

        if all_back:
            archive_equipment_request(equip_request, BookingHistory.RETURNED, by=request.user)
            messages.success(request, f"All equipment returned. {equip_request.name}'s request was "
                                      f"removed from their list and saved in Previous bookings.")
        else:
            left = sum(1 for line in lines if not line.returned)
            messages.info(request, f"Saved. {left} item(s) still to be returned by {equip_request.name}.")
    return redirect("equipment_returns")


# ---------------- Previous bookings ----------------
@login_required
def previous_bookings(request):
    """Old, deleted and returned records. Lab administrators see everyone's; other users see only their own."""
    archive_finished_bookings()
    records = visible_to(BookingHistory.objects.all(), request.user)

    kind = request.GET.get("kind", "")
    reason = request.GET.get("reason", "")
    q = request.GET.get("q", "").strip()
    if kind in dict(BookingHistory.KIND_CHOICES):
        records = records.filter(kind=kind)
    if reason in dict(BookingHistory.REASON_CHOICES):
        records = records.filter(reason=reason)
    if q:
        records = records.filter(
            Q(name__icontains=q) | Q(email__icontains=q)
            | Q(department__icontains=q) | Q(items__icontains=q)
        )

    return render(request, "djangoapp/previous_bookings.html", {
        "records": records.select_related("user", "archived_by"),
        "kinds": BookingHistory.KIND_CHOICES,
        "reasons": BookingHistory.REASON_CHOICES,
        "selected_kind": kind,
        "selected_reason": reason,
        "q": q,
        "is_admin": is_manager(request.user),
    })


# ---------------- Accounts ----------------
def signup(request):
    if request.user.is_authenticated:
        return redirect("lab_book")

    if request.method == "POST":
        form = SignupForm(request.POST, request.FILES)      # request.FILES carries the ID card photo
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Account created. You can now book labs and equipment.")
            return redirect("lab_prac")
    else:
        form = SignupForm()
    return render(request, "djangoapp/signup.html", {"form": form})


class LabLoginView(LoginView):
    """Normal Django login, plus a COOKIE that remembers the username (never the password)."""
    template_name = "djangoapp/login.html"
    redirect_authenticated_user = True

    def get_initial(self):
        initial = super().get_initial()
        saved = self.request.COOKIES.get(USERNAME_COOKIE)      # request.COOKIES.get(...)
        if saved:
            initial["username"] = saved
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.method == "POST":
            context["remember_checked"] = "remember_username" in self.request.POST
        else:
            context["remember_checked"] = bool(self.request.COOKIES.get(USERNAME_COOKIE))
        return context

    def form_valid(self, form):
        response = super().form_valid(form)                    # logs in; the SESSION now holds the user
        user = form.get_user()
        messages.success(self.request, f"Welcome back, {user.get_full_name() or user.get_username()}!")
        if self.request.POST.get("remember_username"):
            response.set_cookie(USERNAME_COOKIE, form.get_user().get_username(),
                                max_age=USERNAME_COOKIE_AGE, httponly=True, samesite="Lax")
        else:
            response.delete_cookie(USERNAME_COOKIE, samesite="Lax")   # response.delete_cookie(...)
        return response


@login_required
def user_logout(request):
    if request.method == "POST":
        logout(request)
        messages.info(request, "You have been logged out.")
        return redirect("login")
    return redirect("lab_prac")


# ---------------- User profile ----------------
@login_required
def profile_view(request):
    """Everyone sees their own profile. Students and faculty: read-only.
    Lab administrators / superusers also get an Edit button."""
    user = request.user
    return render(request, "djangoapp/profile.html", {
        "user_profile": get_profile(user),
        "admin_profile": AdminProfile.objects.filter(user=user).first() if is_manager(user) else None,
        "can_edit": is_manager(user),
    })


@role_required("lab_admin")          # superusers always pass this decorator
def profile_edit(request):
    """Only lab administrators and superusers can change their profile."""
    user = request.user
    profile = get_profile(user)
    admin_profile, _ = AdminProfile.objects.get_or_create(user=user)

    if request.method == "POST":
        form = ProfileEditForm(request.POST, instance=profile)
        admin_form = AdminProfileForm(request.POST, instance=admin_profile)
        if form.is_valid() and admin_form.is_valid():
            with transaction.atomic():
                form.save()
                admin_form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        form = ProfileEditForm(instance=profile)
        admin_form = AdminProfileForm(instance=admin_profile)

    return render(request, "djangoapp/profile_edit.html", {
        "form": form,
        "admin_form": admin_form,
        "user_profile": profile,
    })


# ---------------- ID cards ----------------
@login_required
def upload_id_card(request):
    """Every user must have an ID card on file. Also used to replace it later."""
    profile = get_profile(request.user)
    old_name = profile.id_card_photo.name          # remember it, the form replaces it in memory
    had_card = bool(old_name)

    if request.method == "POST":
        form = IDCardForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            card = form.save(commit=False)
            card.id_card_uploaded_at = timezone.now()
            card.save()

            # A replaced photo must not stay on disk
            if old_name and old_name != card.id_card_photo.name:
                card.id_card_photo.storage.delete(old_name)

            messages.success(request, "ID card photo saved.")
            return redirect(settings.LOGIN_REDIRECT_URL)
    else:
        form = IDCardForm(instance=profile)

    return render(request, "djangoapp/id_card_upload.html", {
        "form": form,
        "had_card": had_card,
        "card_profile": profile,
    })


@role_required("lab_admin")
def id_card_list(request):
    """Lab administrators: every submitted ID card, with View and Download."""
    submitted = Profile.objects.select_related("user").exclude(id_card_photo="")
    role = request.GET.get("role", "")
    q = request.GET.get("q", "").strip()

    if role in dict(Profile.ROLE_CHOICES):
        submitted = submitted.filter(role=role)
    if q:
        submitted = submitted.filter(
            Q(user__username__icontains=q) | Q(user__first_name__icontains=q)
            | Q(user__email__icontains=q) | Q(department__icontains=q)
        )

    pending = Profile.objects.select_related("user").filter(id_card_photo="")
    return render(request, "djangoapp/id_card_list.html", {
        "profiles": submitted.order_by("-id_card_uploaded_at"),
        "pending": pending,
        "roles": Profile.ROLE_CHOICES,
        "selected_role": role,
        "q": q,
    })


@login_required
def id_card_file(request, id):
    """Serves the private image. Lab administrators: any card. Everyone else: only their own.
    Add ?download=1 to force a download instead of showing it in the browser."""
    profile = get_object_or_404(Profile.objects.select_related("user"), id=id)
    if not (is_manager(request.user) or request.user.is_staff or profile.user_id == request.user.id):
        raise PermissionDenied
    if not profile.id_card_photo:
        raise Http404("No ID card uploaded.")

    try:
        handle = profile.id_card_photo.open("rb")
    except FileNotFoundError:
        raise Http404("ID card file is missing from storage.")

    ext = os.path.splitext(profile.id_card_photo.name)[1]
    response = FileResponse(
        handle,
        as_attachment=request.GET.get("download") == "1",
        filename=f"id_card_{profile.user.get_username()}{ext}",
    )
    response["Cache-Control"] = "private, no-store"
    return response
