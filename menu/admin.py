from django.contrib import admin

from .models import AddIn, AddInCategory, MenuCategory, MenuItem, MenuItemSize, RewardItem, Size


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
    filter_horizontal = ("allowed_add_in_categories",)
    inlines = [MenuItemSizeInline]


class AddInInline(admin.TabularInline):
    model = AddIn
    extra = 1


@admin.register(AddInCategory)
class AddInCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "min_choices", "max_choices", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    inlines = [AddInInline]


@admin.register(AddIn)
class AddInAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "is_sold_out", "is_active", "display_order")
    list_filter = ("category", "is_sold_out", "is_active")
    list_editable = ("price", "is_sold_out", "is_active")
    search_fields = ("name",)


@admin.register(RewardItem)
class RewardItemAdmin(admin.ModelAdmin):
    list_display = ("name", "points_cost", "size", "free_add_ins", "is_active")
    list_filter = ("is_active", "eligible_categories")
    list_editable = ("points_cost", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("eligible_categories",)
