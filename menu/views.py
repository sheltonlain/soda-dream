from django.shortcuts import render
from django.views.generic import TemplateView

from accounts.permissions import ADMIN_ROLES, RoleRequiredMixin


def menu_index(request):
    """Customer menu. Placeholder until Phase 2."""
    return render(request, "menu/index.html")


class ManageHomeView(RoleRequiredMixin, TemplateView):
    """Admin management area. Placeholder until Phase 21."""

    allowed_roles = ADMIN_ROLES
    template_name = "menu/manage_home.html"
