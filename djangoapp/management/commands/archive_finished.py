from django.core.management.base import BaseCommand

from djangoapp.archive import archive_finished_bookings


class Command(BaseCommand):
    help = "Moves lab bookings whose date and time are over into Previous bookings (BookingHistory)."

    def handle(self, *args, **options):
        moved = archive_finished_bookings()
        self.stdout.write(self.style.SUCCESS(f"{moved} finished booking(s) moved to Previous bookings."))
