from django.contrib import admin

from .models import Order, OrderItem, OrderItemAddIn


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    raw_id_fields = ("item_size",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """Uses the default manager (all_objects), so carts are visible here for debugging."""

    list_display = ("pk", "placed_by", "status", "order_type", "created_at")
    list_filter = ("status", "order_type")
    search_fields = ("placed_by__username", "placed_by__email")
    raw_id_fields = ("placed_by",)
    inlines = [OrderItemInline]


@admin.register(OrderItemAddIn)
class OrderItemAddInAdmin(admin.ModelAdmin):
    """Read-mostly view of add-ins on order lines, for debugging."""

    list_display = ("order_item", "add_in", "quantity", "unit_price", "free_quantity")
    raw_id_fields = ("order_item", "add_in")
