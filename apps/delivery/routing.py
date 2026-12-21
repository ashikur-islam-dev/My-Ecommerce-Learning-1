from django.urls import path

from .consumers import (
    DriverLocationConsumer,
    CustomerDeliveryTrackingConsumer,
)

websocket_urlpatterns = [
    path(
        "ws/delivery/driver/",
        DriverLocationConsumer.as_asgi(),
    ),
    path(
        "ws/delivery/customer/<uuid:order_number>/",
        CustomerDeliveryTrackingConsumer.as_asgi(),
    ),
]
