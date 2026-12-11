from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from menu.tests.factories import make_item
from orders.models import Order
from orders.services import create_in_store_order
from payments.models import Payment

pytestmark = pytest.mark.django_db


def ticket_for(employee, name="Sam", price="3.00", quantity=2):
    """An employee's POS draft with one line, named for the customer."""
    draft = Order.pos_draft_for(employee)
    item_size = make_item(prices=(price,)).item_sizes.get()
    draft.add_item(item_size, quantity)
    draft.customer_name = name
    draft.save()
    return draft, item_size


def test_sending_a_ticket_puts_it_straight_into_preparing_with_snapshots(employee):
    draft, item_size = ticket_for(employee)  # 2 × $3.00

    sale = create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)

    order = Order.all_objects.get(pk=draft.pk)
    assert order.status == Order.Status.PREPARING
    assert Order.objects.filter(pk=order.pk).exists()  # no longer hidden from the board as a cart
    assert order.order_type == Order.Type.IN_STORE
    assert order.pickup_time is None
    assert order.customer_name == "Sam"
    assert (order.subtotal, order.discount_total, order.tax, order.total) == (
        Decimal("6.00"),
        Decimal("0.00"),
        Decimal("0.50"),  # 8.25% of $6.00 = 0.495, rounded half up
        Decimal("6.50"),
    )
    change = order.status_changes.get()
    assert (change.from_status, change.to_status, change.changed_by) == ("cart", "preparing", employee)

    item_size.price = Decimal("9.99")  # a later price change doesn't touch the receipt
    item_size.save()
    assert order.items.get().line_total() == Decimal("6.00")

    assert list(order.payments.values_list("method", "amount")) == [("store_card", Decimal("6.50"))]
    assert sale.order == order
    assert Order.existing_cart(employee) is None  # the next ticket starts fresh


def test_cash_gives_change_but_stores_only_the_order_total(employee):
    draft, _ = ticket_for(employee)  # total $6.50

    with pytest.raises(ValidationError):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.CASH, cash_received=Decimal("6.49"))
    draft.refresh_from_db()
    assert draft.status == Order.Status.CART  # too little cash: nothing changed
    assert not draft.payments.exists()

    sale = create_in_store_order(draft.pk, by=employee, method=Payment.Method.CASH, cash_received=Decimal("20.00"))

    assert sale.change_due == Decimal("13.50")
    assert list(sale.order.payments.values_list("method", "amount")) == [("cash", Decimal("6.50"))]


def test_each_employee_has_one_draft_hidden_from_staff_lists(employee):
    from accounts.tests.factories import EmployeeFactory
    from orders.queries import board_orders, staff_orders

    draft, _ = ticket_for(employee)
    assert Order.pos_draft_for(employee) == draft  # the same ticket again, not a second one
    other = Order.pos_draft_for(EmployeeFactory())
    assert other != draft and other.order_type == Order.Type.IN_STORE

    assert draft not in board_orders() and draft not in staff_orders()
    assert not Order.objects.filter(pk__in=[draft.pk, other.pk]).exists()


def test_customers_have_no_pos_draft_and_cant_send_one(customer, employee):
    draft, _ = ticket_for(employee)
    with pytest.raises(PermissionDenied):
        Order.pos_draft_for(customer)
    with pytest.raises(PermissionDenied):
        create_in_store_order(draft.pk, by=customer, method=Payment.Method.STORE_CARD)


def test_an_employee_cant_send_another_employees_ticket(employee):
    from accounts.tests.factories import EmployeeFactory

    draft, _ = ticket_for(employee)
    with pytest.raises(PermissionDenied):
        create_in_store_order(draft.pk, by=EmployeeFactory(), method=Payment.Method.STORE_CARD)


def test_an_empty_or_sold_out_ticket_cant_be_sent_and_nothing_changes(employee):
    empty = Order.pos_draft_for(employee)
    with pytest.raises(ValidationError, match="Add an item"):
        create_in_store_order(empty.pk, by=employee, method=Payment.Method.STORE_CARD)

    draft, item_size = ticket_for(employee)
    item_size.item.set_sold_out(True, employee)
    with pytest.raises(ValidationError, match="sold out"):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    draft.refresh_from_db()
    assert draft.status == Order.Status.CART
    assert not draft.payments.exists() and not draft.status_changes.exists()


def test_sold_out_items_and_add_ins_cant_go_on_a_ticket(employee):
    from menu.tests.factories import AddInFactory

    draft = Order.pos_draft_for(employee)
    item = make_item()
    flavor = AddInFactory()
    item.allowed_add_in_categories.add(flavor.category)
    flavor.set_sold_out(True, employee)
    with pytest.raises(ValidationError, match="sold out"):
        draft.add_item(item.item_sizes.get(), 1, {flavor: 1})
    item.set_sold_out(True, employee)
    with pytest.raises(ValidationError, match="sold out"):
        draft.add_item(item.item_sizes.get(), 1)
    assert not draft.items.exists()


def test_a_second_send_is_refused_and_records_nothing_more(employee):
    draft, _ = ticket_for(employee)
    create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    with pytest.raises(ValidationError, match="already sent"):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    assert draft.payments.count() == 1 and draft.status_changes.count() == 1


def test_only_cash_or_the_store_terminal_can_pay_and_cash_needs_an_amount(employee):
    draft, _ = ticket_for(employee)
    with pytest.raises(ValidationError):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.STRIPE_CARD)
    with pytest.raises(ValidationError, match="cash received"):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.CASH)
    draft.refresh_from_db()
    assert draft.status == Order.Status.CART


def test_line_notes_up_to_60_characters_are_kept_and_longer_ones_rejected(employee):
    draft = Order.pos_draft_for(employee)
    item_size = make_item().item_sizes.get()

    line = draft.add_item(item_size, 1, note="  light ice  ")
    assert line.note == "light ice"
    with pytest.raises(ValidationError, match="60"):
        draft.add_item(item_size, 1, note="x" * 61)
    assert draft.items.count() == 1

    line.change(item_size, 1, note="x" * 60)
    assert line.note == "x" * 60
    with pytest.raises(ValidationError, match="60"):
        line.change(item_size, 1, note="x" * 61)
    line.refresh_from_db()
    assert line.note == "x" * 60
    line.change(item_size, 2)  # no note given: the note stays (the customer cart's editor has none)
    line.refresh_from_db()
    assert line.note == "x" * 60


def test_food_goes_straight_on_and_drinks_open_the_picker():
    from menu.tests.factories import AddInFactory

    cookie = make_item()
    drink = make_item(prices=("3.00", "4.00"))
    float_ = make_item()
    float_.allowed_add_in_categories.add(AddInFactory().category)

    assert not cookie.needs_picker
    assert drink.needs_picker and float_.needs_picker


def test_rewards_on_a_ticket_spend_the_linked_accounts_points_on_send_with_the_employee_recorded(employee):
    from accounts.models import PointsTransaction
    from accounts.tests.factories import RewardsAccountFactory
    from menu.tests.factories import RewardItemFactory

    account = RewardsAccountFactory(points_balance=60)
    draft, item_size = ticket_for(employee, price="3.00", quantity=2)
    reward = RewardItemFactory(points_cost=50, categories=[item_size.item.category])
    draft.set_rewards_account(account, by=employee)
    draft.items.get().apply_reward(reward, account, employee)  # one of the two is free

    account.add_points(-20, PointsTransaction.Kind.ADJUST)  # meanwhile the balance drops to 40
    with pytest.raises(ValidationError, match="points"):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    draft.refresh_from_db()
    account.refresh_from_db()
    assert draft.status == Order.Status.CART and not draft.payments.exists()
    assert account.points_balance == 40  # nothing spent

    account.add_points(20, PointsTransaction.Kind.ADJUST)
    sale = create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)

    account.refresh_from_db()
    assert account.points_balance == 10
    redeem = account.points_transactions.get(kind=PointsTransaction.Kind.REDEEM)
    assert (redeem.points, redeem.created_by, redeem.order) == (-50, employee, sale.order)
    assert sale.order.rewards_account == account
    assert (sale.order.discount_total, sale.order.total) == (Decimal("3.00"), Decimal("3.25"))


def test_a_gift_card_pays_first_on_send_and_cash_or_the_terminal_covers_the_rest(employee):
    from accounts.tests.factories import RewardsAccountFactory
    from payments.models import GiftCardTransaction
    from payments.tests.factories import GiftCardFactory

    # A claimed card plus the store terminal.
    claimed = GiftCardFactory(balance=Decimal("4.00"), owner=RewardsAccountFactory())
    draft, _ = ticket_for(employee)  # total $6.50
    draft.set_ticket_gift_card(claimed, by=employee)
    sale = create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)

    assert list(sale.order.payments.values_list("method", "amount", "gift_card")) == [
        ("gift_card", Decimal("4.00"), claimed.pk),
        ("store_card", Decimal("2.50"), None),
    ]
    claimed.refresh_from_db()
    assert (claimed.balance, claimed.is_active) == (Decimal("0.00"), False)
    redeem = claimed.transactions.get(kind=GiftCardTransaction.Kind.REDEEM)
    assert (redeem.amount, redeem.payment.order) == (Decimal("-4.00"), sale.order)

    # An unclaimed card plus cash: change is worked out on what's left after the card.
    unclaimed = GiftCardFactory(balance=Decimal("5.00"))
    draft, _ = ticket_for(employee)
    draft.set_ticket_gift_card(unclaimed, by=employee)
    with pytest.raises(ValidationError, match="cover"):
        create_in_store_order(draft.pk, by=employee, method=Payment.Method.CASH, cash_received=Decimal("1.00"))
    unclaimed.refresh_from_db()
    assert unclaimed.balance == Decimal("5.00")  # short cash: the card isn't touched
    sale = create_in_store_order(draft.pk, by=employee, method=Payment.Method.CASH, cash_received=Decimal("2.00"))

    assert sale.change_due == Decimal("0.50")
    assert list(sale.order.payments.values_list("method", "amount")) == [
        ("gift_card", Decimal("5.00")),
        ("cash", Decimal("1.50")),
    ]
    unclaimed.refresh_from_db()
    assert (unclaimed.balance, unclaimed.owner) == (Decimal("0.00"), None)

    # A card that covers it all needs no other payment.
    big = GiftCardFactory(balance=Decimal("10.00"))
    draft, _ = ticket_for(employee)
    draft.set_ticket_gift_card(big, by=employee)
    sale = create_in_store_order(draft.pk, by=employee, method=None)
    assert list(sale.order.payments.values_list("method", "amount")) == [("gift_card", Decimal("6.50"))]
    big.refresh_from_db()
    assert big.balance == Decimal("3.50")


def test_the_linked_rewards_account_earns_points_when_the_order_is_picked_up(employee):
    from accounts.tests.factories import RewardsAccountFactory

    account = RewardsAccountFactory()
    draft, _ = ticket_for(employee, price="3.00", quantity=4)  # $12.00 before tax
    draft.set_rewards_account(account, by=employee)
    order = create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD).order

    order.change_status(Order.Status.READY, by=employee)
    order.change_status(Order.Status.PICKED_UP, by=employee)

    account.refresh_from_db()
    assert account.points_balance == 12


def test_switching_or_removing_the_rewards_account_takes_rewards_off_the_ticket(employee, customer):
    from accounts.tests.factories import RewardsAccountFactory
    from menu.tests.factories import RewardItemFactory

    first, second = RewardsAccountFactory(points_balance=100), RewardsAccountFactory(points_balance=100)
    draft, item_size = ticket_for(employee, quantity=1)
    reward = RewardItemFactory(categories=[item_size.item.category])
    draft.set_rewards_account(first, by=employee)
    line = draft.items.get()
    line.apply_reward(reward, first, employee)

    draft.set_rewards_account(first, by=employee)  # the same account again keeps the reward
    line.refresh_from_db()
    assert line.reward_item == reward
    draft.set_rewards_account(second, by=employee)
    line.refresh_from_db()
    assert (line.reward_item, line.points_spent) == (None, 0)
    with pytest.raises(PermissionDenied):
        draft.set_rewards_account(first, by=customer)


def test_a_used_up_gift_card_cant_go_on_a_ticket_and_customers_cant_add_one(employee, customer):
    from payments.tests.factories import GiftCardFactory

    draft, _ = ticket_for(employee)
    card = GiftCardFactory(balance=Decimal("2.00"))
    card.redeem(Decimal("2.00"))
    with pytest.raises(ValidationError, match="no balance"):
        draft.set_ticket_gift_card(card, by=employee)
    with pytest.raises(PermissionDenied):
        draft.set_ticket_gift_card(GiftCardFactory(), by=customer)


def test_send_saves_the_ticket_name_on_a_nameless_account_but_never_overwrites_one(employee):
    from accounts.tests.factories import RewardsAccountFactory

    nameless = RewardsAccountFactory()
    draft, _ = ticket_for(employee, name="Jordan")
    draft.set_rewards_account(nameless, by=employee)
    create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    nameless.refresh_from_db()
    assert nameless.name == "Jordan"

    named = RewardsAccountFactory(name="Jordan Lee")
    draft, _ = ticket_for(employee, name="Jordan's friend")  # a friend picking up under their own name
    draft.set_rewards_account(named, by=employee)
    create_in_store_order(draft.pk, by=employee, method=Payment.Method.STORE_CARD)
    named.refresh_from_db()
    assert named.name == "Jordan Lee"
