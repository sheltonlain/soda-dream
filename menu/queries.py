"""Query functions for the customer menu."""

from django.db.models import Count, Min, Q

from menu.models import MenuCategory, MenuItem

# Whitelist: URL sort value -> (label, ORM ordering). Anything else falls back to DEFAULT_SORT.
SORTS = {
    "popular": ("Popular", ["-is_popular", "category__display_order", "category__name", "display_order", "name"]),
    "name": ("Name", ["name"]),
    "price": ("Price: low to high", ["starting_price", "name"]),
    "-price": ("Price: high to low", ["-starting_price", "name"]),
}
DEFAULT_SORT = "popular"


def menu_items(category=None, q="", sort=DEFAULT_SORT):
    """Active items in active categories, filtered, searched, and sorted for the customer menu."""
    items = (
        MenuItem.objects.filter(is_active=True, category__is_active=True)
        .select_related("category")
        .annotate(starting_price=Min("item_sizes__price", filter=Q(item_sizes__size__is_active=True)))
        .filter(starting_price__isnull=False)  # no active size means nothing to order
    )
    if category is not None:
        items = items.filter(category=category)
    if q:
        items = items.filter(Q(name__icontains=q) | Q(description__icontains=q))
    _label, ordering = SORTS.get(sort, SORTS[DEFAULT_SORT])
    return items.order_by(*ordering)


def category_tabs(q=""):
    """Tabs for the menu: [(None, total) for "All", then (category, count) per active category].

    Counts use the same rules as menu_items for the current search, so a tab with no matches shows 0.
    """
    counts = dict(menu_items(q=q).order_by().values_list("category").annotate(n=Count("id", distinct=True)))
    categories = MenuCategory.objects.filter(is_active=True)
    return [(None, sum(counts.values()))] + [(c, counts.get(c.pk, 0)) for c in categories]
