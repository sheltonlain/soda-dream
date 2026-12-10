from decimal import Decimal

import factory

from payments.models import GiftCard


class GiftCardFactory(factory.django.DjangoModelFactory):
    """A gift card issued through GiftCard.issue, so its ledger starts with an issue row."""

    class Meta:
        model = GiftCard

    code = factory.Sequence(lambda n: f"TEST{n:012d}")
    balance = Decimal("25.00")
    owner = None

    @classmethod
    def _create(cls, model_class, code, balance, owner=None, **kwargs):
        return model_class.issue(balance, code=code, owner=owner)
