from django.contrib import admin

from .models import MenuCategory, MenuItem, MenuItemSize, Size


@admin.register(MenuCategory)
class MenuCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


@admin.register(Size)
class SizeAdmin(admin.ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


class MenuItemSizeInline(admin.TabularInline):
    model = MenuItemSize
    extra = 1
    min_num = 1


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "is_active", "is_sold_out", "is_popular", "display_order")
    list_filter = ("category", "is_active", "is_sold_out", "is_popular")
    search_fields = ("name", "description")
    readonly_fields = ("slug",)
    inlines = [MenuItemSizeInline]
