"""The payment processor boundary. Every Stripe call goes through here (added in Phase 9).

Callers get plain values only: no Stripe objects or exceptions leave this module.
"""

from django.conf import settings


def is_configured():
    """True when processor keys are set, so card payments can be taken."""
    return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_PUBLISHABLE_KEY)
