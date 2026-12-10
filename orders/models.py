from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

MAX_LINE_QUANTITY = 20


def validate_line_quantity(quantity):
    if not 1 <= quantity <= MAX_LINE_QUANTITY:
        raise ValidationError(f"Quantity must be between 1 and {MAX_LINE_QUANTITY}.")


class PlacedOrderManager(models.Manager):
    """Staff-facing manager: hides carts (online carts and POS drafts)."""

    def get_queryset(self):
        return super().get_queryset().exclude(status=Order.Status.CART)


class Order(models.Model):
    """An order. While its status is `cart` it is a customer's cart (or an employee's POS draft)."""

    class Status(models.TextChoices):
        CART = "cart", "Cart"
        PLACED = "placed", "Placed"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready"
        PICKED_UP = "picked_up", "Picked up"
        CANCELLED = "cancelled", "Cancelled"

    class Type(models.TextChoices):
        ONLINE = "online", "Online"
        IN_STORE = "in_store", "In-store"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CART)
    order_type = models.CharField(max_length=20, choices=Type.choices, default=Type.ONLINE)
    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    all_objects = models.Manager()  # includes carts; the default manager (admin, related lookups)
    objects = PlacedOrderManager()

    class Meta:
        default_manager_name = "all_objects"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["placed_by"], condition=models.Q(status="cart"), name="one_cart_per_user"),
        ]

    def __str__(self):
        return f"Order #{self.pk} ({self.get_status_display()})"

    @classmethod
    def cart_for(cls, user):
        """The user's cart, created if they don't have one yet."""
        # get_or_create retries the lookup if a concurrent request created the cart first.
        cart, _created = cls.all_objects.get_or_create(placed_by=user, status=cls.Status.CART)
        return cart

    @classmethod
    def existing_cart(cls, user):
        """The user's cart, or None. Unlike cart_for, never creates one."""
        return cls.all_objects.filter(placed_by=user, status=cls.Status.CART).first()

    def ensure_cart(self):
        if self.status != self.Status.CART:
            raise ValidationError("This order has already been placed and can't be changed.")

    @transaction.atomic
    def add_item(self, item_size, quantity=1, add_ins=None):
        """Add a line to this cart. Re-checks on the server that the item and its add-ins can be ordered.

        `add_ins` maps AddIn to quantity (for example {vanilla: 2} for two pumps).
        """
        add_ins = add_ins or {}
        self.ensure_cart()
        validate_line_quantity(quantity)
        item_size.ensure_orderable()
        item_size.item.validate_add_ins(add_ins)
        line = self.items.create(item_size=item_size, quantity=quantity)
        line.replace_add_ins(add_ins)
        return line

    def item_count(self):
        return self.items.aggregate(n=models.Sum("quantity"))["n"] or 0

    def calculate_subtotal(self):
        """Sum of the line totals, before discounts and tax."""
        lines = self.items.select_related("item_size").prefetch_related("add_ins__add_in")
        return sum((line.line_total() for line in lines), Decimal("0.00"))


class OrderItem(models.Model):
    """One line of an order: a menu item in one size, times a quantity."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    item_size = models.ForeignKey("menu.MenuItemSize", on_delete=models.PROTECT, related_name="order_items")
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, help_text="Snapshot of the price when placed."
    )

    class Meta:
        ordering = ["pk"]
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gte=1), name="order_item_quantity_min_1")]

    def __str__(self):
        return f"{self.quantity} × {self.item_size}"

    def base_price(self):
        """The size's price: snapshotted once placed, current while in a cart."""
        return self.unit_price if self.unit_price is not None else self.item_size.price

    def add_ins_total(self):
        """Price of the add-ins on one unit of this line (quantities counted)."""
        return sum((a.total() for a in self.add_ins.all()), Decimal("0.00"))

    def price_each(self):
        """One unit of this line: size price plus its add-ins."""
        return self.base_price() + self.add_ins_total()

    def line_total(self):
        return self.price_each() * self.quantity

    def set_quantity(self, quantity):
        """Change the quantity of a cart line. Buying more of an item re-checks that it can be ordered."""
        self.order.ensure_cart()
        validate_line_quantity(quantity)
        if quantity > self.quantity:
            self.item_size.ensure_orderable()
            self.item_size.item.validate_add_ins(self.add_in_quantities())
        self.quantity = quantity
        self.save(update_fields=["quantity"])

    @transaction.atomic
    def change(self, item_size, quantity, add_ins=None):
        """Edit a cart line: another size of the same item, a new quantity, and a new set of add-ins."""
        add_ins = add_ins or {}
        self.order.ensure_cart()
        if item_size.item_id != self.item_size.item_id:
            raise ValidationError("Pick a size of the same item.")
        validate_line_quantity(quantity)
        item_size.ensure_orderable()
        item_size.item.validate_add_ins(add_ins)
        self.item_size = item_size
        self.quantity = quantity
        self.save(update_fields=["item_size", "quantity"])
        self.replace_add_ins(add_ins)

    def unavailable_add_ins(self):
        """Add-ins on this line that can't be ordered right now (sold out or archived)."""
        return [a for a in self.add_ins.all() if not a.add_in.is_orderable]

    def add_in_quantities(self):
        """This line's add-ins as {AddIn: quantity}, the shape add_item and change take."""
        return {a.add_in: a.quantity for a in self.add_ins.select_related("add_in__category")}

    def replace_add_ins(self, add_ins):
        """Swap this line's add-ins for {AddIn: quantity}. Callers validate first."""
        self.add_ins.all().delete()
        OrderItemAddIn.objects.bulk_create(
            OrderItemAddIn(order_item=self, add_in=add_in, quantity=qty) for add_in, qty in add_ins.items()
        )


class OrderItemAddIn(models.Model):
    """An add-in on one order line, with its quantity (extra pumps). Name and price are snapshotted when placed."""

    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name="add_ins")
    add_in = models.ForeignKey("menu.AddIn", on_delete=models.PROTECT, related_name="order_item_add_ins")
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, help_text="Snapshot of the price when placed."
    )
    name = models.CharField(max_length=60, blank=True, help_text="Snapshot of the add-in's name when placed.")
    free_quantity = models.PositiveSmallIntegerField(default=0, help_text="Units free on a reward drink.")

    class Meta:
        ordering = ["add_in__category__display_order", "add_in__display_order", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["order_item", "add_in"], name="unique_add_in_per_line"),
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name="order_item_add_in_quantity_min_1"),
            models.CheckConstraint(
                condition=models.Q(free_quantity__lte=models.F("quantity")), name="free_add_ins_lte_quantity"
            ),
        ]

    def __str__(self):
        return f"{self.quantity} × {self.display_name}"

    @property
    def display_name(self):
        return self.name or self.add_in.name

    def price_each(self):
        """The snapshotted price once placed; the add-in's current price while in a cart."""
        return self.unit_price if self.unit_price is not None else self.add_in.price

    def total(self):
        return self.price_each() * self.quantity
