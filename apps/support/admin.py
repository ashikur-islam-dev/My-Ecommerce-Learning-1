from django.contrib import admin

from .models import ChatMessage, Dispute, Ticket


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ("created_at", "updated_at")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        "id", "subject", "user", "category",
        "priority", "status", "assigned_to", "created_at",
    )
    list_filter = ("status", "priority", "category", "created_at")
    search_fields = (
        "subject", "description", "user__email",
        "assigned_to__email",
    )
    autocomplete_fields = ("user", "order", "assigned_to")
    readonly_fields = ("created_at", "updated_at")
    inlines = (ChatMessageInline,)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "ticket", "sender", "is_read", "created_at")
    list_filter = ("is_read", "created_at")
    search_fields = ("message", "sender__email", "ticket__subject")
    autocomplete_fields = ("ticket", "sender")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = (
        "id", "order", "raised_by", "status",
        "assigned_to", "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = (
        "reason", "order__order_number",
        "raised_by__email", "assigned_to__email",
    )
    autocomplete_fields = ("order", "raised_by", "assigned_to", "ticket")
    readonly_fields = ("created_at", "updated_at")
