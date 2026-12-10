from django.contrib import admin

from .models import VendorProfile, Showroom


@admin.register(VendorProfile)
class VendorProfileAdmin(admin.ModelAdmin):
    list_display = (
        "business_name",
        "user",
        "application_status",
        "kyc_status",
        "applied_at",
    )
    list_filter = (
        "application_status",
        "kyc_status",
    )
    search_fields = (
        "business_name",
        "user__email",
        "user__phone_number",
    )
    readonly_fields = (
        "applied_at",
    )


@admin.register(Showroom)
class ShowroomAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "vendor",
        "application_status",
        "applied_at",
    )
    list_filter = (
        "application_status",
    )
    search_fields = (
        "name",
        "vendor__business_name",
        "vendor__user__email",
    )
    readonly_fields = (
        "applied_at",
    )

