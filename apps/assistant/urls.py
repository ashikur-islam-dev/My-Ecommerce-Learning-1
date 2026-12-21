from django.urls import path

from .views import (
    AssistantChatAPIView,
    AssistantSessionListAPIView,
    AssistantSessionDetailAPIView,
    AssistantUsageAPIView,
)

urlpatterns = [
    path("chat/", AssistantChatAPIView.as_view(), name="assistant-chat"),
    path("sessions/", AssistantSessionListAPIView.as_view(), name="assistant-sessions"),
    path("sessions/<int:pk>/", AssistantSessionDetailAPIView.as_view(), name="assistant-session-detail"),
    path("usage/", AssistantUsageAPIView.as_view(), name="assistant-usage"),
]
