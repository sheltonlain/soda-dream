from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F
from django.urls import reverse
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


class SizeQuerySet(models.QuerySet):
    def drink_sizes(self):
        """The active sizes every drink is offered in (Small, Medium, Large)."""
        return self.filter(is_active=True, is_one_size=False)

    def one_size(self):
        """The hidden single size that items without sizes (treats) are priced in. Created if missing."""
        size, _ = self.get_or_create(is_one_size=True, defaults={"name": ONE_SIZE_NAME, "display_order": 999})
        return size


ONE_SIZE_NAME = "Regular"


class Size(models.Model):
    """A shared size list (Small, Medium, ...). Archive with is_active instead of deleting.

    One row is the "one size" (Regular): items without sizes are priced in it, since every order line needs a size.
    """

    name = models.CharField(max_length=30, unique=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    is_one_size = models.BooleanField(
        default=False, help_text="The single size used by items without sizes (treats). Only one size can have it."
    )

    objects = SizeQuerySet.as_manager()

    class Meta:
        ordering = ["display_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_one_size"], condition=models.Q(is_one_size=True), name="only_one_one_size"
            ),
        ]

    def __str__(self):
        return self.name


class SoldOutMixin:
    """Shared sold-out toggle for menu items and add-ins. Set `sold_out_url_name` on the model."""

    sold_out_url_name = ""

    def get_sold_out_url(self):
        return reverse(self.sold_out_url_name, args=[self.pk])

    def set_sold_out(self, sold_out, user):
        """Mark sold out (or back in stock). Staff only; separate from archiving."""
        if not (user.is_authenticated and user.is_employee_or_admin):
            raise PermissionDenied
        self.is_sold_out = bool(sold_out)
        self.save(update_fields=["is_sold_out"])


MAX_ADD_IN_UNITS = 6  # most units of one add-in on a drink (for example 6 pumps of vanilla)


class AddInCategory(models.Model):
    """A group of add-ins (Bases, Flavors, ...) with how many units an item may take from it."""

    name = models.CharField(max_length=60, unique=True)
    display_order = models.PositiveIntegerField(default=0)
    min_choices = models.PositiveSmallIntegerField(default=0, help_text="Units required (Bases = 1).")
    max_choices = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Most units allowed. Leave blank for no limit."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "add-in categories"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_choices__isnull=True) | models.Q(max_choices__gte=models.F("min_choices")),
                name="add_in_category_max_gte_min",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        if self.max_choices is not None and self.max_choices < self.min_choices:
            raise ValidationError({"max_choices": "Maximum can't be less than the minimum."})

    @property
    def is_single_choice(self):
        return self.max_choices == 1


class AddIn(SoldOutMixin, models.Model):
    """An extra for a drink (a base soda, a flavor pump, a cream). One flat price across sizes."""

    sold_out_url_name = "menu:sold_out_add_in"

    category = models.ForeignKey(AddInCategory, on_delete=models.PROTECT, related_name="add_ins")
    name = models.CharField(max_length=60)
    price = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    display_order = models.PositiveIntegerField(default=0)
    is_sold_out = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, help_text="Uncheck to archive the add-in.")

    class Meta:
        ordering = ["category__display_order", "display_order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="unique_add_in_name_per_category"),
            models.CheckConstraint(condition=models.Q(price__gte=0), name="add_in_price_not_negative"),
        ]

    def __str__(self):
        return f"{self.name} ({self.category})"

    @property
    def is_orderable(self):
        return self.is_active and self.category.is_active and not self.is_sold_out


class MenuItem(SoldOutMixin, models.Model):
    sold_out_url_name = "menu:sold_out_item"

    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True, editable=False)
    description = models.TextField(blank=True)
    photo = models.ImageField(upload_to="menu/", blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_sold_out = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, help_text="Uncheck to archive the item.")
    is_popular = models.BooleanField(default=False)
    has_sizes = models.BooleanField(
        default=True, help_text="Drinks come in every size, each with its own price. Treats have one price."
    )
    sizes = models.ManyToManyField(Size, through="MenuItemSize", related_name="menu_items")
    allowed_add_in_categories = models.ManyToManyField(
        AddInCategory, blank=True, related_name="menu_items", help_text="Add-in groups customers can pick from."
    )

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

    @property
    def needs_picker(self):
        """True for drinks: more than one size or any add-ins to choose. Food (one size, nothing to add) goes
        straight onto a POS ticket. Uses the POS query's annotations when present."""
        sizes = getattr(self, "active_size_count", None)
        if sizes is None:
            sizes = self.item_sizes.filter(size__is_active=True).count()
        groups = getattr(self, "add_in_group_count", None)
        if groups is None:
            groups = self.add_in_categories().count()
        return sizes > 1 or groups > 0

    def add_in_categories(self):
        """The active add-in categories this item allows, in display order."""
        return self.allowed_add_in_categories.filter(is_active=True)

    def validate_add_ins(self, add_ins):
        """Raise ValidationError unless {AddIn: quantity} is a valid set of add-ins for this item.

        Only add-ins from the item's allowed (active) categories, each category's min/max respected
        (counting units, so 2× Cola is two bases), and nothing sold out or archived.
        """
        errors = []
        allowed = list(self.add_in_categories())
        allowed_ids = {c.pk for c in allowed}
        units = dict.fromkeys(allowed_ids, 0)
        for add_in, quantity in add_ins.items():
            if not 1 <= quantity <= MAX_ADD_IN_UNITS:
                errors.append(f"{add_in.name}: pick between 1 and {MAX_ADD_IN_UNITS}.")
            elif add_in.category_id not in allowed_ids:
                errors.append(f"{add_in.name} can't be added to {self.name}.")
            elif not add_in.is_orderable:
                errors.append(f"Sorry, {add_in.name} is sold out.")
            else:
                units[add_in.category_id] += quantity
        for category in allowed:
            count = units[category.pk]
            if count < category.min_choices:
                errors.append(f"Pick {category.min_choices} from {category.name}.")
            elif category.max_choices is not None and count > category.max_choices:
                errors.append(f"Pick at most {category.max_choices} from {category.name}.")
        if errors:
            raise ValidationError(errors)

    def make_room_in_category(self):
        """If another item in the category already has this position, shift it and the ones after it down one,
        so this item takes the position instead of tying with it."""
        siblings = MenuItem.objects.filter(category_id=self.category_id).exclude(pk=self.pk)
        if siblings.filter(display_order=self.display_order).exists():
            siblings.filter(display_order__gte=self.display_order).update(display_order=F("display_order") + 1)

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

    @property
    def size_label(self):
        """The size to show on carts, tickets, and receipts: blank for the hidden one size (treats)."""
        return "" if self.size.is_one_size else self.size.name

    @property
    def has_been_ordered(self):
        """True once any order line (even a cart line) points here. Then it can't be deleted (PROTECT)."""
        return self.pk is not None and self.order_items.exists()

    def ensure_orderable(self):
        """Raise ValidationError unless this item can be ordered in this size right now."""
        if not self.item.is_available or not self.size.is_active:
            size = f" ({self.size_label})" if self.size_label else ""
            raise ValidationError(f"{self.item.name}{size} is no longer on the menu.")
        if self.item.is_sold_out:
            raise ValidationError(f"Sorry, {self.item.name} is sold out.")


class RewardItemQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class RewardItem(models.Model):
    """Something customers can redeem points for: a free drink or treat from the eligible categories."""

    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=200, blank=True)
    points_cost = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    eligible_categories = models.ManyToManyField(
        MenuCategory, related_name="reward_items", help_text="Items in these categories can take this reward."
    )
    size = models.ForeignKey(
        Size,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reward_items",
        help_text="Leave blank for any size.",
    )
    free_add_ins = models.PositiveSmallIntegerField(
        default=3, help_text="Add-in units free on a reward drink (the cheapest first; bases don't count)."
    )
    is_active = models.BooleanField(default=True, help_text="Uncheck to archive the reward.")

    objects = RewardItemQuerySet.as_manager()

    class Meta:
        ordering = ["points_cost", "name"]
        constraints = [models.CheckConstraint(condition=models.Q(points_cost__gte=1), name="reward_cost_at_least_1")]

    def __str__(self):
        return f"{self.name} ({self.points_cost} pts)"

    def is_eligible_for(self, item_size):
        """True when this reward can go on a line of `item_size`: active, the item's category, and the size if set."""
        if not self.is_active:
            return False
        if self.size_id is not None and item_size.size_id != self.size_id:
            return False
        return self.eligible_categories.filter(pk=item_size.item.category_id).exists()

    def points_needed(self, balance):
        """Points still to earn before this reward is affordable (0 when it already is)."""
        return max(0, self.points_cost - balance)

    def progress_percent(self, balance):
        """How close `balance` is to this reward, 0-100."""
        return min(100, max(0, balance) * 100 // self.points_cost)
