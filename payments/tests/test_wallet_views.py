from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import RewardsAccountFactory, VerifiedCustomerFactory
from payments.models import GiftCardTransaction
from payments.tests.factories import GiftCardFactory

pytestmark = pytest.mark.django_db

ACCOUNT_URL = reverse("accounts:account")


def test_wallet_lists_only_my_cards_with_money_left(client):
    user = VerifiedCustomerFactory()
    mine = GiftCardFactory(code="MINE000000001111", balance=Decimal("18.00"), owner=user.rewards_account)
    used_up = GiftCardFactory(code="USED000000002222", balance=Decimal("4.00"), owner=user.rewards_account)
    used_up.redeem(Decimal("4.00"))
    GiftCardFactory(code="THEM000000003333", owner=RewardsAccountFactory())
    GiftCardFactory(code="FREE000000004444")  # unclaimed

    client.force_login(user)
    response = client.get(ACCOUNT_URL)

    assert response.status_code == 200
    assert [card.pk for card in response.context["gift_cards"]] == [mine.pk]
    html = response.content.decode()
    assert "••••1111" in html and "$18.00" in html
    for hidden in ("2222", "3333", "4444"):
        assert f"••••{hidden}" not in html


def test_giving_away_someone_elses_card_is_404_and_changes_nothing(client):
    user = VerifiedCustomerFactory()
    theirs = GiftCardFactory(owner=RewardsAccountFactory())
    unclaimed = GiftCardFactory()

    client.force_login(user)
    for card in (theirs, unclaimed):
        response = client.post(reverse("payments:give_away_gift_card", args=[card.pk]))
        assert response.status_code == 404

    theirs.refresh_from_db()
    unclaimed.refresh_from_db()
    assert theirs.owner is not None
    assert unclaimed.owner is None
    assert not GiftCardTransaction.objects.filter(kind=GiftCardTransaction.Kind.RELEASE).exists()


def test_account_page_requires_a_customer_login(client, employee):
    response = client.get(ACCOUNT_URL)
    assert response.status_code == 302
    assert reverse("accounts:login") in response.url
    client.force_login(employee)
    assert client.get(ACCOUNT_URL).status_code == 403


def test_wallet_shows_each_cards_transaction_history(client):
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(balance=Decimal("20.00"), owner=user.rewards_account)
    card.redeem(Decimal("6.25"))

    client.force_login(user)
    html = client.get(ACCOUNT_URL).content.decode()

    assert html.count('data-testid="gift-card-transaction"') == 2
    assert "Issued" in html and "Redeemed" in html and "-6.25" in html


def test_giving_away_my_card_releases_it_and_shows_the_code_once(client):
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(code="GIVE000000005555", balance=Decimal("9.00"), owner=user.rewards_account)
    client.force_login(user)

    response = client.post(reverse("payments:give_away_gift_card", args=[card.pk]))

    assert response.status_code == 302
    assert response.url == ACCOUNT_URL
    card.refresh_from_db()
    assert card.owner is None
    assert card.transactions.filter(kind=GiftCardTransaction.Kind.RELEASE).count() == 1
    first = client.get(ACCOUNT_URL)
    assert "GIVE-0000-0000-5555" in first.content.decode()
    assert list(first.context["gift_cards"]) == []
    assert "GIVE-0000-0000-5555" not in client.get(ACCOUNT_URL).content.decode()


def test_a_used_up_card_cant_be_given_away(client):
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(balance=Decimal("3.00"), owner=user.rewards_account)
    card.redeem(Decimal("3.00"))
    client.force_login(user)

    response = client.post(reverse("payments:give_away_gift_card", args=[card.pk]), follow=True)

    card.refresh_from_db()
    assert card.owner == user.rewards_account
    assert not card.transactions.filter(kind=GiftCardTransaction.Kind.RELEASE).exists()
    assert "no balance left" in response.content.decode()


def test_give_away_needs_post(client):
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(owner=user.rewards_account)
    client.force_login(user)
    assert client.get(reverse("payments:give_away_gift_card", args=[card.pk])).status_code == 405


def test_a_released_card_can_be_added_by_another_customer(client):
    giver, friend = VerifiedCustomerFactory(), VerifiedCustomerFactory()
    card = GiftCardFactory(code="FRND000000006666", balance=Decimal("11.00"), owner=giver.rewards_account)
    client.force_login(giver)
    client.post(reverse("payments:give_away_gift_card", args=[card.pk]))

    client.force_login(friend)
    response = client.post(reverse("payments:add_gift_card"), {"code": "frnd-0000-0000-6666"}, follow=True)

    card.refresh_from_db()
    assert card.owner == friend.rewards_account
    assert card.balance == Decimal("11.00")
    assert [c.pk for c in response.context["gift_cards"]] == [card.pk]


def test_adding_a_code_refuses_unknown_and_other_peoples_cards(client):
    user = VerifiedCustomerFactory()
    theirs = GiftCardFactory(code="OWND000000007777", owner=RewardsAccountFactory())
    client.force_login(user)

    unknown = client.post(reverse("payments:add_gift_card"), {"code": "NOPE-NOPE-NOPE-NOPE"}, follow=True)
    owned = client.post(reverse("payments:add_gift_card"), {"code": "OWND000000007777"}, follow=True)

    assert "couldn&#x27;t find a gift card" in unknown.content.decode()
    assert "belongs to another account" in owned.content.decode()
    theirs.refresh_from_db()
    assert theirs.owner != user.rewards_account
    assert list(owned.context["gift_cards"]) == []


def test_unverified_customers_cant_add_a_gift_card(client, customer):
    card = GiftCardFactory(code="UNVR000000008888")
    client.force_login(customer)

    response = client.post(reverse("payments:add_gift_card"), {"code": "UNVR000000008888"}, follow=True)

    card.refresh_from_db()
    assert card.owner is None
    assert "Verify your phone to add a gift card" in response.content.decode()
