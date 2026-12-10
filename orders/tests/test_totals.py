from decimal import Decimal

import pytest

from menu.tests.factories import make_item
from orders.models import Order, Totals
from orders.tests.factories import CartFactory, OrderItemFactory


@pytest.mark.django_db
def test_totals_tax_subtotal_minus_discount_at_store_rate_rounded_to_the_cent(monkeypatch):
    cart = CartFactory()
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.15"]).item_sizes.get(), quantity=2)

    # 6.30 × 8.25% = 0.51975 → 0.52 (default store tax rate).
    assert cart.calculate_totals() == Totals(
        subtotal=Decimal("6.30"), discount=Decimal("0.00"), tax=Decimal("0.52"), total=Decimal("6.82")
    )

    # With a $1.00 rewards discount (Phase 14), tax is on 5.30: 0.43725 → 0.44.
    monkeypatch.setattr(Order, "calculate_discount", lambda self: Decimal("1.00"))
    assert cart.calculate_totals() == Totals(
        subtotal=Decimal("6.30"), discount=Decimal("1.00"), tax=Decimal("0.44"), total=Decimal("5.74")
    )
