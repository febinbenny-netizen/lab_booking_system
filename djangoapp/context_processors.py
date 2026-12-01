from .utils import get_profile


def user_profile(request):
    """Makes `user_profile` available in every template."""
    if request.user.is_authenticated:
        return {"user_profile": get_profile(request.user)}
    return {}
