"""The real gateway module with the Stripe client stubbed out: only plain values come back."""

from types import SimpleNamespace

import pytest
import stripe

from payments import gateway


def intent(**overrides):
    values = {
        "id": "pi_123",
        "status": "requires_payment_method",
        "amount": 650,
        "metadata": {"order_id": "7"},
        "client_secret": "pi_123_secret",
        "payment_method": None,
    }
    return stripe.PaymentIntent.construct_from({**values, **overrides}, "sk_test_stub")  # a real Stripe object


class StubIntents:
    def __init__(self, current=None, error=None):
        self.current, self.error, self.calls = current, error, []

    def _answer(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        if self.error:
            raise self.error
        return self.current

    def create(self, params):
        self.current = intent(amount=params["amount"], metadata=params["metadata"])
        return self._answer("create", params)

    def retrieve(self, processor_id, params=None):
        return self._answer("retrieve", processor_id)

    def update(self, processor_id, params):
        self.current = intent(**{**self.current.to_dict(), "amount": params["amount"]})
        return self._answer("update", processor_id, params)


@pytest.fixture
def stub(monkeypatch):
    holder = SimpleNamespace(intents=StubIntents(), refunds=SimpleNamespace())
    client = SimpleNamespace(v1=SimpleNamespace(payment_intents=holder.intents, refunds=holder.refunds))
    monkeypatch.setattr(gateway, "_client", lambda: client)
    return holder


def test_prepare_creates_a_payment_with_the_order_in_its_metadata(stub):
    result = gateway.prepare_payment(650, 7)

    assert isinstance(result, gateway.PaymentResult)
    assert (result.processor_id, result.amount_cents, result.order_id, result.client_secret) == (
        "pi_123",
        650,
        7,
        "pi_123_secret",
    )
    assert stub.intents.calls[0][1][0]["metadata"] == {"order_id": "7"}


def test_prepare_updates_an_unpaid_payment_for_the_same_order(stub):
    stub.intents.current = intent()

    result = gateway.prepare_payment(450, 7, "pi_123")

    assert [name for name, *_ in stub.intents.calls] == ["retrieve", "update"]
    assert result.amount_cents == 450


def test_get_payment_reads_the_card_last4(stub):
    stub.intents.current = intent(
        status="succeeded", payment_method=SimpleNamespace(card=SimpleNamespace(last4="4242"))
    )

    result = gateway.get_payment("pi_123")

    assert result.succeeded and result.card_last4 == "4242"


def test_stripe_errors_never_leave_the_gateway(stub):
    stub.intents.error = stripe.APIConnectionError("network down")
    stub.refunds.create = lambda params, options=None: (_ for _ in ()).throw(stripe.InvalidRequestError("no", "amount"))

    assert gateway.get_payment("pi_123").status == gateway.ERROR
    assert gateway.prepare_payment(650, 7).status == gateway.ERROR
    assert gateway.refund("pi_123", 650).status == gateway.FAILED


@pytest.mark.parametrize(
    ("stripe_status", "status"),
    [("succeeded", "succeeded"), ("pending", "pending"), ("requires_action", "pending"), ("failed", "failed")],
)
def test_refund_statuses_map_to_succeeded_pending_or_failed(stub, stripe_status, status):
    stub.refunds.create = lambda params, options=None: stripe.Refund.construct_from(
        {"id": "re_1", "status": stripe_status}, "k"
    )

    assert gateway.refund("pi_123", 650).status == status


def test_a_refund_sends_its_idempotency_key(stub):
    calls = []

    def create(params, options=None):
        calls.append((params, options))
        return stripe.Refund.construct_from({"id": "re_1", "status": "succeeded"}, "k")

    stub.refunds.create = create

    gateway.refund("pi_123", 650, idempotency_key="cancel-payment-9")
    gateway.refund("pi_123", 650)

    assert calls == [
        ({"payment_intent": "pi_123", "amount": 650}, {"idempotency_key": "cancel-payment-9"}),
        ({"payment_intent": "pi_123", "amount": 650}, {}),
    ]
