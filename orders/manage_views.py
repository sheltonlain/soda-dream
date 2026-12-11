"""Admin pages for pickup slot overrides and store settings (/manage/).

Plain create/list/delete/edit pages are generic class-based views; the pause button is a workflow, so a function.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.dateformat import format as date_format
from django.utils.dateformat import time_format
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.permissions import ADMIN_ROLES, RoleRequiredMixin, role_required

from . import slots
from .forms import SlotOverrideForm, StoreSettingsForm
from .models import SlotOverride, StoreSettings
from .services import pause_online_orders_today


class AdminOnlyMixin(RoleRequiredMixin):
    allowed_roles = ADMIN_ROLES


def _kept_message(override):
    booked = override.booked_orders().count()
    if not booked:
        return ""
    noun = "order" if booked == 1 else "orders"
    return f" {booked} {noun} already booked in that window {'is' if booked == 1 else 'are'} kept."


class SlotOverrideListView(AdminOnlyMixin, ListView):
    """Overrides for today and later, plus the pause button."""

    template_name = "orders/manage/slot_override_list.html"
    context_object_name = "overrides"

    def get_queryset(self):
        return SlotOverride.objects.filter(date__gte=slots.local_now().date()).select_related("created_by")

    def get_context_data(self, **kwargs):
        now = slots.local_now()
        kwargs["today"] = now.date()
        kwargs["paused_now"] = SlotOverride.objects.filter(
            date=now.date(), start_time__lte=now.time(), end_time__gt=now.time(), max_orders=0
        ).first()
        return super().get_context_data(**kwargs)


class SlotOverrideCreateView(AdminOnlyMixin, CreateView):
    model = SlotOverride
    form_class = SlotOverrideForm
    template_name = "orders/manage/slot_override_form.html"
    success_url = reverse_lazy("orders:manage_slot_overrides")

    def get_initial(self):
        return {"date": slots.local_now().date()}

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Added the override for {date_format(self.object.date, 'D M j')}.{_kept_message(self.object)}",
        )
        return response


class SlotOverrideDeleteView(AdminOnlyMixin, DeleteView):
    model = SlotOverride
    template_name = "orders/manage/slot_override_confirm_delete.html"
    success_url = reverse_lazy("orders:manage_slot_overrides")

    def form_valid(self, form):
        messages.success(self.request, "Deleted the override. Pickup times follow the store hours again.")
        return super().form_valid(form)


@role_required(*ADMIN_ROLES)
@require_POST
def pause_online_orders(request):
    try:
        pause = pause_online_orders_today(request.user)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(
            request,
            f"Online orders are paused until {time_format(pause.end_time, 'g:i A')} today.{_kept_message(pause)}"
            " Delete the override below to reopen.",
        )
    return redirect("orders:manage_slot_overrides")


class StoreSettingsUpdateView(AdminOnlyMixin, UpdateView):
    form_class = StoreSettingsForm
    template_name = "orders/manage/settings_form.html"
    success_url = reverse_lazy("orders:manage_settings")

    def get_object(self, queryset=None):
        return StoreSettings.load()

    def form_valid(self, form):
        messages.success(self.request, "Saved store settings. Changes apply to new orders only.")
        return super().form_valid(form)
