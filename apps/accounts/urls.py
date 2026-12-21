from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from .views import (
    CurrentUserAPIView,
    RegistrationAPIView,
    AddressListCreateAPIView,
    AddressDetailAPIView,
)

urlpatterns = [
    path("auth/register/", RegistrationAPIView.as_view(), name="register"),
    path("auth/login/", TokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("me/", CurrentUserAPIView.as_view(), name="current-user"),
    path("addresses/", AddressListCreateAPIView.as_view(), name="address-list-create"),
    path(
        "addresses/<int:pk>/",
        AddressDetailAPIView.as_view(),
        name="address-detail",
    ),
]

