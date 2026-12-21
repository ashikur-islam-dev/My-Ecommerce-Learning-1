from django.urls import path

from .views import (
    TicketListCreateAPIView,
    TicketDetailAPIView,
    TicketStaffUpdateAPIView,
    TicketMessageListCreateAPIView,
    DisputeListCreateAPIView,
    DisputeDetailAPIView,
    DisputeStaffReviewAPIView,
)

urlpatterns = [
    path("tickets/", TicketListCreateAPIView.as_view(), name="ticket-list-create"),
    path("tickets/<int:pk>/", TicketDetailAPIView.as_view(), name="ticket-detail"),
    path("tickets/<int:pk>/staff/", TicketStaffUpdateAPIView.as_view(), name="ticket-staff-update"),
    path("tickets/<int:ticket_id>/messages/", TicketMessageListCreateAPIView.as_view(), name="ticket-messages"),
    path("disputes/", DisputeListCreateAPIView.as_view(), name="dispute-list-create"),
    path("disputes/<int:pk>/", DisputeDetailAPIView.as_view(), name="dispute-detail"),
    path("disputes/<int:pk>/review/", DisputeStaffReviewAPIView.as_view(), name="dispute-review"),
]
