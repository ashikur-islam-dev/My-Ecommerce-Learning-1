from django.urls import path

from .views import (
    OrderListAPIView,
    OrderDetailAPIView,
    VendorOrderItemListAPIView,
    VendorOrderItemStatusUpdateAPIView,
    ReturnRequestListCreateAPIView,
    ReturnRequestDetailAPIView,
)

urlpatterns = [
    path("", OrderListAPIView.as_view(), name="order-list"),
    path(
        "<uuid:order_number>/",
        OrderDetailAPIView.as_view(),
        name="order-detail",
    ),
    path(
        "vendor/items/",
        VendorOrderItemListAPIView.as_view(),
        name="vendor-order-item-list",
    ),
    path(
        "vendor/items/<int:pk>/status/",
        VendorOrderItemStatusUpdateAPIView.as_view(),
        name="vendor-order-item-status",
    ),
    path(
        "returns/",
        ReturnRequestListCreateAPIView.as_view(),
        name="return-request-list-create",
    ),
    path(
        "returns/<int:pk>/",
        ReturnRequestDetailAPIView.as_view(),
        name="return-request-detail",
    ),
]