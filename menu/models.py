from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


class MenuCategory(models.Model):
    name = models.CharField(max_length=60, unique=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "menu categories"

    def __str__(self):
        return self.name


class Size(models.Model):
    """A shared size list (Small, Medium, ...). Archive with is_active instead of deleting."""

    name = models.CharField(max_length=30, unique=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True, editable=False)
    description = models.TextField(blank=True)
    photo = models.ImageField(upload_to="menu/", blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_sold_out = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, help_text="Uncheck to archive the item.")
    is_popular = models.BooleanField(default=False)
    sizes = models.ManyToManyField(Size, through="MenuItemSize", related_name="menu_items")

    class Meta:
        ordering = ["category__display_order", "display_order", "name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # The slug is set once from the name and never changes, so customer links stay stable.
        if not self.slug:
            self.slug = self._unique_slug()
        super().save(*args, **kwargs)

    @property
    def is_available(self):
        """Listed on the menu (not archived, category shown). Sold-out items are still available to view."""
        return self.is_active and self.category.is_active

    @property
    def is_orderable(self):
        return self.is_available and not self.is_sold_out

    def _unique_slug(self):
        base = slugify(self.name)[:80] or "item"
        slug, n = base, 2
        while MenuItem.objects.filter(slug=slug).exists():
            slug, n = f"{base}-{n}", n + 1
        return slug


class MenuItemSize(models.Model):
    """The price of one menu item in one size. Order lines point here."""

    item = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name="item_sizes")
    size = models.ForeignKey(Size, on_delete=models.PROTECT, related_name="item_sizes")
    price = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        ordering = ["size__display_order"]
        constraints = [
            models.UniqueConstraint(fields=["item", "size"], name="unique_item_size"),
            models.CheckConstraint(condition=models.Q(price__gte=0), name="item_size_price_not_negative"),
        ]

    def __str__(self):
        return f"{self.item} ({self.size}) ${self.price}"

    def ensure_orderable(self):
        """Raise ValidationError unless this item can be ordered in this size right now."""
        if not self.item.is_available or not self.size.is_active:
            raise ValidationError(f"{self.item.name} ({self.size.name}) is no longer on the menu.")
        if self.item.is_sold_out:
            raise ValidationError(f"Sorry, {self.item.name} is sold out today.")
