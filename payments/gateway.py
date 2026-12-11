"""The payment processor boundary. Every Stripe call goes through here.

Callers pass and get plain values only: amounts in cents, the order id, the processor's payment id, and the
small result objects below. No Stripe objects, other Stripe ids, or Stripe exceptions leave this module, so
switching processors means changing only this file and the checkout page's card form. Tests replace these
functions with a fake (see payments/tests/fake_gateway.py).
"""

import logging
from dataclasses import dataclass

import stripe
from django.conf import settings

logger = logging.getLogger(__name__)

SUCCEEDED = "succeeded"
PENDING = "pending"
FAILED = "failed"
ERROR = "error"  # the processor couldn't be reached or refused the request

# PaymentIntent statuses that can still take a new amount; any other status needs a fresh intent.
_UPDATABLE = {"requires_payment_method", "requires_confirmation", "requires_action"}


@dataclass(frozen=True)
class PaymentResult:
    """A card payment as the processor sees it. `status` is the processor's status, `succeeded` once charged."""

    status: str
    processor_id: str = ""
    amount_cents: int = 0
    order_id: int | None = None
    card_last4: str = ""
    client_secret: str = ""  # handed to the card form to confirm the payment in the browser
    error: str = ""

    @property
    def succeeded(self):
        return self.status == SUCCEEDED


@dataclass(frozen=True)
class RefundResult:
    """`status` is succeeded, pending (accepted, still processing), or failed."""

    status: str
    processor_id: str = ""
    error: str = ""

    @property
    def accepted(self):
        return self.status in {SUCCEEDED, PENDING}


def is_configured():
    """True when processor keys are set, so card payments can be taken."""
    return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_PUBLISHABLE_KEY)


def publishable_key():
    return settings.STRIPE_PUBLISHABLE_KEY


def _client():
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


def _error_message(e):
    return getattr(e, "user_message", None) or "Card payments aren't working right now. Please try again."


def _order_id(intent):
    """The order id saved in a PaymentIntent's metadata, as a string ('' if missing).

    Stripe objects aren't dicts (stripe-python 8+), so convert before reading keys.
    """
    metadata = intent.metadata.to_dict() if intent.metadata else {}
    return str(metadata.get("order_id", ""))


def _payment_result(intent):
    method = intent.payment_method if not isinstance(intent.payment_method, str) else None
    card = getattr(method, "card", None) if method else None
    order_id = _order_id(intent)
    return PaymentResult(
        status=intent.status,
        processor_id=intent.id,
        amount_cents=intent.amount,
        order_id=int(order_id) if order_id.isdigit() else None,
        card_last4=getattr(card, "last4", "") or "",
        client_secret=intent.client_secret or "",
    )


def prepare_payment(amount_cents, order_id, processor_id=""):
    """Create a card payment for `amount_cents`, or update the existing one if it can still change.

    The order id goes in the payment's metadata, so a later check (or webhook) knows which cart it paid for.
    Returns a PaymentResult; status `error` if the processor refused.
    """
    client = _client()
    try:
        if processor_id:
            intent = client.v1.payment_intents.retrieve(processor_id)
            if intent.status == SUCCEEDED:
                return _payment_result(intent)  # already paid: the caller completes the order
            if intent.status in _UPDATABLE and _order_id(intent) == str(order_id):
                intent = client.v1.payment_intents.update(processor_id, params={"amount": amount_cents})
                return _payment_result(intent)
        intent = client.v1.payment_intents.create(
            params={
                "amount": amount_cents,
                "currency": "usd",
                "automatic_payment_methods": {"enabled": True},
                "metadata": {"order_id": str(order_id)},
            }
        )
        return _payment_result(intent)
    except stripe.StripeError as e:
        logger.warning("Preparing a card payment for order %s failed: %s", order_id, e)
        return PaymentResult(status=ERROR, processor_id=processor_id, error=_error_message(e))


def get_payment(processor_id):
    """The current state of a card payment, as a PaymentResult (status `error` if it can't be read)."""
    try:
        intent = _client().v1.payment_intents.retrieve(processor_id, params={"expand": ["payment_method"]})
    except stripe.StripeError as e:
        logger.warning("Reading card payment %s failed: %s", processor_id, e)
        return PaymentResult(status=ERROR, processor_id=processor_id, error=_error_message(e))
    return _payment_result(intent)


def refund(processor_id, amount_cents, idempotency_key=""):
    """Refund `amount_cents` of a card payment. Returns a RefundResult: succeeded, pending, or failed.

    Repeating a call with the same `idempotency_key` returns the first call's result instead of refunding again
    (the processor keeps keys for about 24 hours), so a retry after a crash can't double-refund or get stuck.
    """
    options = {"idempotency_key": idempotency_key} if idempotency_key else {}
    try:
        result = _client().v1.refunds.create(
            params={"payment_intent": processor_id, "amount": amount_cents}, options=options
        )
    except stripe.StripeError as e:
        logger.error("Refunding card payment %s failed: %s", processor_id, e)
        return RefundResult(status=FAILED, processor_id=processor_id, error=_error_message(e))
    if result.status == SUCCEEDED:
        status = SUCCEEDED
    elif result.status in {"pending", "requires_action"}:
        status = PENDING
    else:
        status = FAILED
    return RefundResult(status=status, processor_id=processor_id, error=getattr(result, "failure_reason", "") or "")
