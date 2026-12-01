"""Moves finished / deleted / returned records into BookingHistory. Used by the views
and by the `archive_finished` management command."""
import datetime

from django.db import transaction
from django.utils import timezone

from .models import BookingHistory, LabBooking


def lab_booking_end(booking):
    """The moment a lab booking is over: its date + the end time of its LAST booked slot."""
    ends = [t.end_time for t in booking.time_slots.all()]
    end_time = max(ends) if ends else datetime.time(23, 59)      # no slot found: end of that day
    return timezone.make_aware(datetime.datetime.combine(booking.date, end_time))


def archive_lab_booking(booking, reason, by=None):
    """Copy a LabBooking into BookingHistory, then remove it from the live table."""
    with transaction.atomic():
        BookingHistory.objects.create(
            kind=BookingHistory.LAB, reason=reason, archived_by=by,
            user=booking.user, original_id=booking.id, booked_on=booking.created,
            name=booking.name, email=booking.email, role=booking.role,
            purpose=booking.purpose, department=booking.department,
            total_students=booking.total_students, date=booking.date, slots=booking.slots,
        )
        booking.delete()


def archive_equipment_request(equip_request, reason, by=None):
    """Copy an EquipmentRequest into BookingHistory, then remove it from the live table."""
    with transaction.atomic():
        for line in equip_request.request_items.all():      # anything still out goes back to the inventory
            line.give_back_stock()
        BookingHistory.objects.create(
            kind=BookingHistory.EQUIPMENT, reason=reason, archived_by=by,
            user=equip_request.user, original_id=equip_request.id, booked_on=equip_request.created,
            name=equip_request.name, email=equip_request.email, role=equip_request.role,
            purpose=equip_request.purpose, department=equip_request.department,
            date=equip_request.date, items=equip_request.items,
        )
        equip_request.delete()


def archive_finished_bookings():
    """Archive every lab booking whose date AND last slot are over. Returns how many were moved."""
    now = timezone.localtime()
    moved = 0
    candidates = LabBooking.objects.filter(date__lte=now.date()).prefetch_related("time_slots")
    for booking in candidates:
        if lab_booking_end(booking) <= now:
            archive_lab_booking(booking, BookingHistory.COMPLETED)
            moved += 1
    return moved
