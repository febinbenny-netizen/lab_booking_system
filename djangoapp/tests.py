import datetime
import io
import os

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import Equipment, EquipmentRequest, LabBooking, Profile
from .utils import (
    DEPARTMENT_COOKIE, EQUIP_DRAFT_KEY, HOME_VISITS_KEY, LAB_DRAFT_KEY, LAST_VISIT_COOKIE,
    PURPOSE_COOKIE, USERNAME_COOKIE,
)


def make_image(name="id.png", fmt="PNG", noise=False):
    buf = io.BytesIO()
    if noise:   # random pixels do not compress, so the PNG is bigger than 2 MB
        Image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3)).save(buf, fmt)
    else:
        Image.new("RGB", (40, 40), "white").save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue())


class IDCardTests(TestCase):
    PASSWORD = "Str0ng!Pass#2026"

    def make_user(self, username, role=Profile.STUDENT, with_card=True):
        user = User.objects.create_user(username, f"{username}@uni.edu", self.PASSWORD)
        profile = user.profile
        profile.role = role
        profile.save()
        if with_card:
            profile.id_card_photo.save("id.png", make_image(), save=True)
            self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        return user

    def signup_data(self, **extra):
        data = {"username": "newbie", "first_name": "New Bie", "email": "newbie@university.in",
                "role": "student", "password1": self.PASSWORD, "password2": self.PASSWORD}
        data.update(extra)
        return data

    # ---- signup ----
    def test_signup_without_photo_is_rejected(self):
        r = self.client.post(reverse("signup"), self.signup_data())
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_rejects_wrong_type_and_big_files(self):
        bad_gif = make_image("id.gif", "GIF")
        big_png = make_image("big.png", noise=True)
        fake = SimpleUploadedFile("id.jpg", b"not really an image")
        for upload in (bad_gif, big_png, fake):
            r = self.client.post(reverse("signup"), self.signup_data(id_card_photo=upload))
            self.assertEqual(r.status_code, 200)
            self.assertIn("id_card_photo", r.context["form"].errors)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_with_valid_photo(self):
        r = self.client.post(reverse("signup"), self.signup_data(id_card_photo=make_image()))
        self.assertEqual(r.status_code, 302)
        profile = User.objects.get(username="newbie").profile
        self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        self.assertTrue(profile.has_id_card)

    def test_signup_only_accepts_college_email(self):
        bad = ["newbie@gmail.com", "newbie@uni.edu", "newbie@mail.university.in",
               "newbie@university.in.evil.com", "newbie@notuniversity.in", "@university.in"]
        for email in bad:
            r = self.client.post(reverse("signup"),
                                 self.signup_data(email=email, id_card_photo=make_image()))
            self.assertEqual(r.status_code, 200, email)
            self.assertIn("email", r.context["form"].errors, email)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_signup_college_email_is_accepted_and_lowercased(self):
        r = self.client.post(reverse("signup"),
                             self.signup_data(email="New_Bie@University.IN", id_card_photo=make_image()))
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(username="newbie")
        self.addCleanup(lambda: user.profile.id_card_photo.delete(save=False))
        self.assertEqual(user.email, "new_bie@university.in")

    # ---- compulsory ----
    def test_user_without_card_is_redirected_everywhere(self):
        self.make_user("nocard", with_card=False)
        self.client.login(username="nocard", password=self.PASSWORD)
        for name in ("lab_book", "lab_equip", "booking_list", "lab_prac"):
            r = self.client.get(reverse(name))
            self.assertRedirects(r, reverse("upload_id_card"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("upload_id_card")).status_code, 200)

    def test_user_with_card_can_use_site(self):
        self.make_user("hascard")
        self.client.login(username="hascard", password=self.PASSWORD)
        self.assertEqual(self.client.get(reverse("lab_book")).status_code, 200)

    def test_upload_page_saves_card_and_unlocks_site(self):
        user = self.make_user("late", with_card=False)
        self.client.login(username="late", password=self.PASSWORD)
        r = self.client.post(reverse("upload_id_card"), {"id_card_photo": make_image()})
        self.assertEqual(r.status_code, 302)
        user.profile.refresh_from_db()
        self.addCleanup(lambda: user.profile.id_card_photo.delete(save=False))
        self.assertTrue(user.profile.has_id_card)
        self.assertEqual(self.client.get(reverse("lab_book")).status_code, 200)

    # ---- who can see / download ----
    def test_only_lab_admin_sees_the_list(self):
        self.make_user("stud")
        self.make_user("boss", role=Profile.LAB_ADMIN)
        self.client.login(username="stud", password=self.PASSWORD)
        self.assertEqual(self.client.get(reverse("id_card_list")).status_code, 403)
        self.client.login(username="boss", password=self.PASSWORD)
        self.assertEqual(self.client.get(reverse("id_card_list")).status_code, 200)

    def test_download_permissions(self):
        a = self.make_user("alice")
        b = self.make_user("bob")
        boss = self.make_user("boss", role=Profile.LAB_ADMIN)

        self.client.login(username="bob", password=self.PASSWORD)
        url = reverse("id_card_file", args=[a.profile.id])
        self.assertEqual(self.client.get(url).status_code, 403)                       # not his card
        self.assertEqual(self.client.get(reverse("id_card_file", args=[b.profile.id])).status_code, 200)

        self.client.login(username="boss", password=self.PASSWORD)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("attachment", r.get("Content-Disposition", ""))              # View
        r = self.client.get(url + "?download=1")
        self.assertIn("attachment", r["Content-Disposition"])                         # Download
        self.assertIn("id_card_alice", r["Content-Disposition"])

    def test_anonymous_cannot_download(self):
        a = self.make_user("alice")
        r = self.client.get(reverse("id_card_file", args=[a.profile.id]))
        self.assertEqual(r.status_code, 302)


def next_open_day():
    """Tomorrow, or the next day after it that is not a Sunday (the lab timetable is Mon-Sat)."""
    d = datetime.date.today() + datetime.timedelta(days=1)
    while d.weekday() == 6:
        d += datetime.timedelta(days=1)
    return d


class SessionAndCookieTests(TestCase):
    """Sessions = data kept on the server. Cookies = small preferences kept in the browser."""
    PASSWORD = "Str0ng!Pass#2026"

    def setUp(self):
        self.user = User.objects.create_user("stud", "stud@uni.edu", self.PASSWORD)
        profile = self.user.profile
        profile.id_card_photo.save("id.png", make_image(), save=True)
        self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        self.client.login(username="stud", password=self.PASSWORD)

    def lab_data(self, **extra):
        data = {"name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "exam",
                "total_students": "30", "department": "Stat", "date": next_open_day().isoformat(),
                "slots": ["09:00", "10:00"], "agree": "on"}
        data.update(extra)
        return data

    # ---- sessions: lab booking draft ----
    def test_valid_lab_booking_is_saved_and_sets_preference_cookies(self):
        r = self.client.post(reverse("lab_book"), self.lab_data())
        self.assertRedirects(r, reverse("booking_list"), fetch_redirect_response=False)
        booking = LabBooking.objects.get()
        self.assertEqual(booking.slots, "09:00,10:00")
        self.assertEqual(booking.user, self.user)
        self.assertEqual(r.cookies[PURPOSE_COOKIE].value, "exam")
        self.assertEqual(r.cookies[DEPARTMENT_COOKIE].value, "Stat")
        self.assertNotIn(LAB_DRAFT_KEY, self.client.session)

    def test_invalid_lab_booking_is_kept_as_a_session_draft(self):
        past = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        r = self.client.post(reverse("lab_book"), self.lab_data(date=past), follow=True)

        self.assertEqual(LabBooking.objects.count(), 0)
        self.assertContains(r, "The date is in the past.")
        # the draft was restored into the form on the redirected page ...
        self.assertEqual(r.context["values"]["total_students"], "30")
        self.assertEqual(r.context["values"]["slots"], ["09:00", "10:00"])
        self.assertContains(r, 'value="30"')
        # ... and is used only once
        self.assertNotIn(LAB_DRAFT_KEY, self.client.session)
        again = self.client.get(reverse("lab_book"))
        self.assertEqual(again.context["values"]["total_students"], "")

    def test_double_booking_is_rejected_and_draft_kept(self):
        LabBooking.objects.create(
            name="Other", email="o@uni.edu", role="Faculty", purpose="class", total_students=10,
            department="DS", date=next_open_day(), slots="09:00",
        )
        self.client.post(reverse("lab_book"), self.lab_data())
        self.assertEqual(LabBooking.objects.count(), 1)             # only the other person's booking
        self.assertIn(LAB_DRAFT_KEY, self.client.session)

    # ---- sessions: equipment draft ----
    def test_equipment_draft_restores_checked_item_and_quantity(self):
        item = Equipment.objects.create(name="Laptop", stock=5)
        self.client.post(reverse("lab_equip"), {
            "name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "project",
            "department": "DS", "date": "",                            # invalid date -> rejected
            "equipment": [str(item.id)], f"qty_{item.id}": "3",
        })
        self.assertEqual(EquipmentRequest.objects.count(), 0)
        self.assertIn(EQUIP_DRAFT_KEY, self.client.session)

        r = self.client.get(reverse("lab_equip"))
        self.assertEqual(r.context["values"]["purpose"], "project")
        row = r.context["equipment_list"][0]
        self.assertTrue(row.checked)
        self.assertEqual(row.qty, 3)
        self.assertNotIn(EQUIP_DRAFT_KEY, self.client.session)

    def test_valid_equipment_request_sets_cookies(self):
        item = Equipment.objects.create(name="Laptop", stock=5)
        r = self.client.post(reverse("lab_equip"), {
            "name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "exam",
            "department": "Stat", "date": next_open_day().isoformat(),
            "equipment": [str(item.id)], f"qty_{item.id}": "2",
        })
        self.assertRedirects(r, reverse("equipment_request_list"), fetch_redirect_response=False)
        self.assertEqual(EquipmentRequest.objects.get().items, "Laptop x2")
        self.assertEqual(r.cookies[PURPOSE_COOKIE].value, "exam")

    # ---- cookies: last used purpose / department ----
    def test_preference_cookies_prefill_the_forms(self):
        self.client.cookies[PURPOSE_COOKIE] = "project"
        self.client.cookies[DEPARTMENT_COOKIE] = "DS"
        for name in ("lab_book", "lab_equip"):
            values = self.client.get(reverse(name)).context["values"]
            self.assertEqual(values["purpose"], "project")
            self.assertEqual(values["department"], "DS")

    def test_tampered_preference_cookie_is_ignored(self):
        self.client.cookies[PURPOSE_COOKIE] = "hacked"                  # users can edit cookies by hand
        r = self.client.get(reverse("lab_book"))
        self.assertEqual(r.context["values"]["purpose"], "class")       # falls back to the default

    # ---- cookies: remember username on the login page ----
    def test_login_remember_username_sets_and_clears_cookie(self):
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "stud", "password": self.PASSWORD,
                                                "remember_username": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.cookies[USERNAME_COOKIE].value, "stud")
        self.assertTrue(r.cookies[USERNAME_COOKIE]["httponly"])

        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "stud", "password": self.PASSWORD})
        self.assertEqual(r.cookies[USERNAME_COOKIE].value, "")           # delete_cookie
        self.assertEqual(r.cookies[USERNAME_COOKIE]["max-age"], 0)

    def test_login_page_prefills_username_from_cookie(self):
        self.client.logout()
        self.client.cookies[USERNAME_COOKIE] = "stud"
        r = self.client.get(reverse("login"))
        self.assertEqual(r.context["form"].initial["username"], "stud")
        self.assertTrue(r.context["remember_checked"])
        self.assertContains(r, 'value="stud"')

    def test_password_is_never_stored_in_a_cookie(self):
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "stud", "password": self.PASSWORD,
                                                "remember_username": "on"})
        for morsel in r.cookies.values():
            self.assertNotIn(self.PASSWORD, morsel.value)

    # ---- session ends on logout ----
    def test_logout_ends_the_session(self):
        self.assertEqual(self.client.get(reverse("booking_list")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("booking_list")).status_code, 302)   # sent to login

    # ---- welcome line ----
    def test_login_shows_welcome_message(self):
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "stud", "password": self.PASSWORD}, follow=True)
        self.assertContains(r, "Welcome back, stud!")

    def test_home_page_counts_visits_in_session_and_sets_last_visit_cookie(self):
        r = self.client.get(reverse("lab_prac"))
        self.assertEqual(r.context["home_visits"], 1)
        self.assertIsNone(r.context["last_visit"])                     # first visit: no cookie yet
        self.assertIn(LAST_VISIT_COOKIE, r.cookies)
        r = self.client.get(reverse("lab_prac"))
        self.assertEqual(r.context["home_visits"], 2)
        self.assertIsNotNone(r.context["last_visit"])                  # cookie came back from the browser
        self.assertContains(r, "Welcome, <b>stud</b>")
        self.assertEqual(self.client.session[HOME_VISITS_KEY], 2)

    def test_garbage_last_visit_cookie_is_ignored(self):
        self.client.cookies[LAST_VISIT_COOKIE] = "garbage"
        self.assertIsNone(self.client.get(reverse("lab_prac")).context["last_visit"])

    def test_home_page_for_anonymous_has_no_welcome(self):
        self.client.logout()
        r = self.client.get(reverse("lab_prac"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Welcome,")

    # ---- admin: Sessions page ----
    def test_sessions_admin_is_superuser_only(self):
        self.client.get(reverse("lab_prac"))                           # puts home_visits in the session
        url = reverse("admin:sessions_session_changelist")

        self.user.is_staff = True                                      # staff but not superuser
        self.user.save()
        self.assertEqual(self.client.get(url).status_code, 403)

        boss = User.objects.create_superuser("root", "root@uni.edu", self.PASSWORD)
        boss.profile.id_card_photo.save("id.png", make_image(), save=True)
        self.addCleanup(lambda: boss.profile.id_card_photo.delete(save=False))
        self.client.login(username="root", password=self.PASSWORD)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "stud")                                 # the student's session, by username

    # ---- confirmation messages ----
    def test_lab_booking_shows_confirmation_once(self):
        day = next_open_day()
        r = self.client.post(reverse("lab_book"), self.lab_data(), follow=True)
        self.assertContains(r, "Booking confirmed!")
        self.assertContains(r, f"{day:%d %b %Y}")
        self.assertContains(r, "09:00, 10:00")
        again = self.client.get(reverse("booking_list"))               # message is shown only once
        self.assertNotContains(again, "Booking confirmed!")

    def test_equipment_request_shows_confirmation(self):
        item = Equipment.objects.create(name="Laptop", stock=5)
        r = self.client.post(reverse("lab_equip"), {
            "name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "exam",
            "department": "Stat", "date": next_open_day().isoformat(),
            "equipment": [str(item.id)], f"qty_{item.id}": "2",
        }, follow=True)
        self.assertContains(r, "Request confirmed!")
        self.assertContains(r, "Laptop x2")


class AjaxTests(TestCase):
    """AJAX (fetch) endpoints. The normal form posts must keep working, and sessions/cookies must behave the same."""
    PASSWORD = "Str0ng!Pass#2026"
    AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

    def setUp(self):
        self.user = User.objects.create_user("stud", "stud@uni.edu", self.PASSWORD)
        profile = self.user.profile
        profile.id_card_photo.save("id.png", make_image(), save=True)
        self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        self.client.login(username="stud", password=self.PASSWORD)

    def lab_data(self, **extra):
        data = {"name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "exam",
                "total_students": "30", "department": "Stat", "date": next_open_day().isoformat(),
                "slots": ["09:00", "10:00"], "agree": "on"}
        data.update(extra)
        return data

    def make_booking(self, user=None, slots="09:00"):
        return LabBooking.objects.create(
            user=user, name="Other", email="o@uni.edu", role="Faculty", purpose="class",
            total_students=10, department="DS", date=next_open_day(), slots=slots)

    # ---- GET: slot availability ----
    def test_slot_api_reports_booked_and_free_slots(self):
        self.make_booking(slots="09:00")
        r = self.client.get(reverse("slot_availability"), {"date": next_open_day().isoformat()})
        self.assertEqual(r.status_code, 200)
        status = {s["slot"]: s["status"] for s in r.json()["slots"]}
        self.assertEqual(status["09:00"], "booked")

    def test_slot_api_rejects_bad_date_and_anonymous(self):
        r = self.client.get(reverse("slot_availability"), {"date": "nonsense"})
        self.assertEqual(r.status_code, 400)
        self.client.logout()
        r = self.client.get(reverse("slot_availability"), {"date": next_open_day().isoformat()})
        self.assertEqual(r.status_code, 302)                     # sent to the login page, as for every other page

    # ---- POST: lab booking ----
    def test_ajax_lab_booking_returns_json_and_keeps_cookies_and_session(self):
        r = self.client.post(reverse("lab_book"), self.lab_data(), **self.AJAX)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(LabBooking.objects.get().user, self.user)
        self.assertEqual(r.cookies[PURPOSE_COOKIE].value, "exam")             # preference cookies still set
        self.assertEqual(r.cookies[DEPARTMENT_COOKIE].value, "Stat")
        self.assertNotIn(LAB_DRAFT_KEY, self.client.session)
        # no flash message is left behind to appear on some later page
        self.assertNotContains(self.client.get(reverse("booking_list")), "Booking confirmed!")

    def test_ajax_lab_booking_errors_are_json_and_draft_is_still_kept(self):
        past = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        r = self.client.post(reverse("lab_book"), self.lab_data(date=past), **self.AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertIn("The date is in the past.", r.json()["errors"])
        self.assertEqual(LabBooking.objects.count(), 0)
        self.assertIn(LAB_DRAFT_KEY, self.client.session)                     # session draft behaves as before

    def test_ajax_double_booking_is_rejected(self):
        self.make_booking(slots="09:00")
        r = self.client.post(reverse("lab_book"), self.lab_data(), **self.AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(LabBooking.objects.count(), 1)

    def test_normal_form_post_still_redirects(self):
        r = self.client.post(reverse("lab_book"), self.lab_data())
        self.assertRedirects(r, reverse("booking_list"), fetch_redirect_response=False)

    # ---- POST: equipment ----
    def test_ajax_equipment_request(self):
        item = Equipment.objects.create(name="Laptop", stock=5)
        data = {"name": "Stud", "email": "stud@uni.edu", "role": "Student", "purpose": "exam",
                "department": "Stat", "date": next_open_day().isoformat(),
                "equipment": [str(item.id)], f"qty_{item.id}": "2"}
        r = self.client.post(reverse("lab_equip"), data, **self.AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(EquipmentRequest.objects.get().items, "Laptop x2")
        self.assertEqual(r.cookies[PURPOSE_COOKIE].value, "exam")

        bad = self.client.post(reverse("lab_equip"), {**data, "equipment": []}, **self.AJAX)
        self.assertEqual(bad.status_code, 400)
        self.assertIn(EQUIP_DRAFT_KEY, self.client.session)

    # ---- POST: delete ----
    def make_admin_client(self):
        from django.test import Client
        boss = User.objects.create_user("boss", "boss@uni.edu", self.PASSWORD)
        profile = boss.profile
        profile.role = Profile.LAB_ADMIN
        profile.save()
        profile.id_card_photo.save("id.png", make_image(), save=True)
        self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        client = Client()
        client.login(username="boss", password=self.PASSWORD)
        return client

    def test_student_cannot_delete_booking(self):
        mine = self.make_booking(user=self.user)
        r = self.client.post(reverse("delete_booking", args=[mine.id]), **self.AJAX)
        self.assertEqual(r.status_code, 403)
        self.assertTrue(LabBooking.objects.filter(id=mine.id).exists())

    def test_admin_can_delete_any_booking(self):
        theirs = self.make_booking(user=self.user)
        r = self.make_admin_client().post(reverse("delete_booking", args=[theirs.id]), **self.AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertFalse(LabBooking.objects.filter(id=theirs.id).exists())

    def test_student_does_not_see_delete_button(self):
        self.make_booking(user=self.user)
        r = self.client.get(reverse("booking_list"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Delete")

    def test_ajax_delete_requires_post(self):
        mine = self.make_booking(user=self.user)
        r = self.make_admin_client().get(reverse("delete_booking", args=[mine.id]), **self.AJAX)
        self.assertEqual(r.status_code, 405)
        self.assertTrue(LabBooking.objects.filter(id=mine.id).exists())

    def test_csrf_is_still_enforced_for_ajax_posts(self):
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        strict.login(username="stud", password=self.PASSWORD)
        r = strict.post(reverse("lab_book"), self.lab_data(), **self.AJAX)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(LabBooking.objects.count(), 0)

    def test_equipment_request_delete_ajax(self):
        req = EquipmentRequest.objects.create(
            user=self.user, name="S", email="s@uni.edu", role="Student", purpose="exam",
            department="DS", date=next_open_day(), items="Laptop x1")
        r = self.client.post(reverse("delete_equipment_request", args=[req.id]), **self.AJAX)
        self.assertEqual(r.status_code, 403)                                   # students cannot delete
        self.assertEqual(EquipmentRequest.objects.count(), 1)
        r = self.make_admin_client().post(reverse("delete_equipment_request", args=[req.id]), **self.AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(EquipmentRequest.objects.count(), 0)



class ProfilePageTests(TestCase):
    PASSWORD = "Str0ng!Pass#2026"

    def make_user(self, username, role=Profile.STUDENT, with_card=True, superuser=False):
        if superuser:
            user = User.objects.create_superuser(username, f"{username}@uni.edu", self.PASSWORD)
        else:
            user = User.objects.create_user(username, f"{username}@uni.edu", self.PASSWORD)
        profile = user.profile
        if not superuser:
            profile.role = role
            profile.save()
        if with_card:
            profile.id_card_photo.save("id.png", make_image(), save=True)
            self.addCleanup(lambda: profile.id_card_photo.delete(save=False))
        return user

    def edit_data(self, **extra):
        data = {"first_name": "Grace", "last_name": "Hopper", "email": "grace@uni.edu",
                "department": "Computer Science", "phone": "9876543210",
                "staff_id": "LA-101", "designation": "Lab Manager", "lab_in_charge": "Lab 2",
                "office_phone": "0801234567", "joined_on": "2024-06-01"}
        data.update(extra)
        return data

    def test_anonymous_is_sent_to_login(self):
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 302)

    def test_student_sees_read_only_profile(self):
        stud = self.make_user("stud")
        stud.first_name = "Sam"
        stud.save()
        self.client.login(username="stud", password=self.PASSWORD)
        r = self.client.get(reverse("profile"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Sam")
        self.assertContains(r, "stud@uni.edu")
        self.assertFalse(r.context["can_edit"])
        self.assertNotContains(r, reverse("profile_edit"))

    def test_student_cannot_edit(self):
        self.make_user("stud")
        self.client.login(username="stud", password=self.PASSWORD)
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 403)
        r = self.client.post(reverse("profile_edit"), self.edit_data())
        self.assertEqual(r.status_code, 403)
        self.assertEqual(User.objects.get(username="stud").first_name, "")

    def test_user_without_id_card_can_still_open_profile(self):
        self.make_user("nocard", with_card=False)
        self.client.login(username="nocard", password=self.PASSWORD)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)

    def test_lab_admin_can_update_profile(self):
        self.make_user("boss", role=Profile.LAB_ADMIN)
        self.client.login(username="boss", password=self.PASSWORD)
        self.assertTrue(self.client.get(reverse("profile")).context["can_edit"])
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 200)

        r = self.client.post(reverse("profile_edit"), self.edit_data())
        self.assertRedirects(r, reverse("profile"))

        boss = User.objects.get(username="boss")
        self.assertEqual((boss.first_name, boss.last_name, boss.email), ("Grace", "Hopper", "grace@uni.edu"))
        self.assertEqual(boss.profile.phone, "9876543210")
        self.assertEqual(boss.admin_profile.staff_id, "LA-101")
        self.assertEqual(boss.admin_profile.joined_on, datetime.date(2024, 6, 1))
        self.assertEqual(boss.profile.role, Profile.LAB_ADMIN)          # role is not editable here

    def test_superuser_can_update_profile(self):
        self.make_user("root", superuser=True)
        self.client.login(username="root", password=self.PASSWORD)
        r = self.client.post(reverse("profile_edit"), self.edit_data(email="root2@uni.edu"))
        self.assertRedirects(r, reverse("profile"))
        self.assertEqual(User.objects.get(username="root").email, "root2@uni.edu")

    def test_email_used_by_another_account_is_rejected(self):
        self.make_user("other")
        self.make_user("boss", role=Profile.LAB_ADMIN)
        self.client.login(username="boss", password=self.PASSWORD)
        r = self.client.post(reverse("profile_edit"), self.edit_data(email="other@uni.edu"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("email", r.context["form"].errors)
        self.assertEqual(User.objects.get(username="boss").email, "boss@uni.edu")

    def test_admin_can_keep_their_own_email(self):
        self.make_user("boss", role=Profile.LAB_ADMIN)
        self.client.login(username="boss", password=self.PASSWORD)
        r = self.client.post(reverse("profile_edit"), self.edit_data(email="boss@uni.edu"))
        self.assertRedirects(r, reverse("profile"))
