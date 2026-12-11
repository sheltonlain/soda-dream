from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.utils import timezone

from accounts.models import RewardsAccount, User
from menu.models import AddIn, AddInCategory, MenuCategory, MenuItem, MenuItemSize, Size
from menu.queries import menu_items
from orders.management.commands.seed_demo import (
    BOARD_ORDERS,
    CANCELLED_HISTORY,
    COUNTER_GIFT_CARD_CODE,
    CUSTOMER_HISTORY,
    DEMO_GIFT_CARD_CODE,
    DEMO_OVERRIDE_REASON,
    HOUSE_GIFT_CARD_CODE,
    STAFF_HISTORY,
    TODAY_FINISHED,
    WALLET_GIFT_CARD_CODE,
)
from orders.models import Order, StoreSettings
from orders.slots import local_now
from orders.tests.factories import OrderFactory
from payments.models import GiftCard, GiftCardTransaction, Payment, normalize_gift_card_code


@pytest.mark.django_db
def test_seed_demo_builds_a_browsable_menu_and_is_safe_to_rerun():
    call_command("seed_demo")
    counts = (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count())

    assert MenuCategory.objects.filter(name="Build Your Own").exists()
    assert menu_items().count() > 12  # enough for a second page
    assert MenuItem.objects.filter(is_sold_out=True).exists()
    # Treats have one price in the hidden one size; drinks have a price for every drink size.
    cookie = MenuItem.objects.get(name="Sugar Cookie")
    assert not cookie.has_sizes and [r.size.is_one_size for r in cookie.item_sizes.all()] == [True]
    fizz = MenuItem.objects.get(name="Cherry Limeade")
    assert fizz.has_sizes and fizz.item_sizes.count() == Size.objects.drink_sizes().count()

    call_command("seed_demo")
    assert (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count()) == counts

    call_command("seed_demo", reset=True)
    assert (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count()) == counts


@pytest.mark.django_db
def test_seed_demo_creates_logins_and_a_walk_in_rewards_account(settings):
    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    call_command("seed_demo")  # rerun must not duplicate or double the points

    customer = User.objects.get(username="customer")
    assert customer.check_password("demo-pass-123")
    assert customer.is_phone_verified
    # 25 starting points, plus points earned once by each picked-up past order (written through the ledger).
    account = customer.rewards_account
    earned = account.points_transactions.filter(kind="earn")
    assert earned.count() == len(CUSTOMER_HISTORY)
    assert account.points_balance == 25 + sum(t.points for t in earned)
    assert User.objects.get(username="employee").role == User.Role.EMPLOYEE
    assert User.objects.get(username="admin").is_staff

    walk_in = RewardsAccount.objects.get(phone="8065550199")
    assert walk_in.user is None
    assert walk_in.name == "Riley Walker"
    assert walk_in.points_balance == 60
    assert walk_in.points_transactions.count() == 1

    cart = Order.existing_cart(customer)
    assert cart.items.count() == 3
    assert cart.items.filter(add_ins__isnull=False).distinct().count() == 2

    call_command("seed_demo", reset=True)
    assert RewardsAccount.objects.filter(phone__in=["8065550100", "8065550199"]).count() == 2
    assert Order.all_objects.filter(placed_by__username="customer", status=Order.Status.CART).count() == 1
    assert User.objects.filter(username="customer").count() == 1


@pytest.mark.django_db
def test_seed_demo_skips_logins_without_a_demo_password(settings):
    settings.DEMO_PASSWORD = ""
    call_command("seed_demo")
    assert not User.objects.filter(username="customer").exists()


@pytest.mark.django_db
def test_seed_demo_adds_add_ins_with_a_one_base_rule_for_build_your_own():
    call_command("seed_demo")
    call_command("seed_demo")
    counts = (AddInCategory.objects.count(), AddIn.objects.count())

    bases = AddInCategory.objects.get(name="Bases")
    assert (bases.min_choices, bases.max_choices) == (1, 1)
    byo = MenuItem.objects.get(name="Build Your Own Soda")
    assert bases in byo.allowed_add_in_categories.all()
    assert not MenuItem.objects.get(name="Cherry Limeade").allowed_add_in_categories.filter(name="Bases").exists()
    assert AddIn.objects.filter(is_sold_out=True).exists()

    call_command("seed_demo", reset=True)
    assert (AddInCategory.objects.count(), AddIn.objects.count()) == counts


@pytest.mark.django_db
def test_seed_demo_creates_store_hours_and_settings():
    from orders.models import StoreHours, StoreSettings

    call_command("seed_demo")
    call_command("seed_demo")

    assert StoreHours.objects.count() == 7
    assert StoreSettings.objects.get().tax_rate == Decimal("0.0825")


@pytest.mark.django_db
def test_seed_demo_closes_the_last_hour_tomorrow_once():
    from orders.models import SlotOverride

    call_command("seed_demo")
    call_command("seed_demo")

    override = SlotOverride.objects.get()
    assert override.date == local_now().date() + timedelta(days=1)
    assert override.max_orders == 0
    assert override.reason == DEMO_OVERRIDE_REASON


@pytest.mark.django_db
def test_seed_demo_creates_an_unclaimed_gift_card_that_covers_the_demo_cart(settings):
    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    call_command("seed_demo")

    card = GiftCard.objects.get(code=normalize_gift_card_code(DEMO_GIFT_CARD_CODE))
    assert card.display_code == "DEMO-2026-GIFT-0050"
    assert card.owner is None
    cart = Order.existing_cart(User.objects.get(username="customer"))
    assert card.balance >= cart.calculate_totals().total

    counter = GiftCard.objects.get(code=normalize_gift_card_code(COUNTER_GIFT_CARD_CODE))
    assert (counter.owner, counter.balance) == (None, Decimal("5.00"))  # less than an order: shows a split payment

    call_command("seed_demo", reset=True)
    assert GiftCard.objects.count() == 4  # the demo card, the POS counter card, the house card, the wallet card


@pytest.mark.django_db
def test_seed_demo_reset_clears_placed_orders_and_their_payments(settings):
    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    customer = User.objects.get(username="customer")
    card = GiftCard.objects.get(code=normalize_gift_card_code(DEMO_GIFT_CARD_CODE))
    card.claim(customer.rewards_account)
    order = OrderFactory(placed_by=customer, rewards_account=customer.rewards_account)
    order.status_changes.create(from_status="cart", to_status="placed", changed_by=customer)
    card.redeem(Decimal("5.00"), Payment.objects.create(order=order, method="gift_card", amount=5, gift_card=card))

    payment = order.payments.get()

    call_command("seed_demo", reset=True)

    assert not Order.all_objects.filter(pk=order.pk).exists()
    assert not Payment.objects.filter(pk=payment.pk).exists()
    card = GiftCard.objects.get(code=normalize_gift_card_code(DEMO_GIFT_CARD_CODE))
    assert card.owner is None and not card.payments.exists()


@pytest.mark.django_db
def test_seed_demo_puts_todays_orders_in_every_board_column(settings):
    from orders.queries import board_orders

    settings.DEMO_PASSWORD = "demo-pass-123"
    real = OrderFactory(customer_name="Already Here", status=Order.Status.CANCELLED)
    call_command("seed_demo")  # a real order placed today doesn't stop the board seeding
    call_command("seed_demo")  # rerun must not add a second set

    orders = list(board_orders())
    assert len(orders) == len(BOARD_ORDERS)
    statuses = {o.status for o in orders}
    assert statuses == {Order.Status.PLACED, Order.Status.PREPARING, Order.Status.READY}
    assert {o.order_type for o in orders} == {Order.Type.ONLINE, Order.Type.IN_STORE}
    for order in orders:
        assert order.total == sum(p.amount for p in order.payments.all())
        assert order.status_changes.last().to_status == order.status
    assert [o.customer_name for o in board_orders("806-555-0199")] == ["Alex"]  # the walk-in rewards account
    today = local_now().date()
    finished_today = Order.objects.exclude(status__in=statuses).filter(created_at__date=today).exclude(pk=real.pk)
    assert finished_today.count() == len(TODAY_FINISHED)  # seeded once, beside the real order
    assert {o.status for o in finished_today} == {Order.Status.PICKED_UP, Order.Status.CANCELLED}
    assert {o.order_type for o in finished_today} == {Order.Type.ONLINE, Order.Type.IN_STORE}
    for order in finished_today:
        paid = sum(p.amount for p in order.payments.all())
        assert paid == (0 if order.status == Order.Status.CANCELLED else order.total)
    today_statuses = set(Order.objects.filter(created_at__date=today).values_list("status", flat=True))
    assert today_statuses >= set(Order.Status.values) - {Order.Status.CART}  # today has every status

    now = local_now()
    window = timedelta(minutes=StoreSettings.load().upcoming_window_minutes)
    assert {o.urgency(now).level for o in orders} >= {"amber", "red"}  # the board shows every urgency color
    upcoming = [o for o in orders if o.is_upcoming(now, window)]
    assert len(upcoming) == 2
    assert any(timezone.localtime(o.pickup_time).date() > now.date() for o in upcoming)  # tomorrow's order

    call_command("seed_demo", reset=True)
    assert len(board_orders()) == len(BOARD_ORDERS)


@pytest.mark.django_db
def test_seed_demo_gives_the_demo_customer_a_tracked_order_and_a_paged_history(settings):
    from orders.queries import customer_orders
    from orders.views import ORDERS_PAGE_SIZE

    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    call_command("seed_demo")  # rerun must not add a second history

    customer = User.objects.get(username="customer")
    orders = list(customer_orders(customer))
    assert len(orders) == len(CUSTOMER_HISTORY) + 2 > ORDERS_PAGE_SIZE  # history, a cancel, today's; two pages
    in_progress = [o for o in orders if o.is_in_progress]
    assert len(in_progress) == 1 and in_progress[0].status_changes.exists()
    history = [o for o in orders if not o.is_in_progress]
    assert {o.status for o in history} == {Order.Status.PICKED_UP, Order.Status.CANCELLED}
    assert {o.order_type for o in history} == {Order.Type.ONLINE, Order.Type.IN_STORE}
    for order in history:
        assert order.created_at.date() < local_now().date()
        paid = sum(p.amount for p in order.payments.all())
        assert paid == (0 if order.status == Order.Status.CANCELLED else order.total)
        assert order.status_changes.last().changed_at > order.created_at
    assert [o.pk for o in history] == sorted(o.pk for o in history)[::-1]  # numbered in date order

    call_command("seed_demo", reset=True)
    assert len(customer_orders(User.objects.get(username="customer"))) == len(CUSTOMER_HISTORY) + 2


@pytest.mark.django_db
def test_seed_demo_creates_reward_items_once():
    from menu.models import RewardItem

    call_command("seed_demo")
    call_command("seed_demo")

    rewards = {r.name: r for r in RewardItem.objects.active()}
    assert len(rewards) == 3
    assert [c.name for c in rewards["Free Treat"].eligible_categories.all()] == ["Treats"]
    assert rewards["Free Medium Drink"].size.name == "Medium"
    assert rewards["Free Medium Drink"].eligible_categories.filter(name="Build Your Own").exists()

    call_command("seed_demo", reset=True)
    assert RewardItem.objects.count() == 3


@pytest.mark.django_db
def test_seed_demo_s_online_board_orders_can_be_cancelled_with_real_refunds(settings):
    from orders.queries import board_orders
    from orders.services import cancel_order

    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    employee = User.objects.get(username="employee")

    cancelled = Order.objects.get(status=Order.Status.CANCELLED, placed_by__username="customer")
    assert cancelled.status_changes.last().reason == CANCELLED_HISTORY[3]
    assert cancelled.payments.filter(amount__lt=0).exists()

    house = GiftCard.objects.get(code=normalize_gift_card_code(HOUSE_GIFT_CARD_CODE))
    assert house.owner is None
    online = next(o for o in board_orders() if o.order_type == Order.Type.ONLINE)
    before = house.balance
    cancel_order(online.pk, by=employee, reason="Demo cancel")  # no processor call: paid by the house card
    house.refresh_from_db()
    assert house.balance == before + online.total


@pytest.mark.django_db
def test_seed_demo_fills_the_staff_order_history_across_days_types_and_statuses(settings):
    from orders.queries import staff_orders

    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    total = staff_orders().count()
    call_command("seed_demo")  # rerun must not add a second history

    assert staff_orders().count() == total
    past = [o for o in staff_orders() if o.created_at.date() < local_now().date()]
    assert len(past) == len(CUSTOMER_HISTORY) + 1 + len(STAFF_HISTORY)
    assert {o.customer_name for o in past} > {"Maya Lopez", "Sam Lee", "Casey", "Morgan"}
    cancelled = [o for o in past if o.status == Order.Status.CANCELLED]
    assert {o.order_type for o in cancelled} == {Order.Type.ONLINE, Order.Type.IN_STORE}
    assert all(sum(p.amount for p in o.payments.all()) == 0 for o in cancelled)
    assert len({o.for_time.date() for o in past}) >= 7  # several days to filter by


@pytest.mark.django_db
def test_seed_demo_gives_the_demo_customer_a_partly_used_gift_card_once(settings):
    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    call_command("seed_demo")

    card = GiftCard.objects.get(code=normalize_gift_card_code(WALLET_GIFT_CARD_CODE))
    customer = User.objects.get(username="customer")
    assert card.owner == customer.rewards_account
    assert Decimal("0") < card.balance < card.transactions.get(kind=GiftCardTransaction.Kind.ISSUE).amount
    assert card.transactions.filter(kind=GiftCardTransaction.Kind.REDEEM).count() == 1
