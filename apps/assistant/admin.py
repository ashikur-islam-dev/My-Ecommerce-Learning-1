from django.contrib import admin

from .models import AssistantUsage, ChatMessage, ChatSession


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ("role", "content", "created_at")
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "title", "is_active", "created_at")
    list_filter = ("is_active", "created_at")
    search_fields = ("user__email", "title")
    readonly_fields = ("created_at", "updated_at")
    inlines = [ChatMessageInline]


@admin.register(AssistantUsage)
class AssistantUsageAdmin(admin.ModelAdmin):
    list_display = ("user", "usage_date", "request_count")
    list_filter = ("usage_date",)
    search_fields = ("user__email",)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "role", "created_at")
    list_filter = ("role", "created_at")
    search_fields = ("content", "session__user__email")
