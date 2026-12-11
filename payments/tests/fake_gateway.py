"""An in-memory stand-in for payments.gateway, so tests never call Stripe."""

import itertools

from payments import gateway
from payments.gateway import PaymentResult, RefundResult


class FakeGateway:
    """Records payments and refunds. Tests set a payment's status to act like the card was charged or declined."""

    def __init__(self):
        self.payments = {}  # processor_id -> PaymentResult
        self.refunds = []  # (processor_id, amount_cents)
        self.refund_status = gateway.SUCCEEDED
        self._refund_keys = {}  # idempotency_key -> RefundResult
        self._ids = itertools.count(1)

    # The gateway interface ------------------------------------------------------------------------

    def is_configured(self):
        return True

    def publishable_key(self):
        return "pk_test_fake"

    def prepare_payment(self, amount_cents, order_id, processor_id=""):
        existing = self.payments.get(processor_id)
        if existing and existing.succeeded:
            return existing
        if existing and existing.order_id == order_id:
            return self._save(existing.processor_id, amount_cents, order_id, "requires_payment_method")
        return self._save(f"pi_fake_{next(self._ids)}", amount_cents, order_id, "requires_payment_method")

    def get_payment(self, processor_id):
        return self.payments.get(processor_id) or PaymentResult(status=gateway.ERROR, error="No such payment.")

    def refund(self, processor_id, amount_cents, idempotency_key=""):
        """Like Stripe: a repeated key returns the first result, and a payment can't be refunded past its amount."""
        if idempotency_key in self._refund_keys:
            return self._refund_keys[idempotency_key]
        refunded = sum(amount for pid, amount in self.refunds if pid == processor_id)
        charged = self.payments[processor_id].amount_cents if processor_id in self.payments else None
        if charged is not None and refunded + amount_cents > charged:
            result = RefundResult(status=gateway.FAILED, processor_id=processor_id, error="Already refunded.")
        else:
            result = RefundResult(status=self.refund_status, processor_id=processor_id)
            if self.refund_status != gateway.FAILED:
                self.refunds.append((processor_id, amount_cents))
        if idempotency_key:
            self._refund_keys[idempotency_key] = result
        return result

    # Test helpers ---------------------------------------------------------------------------------

    def charge(self, amount_cents, order_id, status=gateway.SUCCEEDED, last4="4242"):
        """A payment the customer has already confirmed in the browser (or that was declined)."""
        return self._save(f"pi_fake_{next(self._ids)}", amount_cents, order_id, status, last4)

    def _save(self, processor_id, amount_cents, order_id, status, last4=""):
        result = PaymentResult(
            status=status,
            processor_id=processor_id,
            amount_cents=amount_cents,
            order_id=order_id,
            card_last4=last4 if status == gateway.SUCCEEDED else "",
            client_secret=f"{processor_id}_secret",
        )
        self.payments[processor_id] = result
        return result


def install(monkeypatch):
    fake = FakeGateway()
    for name in ("is_configured", "publishable_key", "prepare_payment", "get_payment", "refund"):
        monkeypatch.setattr(gateway, name, getattr(fake, name))
    return fake
