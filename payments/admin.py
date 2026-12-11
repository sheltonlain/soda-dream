from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import GiftCard, GiftCardTransaction, Payment


class ReadOnlyAdmin(ModelAdmin):
    """View only: balances and payments change only through model methods that also write the ledger."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class GiftCardTransactionInline(TabularInline):
    model = GiftCardTransaction
    extra = 0
    can_delete = False
    fields = ("created_at", "kind", "amount", "balance_before", "balance_after", "payment")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(GiftCard)
class GiftCardAdmin(ReadOnlyAdmin):
    list_display = ("display_code", "balance", "is_active", "owner", "created_at")
    list_filter = ("is_active",)
    search_fields = ("code", "owner__phone")
    inlines = [GiftCardTransactionInline]


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("pk", "order", "method", "amount", "gift_card", "card_last4", "processor_id", "created_at")
    list_filter = ("method",)
    search_fields = ("processor_id", "order__pk")
