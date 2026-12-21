from django.contrib import admin

from .models import Event, Invitation


class InvitationInline(admin.TabularInline):
    model = Invitation
    extra = 0
    fields = (
        "email",
        "invited_user",
        "status",
        "accepted_at",
        "order",
    )
    readonly_fields = ("accepted_at",)
    show_change_link = True


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "organizer",
        "selected_product",
        "event_date",
        "order_deadline",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "event_date", "created_at")
    search_fields = (
        "title",
        "organizer__email",
        "selected_product__name",
    )
    autocomplete_fields = ("organizer", "selected_product")
    readonly_fields = ("created_at", "updated_at")
    inlines = (InvitationInline,)


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "event",
        "invited_user",
        "status",
        "accepted_at",
        "order",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = (
        "email",
        "event__title",
        "invited_user__email",
    )
    autocomplete_fields = ("event", "invited_user", "order")
    readonly_fields = ("token", "created_at", "updated_at")
