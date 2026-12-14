from django.contrib import admin

from .models import DeliveryAssignment, DriverOffer, DriverProfile


@admin.register(DriverProfile)
class DriverProfileAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "vehicle_type",
        "vehicle_registration_number",
        "application_status",
        "kyc_status",
        "is_online",
        "applied_at",
    )
    list_filter = (
        "application_status",
        "kyc_status",
        "is_online",
    )
    search_fields = (
        "user__email",
        "user__phone_number",
        "vehicle_registration_number",
    )
    readonly_fields = (
        "user",
        "vehicle_type",
        "vehicle_registration_number",
        "application_status",
        "kyc_status",
        "is_online",
        "latitude",
        "longitude",
        "last_location_at",
        "applied_at",
        "reviewed_at",
        "reviewed_by",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliveryAssignment)
class DeliveryAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "driver",
        "status",
        "assigned_at",
        "delivered_at",
    )
    list_filter = ("status",)
    readonly_fields = tuple(
        field.name for field in DeliveryAssignment._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DriverOffer)
class DriverOfferAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "assignment",
        "driver",
        "attempt_number",
        "status",
        "offered_at",
        "expires_at",
    )
    list_filter = ("status",)
    readonly_fields = tuple(
        field.name for field in DriverOffer._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
