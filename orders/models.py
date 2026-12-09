from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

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

    def add_item(self, item_size, quantity=1):
        """Add a line to this cart. Re-checks on the server that the item can be ordered."""
        self.ensure_cart()
        validate_line_quantity(quantity)
        item_size.ensure_orderable()
        return self.items.create(item_size=item_size, quantity=quantity)

    def item_count(self):
        return self.items.aggregate(n=models.Sum("quantity"))["n"] or 0

    def calculate_subtotal(self):
        """Sum of the line totals, before discounts and tax."""
        return sum((line.line_total() for line in self.items.select_related("item_size")), Decimal("0.00"))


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

    def price_each(self):
        """The snapshotted price once placed; the size's current price while in a cart."""
        return self.unit_price if self.unit_price is not None else self.item_size.price

    def line_total(self):
        return self.price_each() * self.quantity

    def set_quantity(self, quantity):
        """Change the quantity of a cart line. Buying more of an item re-checks that it can be ordered."""
        self.order.ensure_cart()
        validate_line_quantity(quantity)
        if quantity > self.quantity:
            self.item_size.ensure_orderable()
        self.quantity = quantity
        self.save(update_fields=["quantity"])

    def change(self, item_size, quantity):
        """Edit a cart line: pick another size of the same item and/or a new quantity."""
        self.order.ensure_cart()
        if item_size.item_id != self.item_size.item_id:
            raise ValidationError("Pick a size of the same item.")
        validate_line_quantity(quantity)
        item_size.ensure_orderable()
        self.item_size = item_size
        self.quantity = quantity
        self.save(update_fields=["item_size", "quantity"])
