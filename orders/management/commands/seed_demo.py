"""Seed a demo shop. Extended in each plan phase; safe to run more than once."""

from datetime import time
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import PointsTransaction, RewardsAccount, User
from menu.models import AddIn, AddInCategory, MenuCategory, MenuItem, MenuItemSize, Size
from menu.tests.factories import (
    AddInCategoryFactory,
    AddInFactory,
    MenuCategoryFactory,
    MenuItemFactory,
    MenuItemSizeFactory,
    SizeFactory,
)
from orders.models import Order, SlotOverride, StoreHours, StoreSettings
from payments.models import GiftCard, GiftCardTransaction, Payment, normalize_gift_card_code

DRINK_SIZES = ["Small", "Medium", "Large"]

# Store hours by weekday (0 = Monday): (open, close). Every day is open so the demo works any day.
STORE_HOURS = {day: (time(7), time(21)) for day in range(6)} | {6: (time(10), time(18))}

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

# An unclaimed gift card: add this code at checkout to claim it and pay for the demo cart.
DEMO_GIFT_CARD_CODE = "DEMO-2026-GIFT-0050"
DEMO_GIFT_CARD_BALANCE = Decimal("50.00")

# The demo customer starts with this in their cart: (item, size, quantity, {add-in: quantity}).
DEMO_CART = [
    ("Cherry Limeade", "Medium", 2, {"Vanilla": 2}),
    ("Build Your Own Soda", "Large", 1, {"Cola": 1, "Coconut": 1, "Lime": 1, "Coconut Cream": 1}),
    ("Sugar Cookie", "Regular", 1, {}),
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
# food has a single "Regular" price.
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
            GiftCardTransaction.objects.all().delete()
            Payment.objects.all().delete()
            Order.all_objects.all().delete()  # cascades to order lines and status changes
            GiftCard.objects.all().delete()
            self.stdout.write("Cleared orders, carts, payments, and gift cards.")
            SlotOverride.objects.all().delete()
            StoreHours.objects.all().delete()
            StoreSettings.objects.all().delete()
            self.stdout.write("Cleared store hours, slot overrides, and settings.")
            PointsTransaction.objects.all().delete()
            RewardsAccount.objects.all().delete()
            User.objects.filter(username__in=[u[0] for u in DEMO_USERS]).delete()
            self.stdout.write("Cleared demo logins and rewards accounts.")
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
        self.seed_store()
        self.seed_users()
        self.seed_rewards_account(WALK_IN_PHONE, WALK_IN_POINTS)
        self.stdout.write(self.style.SUCCESS(f"Walk-in rewards account {WALK_IN_PHONE} has {WALK_IN_POINTS} points."))
        self.seed_gift_card()

    def seed_gift_card(self):
        """An unclaimed gift card with enough balance for the demo cart, once."""
        card = GiftCard.objects.filter(code=normalize_gift_card_code(DEMO_GIFT_CARD_CODE)).first()
        if card is None:
            card = GiftCard.issue(DEMO_GIFT_CARD_BALANCE, code=DEMO_GIFT_CARD_CODE)
        self.stdout.write(
            self.style.SUCCESS(f"Unclaimed gift card {card.display_code} has ${card.balance} (add it at checkout).")
        )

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

    def seed_rewards_account(self, phone, points):
        """Create a rewards account with starting points (written through the ledger) once."""
        account, created = RewardsAccount.objects.get_or_create(phone=phone)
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
        sizes["Regular"] = SizeFactory(name="Regular", display_order=len(DRINK_SIZES))

        for cat_order, (cat_name, items) in enumerate(MENU):
            category = MenuCategoryFactory(name=cat_name, display_order=cat_order)
            for item_order, (name, description, prices, sold_out, popular) in enumerate(items):
                item = MenuItemFactory(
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
                size_names = DRINK_SIZES if len(prices) == len(DRINK_SIZES) else ["Regular"]
                for size_name, price in zip(size_names, prices, strict=True):
                    MenuItemSizeFactory(item=item, size=sizes[size_name], price=Decimal(price))
