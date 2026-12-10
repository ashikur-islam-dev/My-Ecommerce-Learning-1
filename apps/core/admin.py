from django.contrib import admin

from .models import SiteSetting


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    list_display = (
        "commission_percentage",
        "payout_hold_hours",
        "return_window_days",
        "monthly_statement_day",
        "updated_at",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

