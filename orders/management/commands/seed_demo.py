"""Seed a demo shop. Extended in each plan phase; safe to run more than once."""

from datetime import time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import PointsTransaction, RewardsAccount, User
from menu.models import AddIn, AddInCategory, MenuCategory, MenuItem, MenuItemSize, RewardItem, Size
from menu.tests.factories import (
    AddInCategoryFactory,
    AddInFactory,
    MenuCategoryFactory,
    MenuItemFactory,
    MenuItemSizeFactory,
    SizeFactory,
)
from orders.models import SLOT_MINUTES, Order, OrderStatusChange, SlotOverride, StoreHours, StoreSettings
from orders.services import cancel_order
from orders.slots import local_now
from payments.models import GiftCard, GiftCardTransaction, Payment, normalize_gift_card_code

DRINK_SIZES = ["Small", "Medium", "Large"]

# Store hours by weekday (0 = Monday): (open, close). Every day is open so the demo works any day.
STORE_HOURS = {day: (time(7), time(21)) for day in range(6)} | {6: (time(10), time(18))}
DEMO_OVERRIDE_REASON = "Early close: staff training"

# (username, role, first name, last name, phone or None). Logins use DEMO_PASSWORD from .env.
DEMO_USERS = [
    ("admin", User.Role.ADMIN, "Avery", "Admin", None),
    ("employee", User.Role.EMPLOYEE, "Emery", "Employee", None),
    ("customer", User.Role.CUSTOMER, "Casey", "Customer", "8065550100"),
]
DEMO_CUSTOMER_POINTS = 25

# A walk-in who earned points at the counter but has no online account yet. Sign up with this
# phone number to see the points carry over.
WALK_IN_PHONE = "8065550199"
WALK_IN_POINTS = 60
WALK_IN_NAME = "Riley Walker"  # shown on the POS when staff look the phone up

# An unclaimed gift card: add this code at checkout to claim it and pay for the demo cart.
DEMO_GIFT_CARD_CODE = "DEMO-2026-GIFT-0050"
DEMO_GIFT_CARD_BALANCE = Decimal("50.00")

# A small unclaimed card for the POS: apply it by code at the counter, then take cash or the terminal for the rest.
COUNTER_GIFT_CARD_CODE = "DEMO-COUN-TERC-ARD5"
COUNTER_GIFT_CARD_BALANCE = Decimal("5.00")

# Pays for today's seeded online orders, so staff can cancel them in the demo and see real refunds (a made-up
# card charge can't be refunded through the processor). Owned by no one, so it never shows in a wallet.
# Saved in the demo customer's wallet, partly spent: shows balance, history, and "Give away" on /account/.
WALLET_GIFT_CARD_CODE = "DEMO-WALL-ETCA-RD25"
WALLET_GIFT_CARD_BALANCE = Decimal("25.00")
WALLET_GIFT_CARD_SPENT = Decimal("7.75")

HOUSE_GIFT_CARD_CODE = "DEMO-HOUS-EORD-ERS1"
HOUSE_GIFT_CARD_BALANCE = Decimal("1000.00")

# The demo customer starts with this in their cart: (item, size, quantity, {add-in: quantity}).
DEMO_CART = [
    ("Cherry Limeade", "Medium", 2, {"Vanilla": 2}),
    ("Build Your Own Soda", "Large", 1, {"Cola": 1, "Coconut": 1, "Lime": 1, "Coconut Cream": 1}),
    ("Sugar Cookie", "Regular", 1, {}),
]

# Regulars who order online but have no demo login: (username, first name, last name, phone).
BOARD_CUSTOMERS = [
    ("maya", "Maya", "Lopez", "8065550111"),
    ("sam", "Sam", "Lee", "8065550112"),
    ("jordan", "Jordan", "Kim", "8065550113"),
    ("riley", "Riley", "Park", "8065550114"),
]

# Today's orders on the staff board: (regular's username, or a walk-in's name; status; minutes since placed;
# pickup in 15-minute slots from the next slot, None for walk-ins; lines as in DEMO_CART).
# The walk-in "Alex" uses the walk-in rewards account, so Find works by phone (806-555-0199).
# Urgency on the board: Alex waits 7 min (amber); Casey 14 min (red); Sam's preparing order is late (red);
# Taylor has sat in Ready ~15 min (red); Riley's later order and Maya's tomorrow order wait in Upcoming.
# "customer" is the demo login: their order shows live on the Orders page as staff move it along.
BOARD_ORDERS = [
    ("customer", Order.Status.PLACED, 3, 1, [("Cherry Limeade", "Medium", 1, {"Vanilla": 1})]),
    ("maya", Order.Status.PLACED, 1, 1, [("Strawberry Dream", "Medium", 1, {}), ("Sugar Cookie", "Regular", 1, {})]),
    ("sam", Order.Status.PLACED, 4, 1, [("Root Beer Float", "Large", 1, {})]),
    ("riley", Order.Status.PLACED, 6, 5, [("Cherry Limeade", "Large", 1, {})]),
    ("maya", Order.Status.PLACED, 10, 96, [("Orange Cream Float", "Medium", 1, {})]),
    ("jordan", Order.Status.PREPARING, 12, 0, [("Dirty Dr. Fizz", "Large", 2, {"Vanilla": 2})]),
    ("sam", Order.Status.PREPARING, 25, -1, [("Sugar Cookie", "Regular", 3, {})]),
    ("Casey", Order.Status.PREPARING, 14, None, [("Root Beer Float", "Medium", 1, {}, "light ice")]),
    (
        "Alex",
        Order.Status.PREPARING,
        7,
        None,
        [("Cherry Limeade", "Small", 1, {}, "no straw"), ("Pretzel Bites", "Regular", 1, {})],
    ),
    (
        "riley",
        Order.Status.READY,
        18,
        -1,
        [("Build Your Own Soda", "Medium", 1, {"Root Beer": 1, "Vanilla": 1, "Vanilla Cream": 1})],
    ),
    ("Taylor", Order.Status.READY, 25, None, [("Chocolate Chip Cookie", "Regular", 2, {})]),
]

# Orders from earlier today that are already finished, so today has every status (history page, "Today" filter):
# (regular's username or a walk-in's name, minutes since placed, cancel reason or "" for picked up, lines).
TODAY_FINISHED = [
    ("jordan", 150, "", [("Strawberry Dream", "Small", 1, {"Vanilla": 1})]),
    ("Quinn", 110, "", [("Root Beer Float", "Large", 1, {}), ("Sugar Cookie", "Regular", 1, {})]),
    ("riley", 80, "Customer called: can't make it today.", [("Blue Lagoon", "Medium", 1, {})]),
]

# The demo customer's past orders, all picked up: (days ago, hour placed, rung up in store, lines as in DEMO_CART).
# Twelve fill more than one page of the Orders page. In-store ones were linked to their rewards account by phone.
CUSTOMER_HISTORY = [
    (1, 15, False, [("Strawberry Dream", "Large", 1, {})]),
    (2, 8, False, [("Rebel Rush", "Medium", 1, {"Blue Raspberry": 1})]),
    (3, 12, True, [("Root Beer Float", "Medium", 1, {}), ("Sugar Cookie", "Regular", 2, {})]),
    (5, 16, False, [("Cherry Limeade", "Large", 1, {"Fresh Lime Wedge": 1})]),
    (6, 9, False, [("Dirty Dr. Fizz", "Medium", 1, {})]),
    (8, 14, False, [("Build Your Own Soda", "Large", 1, {"Cream Soda": 1, "Cherry": 2})]),
    (9, 11, True, [("Tropical Refresher", "Small", 1, {})]),
    (11, 17, False, [("Blue Lagoon", "Medium", 2, {})]),
    (13, 10, False, [("Orange Cream Float", "Large", 1, {})]),
    (15, 13, False, [("Coconut Cove", "Small", 1, {}), ("Pretzel Bites", "Regular", 1, {})]),
    (18, 15, False, [("Cherry Limeade", "Medium", 1, {})]),
    (21, 8, False, [("Chocolate Chip Cookie", "Regular", 3, {})]),
]

# Past orders from the regulars and walk-ins, for the staff order history: (regular's username or a walk-in's
# name, days ago, hour placed, cancel reason or "" for picked up, lines as in DEMO_CART).
STAFF_HISTORY = [
    ("maya", 1, 9, "", [("Strawberry Dream", "Large", 1, {})]),
    ("Casey", 1, 13, "", [("Root Beer Float", "Medium", 1, {}), ("Sugar Cookie", "Regular", 1, {})]),
    ("sam", 2, 16, "Customer called to cancel.", [("Cherry Limeade", "Large", 2, {})]),
    ("Jamie", 2, 11, "", [("Tropical Refresher", "Medium", 1, {})]),
    ("jordan", 3, 8, "", [("Dirty Dr. Fizz", "Medium", 1, {"Vanilla": 1})]),
    ("Morgan", 4, 15, "Rang up the wrong drink.", [("Blue Lagoon", "Small", 1, {})]),
    ("riley", 5, 12, "", [("Coconut Cove", "Large", 1, {}), ("Pretzel Bites", "Regular", 1, {})]),
    ("maya", 6, 17, "", [("Orange Cream Float", "Medium", 1, {})]),
]

# A cancelled order in the demo customer's history, refunded by the cancel service: (days ago, hour, lines, reason).
CANCELLED_HISTORY = (4, 13, [("Cherry Limeade", "Medium", 1, {})], "Out of cherry syrup, sorry!")

DRINK_CATEGORIES = ["Signature Sodas", "Floats & Shakes", "Energy & Refreshers", "Build Your Own"]

# (name, description, points cost, eligible categories, size or None for any). The demo customer can afford
# the first two and is part-way to the third; the walk-in (60 points) can afford the first two.
REWARD_ITEMS = [
    ("Free Treat", "Any cookie or snack from the Treats menu.", 25, ["Treats"], None),
    ("Free Medium Drink", "Any medium drink, with up to 3 add-ins free.", 50, DRINK_CATEGORIES, "Medium"),
    ("Free Large Drink", "Any large drink, with up to 3 add-ins free.", 100, DRINK_CATEGORIES, "Large"),
]

# (category, min choices, max choices or None, [(add-in, price, sold out)]). Bases: exactly one, on Build Your Own.
ADD_INS = [
    (
        "Bases",
        1,
        1,
        [
            ("Cola", "0.00", False),
            ("Lemon-Lime", "0.00", False),
            ("Root Beer", "0.00", False),
            ("Cream Soda", "0.00", False),
            ("Sparkling Water", "0.00", False),
        ],
    ),
    (
        "Flavors",
        0,
        None,
        [
            ("Vanilla", "0.50", False),
            ("Coconut", "0.50", False),
            ("Strawberry", "0.50", False),
            ("Cherry", "0.50", False),
            ("Lime", "0.50", False),
            ("Blue Raspberry", "0.50", False),
            ("Mango", "0.50", False),
            ("Peach", "0.50", True),
        ],
    ),
    ("Creams", 0, None, [("Coconut Cream", "0.75", False), ("Vanilla Cream", "0.75", False)]),
    ("Extras", 0, None, [("Fresh Lime Wedge", "0.25", False), ("Gummy Bears", "0.60", False)]),
]

# Which add-in categories each menu category allows. Treats take none.
ALLOWED_ADD_INS = {
    "Signature Sodas": ["Flavors", "Creams", "Extras"],
    "Floats & Shakes": ["Flavors"],
    "Energy & Refreshers": ["Flavors", "Extras"],
    "Build Your Own": ["Bases", "Flavors", "Creams", "Extras"],
}

# (category, [(name, description, prices by size, sold out, popular)]). Drinks list Small/Medium/Large prices;
# food (has_sizes off) has a single price in the hidden one size, "Regular".
MENU = [
    (
        "Signature Sodas",
        [
            ("Dirty Dr. Fizz", "Cola with coconut cream and a squeeze of lime.", ["3.25", "3.95", "4.65"], False, True),
            (
                "Strawberry Dream",
                "Lemon-lime soda with strawberry and vanilla cream.",
                ["3.25", "3.95", "4.65"],
                False,
                True,
            ),
            ("Coconut Cove", "Citrus soda with coconut and pineapple.", ["3.25", "3.95", "4.65"], False, False),
            (
                "Peach Sunrise",
                "Lemon-lime soda with peach and a splash of grenadine.",
                ["3.25", "3.95", "4.65"],
                True,
                False,
            ),
            ("Cherry Limeade", "Sparkling limeade with cherry and fresh lime.", ["2.95", "3.65", "4.35"], False, True),
            (
                "Blue Lagoon",
                "Lemon-lime soda with blue raspberry and coconut cream.",
                ["3.25", "3.95", "4.65"],
                False,
                False,
            ),
        ],
    ),
    (
        "Floats & Shakes",
        [
            (
                "Root Beer Float",
                "Classic root beer with a scoop of vanilla ice cream.",
                ["4.25", "4.95", "5.65"],
                False,
                True,
            ),
            ("Orange Cream Float", "Orange soda with vanilla ice cream.", ["4.25", "4.95", "5.65"], False, False),
            ("Cookie Butter Shake", "Vanilla shake blended with cookie butter.", ["4.95", "5.75", "6.45"], True, False),
        ],
    ),
    (
        "Energy & Refreshers",
        [
            ("Rebel Rush", "Energy drink with blue raspberry and coconut.", ["3.75", "4.45", "5.15"], False, False),
            (
                "Tropical Refresher",
                "Mango and passion fruit over sparkling water.",
                ["3.45", "4.15", "4.85"],
                False,
                False,
            ),
        ],
    ),
    (
        "Build Your Own",
        [
            (
                "Build Your Own Soda",
                "Pick a base soda and any flavors you like.",
                ["2.75", "3.45", "4.15"],
                False,
                False,
            ),
        ],
    ),
    (
        "Treats",
        [
            ("Sugar Cookie", "Soft-baked sugar cookie with pink frosting.", ["2.50"], False, True),
            ("Chocolate Chip Cookie", "Warm chocolate chip cookie.", ["2.50"], False, False),
            ("Lemon Cookie", "Chilled lemon cookie with a sweet glaze.", ["2.75"], True, False),
            ("Pretzel Bites", "Soft pretzel bites with cheese sauce.", ["4.25"], False, False),
        ],
    ),
]


class Command(BaseCommand):
    help = "Seed a demo shop: menu with add-ins, store hours, demo logins, rewards accounts, and a gift card."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the demo data before seeding.")

    @transaction.atomic
    def handle(self, *args, reset=False, **options):
        if reset:
            PointsTransaction.objects.all().delete()  # earn rows point at orders
            GiftCardTransaction.objects.all().delete()
            Payment.objects.all().delete()
            Order.all_objects.all().delete()  # cascades to order lines and status changes
            GiftCard.objects.all().delete()
            self.stdout.write("Cleared orders, carts, payments, and gift cards.")
            SlotOverride.objects.all().delete()
            StoreHours.objects.all().delete()
            StoreSettings.objects.all().delete()
            self.stdout.write("Cleared store hours, slot overrides, and settings.")
            RewardsAccount.objects.all().delete()
            usernames = [u[0] for u in DEMO_USERS] + [c[0] for c in BOARD_CUSTOMERS]
            User.objects.filter(username__in=usernames).delete()
            self.stdout.write("Cleared demo logins and rewards accounts.")
            RewardItem.objects.all().delete()
            MenuItem.objects.all().delete()  # cascades to item sizes
            AddIn.objects.all().delete()
            AddInCategory.objects.all().delete()
            Size.objects.all().delete()
            MenuCategory.objects.all().delete()
            self.stdout.write("Cleared menu data.")

        self.seed_menu()
        self.stdout.write(
            self.style.SUCCESS(f"Seeded {MenuItem.objects.count()} menu items and {AddIn.objects.count()} add-ins.")
        )
        self.seed_reward_items()
        self.seed_store()
        self.seed_users()
        self.seed_rewards_account(WALK_IN_PHONE, WALK_IN_POINTS, name=WALK_IN_NAME)
        self.stdout.write(
            self.style.SUCCESS(f"Walk-in rewards account {WALK_IN_PHONE} ({WALK_IN_NAME}) has {WALK_IN_POINTS} points.")
        )
        self.seed_gift_card()
        self.seed_customer_history()
        self.seed_staff_history()
        self.seed_board_orders()

    def seed_reward_items(self):
        """Rewards customers can redeem points for, once each."""
        for name, description, cost, category_names, size_name in REWARD_ITEMS:
            reward, created = RewardItem.objects.get_or_create(
                name=name,
                defaults={
                    "description": description,
                    "points_cost": cost,
                    "size": Size.objects.get(name=size_name) if size_name else None,
                },
            )
            if created:
                reward.eligible_categories.set(MenuCategory.objects.filter(name__in=category_names))
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(REWARD_ITEMS)} reward items."))

    def seed_gift_card(self):
        """An unclaimed gift card with enough balance for the demo cart, and a small one for the POS, once each."""
        for code, balance, where in (
            (DEMO_GIFT_CARD_CODE, DEMO_GIFT_CARD_BALANCE, "add it at checkout"),
            (COUNTER_GIFT_CARD_CODE, COUNTER_GIFT_CARD_BALANCE, "apply it on the POS, then pay the rest"),
        ):
            card = GiftCard.objects.filter(code=normalize_gift_card_code(code)).first()
            if card is None:
                card = GiftCard.issue(balance, code=code)
            self.stdout.write(
                self.style.SUCCESS(f"Unclaimed gift card {card.display_code} has ${card.balance} ({where}).")
            )

    def seed_wallet_gift_card(self, account):
        """A partly used gift card saved to the demo customer's account, once."""
        card = GiftCard.objects.filter(code=normalize_gift_card_code(WALLET_GIFT_CARD_CODE)).first()
        if card is None:
            card = GiftCard.issue(WALLET_GIFT_CARD_BALANCE, code=WALLET_GIFT_CARD_CODE, owner=account)
            card.redeem(WALLET_GIFT_CARD_SPENT)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo customer's saved gift card {card.display_code} has ${card.balance} (see Account)."
            )
        )

    def house_gift_card(self):
        """The unowned card that pays for seeded online orders, issued once."""
        card = GiftCard.objects.filter(code=normalize_gift_card_code(HOUSE_GIFT_CARD_CODE)).first()
        return card or GiftCard.issue(HOUSE_GIFT_CARD_BALANCE, code=HOUSE_GIFT_CARD_CODE)

    def seed_board_orders(self):
        """Today's orders in every status (board columns plus a few finished), once a day.

        Needs the demo employee (DEMO_PASSWORD).
        """
        employee = User.objects.filter(username="employee").first()
        if employee is None:
            return
        now = local_now()
        regulars = [c[0] for c in BOARD_CUSTOMERS]
        if Order.objects.filter(placed_by__username__in=regulars, created_at__date=now.date()).exists():
            return  # already seeded today; real orders placed today don't count
        self.seed_regulars()
        start_of_day = now.replace(hour=0, minute=1, second=0, microsecond=0)
        for who, minutes_ago, reason, lines in TODAY_FINISHED:
            placed_at = max(now - timedelta(minutes=minutes_ago), start_of_day)  # stays today just after midnight
            pickup = placed_at + timedelta(minutes=20) if who in regulars else None
            status = Order.Status.CANCELLED if reason else Order.Status.PICKED_UP
            self.seed_board_order(who, status, placed_at, pickup, lines, employee, cancel_reason=reason)
        next_slot = now.replace(second=0, microsecond=0) + timedelta(minutes=-now.minute % SLOT_MINUTES)
        for who, status, minutes_ago, slots_ahead, lines in BOARD_ORDERS:
            pickup = None if slots_ahead is None else next_slot + timedelta(minutes=SLOT_MINUTES * slots_ahead)
            self.seed_board_order(who, status, now - timedelta(minutes=minutes_ago), pickup, lines, employee)
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(BOARD_ORDERS)} of today's orders on the staff board "
                f"and {len(TODAY_FINISHED)} finished earlier today."
            )
        )

    def seed_regulars(self):
        """The online regulars (no demo login) and their rewards accounts, once."""
        for username, first, last, phone in BOARD_CUSTOMERS:
            user, created = User.objects.get_or_create(
                username=username, defaults={"first_name": first, "last_name": last, "phone": phone}
            )
            if created:
                user.set_unusable_password()  # a regular in the demo data, not a login
                user.phone_verified_at = timezone.now()
                user.save()
            RewardsAccount.objects.get_or_create(phone=phone, defaults={"user": user})

    def seed_staff_history(self):
        """A week of past orders from the regulars and walk-ins, once. Needs the demo employee (DEMO_PASSWORD)."""
        employee = User.objects.filter(username="employee").first()
        if employee is None:
            return
        today = local_now().date()
        regulars = [c[0] for c in BOARD_CUSTOMERS]
        if Order.objects.filter(placed_by__username__in=regulars, created_at__date__lt=today).exists():
            return
        self.seed_regulars()
        now = local_now()
        for who, days_ago, hour, reason, lines in sorted(STAFF_HISTORY, key=lambda e: (-e[1], e[2])):  # oldest first
            placed_at = (now - timedelta(days=days_ago)).replace(hour=hour, minute=25, second=0, microsecond=0)
            pickup = placed_at + timedelta(minutes=20) if who in regulars else None
            status = Order.Status.CANCELLED if reason else Order.Status.PICKED_UP
            self.seed_board_order(who, status, placed_at, pickup, lines, employee, cancel_reason=reason)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(STAFF_HISTORY)} past orders for the staff order history."))

    def seed_customer_history(self):
        """The demo customer's past orders, once. Needs the demo logins (DEMO_PASSWORD)."""
        employee = User.objects.filter(username="employee").first()
        customer = User.objects.filter(username="customer").first()
        if employee is None or customer is None:
            return
        today = local_now().date()
        if Order.objects.filter(placed_by=customer, created_at__date__lt=today).exists():
            return
        now = local_now()
        days_ago, hour, lines, reason = CANCELLED_HISTORY
        entries = [(*entry, "") for entry in CUSTOMER_HISTORY] + [(days_ago, hour, False, lines, reason)]
        for days_ago, hour, in_store, lines, reason in sorted(entries, key=lambda e: -e[0]):  # oldest first
            placed_at = (now - timedelta(days=days_ago)).replace(hour=hour, minute=10, second=0, microsecond=0)
            pickup = None if in_store else placed_at + timedelta(minutes=20)
            who = customer.get_full_name() if in_store else "customer"
            status = Order.Status.CANCELLED if reason else Order.Status.PICKED_UP
            self.seed_board_order(
                who, status, placed_at, pickup, lines, employee, account=customer.rewards_account, cancel_reason=reason
            )
        self.stdout.write(
            self.style.SUCCESS(f"Seeded {len(entries)} past orders (one cancelled) for the demo customer.")
        )

    def seed_board_order(self, who, status, placed_at, pickup, lines, employee, account=None, cancel_reason=""):
        """Build an order as checkout or the counter would, move it along its statuses, then backdate its times.

        `who` is a username (an online order) or a walk-in's name (rung up by the employee, linked to `account`).
        Online orders that aren't finished are paid with the house gift card, so they can be cancelled for real;
        a `cancelled` order is cancelled through the cancel service with `cancel_reason`.
        """
        customer = User.objects.filter(username=who).first()
        if customer:
            placed_by, account, name = customer, customer.rewards_account, customer.get_full_name()
            order_type, first_status = Order.Type.ONLINE, Order.Status.PLACED
        else:  # a walk-in rung up by the employee
            placed_by, name = employee, who
            if account is None and who == "Alex":
                account = RewardsAccount.objects.get(phone=WALK_IN_PHONE)
            order_type, first_status = Order.Type.IN_STORE, Order.Status.PREPARING
        # Created straight in its first status (recorded below as a change from cart): the demo customer keeps
        # a saved cart, and the one-cart-per-user constraint forbids building this order as a second one.
        order = Order.all_objects.create(
            placed_by=placed_by,
            order_type=order_type,
            customer_name=name,
            rewards_account=account,
            pickup_time=pickup,
            status=first_status,
        )
        # Written directly, not with add_item: these were ordered earlier in the shift, so an item staff have
        # since marked sold out still belongs on them.
        for item_name, size_name, quantity, add_in_names, *note in lines:  # an optional fifth value is a line note
            line = order.items.create(
                item_size=MenuItemSize.objects.get(item__name=item_name, size__name=size_name),
                quantity=quantity,
                note=note[0] if note else "",
            )
            line.replace_add_ins({AddIn.objects.get(name=n): qty for n, qty in add_in_names.items()})
        order.snapshot_prices()
        totals = order.calculate_totals()
        order.subtotal, order.discount_total, order.tax, order.total = (
            totals.subtotal,
            totals.discount,
            totals.tax,
            totals.total,
        )
        order.save()
        if order_type == Order.Type.ONLINE and status != Order.Status.PICKED_UP:
            house = self.house_gift_card()
            payment = Payment.objects.create(
                order=order, method=Payment.Method.GIFT_CARD, amount=totals.total, gift_card=house
            )
            house.redeem(totals.total, payment)
        elif order_type == Order.Type.ONLINE:
            Payment.objects.create(
                order=order,
                method=Payment.Method.STRIPE_CARD,
                amount=totals.total,
                card_last4="4242",
                processor_id=f"seed_{order.pk}",
            )
        else:
            Payment.objects.create(order=order, method=Payment.Method.CASH, amount=totals.total)
        OrderStatusChange.objects.create(
            order=order, from_status=Order.Status.CART, to_status=first_status, changed_by=placed_by
        )
        if status == Order.Status.CANCELLED:
            cancel_order(order.pk, by=employee, reason=cancel_reason)
            order.refresh_from_db()
        while order.status != status:
            order.advance(by=employee)

        # Spread the status changes over at most 30 minutes after placing, so the timeline reads like a real shift.
        Order.all_objects.filter(pk=order.pk).update(created_at=placed_at)
        changes = list(order.status_changes.all())
        span = min(local_now() - placed_at, timedelta(minutes=30))
        for i, change in enumerate(changes):
            change.changed_at = placed_at + span * i / (len(changes) + 0.5)
            change.save(update_fields=["changed_at"])

    def seed_store(self):
        """Store settings (defaults: 8.25% tax, 15-minute lead time) and opening hours, once."""
        settings_row = StoreSettings.load()
        for day, (open_time, close_time) in STORE_HOURS.items():
            StoreHours.objects.get_or_create(
                day_of_week=day, defaults={"open_time": open_time, "close_time": close_time}
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Store hours set for 7 days; {settings_row.default_slot_capacity} orders per 15-minute slot."
            )
        )
        self.seed_slot_override()

    def seed_slot_override(self):
        """An early close tomorrow, so /manage/slot-overrides/ has an example. Once per date."""
        tomorrow = local_now().date() + timedelta(days=1)
        close = STORE_HOURS[tomorrow.weekday()][1]
        start = time(close.hour - 1, close.minute)
        if SlotOverride.objects.filter(date=tomorrow, start_time__lt=close, end_time__gt=start).exists():
            return
        override = SlotOverride(
            date=tomorrow, start_time=start, end_time=close, max_orders=0, reason=DEMO_OVERRIDE_REASON
        )
        override.full_clean()
        override.save()
        self.stdout.write(self.style.SUCCESS(f"Tomorrow closes an hour early ({start:%H:%M}): {DEMO_OVERRIDE_REASON}."))

    def seed_users(self):
        password = settings.DEMO_PASSWORD
        if not password:
            self.stdout.write(self.style.WARNING("DEMO_PASSWORD is not set in .env; skipping demo logins."))
            return
        for username, role, first, last, phone in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"role": role, "first_name": first, "last_name": last, "email": f"{username}@example.com"},
            )
            if created:
                user.set_password(password)
                if phone:
                    user.phone = phone
                    user.phone_verified_at = timezone.now()
                user.save()
            if phone:
                account = self.seed_rewards_account(phone, DEMO_CUSTOMER_POINTS)
                if account.user_id is None:
                    account.user = user
                    account.save(update_fields=["user"])
            if role == User.Role.CUSTOMER:
                self.seed_cart(user)
                self.seed_wallet_gift_card(user.rewards_account)
        self.stdout.write(
            self.style.SUCCESS(f"Demo logins: {', '.join(u[0] for u in DEMO_USERS)} (password from .env).")
        )

    def seed_cart(self, user):
        """Give the demo customer a saved cart, once (an emptied cart stays empty on rerun)."""
        cart, created = Order.all_objects.get_or_create(placed_by=user, status=Order.Status.CART)
        if not created:
            return
        for item_name, size_name, quantity, add_in_names in DEMO_CART:
            add_ins = {AddIn.objects.get(name=name): qty for name, qty in add_in_names.items()}
            cart.add_item(MenuItemSize.objects.get(item__name=item_name, size__name=size_name), quantity, add_ins)

    def seed_rewards_account(self, phone, points, name=""):
        """Create a rewards account with starting points (written through the ledger) once."""
        account, created = RewardsAccount.objects.get_or_create(phone=phone, defaults={"name": name})
        if created:
            account.add_points(points, PointsTransaction.Kind.ADJUST)
        return account

    def seed_add_ins(self):
        """Add-in categories and add-ins, keyed by category name."""
        categories = {}
        for cat_order, (cat_name, min_choices, max_choices, add_ins) in enumerate(ADD_INS):
            category = AddInCategoryFactory(
                name=cat_name, display_order=cat_order, min_choices=min_choices, max_choices=max_choices
            )
            categories[cat_name] = category
            for order, (name, price, sold_out) in enumerate(add_ins):
                AddInFactory(
                    category=category, name=name, price=Decimal(price), display_order=order, is_sold_out=sold_out
                )
        return categories

    def seed_menu(self):
        add_in_categories = self.seed_add_ins()
        sizes = {name: SizeFactory(name=name, display_order=i) for i, name in enumerate(DRINK_SIZES)}
        sizes["Regular"] = SizeFactory(name="Regular", display_order=len(DRINK_SIZES), is_one_size=True)

        for cat_order, (cat_name, items) in enumerate(MENU):
            category = MenuCategoryFactory(name=cat_name, display_order=cat_order)
            for item_order, (name, description, prices, sold_out, popular) in enumerate(items):
                has_sizes = len(prices) == len(DRINK_SIZES)
                item = MenuItemFactory(
                    has_sizes=has_sizes,
                    name=name,
                    category=category,
                    description=description,
                    display_order=item_order,
                    is_sold_out=sold_out,
                    is_popular=popular,
                )
                item.allowed_add_in_categories.set(
                    [add_in_categories[name] for name in ALLOWED_ADD_INS.get(cat_name, [])]
                )
                size_names = DRINK_SIZES if has_sizes else ["Regular"]
                for size_name, price in zip(size_names, prices, strict=True):
                    MenuItemSizeFactory(item=item, size=sizes[size_name], price=Decimal(price))
