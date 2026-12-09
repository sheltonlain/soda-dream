"""Seed a demo shop. Extended in each plan phase; safe to run more than once."""

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from menu.models import MenuCategory, MenuItem, Size
from menu.tests.factories import MenuCategoryFactory, MenuItemFactory, MenuItemSizeFactory, SizeFactory

DRINK_SIZES = ["Small", "Medium", "Large"]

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
    help = "Seed a demo shop: menu categories, sizes, and items with prices (including sold-out items)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the demo data before seeding.")

    @transaction.atomic
    def handle(self, *args, reset=False, **options):
        if reset:
            MenuItem.objects.all().delete()  # cascades to item sizes
            Size.objects.all().delete()
            MenuCategory.objects.all().delete()
            self.stdout.write("Cleared menu data.")

        self.seed_menu()
        self.stdout.write(self.style.SUCCESS(f"Seeded {MenuItem.objects.count()} menu items."))

    def seed_menu(self):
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
                size_names = DRINK_SIZES if len(prices) == len(DRINK_SIZES) else ["Regular"]
                for size_name, price in zip(size_names, prices, strict=True):
                    MenuItemSizeFactory(item=item, size=sizes[size_name], price=Decimal(price))
