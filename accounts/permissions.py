"""Role-based access: one shared check behind a view decorator and a CBV mixin.

Logged-out users are redirected to login; logged-in users with the wrong role get 403.
"""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django_htmx.http import HttpResponseClientRedirect

from .models import User

CUSTOMER_ROLES = (User.Role.CUSTOMER,)
STAFF_ROLES = (User.Role.EMPLOYEE, User.Role.ADMIN)
ADMIN_ROLES = (User.Role.ADMIN,)


def check_role(request, roles):
    """Return a login redirect for anonymous users, raise PermissionDenied for the wrong role, else None."""
    user = request.user
    if not user.is_authenticated:
        if request.htmx:
            # A plain redirect would swap the login page into the middle of the current page.
            # Send the whole browser to login, then back to the page the user was on.
            next_url = request.htmx.current_url_abs_path or request.get_full_path()
            return HttpResponseClientRedirect(redirect_to_login(next_url).url)
        return redirect_to_login(request.get_full_path())
    if user.role not in roles:
        raise PermissionDenied
    return None


def role_required(*roles):
    """Decorator for function-based views: `@role_required(*STAFF_ROLES)`."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            denied = check_role(request, roles)
            if denied is not None:
                return denied
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


class RoleRequiredMixin:
    """Mixin for class-based views. Set `allowed_roles` on the view."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        denied = check_role(request, self.allowed_roles)
        if denied is not None:
            return denied
        return super().dispatch(request, *args, **kwargs)
