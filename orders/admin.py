from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .forms import SlotOverrideForm, StoreSettingsForm
from .models import Order, OrderItem, OrderItemAddIn, OrderStatusChange, SlotOverride, StoreHours, StoreSettings


class OrderItemInline(TabularInline):
    model = OrderItem
    extra = 0
    raw_id_fields = ("item_size",)


class OrderStatusChangeInline(TabularInline):
    model = OrderStatusChange
    extra = 0
    can_delete = False
    fields = ("changed_at", "from_status", "to_status", "changed_by", "reason")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    """Uses the default manager (all_objects), so carts are visible here for debugging."""

    list_display = ("pk", "customer_name", "placed_by", "status", "order_type", "pickup_time", "total", "created_at")
    list_filter = ("status", "order_type")
    search_fields = ("customer_name", "placed_by__username", "placed_by__email")
    raw_id_fields = ("placed_by", "rewards_account", "gift_card")
    # Status changes go through Order.change_status; totals are snapshots taken at placement.
    readonly_fields = ("status", "subtotal", "discount_total", "tax", "total")
    inlines = [OrderItemInline, OrderStatusChangeInline]


@admin.register(OrderItemAddIn)
class OrderItemAddInAdmin(ModelAdmin):
    """Read-mostly view of add-ins on order lines, for debugging."""

    list_display = ("order_item", "add_in", "quantity", "unit_price", "free_quantity")
    raw_id_fields = ("order_item", "add_in")


@admin.register(StoreHours)
class StoreHoursAdmin(ModelAdmin):
    list_display = ("day_of_week", "open_time", "close_time", "max_orders_per_slot")


@admin.register(SlotOverride)
class SlotOverrideAdmin(ModelAdmin):
    """Overlaps are rejected by SlotOverride.clean(). Same form as /manage/slot-overrides/."""

    form = SlotOverrideForm
    list_display = ("date", "start_time", "end_time", "max_orders", "reason", "created_by")
    list_filter = ("date",)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(StoreSettings)
class StoreSettingsAdmin(ModelAdmin):
    """A single row: it can be edited but not added twice or deleted. Same form as /manage/settings/."""

    form = StoreSettingsForm
    list_display = ("__str__", "tax_rate", "min_lead_minutes", "upcoming_window_minutes", "default_slot_capacity")

    def has_add_permission(self, request):
        return not StoreSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
