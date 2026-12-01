from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .utils import get_profile


def role_required(*roles):
    """Allow only logged-in users whose role is in `roles` (superusers always pass).

    @role_required("lab_admin")
    def approve_booking(request, id): ...
    """
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_superuser and get_profile(request.user).role not in roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator
