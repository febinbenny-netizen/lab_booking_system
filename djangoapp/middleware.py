from django.shortcuts import redirect
from django.urls import Resolver404, resolve

from .utils import get_profile

# Pages a user without an ID card is still allowed to reach.
EXEMPT_URL_NAMES = {"upload_id_card", "id_card_file", "logout", "profile"}
EXEMPT_PREFIXES = ("/static/", "/admin/")     # /admin/ stays open so a superuser can never be locked out


class IDCardRequiredMiddleware:
    """Makes the ID card photo compulsory: a logged-in user without one is sent to the upload page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not request.path.startswith(EXEMPT_PREFIXES):
            try:
                url_name = resolve(request.path_info).url_name
            except Resolver404:
                url_name = None

            if url_name not in EXEMPT_URL_NAMES and not get_profile(user).has_id_card:
                return redirect("upload_id_card")

        return self.get_response(request)
