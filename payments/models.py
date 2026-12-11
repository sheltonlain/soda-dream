import re
import secrets
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction

GIFT_CARD_CODE_LENGTH = 16
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread


def normalize_gift_card_code(value):
    """A gift card code as stored: uppercase letters and digits, no spaces or dashes."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def ensure_payments_cover(total, amounts):
    """Raise ValidationError unless the payment `amounts` add up to exactly the order `total`.

    Overpaying fails too: cash change is never stored, only the order's share of the cash.
    """
    paid = sum(amounts, Decimal("0.00"))
    if paid < total:
        raise ValidationError(f"Payments cover ${paid} of ${total}. Record ${total - paid} more.")
    if paid > total:
        raise ValidationError(f"Payments add up to ${paid}, more than the ${total} total.")


def format_gift_card_code(code):
    """'DEMO2026GIFT0050' as 'DEMO-2026-GIFT-0050'."""
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


class GiftCardQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Staff see every card; customers only cards owned by their rewards account."""
        if user.is_employee_or_admin:
            return self
        account = getattr(user, "rewards_account", None)
        if account is None:
            return self.none()
        return self.filter(owner=account)

    def usable(self):
        """Cards with money left on them."""
        return self.filter(is_active=True, balance__gt=0)


class GiftCard(models.Model):
    """A stored-value card. Its balance changes only through methods that also write a GiftCardTransaction."""

    code = models.CharField(max_length=GIFT_CARD_CODE_LENGTH, unique=True)
    balance = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    is_active = models.BooleanField(default=True, help_text="Inactive at $0; reactivated on reload or refund.")
    owner = models.ForeignKey(
        "accounts.RewardsAccount", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_cards"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = GiftCardQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(balance__gte=0), name="gift_card_balance_not_negative")
        ]

    def __str__(self):
        return f"{self.display_code} (${self.balance})"

    @property
    def display_code(self):
        return format_gift_card_code(self.code)

    @property
    def last4(self):
        return self.code[-4:]

    @classmethod
    @transaction.atomic
    def issue(cls, amount, code=None, owner=None):
        """Create a card with a starting balance and its issue ledger row."""
        amount = Decimal(amount)
        if amount <= 0:
            raise ValidationError("A gift card needs a balance above $0.")
        card = cls.objects.create(code=normalize_gift_card_code(code) or cls._new_code(), owner=owner)
        card._apply(amount, GiftCardTransaction.Kind.ISSUE)
        return card

    @classmethod
    def _new_code(cls):
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(GIFT_CARD_CODE_LENGTH))
            if not cls.objects.filter(code=code).exists():
                return code

    @classmethod
    def find(cls, code):
        """The card with this code (any formatting), or a ValidationError."""
        card = cls.objects.filter(code=normalize_gift_card_code(code)).first()
        if card is None:
            raise ValidationError("We couldn't find a gift card with that code.")
        return card

    def is_usable_by(self, account):
        return account is not None and self.owner_id == account.pk and self.is_active and self.balance > 0

    @transaction.atomic
    def claim(self, account):
        """Save this card to a rewards account. A card owned by another account can't be claimed."""
        card = GiftCard.objects.select_for_update().get(pk=self.pk)
        if card.owner_id == account.pk:
            return  # already theirs
        if card.owner_id is not None:
            raise PermissionDenied("This gift card belongs to another account.")
        if not card.is_active or card.balance <= 0:
            raise ValidationError("This gift card has no balance left.")
        card.owner = account
        card.save(update_fields=["owner"])
        self.owner = account
        card._write_ledger(Decimal("0.00"), GiftCardTransaction.Kind.CLAIM, card.balance)

    @transaction.atomic
    def release(self, account):
        """Give this card away: clear its owner so someone else can claim it by code. $0 cards can't be released."""
        card = GiftCard.objects.select_for_update().get(pk=self.pk)
        if account is None or card.owner_id != account.pk:
            raise PermissionDenied("This gift card isn't yours to give away.")
        if not card.is_active or card.balance <= 0:
            raise ValidationError("This gift card has no balance left, so it can't be given away.")
        card.owner = None
        card.save(update_fields=["owner"])
        self.owner = None
        card._write_ledger(Decimal("0.00"), GiftCardTransaction.Kind.RELEASE, card.balance)

    @transaction.atomic
    def redeem(self, amount, payment=None):
        """Spend `amount` from this card. Raises ValidationError if the balance is too low."""
        amount = Decimal(amount)
        card = GiftCard.objects.select_for_update().get(pk=self.pk)
        if amount <= 0:
            raise ValidationError("Enter an amount above $0.")
        if not card.is_active or card.balance < amount:
            raise ValidationError(f"Gift card {card.display_code} doesn't have ${amount} left.")
        txn = card._apply(-amount, GiftCardTransaction.Kind.REDEEM, payment)
        self.balance, self.is_active = card.balance, card.is_active
        return txn

    @transaction.atomic
    def refund(self, amount, payment=None):
        """Put `amount` back on this card (a cancelled order), reactivating it if it was used up."""
        amount = Decimal(amount)
        if amount <= 0:
            raise ValidationError("Enter an amount above $0.")
        card = GiftCard.objects.select_for_update().get(pk=self.pk)
        txn = card._apply(amount, GiftCardTransaction.Kind.REFUND, payment)
        self.balance, self.is_active = card.balance, card.is_active
        return txn

    def _apply(self, amount, kind, payment=None):
        """Change the balance and write the matching ledger row. Callers hold the row lock."""
        before = self.balance
        self.balance = before + amount
        self.is_active = self.balance > 0
        self.save(update_fields=["balance", "is_active"])
        return self._write_ledger(amount, kind, before, payment)

    def _write_ledger(self, amount, kind, before, payment=None):
        return GiftCardTransaction.objects.create(
            gift_card=self, kind=kind, amount=amount, balance_before=before, balance_after=self.balance, payment=payment
        )


class GiftCardTransaction(models.Model):
    """Ledger of every gift card change, written together with the balance."""

    class Kind(models.TextChoices):
        ISSUE = "issue", "Issued"
        RELOAD = "reload", "Reloaded"
        REDEEM = "redeem", "Redeemed"
        REFUND = "refund", "Refunded"
        RELEASE = "release", "Given away"
        CLAIM = "claim", "Claimed"
        PURCHASE = "purchase", "Purchased"  # reserved for online gift card sales

    gift_card = models.ForeignKey(GiftCard, on_delete=models.PROTECT, related_name="transactions")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(max_digits=8, decimal_places=2, help_text="Signed: negative spends.")
    balance_before = models.DecimalField(max_digits=8, decimal_places=2)
    balance_after = models.DecimalField(max_digits=8, decimal_places=2)
    payment = models.ForeignKey(
        "Payment", on_delete=models.PROTECT, null=True, blank=True, related_name="gift_card_transactions"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount:+}"


class Payment(models.Model):
    """Money in (positive) or a refund (negative) for an order."""

    class Method(models.TextChoices):
        STRIPE_CARD = "stripe_card", "Card (online)"
        STORE_CARD = "store_card", "Card (store terminal)"
        CASH = "cash", "Cash"
        GIFT_CARD = "gift_card", "Gift card"

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    method = models.CharField(max_length=20, choices=Method.choices)
    amount = models.DecimalField(max_digits=8, decimal_places=2, help_text="Refunds are negative rows.")
    gift_card = models.ForeignKey(GiftCard, on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    card_last4 = models.CharField(max_length=4, blank=True)
    processor_id = models.CharField(max_length=255, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.get_method_display()} ${self.amount}"

    @property
    def description(self):
        if self.gift_card_id:
            return f"Gift card ••••{self.gift_card.last4}"
        if self.card_last4:
            return f"{self.get_method_display()} ••••{self.card_last4}"
        return self.get_method_display()
