from django.urls import path

from .views import (
    CurrentUserAPIView,
    AddressListCreateAPIView,
    AddressDetailAPIView,
)

urlpatterns = [
    path("me/", CurrentUserAPIView.as_view(), name="current-user"),
    path("addresses/", AddressListCreateAPIView.as_view(), name="address-list-create"),
    path(
        "addresses/<int:pk>/",
        AddressDetailAPIView.as_view(),
        name="address-detail",
    ),
]

