from django.contrib import admin

from .models import CustomRequest, Measurement


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "user", "unit", "created_at")
    list_filter = ("unit", "created_at")
    search_fields = ("name", "user__username", "user__email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(CustomRequest)
class CustomRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "vendor",
        "status",
        "quote_amount",
        "delivery_method",
        "created_at",
    )
    list_filter = ("status", "delivery_method", "created_at")
    search_fields = (
        "customer__username",
        "customer__email",
        "vendor__user__username",
        "description",
    )
    readonly_fields = ("created_at", "updated_at")
