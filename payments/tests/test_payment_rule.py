from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from payments.models import ensure_payments_cover


def test_payments_must_add_up_to_exactly_the_order_total():
    total = Decimal("7.58")

    ensure_payments_cover(total, [Decimal("7.58")])  # one payment covering it
    ensure_payments_cover(total, [Decimal("5.00"), Decimal("2.58")])  # gift card + cash, say

    for amounts in ([], [Decimal("7.57")], [Decimal("5.00"), Decimal("2.59")], [Decimal("10.00")]):
        with pytest.raises(ValidationError):
            ensure_payments_cover(total, amounts)
