import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models, transaction

DAYS = [("MON", "MON"), ("TUE", "TUE"), ("WED", "WED"), ("THU", "THU"), ("FRI", "FRI"), ("SAT", "SAT")]


def private_storage():
    """ID cards live outside MEDIA_ROOT, so they are never reachable by a public URL."""
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


def id_card_path(instance, filename):
    """Random file name: no clashes, and the original file name is not exposed."""
    ext = os.path.splitext(filename)[1].lower()
    return f"id_cards/{instance.user_id}_{uuid.uuid4().hex}{ext}"


class Profile(models.Model):
    """Extra details for every login account, including the role."""

    STUDENT = "student"
    FACULTY = "faculty"
    LAB_ADMIN = "lab_admin"
    ROLE_CHOICES = [
        (STUDENT, "Student"),
        (FACULTY, "Faculty"),
        (LAB_ADMIN, "Lab Administrator"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=STUDENT)
    department = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=15, blank=True)

    # Compulsory ID card photo (enforced at signup and by IDCardRequiredMiddleware).
    # blank=True only so accounts created before this feature can exist until they upload.
    id_card_photo = models.ImageField(upload_to=id_card_path, storage=private_storage, blank=True)
    id_card_uploaded_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def has_id_card(self):
        return bool(self.id_card_photo)

    @property
    def is_manager(self):
        """Lab administrators (and superusers) can see and manage everyone's bookings."""
        return self.role == self.LAB_ADMIN or self.user.is_superuser


class AdminProfile(models.Model):
    """Extra details for lab administrators only (Profile.role == lab_admin, or superusers).

    Login, password and the Django admin site still use the normal auth_user table;
    this table only stores additional information linked to that account.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_profile"
    )
    staff_id = models.CharField(max_length=30, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    lab_in_charge = models.CharField(max_length=100, blank=True)
    office_phone = models.CharField(max_length=15, blank=True)
    joined_on = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Admin: {self.user.username}"


class TimeSlot(models.Model):
    """The bookable slots. `label` uses the same text as TimetableEntry.slot and
    LabBooking.slots (e.g. "09:00"), so they line up with the existing data."""

    label = models.CharField(max_length=5, unique=True)    # "09:00"
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return f"{self.label} ({self.start_time:%H:%M}-{self.end_time:%H:%M})"


class TimetableEntry(models.Model):
    day = models.CharField(max_length=3, choices=DAYS)
    slot = models.CharField(max_length=5)          # e.g. "09:00"
    course = models.CharField(max_length=20)       # e.g. "CS101"


class Equipment(models.Model):
    name = models.CharField(max_length=50)
    available = models.BooleanField(default=True)
    stock = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.name} ({self.stock})"


class LabBooking(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="lab_bookings",
    )
    name = models.CharField(max_length=100)
    email = models.EmailField()
    role = models.CharField(max_length=50)
    purpose = models.CharField(max_length=20)
    total_students = models.PositiveIntegerField()
    department = models.CharField(max_length=50)
    date = models.DateField()
    slots = models.CharField(max_length=100)       # "09:00,10:00"  (text copy, kept for the templates)
    # The real link: one row per booked slot in the join table djangoapp_labbooking_time_slots
    time_slots = models.ManyToManyField(TimeSlot, blank=True, related_name="lab_bookings")
    created = models.DateTimeField(auto_now_add=True)

    def set_slots(self, labels):
        """Save the chosen slots as real links AND refresh the text copy, together."""
        labels = sorted(set(labels))
        with transaction.atomic():
            self.time_slots.set(TimeSlot.objects.filter(label__in=labels))
            self.slots = ",".join(labels)
            self.save(update_fields=["slots"])


class EquipmentRequest(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="equipment_requests",
    )
    name = models.CharField(max_length=100)
    email = models.EmailField()
    role = models.CharField(max_length=50)
    purpose = models.CharField(max_length=20)
    department = models.CharField(max_length=50)
    date = models.DateField()
    items = models.CharField(max_length=300)       # "Laptop x2, Mouse x1"  (text copy, kept for the templates)
    # The real link, with a quantity per item (table djangoapp_equipmentrequestitem)
    equipment_items = models.ManyToManyField(
        Equipment, through="EquipmentRequestItem", related_name="requests"
    )
    created = models.DateTimeField(auto_now_add=True)

    def set_items(self, pairs):
        """pairs = [(Equipment, quantity), ...]. Saves the real links, refreshes the text copy and
        keeps the inventory (Equipment.stock) in step: new/larger quantities are taken out of
        stock, removed/smaller quantities are put back. Items already marked returned are untouched."""
        with transaction.atomic():
            old = {line.equipment_id: line for line in self.request_items.select_related("equipment")}
            keep_ids = {e.id for e, _ in pairs}

            for equipment_id, line in old.items():          # items taken off the request
                if equipment_id not in keep_ids:
                    line.give_back_stock()
                    line.delete()

            for e, q in pairs:
                line = old.get(e.id)
                if line is None:                            # new item on the request
                    line = EquipmentRequestItem(request=self, equipment=e, quantity=q)
                    line.take_stock()
                    line.save()
                else:                                       # existing item, maybe a new quantity
                    if not line.returned:
                        line.give_back_stock()
                        line.quantity = q
                        line.take_stock()
                    else:
                        line.quantity = q
                    line.save()

            self.items = ", ".join(f"{e.name} x{q}" for e, q in pairs)
            self.save(update_fields=["items"])


class EquipmentRequestItem(models.Model):
    """One line of an equipment request: which equipment, and how many."""

    request = models.ForeignKey(EquipmentRequest, on_delete=models.CASCADE, related_name="request_items")
    # PROTECT: equipment that has been requested cannot be deleted by accident.
    # Untick "available" in the admin to retire an item instead.
    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="request_items")
    quantity = models.PositiveIntegerField(default=1)
    returned = models.BooleanField(default=False)          # ticked by the admin on the returns page
    returned_at = models.DateTimeField(null=True, blank=True)
    # How many units this line has taken OUT of Equipment.stock and not yet put back.
    # Returning the item adds exactly this number back (0 for requests made before stock tracking).
    stock_taken = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "equipment"], name="one_line_per_equipment"),
        ]

    def take_stock(self):
        """Take this line's quantity out of the inventory (never below 0) and remember how many."""
        with transaction.atomic():
            equipment = Equipment.objects.select_for_update().get(pk=self.equipment_id)
            taken = min(self.quantity, equipment.stock)
            equipment.stock -= taken
            equipment.save(update_fields=["stock"])
        self.stock_taken = taken

    def give_back_stock(self):
        """Put whatever this line took back into the inventory."""
        if self.stock_taken:
            Equipment.objects.filter(pk=self.equipment_id).update(
                stock=models.F("stock") + self.stock_taken
            )
        self.stock_taken = 0

    def __str__(self):
        return f"{self.equipment.name} x{self.quantity}"


class BookingHistory(models.Model):
    """Previous bookings. Finished, deleted or returned records are copied here before they
    leave the live tables, so nothing is ever lost. One row = one old lab booking or equipment request."""

    LAB = "lab"
    EQUIPMENT = "equipment"
    KIND_CHOICES = [(LAB, "Lab booking"), (EQUIPMENT, "Equipment request")]

    COMPLETED = "completed"
    DELETED = "deleted"
    RETURNED = "returned"
    REASON_CHOICES = [
        (COMPLETED, "Completed (time over)"),
        (DELETED, "Deleted"),
        (RETURNED, "Equipment returned"),
    ]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    reason = models.CharField(max_length=10, choices=REASON_CHOICES)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="booking_history",
    )
    name = models.CharField(max_length=100)
    email = models.EmailField()
    role = models.CharField(max_length=50, blank=True)
    purpose = models.CharField(max_length=20, blank=True)
    department = models.CharField(max_length=50, blank=True)
    total_students = models.PositiveIntegerField(null=True, blank=True)   # lab bookings only
    date = models.DateField()
    slots = models.CharField(max_length=100, blank=True)                  # lab bookings: "09:00,10:00"
    items = models.CharField(max_length=300, blank=True)                  # equipment: "Laptop x2"

    original_id = models.PositiveIntegerField(null=True, blank=True)      # id the record had before archiving
    booked_on = models.DateTimeField(null=True, blank=True)               # when the user originally booked
    archived_at = models.DateTimeField(auto_now_add=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )                                                                     # empty = archived automatically

    class Meta:
        ordering = ["-archived_at"]
        verbose_name_plural = "booking history"

    def __str__(self):
        return f"{self.get_kind_display()} on {self.date} - {self.name} ({self.get_reason_display()})"
