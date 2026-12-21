from django.contrib import admin

from .models import (
    GrowthSettings,
    Referral,
    ReferralProfile,
    ReferralReward,
    TopVendorBadge,
)


@admin.register(ReferralProfile)
class ReferralProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "code", "created_at")
    search_fields = ("user__email", "code")
    readonly_fields = ("code", "created_at", "updated_at")


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    list_display = ("referrer", "referred_user", "referral_code", "created_at")
    search_fields = ("referrer__email", "referred_user__email", "referral_code")
    readonly_fields = ("created_at", "updated_at")


@admin.register(ReferralReward)
class ReferralRewardAdmin(admin.ModelAdmin):
    list_display = ("beneficiary", "amount", "status", "eligible_at", "credited_at")
    list_filter = ("status",)
    search_fields = ("beneficiary__email",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(GrowthSettings)
class GrowthSettingsAdmin(admin.ModelAdmin):
    list_display = ("referral_reward_amount", "return_window_days", "updated_at")
    readonly_fields = ("created_at", "updated_at")


@admin.register(TopVendorBadge)
class TopVendorBadgeAdmin(admin.ModelAdmin):
    list_display = ("vendor", "is_active", "assigned_by", "assigned_at")
    list_filter = ("is_active",)
    search_fields = ("vendor__business_name", "vendor__user__email")
    readonly_fields = ("assigned_at", "created_at", "updated_at")
