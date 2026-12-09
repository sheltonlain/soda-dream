from django import forms

from menu.models import MenuCategory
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
