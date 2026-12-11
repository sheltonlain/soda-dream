from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from accounts.permissions import ADMIN_ROLES, CUSTOMER_ROLES, STAFF_ROLES, RoleRequiredMixin, check_role, role_required
from menu.forms import MenuFilterForm
from menu.models import AddIn, MenuItem
from menu.queries import category_tabs, menu_items
from orders.forms import CartLineForm
from orders.models import Order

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


def menu_item(request, slug):
    """Item page: pick a size and quantity. Anyone can look; adding to the cart needs a customer login."""
    item = get_object_or_404(
        MenuItem.objects.select_related("category"), slug=slug, is_active=True, category__is_active=True
    )
    added = None
    if request.method == "POST":
        denied = check_role(request, CUSTOMER_ROLES)
        if denied is not None:
            return denied
        form = CartLineForm(item, request.POST)
        if form.is_valid():
            try:
                added = Order.cart_for(request.user).add_item(
                    form.cleaned_data["size"], form.cleaned_data["quantity"], form.add_ins()
                )
            except ValidationError as e:
                form.add_error(None, e)
        if added and not request.htmx:
            size = f" ({added.item_size.size_label})" if added.item_size.size_label else ""
            messages.success(request, f"Added {added.quantity} × {item.name}{size}.")
            return redirect("orders:cart")
        if added:
            form = CartLineForm(item)  # fresh form, ready to add another
    else:
        form = CartLineForm(item)
    context = {"item": item, "form": form, "added": added}
    template = "menu/_add_to_cart.html" if request.htmx else "menu/item.html"
    return render(request, template, context)


@role_required(*STAFF_ROLES)
def sold_out(request):
    """Staff page: one-tap sold-out toggles for menu items and add-ins. Archived ones aren't listed."""
    context = {
        "items": MenuItem.objects.filter(is_active=True, category__is_active=True).select_related("category"),
        "add_ins": AddIn.objects.filter(is_active=True, category__is_active=True).select_related("category"),
    }
    return render(request, "menu/sold_out.html", context)


@role_required(*STAFF_ROLES)
@require_POST
def sold_out_toggle(request, pk, model):
    """Set one item or add-in sold out (sold_out=true) or back in stock. Returns its row."""
    thing = get_object_or_404(model, pk=pk, is_active=True)
    # The button sends the state it wants, so a double-tap can't flip it back.
    thing.set_sold_out(request.POST.get("sold_out") == "true", request.user)
    if not request.htmx:
        return redirect("menu:sold_out")
    return render(request, "menu/_sold_out_row.html", {"thing": thing})


class ManageHomeView(RoleRequiredMixin, TemplateView):
    """Admin management home: links to the menu, add-in, pickup slot, and settings pages and Django admin."""

    allowed_roles = ADMIN_ROLES
    template_name = "menu/manage_home.html"
