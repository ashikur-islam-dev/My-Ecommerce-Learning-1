from django.contrib import admin

from .models import Order, OrderItem, ReturnRequest


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = (
        "product",
        "variant",
        "product_name",
        "variant_size",
        "quantity",
        "unit_price",
        "discount_percentage",
        "line_total",
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "user",
        "status",
        "delivery_method",
        "total_amount",
        "created_at",
    )
    list_filter = ("status", "delivery_method", "created_at")
    search_fields = ("order_number", "user__email")
    readonly_fields = (
        "order_number",
        "created_at",
        "updated_at",
    )
    inlines = [OrderItemInline]


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "product_name",
        "order",
        "quantity",
        "unit_price",
        "status",
    )
    list_filter = ("status",)
    search_fields = (
        "product_name",
        "order__order_number",
    )


@admin.register(ReturnRequest)
class ReturnRequestAdmin(admin.ModelAdmin):
    list_display = (
        "order_item",
        "user",
        "status",
        "reviewed_by",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = (
        "user__email",
        "order_item__product_name",
    )
    readonly_fields = ("created_at", "updated_at")

