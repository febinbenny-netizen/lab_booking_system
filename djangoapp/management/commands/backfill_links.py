from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction

from djangoapp.models import Equipment, EquipmentRequest, EquipmentRequestItem, LabBooking, TimeSlot

# The slots the site has always used: 09:00-09:50 ... 15:00-15:50
SLOT_HOURS = range(9, 16)


def parse_items(text):
    """'Laptop x2, Mouse x1' -> {'Laptop': 2, 'Mouse': 1}"""
    result = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, qty = part.rpartition(" x")
        if sep and qty.isdigit():
            result[name.strip()] = int(qty)
        else:
            result[part] = 1
    return result


class Command(BaseCommand):
    help = ("One-time conversion: fills the TimeSlot table and turns the old text in "
            "LabBooking.slots / EquipmentRequest.items into real links. Safe to run again.")

    @transaction.atomic
    def handle(self, *args, **options):
        # 1. Time slots
        for h in SLOT_HOURS:
            TimeSlot.objects.update_or_create(
                label=f"{h:02d}:00",
                defaults={"start_time": time(h, 0), "end_time": time(h, 50), "is_active": True},
            )
        # A 16:00 slot was never part of the site; remove it if it came from the earlier shell snippet.
        TimeSlot.objects.filter(label="16:00", lab_bookings__isnull=True).delete()
        self.stdout.write(f"Time slots in table: {TimeSlot.objects.count()}")

        # 2. Lab bookings: "09:00,10:00" -> links
        known = {t.label for t in TimeSlot.objects.all()}
        linked = skipped = 0
        for b in LabBooking.objects.all():
            if b.time_slots.exists():
                skipped += 1
                continue
            labels = [x.strip() for x in b.slots.split(",") if x.strip()]
            for missing in sorted(set(labels) - known):
                self.stdout.write(self.style.WARNING(
                    f"  Booking {b.id}: slot '{missing}' is not in the TimeSlot table (kept only as text)"))
            b.time_slots.set(TimeSlot.objects.filter(label__in=labels))
            linked += 1
        self.stdout.write(f"Lab bookings converted: {linked} (already done: {skipped})")

        # 3. Equipment requests: "Laptop x2, Mouse x1" -> link rows with quantity
        converted = skipped = 0
        for r in EquipmentRequest.objects.all():
            if r.request_items.exists():
                skipped += 1
                continue
            for name, qty in parse_items(r.items).items():
                equipment = Equipment.objects.filter(name=name).first()
                if equipment is None:
                    self.stdout.write(self.style.WARNING(
                        f"  Request {r.id}: no equipment named '{name}' (kept only as text)"))
                    continue
                EquipmentRequestItem.objects.update_or_create(
                    request=r, equipment=equipment, defaults={"quantity": qty})
            converted += 1
        self.stdout.write(f"Equipment requests converted: {converted} (already done: {skipped})")
        self.stdout.write(self.style.SUCCESS("Done."))
