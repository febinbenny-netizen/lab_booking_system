# Lab & Equipment Booking (booking system + login, one project)

Everything lives in the `djangoapp` app: bookings, signup, login, logout, password reset and roles.

## Run (from the folder that contains manage.py)

    venv\Scripts\activate
    pip install -r requirements.txt     # now includes Pillow (needed for ID card images)
    python manage.py migrate
    python manage.py createsuperuser      # becomes a Lab Administrator automatically
    python manage.py runserver

Open http://127.0.0.1:8000/

## Keep your old data (timetable, equipment, bookings)
Before `migrate`, copy `db.sqlite3` from your OLD booking project folder into this folder (next to manage.py).
Migration 0003 adds the login tables and a `user` column to bookings without deleting anything.
Old bookings have no owner, so only Lab Administrators can see them.

## Who sees what
- Student / Faculty: must log in, can create bookings, and see/edit/delete only their own.
- Lab Administrator (or superuser): sees and manages everyone's bookings and requests.
- Change someone's role: /admin/ -> Users -> open the user -> Profile -> Role.

## Protect a new view
    from django.contrib.auth.decorators import login_required
    from djangoapp.decorators import role_required

    @login_required
    def my_view(request): ...

    @role_required("lab_admin")
    def admin_only_view(request): ...

## ID card photo (compulsory for everyone)
- Signup now asks for an ID card photo (JPG/PNG, max 2 MB). Sign-up fails without it.
- Existing accounts (and superusers) are redirected to `/id-card/upload/` on their next page visit until they upload one
  (`djangoapp/middleware.py`; `/admin/` stays open so nobody is locked out).
- Photos are stored in `private_media/id_cards/` (NOT under a public URL) and only served by the `id_card_file` view:
  a Lab Administrator can open/download any card, everyone else only their own.
- Lab Administrators: nav bar -> **ID Cards** (`/id-cards/`) lists every card with View / Download buttons,
  search, role filter, and the accounts that still have no card. Cards are also linked in /admin/ -> Users.
- Run the new tests: `python manage.py test djangoapp`
- Back up `private_media/` together with `db.sqlite3`.

## Sessions and cookies
**Sessions** = data kept on the server (table `django_session`); the browser only holds the session ID
(cookie `labsite_sessionid`). **Cookies** = small harmless values kept in the browser.

| Where | What | Type | Code |
| --- | --- | --- | --- |
| Lab booking / Equipment pages | If the form is rejected (past date, clashing slot, no equipment ...) what you typed is kept as a *draft* and put back in the form once | Session | `request.session[...] = data` / `request.session.pop(...)` in `views.py` |
| Whole site | Logged out after 1 hour with no activity, or when the browser is closed; Logout flushes the session | Session | `SESSION_*` settings in `settings.py`, `logout()` |
| Login / Home page | "Welcome back, <name>!" after login. Home page: "You have opened this page N times since you logged in" (session counter, reset on logout) and "Your previous visit was ..." | Session `home_visits` + cookie `labsite_last_visit` | `lab_prac()` and `LabLoginView.form_valid()` in `views.py` |
| Login page | "Remember my username on this device" (never the password) | Cookie `labsite_username`, 30 days | `LabLoginView` in `views.py` (`set_cookie`, `request.COOKIES.get`, `delete_cookie`) |
| Lab booking / Equipment pages | Last used Purpose and Department are pre-selected next time | Cookies `labsite_last_purpose`, `labsite_last_department`, 90 days | `remember_preferences()` / `cookie_choice()` in `utils.py` |

Cookie values are checked against the allowed choices before use, because a user can edit cookies by hand.

### How to test (Chrome: F12 -> Application)
1. **Cookie**: log out, log in with "Remember my username" ticked. *Application -> Cookies* shows `labsite_username`.
   Log out and open the login page: the username is already filled in. Log in again with the box unticked: the cookie is deleted.
2. **Preference cookies**: submit a booking with Purpose = Exam and Department = Statistics. Cookies `labsite_last_purpose` and
   `labsite_last_department` appear. Open Lab Booking again: Exam / Statistics are pre-selected.
3. **Session draft**: on Lab Booking pick a past date and submit. The error is shown and your other entries are still in the form.
   Only `labsite_sessionid` is in the browser; the draft itself is in the server database (not visible in DevTools).
4. **Session cookie**: *Application -> Cookies -> labsite_sessionid* is `HttpOnly`. Delete it and refresh: you are sent to the login page.

5. **See the server-side data**: log in to `/admin/` as a superuser -> **Sessions**. Each row is one browser: user, expiry and the
   stored data (`home_visits`, `lab_booking_draft`, ...). Superusers only, read-only; deleting a row logs that browser out.

Run the tests: `python manage.py test djangoapp`

## AJAX (Fetch API) - added following the "Django AJAX / Fetch Practical Guide"
Files: `djangoapp/static/djangoapp/ajax.js` (all the JavaScript), `slot_availability()` and the `is_ajax()` branches in `views.py`,
route `api/slots/` in `urls.py`, `{% block extra_js %}` in `base.html`, small additions at the end of `style.css`.

| Page | AJAX feature | Method | Guide practical |
| --- | --- | --- | --- |
| Lab Booking | Picking a date asks `/api/slots/?date=...` and marks slots already booked by someone else | GET (`JsonResponse`) | 2 + 4 |
| Lab Booking / Equipment | Submit runs in the background; errors or the confirmation appear on the same page | POST + CSRF header | 3 + optional extension |
| My / All Class Bookings, Equipment Requests | Delete removes the row without reloading | POST + CSRF header | 3 |

How it stays safe:
- **Progressive enhancement**: the original `<form method="post">` and redirects are untouched. Without JavaScript everything works as before.
  A request is treated as AJAX only when it carries the header `X-Requested-With: XMLHttpRequest` (`is_ajax()` in `views.py`).
- **Sessions**: same `labsite_sessionid` cookie; the form draft (`lab_booking_draft` / `equipment_request_draft`) is still saved on a rejected
  submit and cleared on success. AJAX responses do not queue flash messages, so none appear later on another page.
- **Cookies**: `remember_preferences()` is still called, so `labsite_last_purpose` / `labsite_last_department` are set (Set-Cookie on a fetch response
  is stored normally). `labsite_csrftoken` is checked as before: the token is sent in the `X-CSRFToken` header.
- **Login / ID card / admin**: all `@login_required`, ownership (`visible_to`) and `IDCardRequiredMiddleware` rules still apply. If the session has expired or an
  ID card is missing, Django redirects and `ajax.js` sends the browser to that page (`response.redirected`). `/admin/` is not touched.
- Tests: `python manage.py test djangoapp` (new class `AjaxTests`).

Test by hand: open Lab Booking, choose a date that already has a booking -> that slot shows "Already booked" with no page reload. Submit a booking -> green message
appears in place (Network tab: one `fetch` request, `labsite_last_purpose` cookie set). Go to *My Class Bookings* -> Delete -> the row disappears without a reload.


## Deployment settings
Set these environment variables in production:
- DJANGO_SECRET_KEY: a long random string
- DJANGO_DEBUG: False
- DJANGO_ALLOWED_HOSTS: your domain, comma separated