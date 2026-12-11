"""Admin management pages for menu items and add-ins (/manage/). Plain CRUD, so generic class-based views."""

from django.contrib import messages
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.permissions import ADMIN_ROLES, RoleRequiredMixin
from menu.forms import AddInForm, MenuItemForm
from menu.models import AddIn, MenuItem


class AdminOnlyMixin(RoleRequiredMixin):
    allowed_roles = ADMIN_ROLES


# --- Menu items -------------------------------------------------------------------------------------------


class MenuItemListView(AdminOnlyMixin, ListView):
    """Every menu item, archived ones included, grouped by category."""

    template_name = "menu/manage/item_list.html"
    context_object_name = "items"

    def get_queryset(self):
        return MenuItem.objects.select_related("category").prefetch_related("item_sizes__size")


class MenuItemFormMixin(AdminOnlyMixin):
    """MenuItemForm saves the item and its prices together."""

    model = MenuItem
    form_class = MenuItemForm
    template_name = "menu/manage/item_form.html"
    success_url = reverse_lazy("menu:manage_items")

    def form_valid(self, form):
        messages.success(self.request, f"Saved {form.instance.name}.")
        return super().form_valid(form)


class MenuItemCreateView(MenuItemFormMixin, CreateView):
    pass


class MenuItemUpdateView(MenuItemFormMixin, UpdateView):
    pass


# --- Add-ins ----------------------------------------------------------------------------------------------


class AddInListView(AdminOnlyMixin, ListView):
    """Every add-in, archived ones included, grouped by category."""

    template_name = "menu/manage/add_in_list.html"
    context_object_name = "add_ins"

    def get_queryset(self):
        return AddIn.objects.select_related("category")


class AddInFormMixin(AdminOnlyMixin):
    model = AddIn
    form_class = AddInForm
    template_name = "menu/manage/add_in_form.html"
    success_url = reverse_lazy("menu:manage_add_ins")

    def form_valid(self, form):
        messages.success(self.request, f"Saved {form.instance.name}.")
        return super().form_valid(form)


class AddInCreateView(AddInFormMixin, CreateView):
    pass


class AddInUpdateView(AddInFormMixin, UpdateView):
    pass


# --- Archive and delete (shared) --------------------------------------------------------------------------


class ArchiveView(AdminOnlyMixin, View):
    """POST active=false to archive, active=true to restore. Archiving is separate from sold out."""

    model = None
    success_url_name = ""
    row_template = ""
    row_context_name = ""

    def post(self, request, pk):
        thing = get_object_or_404(self.model, pk=pk)
        # The button sends the state it wants, so a double-click can't flip it back.
        thing.is_active = request.POST.get("active") == "true"
        thing.save(update_fields=["is_active"])
        if request.htmx:
            # Swap just the row, so the list doesn't reload and jump to the top.
            return render(request, self.row_template, {self.row_context_name: thing})
        verb = "Restored" if thing.is_active else "Archived"
        messages.success(request, f"{verb} {thing.name}.")
        return redirect(self.success_url_name)


class ProtectedDeleteView(AdminOnlyMixin, DeleteView):
    """Delete only things that were never ordered; anything else must be archived instead."""

    template_name = "menu/manage/confirm_delete.html"
    success_url_name = ""
    edit_url_name = ""
    archive_url_name = ""

    def get_success_url(self):
        return reverse(self.success_url_name)

    def get_context_data(self, **kwargs):
        kwargs["edit_url"] = reverse(self.edit_url_name, args=[self.object.pk])
        kwargs["archive_url"] = reverse(self.archive_url_name, args=[self.object.pk])
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        name = self.object.name
        try:
            response = super().form_valid(form)
        except ProtectedError:
            # Order lines point at it (PROTECT). Send the admin to the edit page, where Active can be unchecked.
            messages.error(self.request, f"{name} has been ordered, so it can't be deleted. Archive it instead.")
            return redirect(self.edit_url_name, self.object.pk)
        messages.success(self.request, f"Deleted {name}.")
        return response
