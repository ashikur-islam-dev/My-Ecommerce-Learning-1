from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class ChatSession(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assistant_sessions",
    )
    title = models.CharField(max_length=200, default="New conversation")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["user", "-updated_at"], name="assistant_user_updated_idx"),
        ]

    def __str__(self):
        return f"Assistant session #{self.pk} - {self.user_id}"


class ChatMessage(BaseModel):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["session", "created_at"], name="assistant_msg_session_idx"),
        ]

    def __str__(self):
        return f"{self.role} - Session #{self.session_id}"


class AssistantUsage(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assistant_usage",
    )
    usage_date = models.DateField()
    request_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "usage_date"],
                name="unique_assistant_daily_usage",
            ),
        ]

    def __str__(self):
        return f"{self.user_id} - {self.usage_date}: {self.request_count}"
