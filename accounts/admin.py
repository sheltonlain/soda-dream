from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group
from unfold.admin import ModelAdmin, TabularInline
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import PointsTransaction, RewardsAccount, User

# Re-register Group with Unfold's styling.
admin.site.unregister(Group)


@admin.register(Group)
class SodaDreamGroupAdmin(GroupAdmin, ModelAdmin):
    pass


@admin.register(User)
class SodaDreamUserAdmin(UserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("username", "email", "first_name", "last_name", "phone")
    readonly_fields = ("is_staff", "is_superuser", "phone_verified_at", "last_login", "date_joined")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "email", "phone", "phone_verified_at")}),
        (
            "Role and access",
            {
                "fields": ("role", "is_active", "is_staff", "is_superuser"),
                "description": "Staff and superuser status follow the role: only admins can open Django admin.",
            },
        ),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("username", "email", "role", "password1", "password2")}),)


class PointsTransactionInline(TabularInline):
    model = PointsTransaction
    extra = 0
    can_delete = False
    fields = ("created_at", "kind", "points", "created_by")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        # Points change only through RewardsAccount.add_points so the balance and ledger stay in step.
        return False


@admin.register(RewardsAccount)
class RewardsAccountAdmin(ModelAdmin):
    list_display = ("__str__", "name", "user", "points_balance", "created_at")
    search_fields = ("phone", "name", "user__username", "user__email", "user__first_name", "user__last_name")
    readonly_fields = ("points_balance", "created_at")
    autocomplete_fields = ("user",)
    inlines = [PointsTransactionInline]
