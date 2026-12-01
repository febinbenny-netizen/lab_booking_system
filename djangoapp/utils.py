from .models import Profile


def get_profile(user):
    """Return the user's Profile, creating one for accounts that existed before login was added."""
    profile, _ = Profile.objects.get_or_create(
        user=user,
        defaults={"role": Profile.LAB_ADMIN if user.is_superuser else Profile.STUDENT},
    )
    return profile


def is_manager(user):
    return user.is_authenticated and get_profile(user).is_manager


def visible_to(queryset, user):
    """Lab administrators see everything; everyone else sees only their own records."""
    return queryset if is_manager(user) else queryset.filter(user=user)


# ---------------------------------------------------------------------------
# Sessions and cookies
# ---------------------------------------------------------------------------
# SESSION (stored on the server, browser only keeps the session ID):
#   a booking form that failed validation is kept as a "draft" so nothing has to be typed again.
# COOKIE (stored in the browser, sent back with every request):
#   small, harmless preferences: the username on the login page, last purpose, last department.
#   Never put passwords or anything private in a cookie - the user can read and edit it.

PURPOSES = [("class", "Class"), ("exam", "Exam"), ("project", "Project")]
DEPARTMENTS = [("Computer Science", "Computer Science"), ("Stat", "Statistics"), ("DS", "Data Science")]

# session keys
HOME_VISITS_KEY = "home_visits"
LAB_DRAFT_KEY = "lab_booking_draft"
EQUIP_DRAFT_KEY = "equipment_request_draft"

# cookie names (prefixed like CSRF_COOKIE_NAME / SESSION_COOKIE_NAME so other local projects cannot clash)
USERNAME_COOKIE = "labsite_username"
PURPOSE_COOKIE = "labsite_last_purpose"
LAST_VISIT_COOKIE = "labsite_last_visit"
DEPARTMENT_COOKIE = "labsite_last_department"

USERNAME_COOKIE_AGE = 30 * 24 * 60 * 60       # 30 days
PREFERENCE_COOKIE_AGE = 90 * 24 * 60 * 60     # 90 days


def cookie_choice(request, cookie_name, choices):
    """Read a preference cookie. A cookie is user-controlled input, so only accept a value that is
    really one of `choices`; anything else falls back to the first choice (the old default)."""
    value = request.COOKIES.get(cookie_name, "")
    return value if value in {key for key, _ in choices} else choices[0][0]


def remember_preferences(response, purpose, department):
    """Write the 'last used' cookies onto `response` (only for valid values)."""
    for name, value, choices in (
        (PURPOSE_COOKIE, purpose, PURPOSES),
        (DEPARTMENT_COOKIE, department, DEPARTMENTS),
    ):
        if value in {key for key, _ in choices}:
            response.set_cookie(name, value, max_age=PREFERENCE_COOKIE_AGE,
                                httponly=True, samesite="Lax")
    return response
