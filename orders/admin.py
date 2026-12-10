from django.contrib import admin

from .models import Order, OrderItem, OrderItemAddIn, SlotOverride, StoreHours, StoreSettings


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    raw_id_fields = ("item_size",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """Uses the default manager (all_objects), so carts are visible here for debugging."""

    list_display = ("pk", "placed_by", "status", "order_type", "pickup_time", "created_at")
    list_filter = ("status", "order_type")
    search_fields = ("placed_by__username", "placed_by__email")
    raw_id_fields = ("placed_by",)
    inlines = [OrderItemInline]


@admin.register(OrderItemAddIn)
class OrderItemAddInAdmin(admin.ModelAdmin):
    """Read-mostly view of add-ins on order lines, for debugging."""

    list_display = ("order_item", "add_in", "quantity", "unit_price", "free_quantity")
    raw_id_fields = ("order_item", "add_in")


@admin.register(StoreHours)
class StoreHoursAdmin(admin.ModelAdmin):
    list_display = ("day_of_week", "open_time", "close_time", "max_orders_per_slot")


@admin.register(SlotOverride)
class SlotOverrideAdmin(admin.ModelAdmin):
    """Overlaps are rejected by SlotOverride.clean(). Custom pages arrive in Phase 22."""

    list_display = ("date", "start_time", "end_time", "max_orders", "reason", "created_by")
    list_filter = ("date",)
    exclude = ("created_by",)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(StoreSettings)
class StoreSettingsAdmin(admin.ModelAdmin):
    """A single row: it can be edited but not added twice or deleted."""

    list_display = ("__str__", "tax_rate", "min_lead_minutes", "upcoming_window_minutes", "default_slot_capacity")

    def has_add_permission(self, request):
        return not StoreSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
