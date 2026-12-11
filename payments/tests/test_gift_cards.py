from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.tests.factories import RewardsAccountFactory, UserFactory, VerifiedCustomerFactory
from payments.models import GiftCard, GiftCardTransaction
from payments.tests.factories import GiftCardFactory

pytestmark = pytest.mark.django_db


def test_claim_saves_an_unowned_card_but_refuses_a_card_owned_by_another_account():
    mine, theirs = RewardsAccountFactory(), RewardsAccountFactory()
    unowned = GiftCardFactory(balance=Decimal("20.00"))
    owned = GiftCardFactory(owner=theirs)

    unowned.claim(mine)
    with pytest.raises(PermissionDenied):
        owned.claim(mine)

    unowned.refresh_from_db()
    owned.refresh_from_db()
    assert unowned.owner == mine
    assert unowned.balance == Decimal("20.00")
    assert unowned.transactions.filter(kind=GiftCardTransaction.Kind.CLAIM, amount=0).count() == 1
    assert owned.owner == theirs
    assert not owned.transactions.filter(kind=GiftCardTransaction.Kind.CLAIM).exists()
    assert GiftCard.objects.filter(owner=mine).count() == 1


def test_issue_writes_the_starting_balance_to_the_ledger():
    card = GiftCard.issue(Decimal("15.00"), code="abcd-efgh 2345 6789")

    assert card.code == "ABCDEFGH23456789"
    assert card.display_code == "ABCD-EFGH-2345-6789"
    assert list(card.transactions.values_list("kind", "amount", "balance_before", "balance_after")) == [
        (GiftCardTransaction.Kind.ISSUE, Decimal("15.00"), Decimal("0.00"), Decimal("15.00"))
    ]


def test_redeem_changes_balance_and_ledger_together_and_goes_inactive_at_zero():
    card = GiftCardFactory(balance=Decimal("10.00"))

    card.redeem(Decimal("4.00"))
    card.redeem(Decimal("6.00"))

    card.refresh_from_db()
    assert card.balance == Decimal("0.00")
    assert not card.is_active
    redeems = card.transactions.filter(kind=GiftCardTransaction.Kind.REDEEM).order_by("pk")
    assert [(t.amount, t.balance_before, t.balance_after) for t in redeems] == [
        (Decimal("-4.00"), Decimal("10.00"), Decimal("6.00")),
        (Decimal("-6.00"), Decimal("6.00"), Decimal("0.00")),
    ]


def test_redeeming_more_than_the_balance_changes_nothing():
    card = GiftCardFactory(balance=Decimal("5.00"))

    with pytest.raises(ValidationError):
        card.redeem(Decimal("5.01"))

    card.refresh_from_db()
    assert card.balance == Decimal("5.00")
    assert card.transactions.count() == 1  # just the issue row


def test_an_empty_card_cant_be_claimed():
    card = GiftCardFactory(balance=Decimal("3.00"))
    card.redeem(Decimal("3.00"))

    with pytest.raises(ValidationError):
        card.claim(RewardsAccountFactory())
    card.refresh_from_db()
    assert card.owner is None


def test_find_ignores_case_dashes_and_spaces():
    card = GiftCardFactory(code="DEMO2026GIFT0050")

    assert GiftCard.find(" demo-2026-gift-0050 ") == card
    with pytest.raises(ValidationError):
        GiftCard.find("NOPE")


def test_customers_see_only_their_own_cards_and_staff_see_all(employee):
    mine = VerifiedCustomerFactory()
    my_card = GiftCardFactory(owner=mine.rewards_account)
    GiftCardFactory(owner=RewardsAccountFactory())
    GiftCardFactory()  # unclaimed

    assert list(GiftCard.objects.visible_to(mine)) == [my_card]
    assert GiftCard.objects.visible_to(employee).count() == 3
    assert not GiftCard.objects.visible_to(UserFactory()).exists()  # no rewards account yet


def test_release_clears_the_owner_and_logs_it_but_refuses_empty_or_someone_elses_cards():
    mine, theirs = RewardsAccountFactory(), RewardsAccountFactory()
    card = GiftCardFactory(balance=Decimal("12.50"), owner=mine)
    empty = GiftCardFactory(balance=Decimal("5.00"), owner=mine)
    empty.redeem(Decimal("5.00"))
    other = GiftCardFactory(owner=theirs)

    card.release(mine)
    with pytest.raises(ValidationError):
        empty.release(mine)
    with pytest.raises(PermissionDenied):
        other.release(mine)

    card.refresh_from_db()
    empty.refresh_from_db()
    other.refresh_from_db()
    assert card.owner is None
    assert card.balance == Decimal("12.50")
    assert list(
        card.transactions.filter(kind=GiftCardTransaction.Kind.RELEASE).values_list(
            "amount", "balance_before", "balance_after"
        )
    ) == [(Decimal("0.00"), Decimal("12.50"), Decimal("12.50"))]
    assert empty.owner == mine
    assert other.owner == theirs
    assert not GiftCardTransaction.objects.filter(
        gift_card__in=[empty, other], kind=GiftCardTransaction.Kind.RELEASE
    ).exists()
