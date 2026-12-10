from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.models import PointsTransaction
from accounts.tests.factories import VerifiedCustomerFactory
from menu.tests.factories import (
    AddInCategoryFactory,
    AddInFactory,
    MenuCategoryFactory,
    MenuItemFactory,
    MenuItemSizeFactory,
    RewardItemFactory,
    SizeFactory,
    make_item,
)
from orders.models import Order
from orders.services import PlacementError, complete_card_payment, place_online_order
from orders.slots import available_slots
from orders.tests.factories import CartFactory, OrderItemAddInFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments.tests.factories import GiftCardFactory


@pytest.mark.django_db
def test_a_reward_drink_gets_its_cheapest_add_in_units_free_skipping_bases():
    bases = AddInCategoryFactory(name="Bases", min_choices=1, max_choices=1)
    flavors = AddInCategoryFactory(name="Flavors")
    drink = make_item(prices=["4.00"], name="Build Your Own")
    reward = RewardItemFactory(name="Free Drink", categories=[drink.category], free_add_ins=3)
    line = OrderItemFactory(item_size=drink.item_sizes.get(), reward_item=reward)

    def add(name, price, quantity=1, category=flavors):
        add_in = AddInFactory(category=category, name=name, price=Decimal(price))
        return OrderItemAddInFactory(order_item=line, add_in=add_in, quantity=quantity)

    cola = add("Cola", "0.10", category=bases)  # cheapest, but a base: never one of the free units
    lime = add("Lime Wedge", "0.25")
    vanilla = add("Vanilla", "0.50", quantity=2)  # two pumps are two units
    cherry = add("Cherry", "0.60")
    cream = add("Cream", "0.75")

    line.assign_free_add_ins()

    rows = (cola, lime, vanilla, cherry, cream)
    for row in rows:
        row.refresh_from_db()
    assert {row.add_in.name: row.free_quantity for row in rows} == {
        "Cola": 0,
        "Lime Wedge": 1,
        "Vanilla": 2,
        "Cherry": 0,
        "Cream": 0,
    }
    # The $4.00 drink plus 1 lime and 2 vanilla are free; the base, cherry, and cream are charged.
    assert line.line_total() == Decimal("6.70")
    assert line.discount() == Decimal("5.25")


def test_placing_spends_a_reward_s_points_once_and_only_if_the_balance_still_covers_them(shop):
    user = VerifiedCustomerFactory()
    account = user.rewards_account
    account.add_points(40, PointsTransaction.Kind.ADJUST)
    drink = make_item(prices=["3.00"])
    reward = RewardItemFactory(name="Free Drink", categories=[drink.category], points_cost=50)
    card = GiftCardFactory(balance=Decimal("20.00"), owner=account)
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30), gift_card=card)
    OrderItemFactory(order=cart, item_size=drink.item_sizes.get(), reward_item=reward, points_spent=50)

    # 40 points can't pay for a 50-point reward: nothing is placed and no points move.
    with pytest.raises(PlacementError, match="points"):
        place_online_order(cart.pk)
    account.refresh_from_db()
    assert account.points_balance == 40
    assert not account.points_transactions.filter(kind=PointsTransaction.Kind.REDEEM).exists()
    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART

    account.add_points(20, PointsTransaction.Kind.ADJUST)  # now 60
    place_online_order(cart.pk)
    place_online_order(cart.pk)  # a reload doesn't spend them again

    account.refresh_from_db()
    assert account.points_balance == 10
    redeemed = account.points_transactions.filter(kind=PointsTransaction.Kind.REDEEM)
    assert list(redeemed.values_list("points", "order_id")) == [(-50, cart.pk)]


# --- Applying rewards to cart lines -----------------------------------------------------------


@pytest.fixture
def setup(shop):
    """A verified customer with 60 points; a drink in Medium ($4.00) and Large ($5.00); a $3.00 cookie.

    "Free Medium Drink" costs 50 points and makes 3 add-in units free.
    """
    drinks, treats = MenuCategoryFactory(name="Drinks"), MenuCategoryFactory(name="Treats")
    medium, large = SizeFactory(name="Medium"), SizeFactory(name="Large")
    flavors = AddInCategoryFactory(name="Flavors")
    drink = MenuItemFactory(name="Cream Soda", category=drinks)
    drink.allowed_add_in_categories.add(flavors)
    user = VerifiedCustomerFactory()
    user.rewards_account.add_points(60, PointsTransaction.Kind.ADJUST)

    class Setup:
        customer = user
        account = user.rewards_account
        cart = CartFactory(placed_by=user, pickup_time=at(14, 30))
        medium_drink = MenuItemSizeFactory(item=drink, size=medium, price=Decimal("4.00"))
        large_drink = MenuItemSizeFactory(item=drink, size=large, price=Decimal("5.00"))
        cookie = MenuItemSizeFactory(item__name="Cookie", item__category=treats, price=Decimal("3.00"))
        vanilla = AddInFactory(category=flavors, name="Vanilla", price=Decimal("0.50"))
        cherry = AddInFactory(category=flavors, name="Cherry", price=Decimal("0.60"))
        reward = RewardItemFactory(name="Free Medium Drink", categories=[drinks], size=medium, points_cost=50)

    return Setup


def test_a_reward_takes_the_drink_and_free_add_ins_off_before_tax(setup):
    s = setup
    line = s.cart.add_item(s.medium_drink, add_ins={s.vanilla: 2})  # $5.00
    s.cart.add_item(s.cookie)  # $3.00

    line.apply_reward(s.reward, s.account, s.customer)

    totals = s.cart.calculate_totals(Decimal("0.0825"))
    assert totals.subtotal == Decimal("8.00")
    assert totals.discount == Decimal("5.00")  # $4.00 drink + 2 free vanilla pumps
    assert totals.tax == Decimal("0.25")  # 8.25% of the $3.00 cookie
    assert totals.total == Decimal("3.25")
    assert s.cart.points_applied() == 50


def test_a_reward_on_a_line_of_several_splits_off_one_unit_with_the_same_add_ins(setup):
    s = setup
    line = s.cart.add_item(s.medium_drink, quantity=3, add_ins={s.vanilla: 1})

    reward_line = line.apply_reward(s.reward, s.account, s.customer)

    line.refresh_from_db()
    assert line.quantity == 2 and line.reward_item is None
    assert reward_line.pk != line.pk
    assert reward_line.quantity == 1 and reward_line.reward_item == s.reward and reward_line.points_spent == 50
    assert reward_line.add_in_quantities() == {s.vanilla: 1}
    assert reward_line.add_ins.get().free_quantity == 1


def test_a_reward_the_points_left_can_t_cover_is_refused(setup):
    s = setup
    first = s.cart.add_item(s.medium_drink)
    second = s.cart.add_item(s.medium_drink, add_ins={s.vanilla: 1})
    first.apply_reward(s.reward, s.account, s.customer)  # 50 of 60 points

    with pytest.raises(ValidationError, match="needs 40 more points"):
        second.apply_reward(s.reward, s.account, s.customer)

    second.refresh_from_db()
    assert second.reward_item is None
    assert s.cart.points_applied() == 50


def test_a_reward_can_t_go_on_a_line_it_doesn_t_fit(setup):
    s = setup
    large = s.cart.add_item(s.large_drink)
    cookie = s.cart.add_item(s.cookie)

    for line in (large, cookie):
        with pytest.raises(ValidationError, match="can't be used"):
            line.apply_reward(s.reward, s.account, s.customer)
    assert s.cart.points_applied() == 0


def test_customers_can_t_spend_another_account_s_points_or_reward_another_cart(setup):
    s = setup
    line = s.cart.add_item(s.medium_drink)
    stranger = VerifiedCustomerFactory()
    stranger.rewards_account.add_points(100, PointsTransaction.Kind.ADJUST)

    with pytest.raises(PermissionDenied):
        line.apply_reward(s.reward, stranger.rewards_account, s.customer)  # my cart, their points
    with pytest.raises(PermissionDenied):
        line.apply_reward(s.reward, stranger.rewards_account, stranger)  # their points, my cart
    line.refresh_from_db()
    assert line.reward_item is None


def test_editing_a_reward_line_rechecks_the_reward_and_its_free_add_ins(setup):
    s = setup
    line = s.cart.add_item(s.medium_drink, add_ins={s.vanilla: 1})
    line = line.apply_reward(s.reward, s.account, s.customer)

    assert line.change(s.medium_drink, 1, {s.vanilla: 2, s.cherry: 2}) is None  # still fits: free units redone
    assert {a.add_in.name: a.free_quantity for a in line.add_ins.all()} == {"Vanilla": 2, "Cherry": 1}

    with pytest.raises(ValidationError, match="covers one item"):
        line.set_quantity(2)
    with pytest.raises(ValidationError, match="covers one item"):
        line.change(s.medium_drink, 2, {})

    assert line.change(s.large_drink, 1, {s.vanilla: 1}) == s.reward  # Large doesn't fit: the reward comes off
    line.refresh_from_db()
    assert line.reward_item is None and line.points_spent == 0
    assert line.add_ins.get().free_quantity == 0
    assert s.cart.calculate_discount() == Decimal("0.00")


def test_removing_a_reward_charges_the_line_in_full_again(setup):
    s = setup
    line = s.cart.add_item(s.medium_drink, add_ins={s.vanilla: 1}).apply_reward(s.reward, s.account, s.customer)

    line.remove_reward()

    assert s.cart.calculate_discount() == Decimal("0.00")
    assert s.cart.points_applied() == 0
    assert line.add_ins.get().free_quantity == 0


def test_checkout_is_blocked_when_points_were_spent_elsewhere_after_applying_a_reward(setup):
    s = setup
    s.cart.add_item(s.medium_drink).apply_reward(s.reward, s.account, s.customer)
    s.account.add_points(-30, PointsTransaction.Kind.ADJUST)  # spent in store meanwhile: 30 left
    s.customer.refresh_from_db()

    assert "enough points" in s.cart.checkout_blocker(s.customer, available_slots())


def test_a_declined_card_costs_no_points(setup, fake_gateway):
    s = setup
    s.cart.add_item(s.medium_drink).apply_reward(s.reward, s.account, s.customer)
    s.cart.add_item(s.cookie)  # $3.25 due on the card
    charge = fake_gateway.charge(325, s.cart.pk, status="requires_payment_method")

    with pytest.raises(PlacementError):
        complete_card_payment(s.cart.pk, charge.processor_id)

    s.account.refresh_from_db()
    assert s.account.points_balance == 60
    assert not s.account.points_transactions.filter(kind=PointsTransaction.Kind.REDEEM).exists()


def test_a_card_paid_reward_order_spends_the_points_and_snapshots_the_discount(setup, fake_gateway):
    s = setup
    s.cart.add_item(s.medium_drink, add_ins={s.vanilla: 1}).apply_reward(s.reward, s.account, s.customer)
    s.cart.add_item(s.cookie)
    charge = fake_gateway.charge(325, s.cart.pk)

    order = complete_card_payment(s.cart.pk, charge.processor_id)

    assert order.status == Order.Status.PLACED
    assert (order.subtotal, order.discount_total, order.total) == (Decimal("7.50"), Decimal("4.50"), Decimal("3.25"))
    assert order.points_to_earn() == 3  # earned on what was paid for, before tax
    s.account.refresh_from_db()
    assert s.account.points_balance == 10
    s.vanilla.price = Decimal("9.99")
    s.vanilla.save()
    assert order.calculate_discount() == Decimal("4.50")  # the receipt doesn't change
