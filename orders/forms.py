from django import forms

from orders.models import MAX_LINE_QUANTITY


class SizeChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.size.name} · ${obj.price}"


class CartLineForm(forms.Form):
    """Size and quantity for one menu item. Used to add a line and to edit one.

    The form only offers the item's active sizes; Order.add_item / OrderItem.change
    still re-check on the server that the item can be ordered.
    """

    size = SizeChoiceField(queryset=None, widget=forms.RadioSelect(attrs={"class": "radio radio-xs"}), empty_label=None)
    quantity = forms.IntegerField(min_value=1, max_value=MAX_LINE_QUANTITY, initial=1)

    def __init__(self, item, *args, **kwargs):
        super().__init__(*args, **kwargs)
        sizes = item.item_sizes.filter(size__is_active=True).select_related("size", "item__category")
        self.fields["size"].queryset = sizes
        if "size" not in self.initial and sizes:
            self.initial["size"] = sizes[0].pk
