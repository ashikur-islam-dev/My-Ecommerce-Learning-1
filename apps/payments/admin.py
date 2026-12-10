from django.contrib import admin

from .models import Payment, Refund


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "transaction_id",
        "user",
        "amount",
        "gateway",
        "status",
        "created_at",
    )
    list_filter = ("status", "gateway", "currency")
    search_fields = (
        "transaction_id",
        "gateway_transaction_id",
        "user__email",
    )
    readonly_fields = (
        "idempotency_key",
        "created_at",
        "updated_at",
        "validated_at",
    )


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "payment",
        "amount",
        "status",
        "reviewed_by",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = (
        "payment__transaction_id",
        "gateway_refund_id",
    )
    readonly_fields = (
        "created_at",
        "updated_at",
        "reviewed_at",
    )