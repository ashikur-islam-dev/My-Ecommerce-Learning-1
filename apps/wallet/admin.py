from django.contrib import admin

from .models import LedgerEntry, Withdrawal, Statement


class ReadOnlyFinancialAdmin(admin.ModelAdmin):
    """
    Financial records can be viewed in Django Admin,
    but cannot be created, edited, or deleted directly.
    """

    def get_readonly_fields(self, request, obj=None):
        return tuple(
            field.name for field in self.model._meta.fields
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj)

    def get_actions(self, request):
        return None


@admin.register(LedgerEntry)
class LedgerEntryAdmin(ReadOnlyFinancialAdmin):
    list_display = (
        "id",
        "vendor",
        "entry_type",
        "amount",
        "order_item",
        "available_at",
        "created_at",
    )
    list_filter = ("entry_type", "created_at")
    search_fields = (
        "vendor__business_name",
        "description",
    )


@admin.register(Withdrawal)
class WithdrawalAdmin(ReadOnlyFinancialAdmin):
    list_display = (
        "id",
        "vendor",
        "amount",
        "status",
        "reviewed_by",
        "reviewed_at",
        "paid_at",
    )
    list_filter = ("status", "created_at")
    search_fields = (
        "vendor__business_name",
        "payout_reference",
    )


@admin.register(Statement)
class StatementAdmin(ReadOnlyFinancialAdmin):
    list_display = (
        "id",
        "vendor",
        "period_start",
        "period_end",
        "opening_balance",
        "closing_balance",
        "generated_at",
    )
    list_filter = ("period_start", "period_end")
    search_fields = ("vendor__business_name",)
