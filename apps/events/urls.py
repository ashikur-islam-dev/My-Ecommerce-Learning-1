from django.urls import path

from .views import (
    EventListCreateAPIView,
    EventDetailAPIView,
    InvitationListCreateAPIView,
    InvitationAcceptAPIView,
    InvitationDeclineAPIView,
)

urlpatterns = [
    path(
        "",
        EventListCreateAPIView.as_view(),
        name="event-list-create",
    ),
    path(
        "invitations/<uuid:token>/accept/",
        InvitationAcceptAPIView.as_view(),
        name="event-invitation-accept",
    ),
    path(
        "invitations/<uuid:token>/decline/",
        InvitationDeclineAPIView.as_view(),
        name="event-invitation-decline",
    ),
    path(
        "<int:event_pk>/invitations/",
        InvitationListCreateAPIView.as_view(),
        name="event-invitation-list-create",
    ),
    path(
        "<int:pk>/",
        EventDetailAPIView.as_view(),
        name="event-detail",
    ),
]
