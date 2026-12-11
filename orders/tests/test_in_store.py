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
