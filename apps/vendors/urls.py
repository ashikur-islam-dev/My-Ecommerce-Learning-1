from django.urls import path

from .views import (
    VendorApplicationCreateAPIView,
    VendorProfileAPIView,
    ShowroomListCreateAPIView,
    ShowroomDetailAPIView,
)

urlpatterns = [
    path(
        "apply/",
        VendorApplicationCreateAPIView.as_view(),
        name="vendor-apply",
    ),
    path(
        "me/",
        VendorProfileAPIView.as_view(),
        name="vendor-profile",
    ),
    path(
        "showrooms/",
        ShowroomListCreateAPIView.as_view(),
        name="showroom-list-create",
    ),
    path(
        "showrooms/<int:pk>/",
        ShowroomDetailAPIView.as_view(),
        name="showroom-detail",
    ),
]
