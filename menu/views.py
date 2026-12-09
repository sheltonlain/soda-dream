from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils.cache import patch_vary_headers
from django.views.generic import TemplateView

from accounts.permissions import ADMIN_ROLES, RoleRequiredMixin
from menu.forms import MenuFilterForm
from menu.queries import category_tabs, menu_items

MENU_PAGE_SIZE = 12


def menu_index(request):
    """Customer menu: tabs, search, sort, and pages. HTMX requests get only the results partial."""
    form = MenuFilterForm(request.GET)
    filters = form.filters()
    page_obj = Paginator(menu_items(**filters), MENU_PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "form": form,
        "filters": filters,
        "tabs": category_tabs(q=filters["q"]),
        "page_obj": page_obj,
    }
    partial = request.htmx and not request.htmx.history_restore_request
    response = render(request, "menu/_results.html" if partial else "menu/index.html", context)
    # The same URL serves a partial or a full page, so caches must key on the HX-Request header.
    patch_vary_headers(response, ["HX-Request"])
    return response


class ManageHomeView(RoleRequiredMixin, TemplateView):
    """Admin management area. Placeholder until Phase 21."""

    allowed_roles = ADMIN_ROLES
    template_name = "menu/manage_home.html"
