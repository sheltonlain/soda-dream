from django import forms
from django.db.models import Prefetch

from menu.models import MAX_ADD_IN_UNITS, AddIn
from orders.models import MAX_LINE_QUANTITY, MAX_NOTE_LENGTH, Order, SlotOverride, StoreSettings
from orders.queries import (
    CUSTOMER_STATUS_FILTERS,
    STAFF_DEFAULT_SORT,
    STAFF_SORTS,
    STAFF_STATUS_FILTERS,
    STAFF_TYPE_FILTERS,
)


class SizeChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.size.name} · ${obj.price}"


class CartLineForm(forms.Form):
    """Size, quantity, and add-ins for one menu item. Used to add a line and to edit one.

    Add-in fields come from the item's allowed categories: a category with at most one choice
    (Bases) is one radio field `cat_<pk>`; other categories get a quantity field `addin_<pk>` per
    add-in. Sold-out add-ins keep their fields (shown disabled) so a forced submission reaches the
    model's validate_add_ins and gets a clear error. Order.add_item / OrderItem.change re-check
    everything on the server.
    """

    size = SizeChoiceField(queryset=None, widget=forms.RadioSelect(attrs={"class": "radio radio-xs"}), empty_label=None)
    quantity = forms.IntegerField(min_value=1, max_value=MAX_LINE_QUANTITY, initial=1)

    def __init__(self, item, *args, add_ins=None, **kwargs):
        super().__init__(*args, **kwargs)
        sizes = item.item_sizes.filter(size__is_active=True).select_related("size", "item__category")
        self.fields["size"].queryset = sizes
        if "size" not in self.initial and sizes:
            self.initial["size"] = sizes[0].pk

        add_ins = add_ins or {}
        self.categories = list(
            item.add_in_categories().prefetch_related(
                Prefetch("add_ins", queryset=AddIn.objects.filter(is_active=True), to_attr="active_add_ins")
            )
        )
        for category in self.categories:
            if category.is_single_choice:
                name = f"cat_{category.pk}"
                choices = [(a.pk, a.name) for a in category.active_add_ins]
                if not category.min_choices:
                    choices.insert(0, ("", "None"))
                self.fields[name] = forms.TypedChoiceField(
                    choices=choices, coerce=int, required=bool(category.min_choices), empty_value=None
                )
                picked = next((a.pk for a in category.active_add_ins if a in add_ins), "")
                self.initial[name] = picked
            else:
                for add_in in category.active_add_ins:
                    name = f"addin_{add_in.pk}"
                    self.fields[name] = forms.IntegerField(min_value=0, max_value=MAX_ADD_IN_UNITS, required=False)
                    self.initial[name] = add_ins.get(add_in, 0)

    def add_ins(self):
        """The picked add-ins as {AddIn: quantity}. Call after is_valid()."""
        picks = {}
        for category in self.categories:
            by_pk = {a.pk: a for a in category.active_add_ins}
            if category.is_single_choice:
                pk = self.cleaned_data.get(f"cat_{category.pk}")
                if pk:
                    picks[by_pk[pk]] = 1
            else:
                for add_in in category.active_add_ins:
                    qty = self.cleaned_data.get(f"addin_{add_in.pk}") or 0
                    if qty:
                        picks[add_in] = qty
        return picks

    def add_in_groups(self):
        """Rows for the template: each category with its add-ins and their current (bound or initial) values."""
        groups = []
        for category in self.categories:
            if category.is_single_choice:
                field = self[f"cat_{category.pk}"]
                value = str(field.value() or "")
                options = [{"add_in": a, "checked": str(a.pk) == value} for a in category.active_add_ins]
                groups.append({"category": category, "field": field, "options": options, "single": True})
            else:
                options = [{"add_in": a, "field": self[f"addin_{a.pk}"]} for a in category.active_add_ins]
                groups.append({"category": category, "options": options, "single": False})
        return groups

    def add_in_errors(self):
        return [e for name, errs in self.errors.items() if name.startswith(("cat_", "addin_")) for e in errs]


class PosLineForm(CartLineForm):
    """The POS picker: CartLineForm plus a note for the maker. Order.add_item / OrderItem.change re-check the note."""

    note = forms.CharField(required=False, max_length=MAX_NOTE_LENGTH)


class CustomerOrderFilterForm(forms.Form):
    """Status filter for the customer's Orders page. Bound to request.GET so it lives in the URL."""

    status = forms.ChoiceField(
        choices=[("", "All orders")] + [(s.value, s.label) for s in map(Order.Status, CUSTOMER_STATUS_FILTERS)],
        required=False,
    )

    def status_filter(self):
        """The chosen status, or "" for all (an unknown status is ignored)."""
        self.is_valid()
        return self.cleaned_data.get("status") or ""


class StaffOrderFilterForm(forms.Form):
    """Search, filters, and sort for the staff order history. Bound to request.GET so state lives in the URL."""

    find = forms.CharField(required=False, max_length=100)
    status = forms.ChoiceField(
        choices=[("", "Any status")] + [(s.value, s.label) for s in map(Order.Status, STAFF_STATUS_FILTERS)],
        required=False,
    )
    type = forms.ChoiceField(
        choices=[("", "Any type")] + [(t.value, t.label) for t in map(Order.Type, STAFF_TYPE_FILTERS)],
        required=False,
    )
    day = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    sort = forms.ChoiceField(choices=[(key, label) for key, (label, _) in STAFF_SORTS.items()], required=False)

    def filters(self):
        """Arguments for staff_orders(); an invalid value is dropped rather than failing the page."""
        self.is_valid()
        data = {name: self.cleaned_data.get(name) for name in self.fields if name not in self.errors}
        return {
            "find": (data.get("find") or "").strip(),
            "status": data.get("status") or "",
            "order_type": data.get("type") or "",
            "day": data.get("day"),
            "sort": data.get("sort") or STAFF_DEFAULT_SORT,
        }


class SlotOverrideForm(forms.ModelForm):
    """Create a slot override. Shared by /manage/slot-overrides/ and Django admin; overlaps are rejected by clean()."""

    class Meta:
        model = SlotOverride
        fields = ["date", "start_time", "end_time", "max_orders", "reason"]
        labels = {"max_orders": "Orders per slot"}


class StoreSettingsForm(forms.ModelForm):
    """Edit the single StoreSettings row. Shared by /manage/settings/ and Django admin."""

    class Meta:
        model = StoreSettings
        fields = ["tax_rate", "min_lead_minutes", "upcoming_window_minutes", "default_slot_capacity"]
        labels = {
            "min_lead_minutes": "Minimum lead time (minutes)",
            "upcoming_window_minutes": "Upcoming window (minutes)",
        }
