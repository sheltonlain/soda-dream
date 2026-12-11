"""Account workflows that touch several models. Each runs in one database transaction."""

import math
import secrets

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    PHONE_CODE_LIFETIME,
    PHONE_CODE_MAX_ATTEMPTS,
    PHONE_CODE_RESEND_WAIT,
    RewardsAccount,
    User,
    clean_account_name,
    format_phone,
    normalize_phone,
)
from .sms import send_sms


class PhoneVerificationError(Exception):
    """A verification step failed; the message is safe to show the customer."""


def send_phone_code(user):
    """Send a fresh 6-digit code to the user's phone. Refused within 60 seconds of the last one."""
    if not user.phone:
        raise PhoneVerificationError("Add a phone number first.")
    seconds_left = resend_wait_seconds(user)
    if seconds_left:
        raise PhoneVerificationError(f"Please wait {seconds_left} seconds before requesting another code.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    user.phone_code_hash = make_password(code)
    user.phone_code_expires_at = timezone.now() + PHONE_CODE_LIFETIME
    user.phone_code_attempts = 0
    user.save(update_fields=["phone_code_hash", "phone_code_expires_at", "phone_code_attempts"])
    send_sms(user.phone, f"Your Soda Dream code is {code}. It expires in 10 minutes.")


def resend_wait_seconds(user):
    """Seconds until another code may be sent (0 when a resend is allowed now)."""
    if user.phone_code_sent_at is None:
        return 0
    remaining = (user.phone_code_sent_at + PHONE_CODE_RESEND_WAIT - timezone.now()).total_seconds()
    return max(0, math.ceil(remaining))


def verify_phone(user, code):
    """Check the code, then link the user to the rewards account for their phone (or create one).

    Checking and linking share one transaction. A wrong guess must still be counted, so code errors
    are raised only after the transaction has committed the attempt.
    """
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        error = _check_code(user, code)
        if error is None:
            return _link_rewards_account(user)
    raise PhoneVerificationError(error)


def _check_code(user, code):
    """Return an error message for a bad code (counting the attempt), or None when it matches."""
    if (
        not user.phone_code_hash
        or user.phone_code_attempts >= PHONE_CODE_MAX_ATTEMPTS
        or timezone.now() >= user.phone_code_expires_at
    ):
        return "This code has expired or is used up. Request a new code."
    if check_password(code, user.phone_code_hash):
        return None
    user.phone_code_attempts += 1
    user.save(update_fields=["phone_code_attempts"])
    left = PHONE_CODE_MAX_ATTEMPTS - user.phone_code_attempts
    if left == 0:
        return "That code isn't right, and it's now used up. Request a new code."
    return f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left."


def _link_rewards_account(user):
    account, _ = RewardsAccount.objects.select_for_update().get_or_create(phone=user.phone)
    if account.user_id not in (None, user.pk):
        raise PhoneVerificationError(
            f"{format_phone(user.phone)} already belongs to another online account. Please ask staff for help."
        )
    account.user = user
    account.save(update_fields=["user"])

    user.phone_verified_at = timezone.now()
    user.phone_code_hash = ""
    user.phone_code_expires_at = None
    user.phone_code_attempts = 0
    user.save(update_fields=["phone_verified_at", "phone_code_hash", "phone_code_expires_at", "phone_code_attempts"])
    return account


def find_rewards_account(phone, by):
    """Staff look up a walk-in's rewards account by phone. Returns it, or None if the number has none."""
    if not by.is_employee_or_admin:
        raise PermissionDenied
    return RewardsAccount.objects.filter(phone=normalize_phone(phone)).first()


def create_rewards_account(phone, by, name=""):
    """Staff create a rewards account with a phone number and an optional name (no linked user). It links to an
    online account later, when that customer verifies the same phone."""
    if not by.is_employee_or_admin:
        raise PermissionDenied
    phone = normalize_phone(phone)
    name = clean_account_name(name)
    with transaction.atomic():
        account, created = RewardsAccount.objects.get_or_create(phone=phone, defaults={"name": name})
    if not created:
        raise ValidationError(f"{format_phone(phone)} already has a rewards account.")
    return account
