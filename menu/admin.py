from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

from .models import AddIn, AddInCategory, MenuCategory, MenuItem, MenuItemSize, RewardItem, Size


@admin.register(MenuCategory)
class MenuCategoryAdmin(ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


@admin.register(Size)
class SizeAdmin(ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


class ViewOnlyMixin:
    """Menu items and add-ins are edited on the /manage/ pages (one editor, one set of rules); admin only shows them."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ManageLinkMixin:
    manage_url_name = ""

    @admin.display(description="Edit")
    def manage_link(self, obj):
        return format_html(
            '<a href="{}" class="text-primary-600 underline">Edit on Manage page</a>',
            reverse(self.manage_url_name, args=[obj.pk]),
        )


class MenuItemSizeInline(ViewOnlyMixin, TabularInline):
    model = MenuItemSize
    fields = ("size", "price")
    readonly_fields = fields
    extra = 0


@admin.register(MenuItem)
class MenuItemAdmin(ViewOnlyMixin, ManageLinkMixin, ModelAdmin):
    manage_url_name = "menu:manage_item_edit"
    list_display = ("name", "category", "has_sizes", "is_active", "is_sold_out", "is_popular", "manage_link")
    list_filter = ("category", "has_sizes", "is_active", "is_sold_out", "is_popular")
    search_fields = ("name", "description")
    fields = (
        "manage_link",
        "name",
        "slug",
        "category",
        "description",
        "photo",
        "has_sizes",
        "allowed_add_in_categories",
        "display_order",
        "is_popular",
        "is_sold_out",
        "is_active",
    )
    readonly_fields = fields
    inlines = [MenuItemSizeInline]


class AddInInline(ViewOnlyMixin, TabularInline):
    model = AddIn
    fields = ("name", "price", "is_sold_out", "is_active")
    readonly_fields = fields
    extra = 0


@admin.register(AddInCategory)
class AddInCategoryAdmin(ModelAdmin):
    list_display = ("name", "min_choices", "max_choices", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    inlines = [AddInInline]


@admin.register(AddIn)
class AddInAdmin(ViewOnlyMixin, ManageLinkMixin, ModelAdmin):
    manage_url_name = "menu:manage_add_in_edit"
    list_display = ("name", "category", "price", "is_sold_out", "is_active", "manage_link")
    list_filter = ("category", "is_sold_out", "is_active")
    search_fields = ("name",)
    fields = ("manage_link", "name", "category", "price", "display_order", "is_sold_out", "is_active")
    readonly_fields = fields


@admin.register(RewardItem)
class RewardItemAdmin(ModelAdmin):
    list_display = ("name", "points_cost", "size", "free_add_ins", "is_active")
    list_filter = ("is_active", "eligible_categories")
    list_editable = ("points_cost", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("eligible_categories",)
