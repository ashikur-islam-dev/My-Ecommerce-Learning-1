from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, Address


@admin.register(User)
class CustomUserAdmin(UserAdmin):

    list_display = (
        "email",
        "phone_number",
        "role",
        "email_verified",
        "phone_verified",
        "is_staff",
        "is_active",
    )

    list_filter = (
        "role",
        "email_verified",
        "phone_verified",
        "is_staff",
        "is_active",
    )

    search_fields = (
        "email",
        "phone_number",
    )

    ordering = ("email",)

    fieldsets = (
        (None, {
            "fields": ("email", "password"),
        }),
        ("Personal Information", {
            "fields": ("first_name", "last_name", "phone_number"),
        }),
        ("RONGORA Account", {
            "fields": ("role", "email_verified", "phone_verified"),
        }),
        ("Permissions", {
            "fields": (
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            ),
        }),
        ("Important Dates", {
            "fields": ("last_login", "date_joined"),
        }),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "email",
                "phone_number",
                "role",
                "password1",
                "password2",
                "is_staff",
                "is_superuser",
            ),
        }),
    )

    filter_horizontal = (
        "groups",
        "user_permissions",
    )


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "phone_number",
        "city",
        "user",
        "is_default",
    )
    list_filter = ("city", "is_default")
    search_fields = ("full_name", "phone_number", "city")
    readonly_fields = ("created_at", "updated_at")
    


