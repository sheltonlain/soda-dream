from django import forms
from django.db import transaction

from menu.models import AddIn, MenuCategory, MenuItem, MenuItemSize, Size
from menu.queries import DEFAULT_SORT, SORTS


class MenuFilterForm(forms.Form):
    """Search, tab, and sort for the customer menu. Bound to request.GET so state lives in the URL."""

    q = forms.CharField(required=False, max_length=100)
    category = forms.ModelChoiceField(queryset=MenuCategory.objects.filter(is_active=True), required=False)
    sort = forms.ChoiceField(choices=[(key, label) for key, (label, _) in SORTS.items()], required=False)

    def filters(self):
        """Valid values, with defaults for anything missing or invalid (a bad sort or tab is ignored)."""
        self.is_valid()
        data = self.cleaned_data
        return {
            "q": (data.get("q") or "").strip(),
            "category": data.get("category"),
            "sort": data.get("sort") or DEFAULT_SORT,
        }


def _price_field(label, initial=None):
    return forms.DecimalField(label=label, required=False, min_value=0, max_digits=6, decimal_places=2, initial=initial)


class MenuItemForm(forms.ModelForm):
    """Create or edit a menu item with its prices.

    A drink (has_sizes) gets one price per drink size, every size required. A treat gets one price, saved in the
    hidden one size. Order lines point at those size rows with PROTECT, so an ordered item can't switch kinds.
    """

    price = _price_field("Price")

    class Meta:
        model = MenuItem
        fields = [
            "name",
            "category",
            "description",
            "photo",
            "has_sizes",
            "allowed_add_in_categories",
            "display_order",
            "is_popular",
            "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "allowed_add_in_categories": forms.CheckboxSelectMultiple,
        }
        labels = {
            "has_sizes": "Has sizes (drinks)",
            "display_order": "Menu position",
            "is_active": "Active (uncheck to archive)",
            "is_popular": "Popular (shown first on the menu and POS)",
        }
        help_texts = {
            "has_sizes": "On: one price for every size. Off: one price (treats).",
            "display_order": "Where it shows in its category on the menu and POS. 0 is first; the rest move down.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.drink_sizes = list(Size.objects.drink_sizes())
        prices = {row.size_id: row.price for row in self.instance.item_sizes.all()} if self.instance.pk else {}
        for size in self.drink_sizes:
            self.fields[self.price_field_name(size)] = _price_field(size.name, prices.get(size.pk))
        if self.instance.pk and not self.instance.has_sizes:
            self.fields["price"].initial = next(iter(prices.values()), None)

    @staticmethod
    def price_field_name(size):
        return f"price_{size.pk}"

    def size_price_fields(self):
        """The bound price field for each drink size, for the template."""
        return [self[self.price_field_name(size)] for size in self.drink_sizes]

    def clean(self):
        cleaned = super().clean()
        has_sizes = cleaned.get("has_sizes", False)
        if has_sizes:
            if not self.drink_sizes:
                self.add_error("has_sizes", "No drink sizes yet. Add them in Back office first.")
            for size in self.drink_sizes:
                name = self.price_field_name(size)
                if cleaned.get(name) is None and name not in self.errors:
                    self.add_error(name, f"Enter a price for {size.name}.")
        elif cleaned.get("price") is None and "price" not in self.errors:
            self.add_error("price", "Enter a price.")
        self._check_kind_change(has_sizes)
        return cleaned

    def _check_kind_change(self, has_sizes):
        """Switching kinds deletes the other kind's price rows; order lines point at them with PROTECT."""
        if self.instance.pk is None:
            return
        rows = self.instance.item_sizes.all()
        leaving = rows.filter(size__is_one_size=True) if has_sizes else rows.filter(size__is_one_size=False)
        if leaving.filter(order_items__isnull=False).exists():
            kind = "one price" if has_sizes else "sizes"
            # instance.name is still the saved name here: ModelForm copies the new values onto it after clean().
            self.add_error(
                "has_sizes",
                f"{self.instance.name} has already been ordered with {kind}, so that can't change. "
                "Archive it and add a new item instead.",
            )

    def _prices(self):
        """{Size: price} this item should be offered in, from the cleaned data."""
        if self.cleaned_data.get("has_sizes"):
            return {size: self.cleaned_data[self.price_field_name(size)] for size in self.drink_sizes}
        return {Size.objects.one_size(): self.cleaned_data["price"]}

    @transaction.atomic
    def save(self, commit=True):
        item = self.instance
        if item.pk is None or {"display_order", "category"} & set(self.changed_data):
            item.make_room_in_category()
        item = super().save(commit=True)
        prices = self._prices()
        # Rows of the other kind go (clean() makes sure none of them were ordered). Archived sizes stay.
        stale = (
            item.item_sizes.filter(size__is_one_size=True)
            if item.has_sizes
            else item.item_sizes.exclude(size__in=list(prices))
        )
        stale.delete()
        for size, price in prices.items():
            MenuItemSize.objects.update_or_create(item=item, size=size, defaults={"price": price})
        return item


class AddInForm(forms.ModelForm):
    """Create or edit an add-in. Shared by the /manage/ pages and Django admin."""

    class Meta:
        model = AddIn
        fields = ["name", "category", "price", "display_order", "is_active"]
        labels = {"is_active": "Active (uncheck to archive)"}
