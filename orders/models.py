from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone

MAX_LINE_QUANTITY = 20
MAX_NOTE_LENGTH = 60
SLOT_MINUTES = 15
CENT = Decimal("0.01")


def validate_line_quantity(quantity):
    if not 1 <= quantity <= MAX_LINE_QUANTITY:
        raise ValidationError(f"Quantity must be between 1 and {MAX_LINE_QUANTITY}.")


def clean_note(note):
    """A line note as stored: trimmed, at most MAX_NOTE_LENGTH characters (longer raises ValidationError)."""
    note = (note or "").strip()
    if len(note) > MAX_NOTE_LENGTH:
        raise ValidationError(f"Keep the note to {MAX_NOTE_LENGTH} characters.")
    return note


def sold_out_message(names):
    """'Root Beer Float is sold out. Remove or edit it to check out.' (or '… and …  are sold out … them …')."""
    if len(names) == 1:
        return f"{names[0]} is sold out. Remove or edit it to check out."
    listed = ", ".join(names[:-1]) + f" and {names[-1]}"
    return f"{listed} are sold out. Remove or edit them to check out."


def _whole_minutes(span):
    """Completed minutes in a timedelta (4 min 59 s is 4)."""
    return max(0, int(span.total_seconds() // 60))


def _minutes_up(span):
    """Minutes in a timedelta, rounded up (10 min 1 s is 11), so a label never looks safer than its color."""
    return -int(-span.total_seconds() // 60)


def _duration(minutes):
    """'25 min', '1 hr', '2 hr 5 min'."""
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} hr {minutes} min" if minutes else f"{hours} hr"


class OrderQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Staff see every order; customers only orders linked to their rewards account (online or in-store)."""
        if user.is_employee_or_admin:
            return self
        account = getattr(user, "rewards_account", None)
        if account is None:
            return self.none()
        return self.filter(rewards_account=account)


class PlacedOrderManager(models.Manager.from_queryset(OrderQuerySet)):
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

    # Statuses that take up a pickup slot. Carts and cancelled orders don't.
    BOOKED_STATUSES = (Status.PLACED, Status.PREPARING, Status.READY)

    class Type(models.TextChoices):
        ONLINE = "online", "Online"
        IN_STORE = "in_store", "In-store"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CART)
    order_type = models.CharField(max_length=20, choices=Type.choices, default=Type.ONLINE)
    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    pickup_time = models.DateTimeField(null=True, blank=True, help_text="Chosen pickup slot. Null for in-store orders.")
    rewards_account = models.ForeignKey(
        "accounts.RewardsAccount", on_delete=models.PROTECT, null=True, blank=True, related_name="orders"
    )
    customer_name = models.CharField(max_length=80, blank=True)
    gift_card = models.ForeignKey(
        "payments.GiftCard",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="The gift card chosen at checkout, while this is a cart.",
    )
    processor_payment_id = models.CharField(
        max_length=255, blank=True, help_text="The card payment started at checkout, reused when Pay is clicked again."
    )
    # Totals snapshotted when the order is placed. Null while a cart.
    subtotal = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    discount_total = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    tax = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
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
    def pos_draft_for(cls, employee):
        """The employee's POS ticket (an in-store cart), created if they don't have one yet. Staff only."""
        if not employee.is_employee_or_admin:
            raise PermissionDenied
        draft, _created = cls.all_objects.get_or_create(
            placed_by=employee, status=cls.Status.CART, defaults={"order_type": cls.Type.IN_STORE}
        )
        return draft

    @classmethod
    def existing_cart(cls, user):
        """The user's cart, or None. Unlike cart_for, never creates one."""
        return cls.all_objects.filter(placed_by=user, status=cls.Status.CART).first()

    # Forward-only moves. Any active order can also be cancelled (through orders.services.cancel_order).
    NEXT_STATUSES = {
        Status.CART: {Status.PLACED, Status.PREPARING},  # online orders are placed; in-store go to preparing
        Status.PLACED: {Status.PREPARING, Status.CANCELLED},
        Status.PREPARING: {Status.READY, Status.CANCELLED},
        Status.READY: {Status.PICKED_UP, Status.CANCELLED},
    }

    @property
    def can_cancel(self):
        return self.Status.CANCELLED in self.NEXT_STATUSES.get(self.status, set())

    @transaction.atomic
    def change_status(self, new_status, by, reason=""):
        """The one way an order's status changes: forward only, recorded as an OrderStatusChange.

        Customers may only place their own cart; every other move is for staff. Cancelling needs a reason.
        """
        reason = (reason or "").strip()
        if new_status not in self.NEXT_STATUSES.get(self.status, set()):
            raise ValidationError(f"An order can't move from {self.get_status_display()} to {new_status}.")
        placing_own_cart = self.status == self.Status.CART and by.pk == self.placed_by_id
        if not (by.is_employee_or_admin or placing_own_cart):
            raise PermissionDenied
        if new_status == self.Status.CANCELLED and not reason:
            raise ValidationError("Enter a reason for cancelling.")
        change = OrderStatusChange.objects.create(
            order=self, from_status=self.status, to_status=new_status, changed_by=by, reason=reason
        )
        self.status = new_status
        self.save(update_fields=["status", "updated_at"])
        if new_status == self.Status.PICKED_UP:
            self.earn_points()
        return change

    # The board's one-tap step for each active status.
    ADVANCE_STEPS = {
        Status.PLACED: Status.PREPARING,
        Status.PREPARING: Status.READY,
        Status.READY: Status.PICKED_UP,
    }

    @property
    def next_status(self):
        """Where the board's one-tap button moves this order, or None when it can't move on."""
        return self.ADVANCE_STEPS.get(self.status)

    ADVANCE_LABELS = {
        Status.PLACED: "Start preparing",
        Status.PREPARING: "Mark ready",
        Status.READY: "Picked up",
    }
    NEW_FOR = timedelta(minutes=2)  # how long a placed order wears the board's NEW badge

    @property
    def is_in_progress(self):
        """Placed, preparing, or ready: the customer's tracker keeps polling until it's picked up or cancelled."""
        return self.status in self.ADVANCE_STEPS

    @property
    def advance_label(self):
        return self.ADVANCE_LABELS.get(self.status, "")

    def advance(self, by):
        """Move a placed order one step forward (the board's one-tap button). Staff only."""
        if self.next_status is None:
            raise ValidationError(f"Order #{self.pk} is {self.get_status_display().lower()} and can't move on.")
        return self.change_status(self.next_status, by=by)

    def status_since(self):
        """When the order entered its current status. Uses the board query's `status_changed_at` when present."""
        annotated = getattr(self, "status_changed_at", None)
        if annotated is not None:
            return annotated
        last = self.status_changes.order_by("-changed_at", "-pk").first()
        return last.changed_at if last else self.created_at

    def is_new(self, now):
        """True for a placed order that arrived within the last couple of minutes."""
        return self.status == self.Status.PLACED and now - self.status_since() < self.NEW_FOR

    def is_upcoming(self, now, window):
        """True for a placed order due more than `window` (a timedelta) from now: it waits in the Upcoming lane."""
        return self.status == self.Status.PLACED and self.pickup_time is not None and self.pickup_time - now > window

    def entered_board_at(self):
        """When the order was placed or rung up. Uses the board query's `entered_board_at` when present."""
        annotated = getattr(self, "board_entered_at", None)
        if annotated is not None:
            return annotated
        first = self.status_changes.order_by("changed_at", "pk").first()
        return first.changed_at if first else self.created_at

    DUE_SOON = timedelta(minutes=10)  # online: amber when due within this
    WAIT_AMBER = timedelta(minutes=5)  # walk-ins: amber after waiting longer than this
    WAIT_RED = timedelta(minutes=10)  # walk-ins and Ready orders: red after waiting longer than this

    def urgency(self, now):
        """How urgent this order is on the board, with its card label.

        Ready orders: how long they've sat in Ready. Online orders: time to pickup. Walk-ins: time since rung up.
        """
        if self.status == self.Status.READY:
            waited = now - self.status_since()
            return Urgency("red" if waited > self.WAIT_RED else "normal", f"waiting {_whole_minutes(waited)} min")
        if self.pickup_time is None:
            waited = now - self.entered_board_at()
            level = "red" if waited > self.WAIT_RED else "amber" if waited > self.WAIT_AMBER else "normal"
            return Urgency(level, f"waiting {_whole_minutes(waited)} min")
        until = self.pickup_time - now
        if until < timedelta(0):
            return Urgency("red", f"{_minutes_up(-until)} min late")
        if until == timedelta(0):
            return Urgency("amber", "due now")
        return Urgency("amber" if until <= self.DUE_SOON else "normal", f"due in {_duration(_minutes_up(until))}")

    def points_to_earn(self):
        """1 point per whole dollar of the snapshotted subtotal minus discounts, before tax (rounded down)."""
        spent = (self.subtotal or Decimal("0.00")) - (self.discount_total or Decimal("0.00"))
        return max(0, int(spent))  # int() truncates: $9.75 earns 9

    def earn_points(self):
        """Post this order's points to its rewards account, once. Returns the ledger row, or None.

        Runs when the order is picked up. Orders with no rewards account, or under $1 after discounts, earn nothing.
        """
        from accounts.models import PointsTransaction

        points = self.points_to_earn()
        if self.rewards_account_id is None or points == 0:
            return None
        already = PointsTransaction.objects.filter(order=self, kind=PointsTransaction.Kind.EARN)
        if already.exists():
            return None
        return self.rewards_account.add_points(points, PointsTransaction.Kind.EARN, order=self)

    HAND_BACK_METHODS = ("cash", "store_card")  # refunds staff return by hand; card and gift card refunds are automatic

    def money_to_hand_back(self):
        """After a cancel, the cash or terminal refunds staff must give back: [('Cash', Decimal('4.33'))]."""
        refunds = self.payments.filter(amount__lt=0, method__in=self.HAND_BACK_METHODS).select_related("gift_card")
        return [(refund.description, -refund.amount) for refund in refunds]

    def set_gift_card(self, gift_card, account):
        """Choose (or with None, clear) the gift card this cart will be paid with."""
        self.ensure_cart()
        if gift_card is not None and not gift_card.is_usable_by(account):
            raise ValidationError("That gift card can't be used. Pick another.")
        self.gift_card = gift_card
        self.save(update_fields=["gift_card", "updated_at"])

    @transaction.atomic
    def set_rewards_account(self, account, by):
        """Link (or with None, unlink) the rewards account a POS ticket earns and spends points with. Staff only.

        Switching or unlinking takes any rewards off the lines: they were going to cost the old account's points.
        """
        if not by.is_employee_or_admin:
            raise PermissionDenied
        self.ensure_cart()
        if (account.pk if account else None) != self.rewards_account_id:
            for line in self.items.filter(reward_item__isnull=False):
                line.remove_reward()
        self.rewards_account = account
        self.save(update_fields=["rewards_account", "updated_at"])

    def set_ticket_gift_card(self, gift_card, by):
        """Put (or with None, take off) a gift card a POS customer hands over. Staff only.

        Unlike online checkout, any card with money on it works at the counter, claimed or not: whoever holds
        the card can spend it. It's redeemed when the ticket is sent.
        """
        if not by.is_employee_or_admin:
            raise PermissionDenied
        self.ensure_cart()
        if gift_card is not None and not (gift_card.is_active and gift_card.balance > 0):
            raise ValidationError(f"Gift card {gift_card.display_code} has no balance left.")
        self.gift_card = gift_card
        self.save(update_fields=["gift_card", "updated_at"])

    def set_processor_payment_id(self, processor_id):
        """Remember the card payment started for this cart, so clicking Pay again updates it."""
        self.ensure_cart()
        self.processor_payment_id = processor_id
        self.save(update_fields=["processor_payment_id", "updated_at"])

    def gift_card_amount(self, total, account):
        """How much of `total` the chosen gift card covers (0 if none is chosen or it can't be used)."""
        card = self.gift_card
        if card is None or not card.is_usable_by(account):
            return Decimal("0.00")
        return min(card.balance, total)

    def snapshot_prices(self):
        """Copy current prices and names onto the lines and their add-ins, so receipts never change."""
        for line in self.items.select_related("item_size").prefetch_related("add_ins__add_in"):
            line.unit_price = line.item_size.price
            line.save(update_fields=["unit_price"])
            for add_in in line.add_ins.all():
                add_in.unit_price = add_in.add_in.price
                add_in.name = add_in.add_in.name
                add_in.save(update_fields=["unit_price", "name"])

    def ensure_cart(self):
        if self.status != self.Status.CART:
            raise ValidationError("This order has already been placed and can't be changed.")

    @transaction.atomic
    def add_item(self, item_size, quantity=1, add_ins=None, note=""):
        """Add a line to this cart. Re-checks on the server that the item and its add-ins can be ordered.

        `add_ins` maps AddIn to quantity (for example {vanilla: 2} for two pumps). `note` is for the maker
        ("light ice"), at most 60 characters.
        """
        add_ins = add_ins or {}
        self.ensure_cart()
        validate_line_quantity(quantity)
        note = clean_note(note)
        item_size.ensure_orderable()
        item_size.item.validate_add_ins(add_ins)
        line = self.items.create(item_size=item_size, quantity=quantity, note=note)
        line.replace_add_ins(add_ins)
        return line

    def set_customer_name(self, name):
        """Save who this POS ticket is for (shown on the board)."""
        self.ensure_cart()
        name = (name or "").strip()
        if len(name) > self._meta.get_field("customer_name").max_length:
            raise ValidationError("Keep the name shorter.")
        self.customer_name = name
        self.save(update_fields=["customer_name", "updated_at"])

    def set_pickup_time(self, pickup_time, slots):
        """Save the chosen pickup slot on this cart. `slots` is the current available_slots() list."""
        self.ensure_cart()
        if pickup_time is not None and pickup_time not in {slot.start for slot in slots}:
            raise ValidationError("That pickup time is no longer available. Pick another.")
        self.pickup_time = pickup_time
        self.save(update_fields=["pickup_time", "updated_at"])

    def unavailable_names(self):
        """What in this cart can't be ordered right now, for messages: 'Root Beer Float', 'Vanilla (in Cream Soda)'."""
        names = []
        lines = self.items.select_related("item_size__item__category", "item_size__size").prefetch_related(
            "add_ins__add_in"
        )
        for line in lines:
            item = line.item_size.item
            try:
                line.item_size.ensure_orderable()
            except ValidationError:
                names.append(item.name)
                continue
            names.extend(f"{a.add_in.name} (in {item.name})" for a in line.unavailable_add_ins())
        return list(dict.fromkeys(names))  # the same item on two lines is named once

    def checkout_blocker(self, user, slots):
        """Why this cart can't be checked out yet, or None when it's ready. `slots` is available_slots()."""
        if user.needs_phone_verification:
            return "Verify your phone to check out."
        if not self.items.exists():
            return "Your cart is empty."
        unavailable = self.unavailable_names()
        if unavailable:
            return sold_out_message(unavailable)
        reward_problem = self.reward_blocker(getattr(user, "rewards_account", None))
        if reward_problem:
            return reward_problem
        if not slots:
            return "No pickup times are left today or tomorrow."
        if self.pickup_time is None:
            return "Choose a pickup time."
        return None

    def item_count(self):
        return self.items.aggregate(n=models.Sum("quantity"))["n"] or 0

    def calculate_subtotal(self):
        """Sum of the line totals, before discounts and tax."""
        lines = self.items.select_related("item_size").prefetch_related("add_ins__add_in")
        return sum((line.line_total() for line in lines), Decimal("0.00"))

    def calculate_discount(self):
        """Rewards discounts on this order: each reward line's base price plus its free add-ins."""
        lines = self.items.filter(reward_item__isnull=False).select_related("item_size").prefetch_related("add_ins")
        return sum((line.discount() for line in lines), Decimal("0.00"))

    def points_applied(self):
        """Points the rewards on this order's lines will cost."""
        return self.items.aggregate(n=models.Sum("points_spent"))["n"] or 0

    def reward_lines(self, account):
        """Lines that carry a reward or could take one with `account`'s points left: [{"line", "options"}].

        Each option is {"reward", "affordable", "needed"}: an active reward the line's item and size qualify for.
        """
        from menu.models import RewardItem

        available = account.points_balance - self.points_applied()
        rewards = list(RewardItem.objects.active())
        rows = []
        for line in self.items.select_related("item_size__item__category", "item_size__size", "reward_item"):
            options = []
            if not line.reward_item_id:
                options = [
                    {"reward": r, "affordable": r.points_cost <= available, "needed": r.points_needed(available)}
                    for r in rewards
                    if r.is_eligible_for(line.item_size)
                ]
            if line.reward_item_id or options:
                rows.append({"line": line, "options": options})
        return rows

    def reward_blocker(self, account):
        """Why the rewards on this cart can't be used right now, or None."""
        lines = list(self.items.filter(reward_item__isnull=False).select_related("reward_item", "item_size__item"))
        if not lines:
            return None
        if account is None:
            return "Verify your phone to use rewards."
        for line in lines:
            if not line.reward_item.is_eligible_for(line.item_size):
                return f"{line.reward_item.name} can't be used on {line.item_size.item.name} anymore. Remove it."
        if sum(line.points_spent for line in lines) > account.points_balance:
            return "You don't have enough points for your rewards. Remove one to check out."
        return None

    def calculate_totals(self, tax_rate=None):
        """Subtotal, discount, tax (on subtotal minus discount, rounded to the cent), and total."""
        if tax_rate is None:
            tax_rate = StoreSettings.load().tax_rate
        subtotal = self.calculate_subtotal()
        discount = min(self.calculate_discount(), subtotal)
        tax = ((subtotal - discount) * tax_rate).quantize(CENT, rounding=ROUND_HALF_UP)
        return Totals(subtotal=subtotal, discount=discount, tax=tax, total=subtotal - discount + tax)


class OrderStatusChange(models.Model):
    """One step in an order's status history."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="status_changes")
    from_status = models.CharField(max_length=20, choices=Order.Status.choices)
    to_status = models.CharField(max_length=20, choices=Order.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=200, blank=True, help_text="Required when cancelling.")

    class Meta:
        ordering = ["changed_at", "pk"]

    def __str__(self):
        return f"#{self.order_id}: {self.from_status} → {self.to_status}"


class OrderItem(models.Model):
    """One line of an order: a menu item in one size, times a quantity."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    item_size = models.ForeignKey("menu.MenuItemSize", on_delete=models.PROTECT, related_name="order_items")
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, help_text="Snapshot of the price when placed."
    )
    reward_item = models.ForeignKey(
        "menu.RewardItem", on_delete=models.PROTECT, null=True, blank=True, related_name="order_items"
    )
    points_spent = models.PositiveIntegerField(default=0, help_text="Points this line's reward costs.")
    note = models.CharField(max_length=MAX_NOTE_LENGTH, blank=True, help_text="For the maker: light ice, nut allergy.")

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

    def assign_free_add_ins(self):
        """Mark which add-in units this line's reward makes free (all none without a reward).

        The cheapest units are free first, up to the reward's limit. Each pump counts as a unit. Add-ins from a
        required category (the base soda) never count.
        """
        rows = list(self.add_ins.select_related("add_in__category"))
        left = self.reward_item.free_add_ins if self.reward_item_id else 0
        free = dict.fromkeys((row.pk for row in rows), 0)
        countable = [row for row in rows if row.add_in.category.min_choices == 0]
        for row in sorted(countable, key=lambda row: (row.price_each(), row.pk)):
            free[row.pk] = min(row.quantity, left)
            left -= free[row.pk]
        for row in rows:
            if row.free_quantity != free[row.pk]:
                row.free_quantity = free[row.pk]
                row.save(update_fields=["free_quantity"])

    def discount(self):
        """What this line's reward takes off: the item's base price plus its free add-ins. A reward line is one unit."""
        if not self.reward_item_id:
            return Decimal("0.00")
        free_add_ins = sum((a.free_quantity * a.price_each() for a in self.add_ins.all()), Decimal("0.00"))
        return self.base_price() + free_add_ins

    def ensure_reward_quantity(self, quantity):
        if self.reward_item_id and quantity != 1:
            raise ValidationError("A reward covers one item. Remove the reward to order more of this one.")

    @transaction.atomic
    def apply_reward(self, reward, account, by):
        """Use `reward` on one unit of this cart line, paid with `account`'s points. Returns the reward line.

        The points are spent when the order is placed. A line with more than one unit is split, so the reward
        line has a quantity of 1. Replaces any reward already on the line.
        """
        self.order.ensure_cart()
        if account is None:
            raise ValidationError("Verify your phone to use rewards.")
        if not (by.is_employee_or_admin or (self.order.placed_by_id == by.pk and account.user_id == by.pk)):
            raise PermissionDenied
        if not reward.is_eligible_for(self.item_size):
            raise ValidationError(f"{reward.name} can't be used on {self.item_size.item.name}.")
        available = account.points_balance - (self.order.points_applied() - self.points_spent)
        if reward.points_cost > available:
            raise ValidationError(f"{reward.name} needs {reward.points_cost - available} more points.")
        line = self
        if self.quantity > 1:
            add_ins = self.add_in_quantities()
            self.quantity -= 1
            self.save(update_fields=["quantity"])
            line = self.order.items.create(item_size=self.item_size, quantity=1, note=self.note)
            line.replace_add_ins(add_ins)
        line.reward_item = reward
        line.points_spent = reward.points_cost
        line.save(update_fields=["reward_item", "points_spent"])
        line.assign_free_add_ins()
        return line

    @transaction.atomic
    def remove_reward(self):
        """Take the reward off this cart line: it's charged in full again."""
        self.order.ensure_cart()
        self.reward_item = None
        self.points_spent = 0
        self.save(update_fields=["reward_item", "points_spent"])
        self.assign_free_add_ins()

    def set_note(self, note):
        """Change only this cart line's note for the maker (at most 60 characters; blank removes it)."""
        self.order.ensure_cart()
        self.note = clean_note(note)
        self.save(update_fields=["note"])

    def set_quantity(self, quantity):
        """Change the quantity of a cart line. Buying more of an item re-checks that it can be ordered."""
        self.order.ensure_cart()
        validate_line_quantity(quantity)
        self.ensure_reward_quantity(quantity)
        if quantity > self.quantity:
            self.item_size.ensure_orderable()
            self.item_size.item.validate_add_ins(self.add_in_quantities())
        self.quantity = quantity
        self.save(update_fields=["quantity"])

    @transaction.atomic
    def change(self, item_size, quantity, add_ins=None, note=None):
        """Edit a cart line: another size of the same item, a new quantity, a new set of add-ins, and (unless
        `note` is None) a new note.

        A reward on the line is checked again: it's removed if the line no longer qualifies (returns the removed
        reward, else None), and its free add-ins are worked out again.
        """
        add_ins = add_ins or {}
        self.order.ensure_cart()
        if item_size.item_id != self.item_size.item_id:
            raise ValidationError("Pick a size of the same item.")
        validate_line_quantity(quantity)
        self.ensure_reward_quantity(quantity)
        if note is not None:
            self.note = clean_note(note)
        item_size.ensure_orderable()
        item_size.item.validate_add_ins(add_ins)
        self.item_size = item_size
        self.quantity = quantity
        self.save(update_fields=["item_size", "quantity", "note"])
        self.replace_add_ins(add_ins)
        removed = None
        if self.reward_item_id and not self.reward_item.is_eligible_for(item_size):
            removed = self.reward_item
            self.remove_reward()
        else:
            self.assign_free_add_ins()
        return removed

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
    def free_label(self):
        """'(free)' when every unit is free, '(1 free)' when some are, else ''."""
        if not self.free_quantity:
            return ""
        return "(free)" if self.free_quantity == self.quantity else f"({self.free_quantity} free)"

    @property
    def display_name(self):
        return self.name or self.add_in.name

    def price_each(self):
        """The snapshotted price once placed; the add-in's current price while in a cart."""
        return self.unit_price if self.unit_price is not None else self.add_in.price

    def total(self):
        return self.price_each() * self.quantity


@dataclass(frozen=True)
class Urgency:
    level: str  # normal, amber, or red
    label: str  # "due in 5 min", "3 min late", "waiting 7 min"


@dataclass(frozen=True)
class Totals:
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    total: Decimal


class StoreSettings(models.Model):
    """Shop-wide settings. A single row (pk=1); use StoreSettings.load()."""

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0.0825"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("0.2"))],
        help_text="As a fraction: 0.0825 is 8.25%.",
    )
    min_lead_minutes = models.PositiveSmallIntegerField(
        default=15, help_text="The earliest pickup is at least this many minutes from now."
    )
    upcoming_window_minutes = models.PositiveSmallIntegerField(
        default=30, help_text="Placed orders due later than this sit in the board's Upcoming lane."
    )
    default_slot_capacity = models.PositiveSmallIntegerField(
        default=4, help_text="Orders per 15-minute slot when store hours don't set one."
    )

    class Meta:
        verbose_name = verbose_name_plural = "store settings"

    def __str__(self):
        return "Store settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        settings_row, _created = cls.objects.get_or_create(pk=1)
        return settings_row


def _on_slot_boundary(value):
    return value.second == 0 and value.microsecond == 0 and value.minute % SLOT_MINUTES == 0


class StoreHours(models.Model):
    """Regular opening hours for one day of the week. A day with no row is closed."""

    class Day(models.IntegerChoices):  # matches date.weekday()
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    day_of_week = models.PositiveSmallIntegerField(choices=Day.choices, unique=True)
    open_time = models.TimeField()
    close_time = models.TimeField()
    max_orders_per_slot = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Blank uses the default slot capacity from store settings."
    )

    class Meta:
        ordering = ["day_of_week"]
        verbose_name_plural = "store hours"

    def __str__(self):
        return f"{self.get_day_of_week_display()} {self.open_time:%H:%M}–{self.close_time:%H:%M}"

    def clean(self):
        if self.open_time and self.close_time:
            if self.close_time <= self.open_time:
                raise ValidationError("Closing time must be after opening time.")
            if not (_on_slot_boundary(self.open_time) and _on_slot_boundary(self.close_time)):
                raise ValidationError(f"Times must be on a {SLOT_MINUTES}-minute boundary (for example 7:00 or 7:15).")


class SlotOverride(models.Model):
    """Changes pickup capacity for a time window on one date: extra capacity, less, or closed (0).

    Slots inside the window use max_orders instead of the store hours, even outside regular hours.
    """

    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    max_orders = models.PositiveSmallIntegerField(help_text="Orders per 15-minute slot. 0 closes the window.")
    reason = models.CharField(max_length=120)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="slot_overrides"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "start_time"]

    def __str__(self):
        return f"{self.date} {self.start_time:%H:%M}–{self.end_time:%H:%M}: {self.max_orders} ({self.reason})"

    def clean(self):
        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                raise ValidationError("End time must be after start time.")
            if not (_on_slot_boundary(self.start_time) and _on_slot_boundary(self.end_time)):
                raise ValidationError(f"Times must be on a {SLOT_MINUTES}-minute boundary (for example 7:00 or 7:15).")
        if self.date and self.start_time and self.end_time:
            overlapping = SlotOverride.objects.filter(
                date=self.date, start_time__lt=self.end_time, end_time__gt=self.start_time
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError("This overlaps another override on the same date.")

    def booked_orders(self):
        """Orders already booked in this window. An override never changes them: they're kept as they are."""
        tz = timezone.get_current_timezone()
        return Order.objects.filter(
            status__in=Order.BOOKED_STATUSES,
            pickup_time__gte=datetime.combine(self.date, self.start_time, tzinfo=tz),
            pickup_time__lt=datetime.combine(self.date, self.end_time, tzinfo=tz),
        )
