import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction

PHONE_CODE_LIFETIME = timedelta(minutes=10)
PHONE_CODE_MAX_ATTEMPTS = 5
PHONE_CODE_RESEND_WAIT = timedelta(seconds=60)


def normalize_phone(value):
    """Return a US phone number as 10 digits, or raise ValidationError."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValidationError("Enter a 10-digit US phone number.")
    return digits


def clean_account_name(name):
    name = (name or "").strip()
    if len(name) > RewardsAccount._meta.get_field("name").max_length:
        raise ValidationError("Keep the name shorter.")
    return name


def format_phone(digits):
    if len(digits or "") != 10:
        return digits or ""
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


class SodaDreamUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Superusers are admins; is_staff then follows from the role in User.save().
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        EMPLOYEE = "employee", "Employee"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)

    # Phone verification. `phone` is the number being verified (10 digits); once verified, the
    # linked RewardsAccount holds the live number. The code is stored hashed, never in plain text.
    phone = models.CharField(max_length=10, blank=True)
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    phone_code_hash = models.CharField(max_length=128, blank=True)
    phone_code_expires_at = models.DateTimeField(null=True, blank=True)
    phone_code_attempts = models.PositiveSmallIntegerField(default=0)

    objects = SodaDreamUserManager()

    def save(self, *args, **kwargs):
        # Only admins may open Django admin, with full rights there. Both flags are
        # derived from role and never set directly.
        is_admin = self.role == self.Role.ADMIN
        self.is_staff = is_admin
        self.is_superuser = is_admin
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "role" in update_fields:
            kwargs["update_fields"] = {*update_fields, "is_staff", "is_superuser"}
        super().save(*args, **kwargs)

    @property
    def is_employee_or_admin(self):
        return self.role in {self.Role.EMPLOYEE, self.Role.ADMIN}

    @property
    def is_phone_verified(self):
        return self.phone_verified_at is not None

    @property
    def needs_phone_verification(self):
        """Customers must verify a phone before checking out or linking to a rewards account."""
        return self.role == self.Role.CUSTOMER and not self.is_phone_verified

    @property
    def phone_code_sent_at(self):
        if self.phone_code_expires_at is None:
            return None
        return self.phone_code_expires_at - PHONE_CODE_LIFETIME


class RewardsAccount(models.Model):
    """Everything customer-owned hangs off this account, keyed by a unique phone number.

    Walk-ins get one with only a phone number (and optionally a name); it links to a User once they verify that
    phone, and the User's name is shown from then on.
    """

    phone = models.CharField(max_length=10, unique=True)
    name = models.CharField(
        max_length=80, blank=True, help_text="A walk-in's name, so staff can confirm it before redeeming points."
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rewards_account",
    )
    points_balance = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["phone"]

    def __str__(self):
        return format_phone(self.phone)

    def clean(self):
        self.phone = normalize_phone(self.phone)

    @property
    def display_name(self):
        """Who this account belongs to: the online account's name once linked, else the walk-in name ("" if none)."""
        if self.user_id:
            return self.user.get_full_name() or self.user.get_username()
        return self.name

    def set_name(self, name, by):
        """Staff save or correct a walk-in's name."""
        if not by.is_employee_or_admin:
            raise PermissionDenied
        name = clean_account_name(name)
        self.name = name
        self.save(update_fields=["name"])

    @transaction.atomic
    def add_points(self, points, kind, created_by=None, order=None):
        """Change the balance and write the matching ledger row together."""
        account = RewardsAccount.objects.select_for_update().get(pk=self.pk)
        account.points_balance += points
        account.save(update_fields=["points_balance"])
        self.points_balance = account.points_balance
        return PointsTransaction.objects.create(
            account=self, kind=kind, points=points, created_by=created_by, order=order
        )


class PointsTransactionQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Staff see every points row; customers only their own rewards account's."""
        if user.is_employee_or_admin:
            return self
        account = getattr(user, "rewards_account", None)
        if account is None:
            return self.none()
        return self.filter(account=account)


class PointsTransaction(models.Model):
    """Ledger of every points change. An order earns points at most once (a DB constraint)."""

    class Kind(models.TextChoices):
        EARN = "earn", "Earned"
        REDEEM = "redeem", "Redeemed"
        ADJUST = "adjust", "Adjustment / refund"

    account = models.ForeignKey(RewardsAccount, on_delete=models.PROTECT, related_name="points_transactions")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    points = models.IntegerField(help_text="Signed: positive adds points, negative spends them.")
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, null=True, blank=True, related_name="points_transactions"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = PointsTransactionQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["order"], condition=models.Q(kind="earn"), name="earn_once_per_order"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {self.points:+d}"
