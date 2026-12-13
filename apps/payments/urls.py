
from django.urls import path

from .views import (
    CheckoutAPIView,
    SSLCommerzSuccessCallbackAPIView,
    SSLCommerzFailCallbackAPIView,
    SSLCommerzCancelCallbackAPIView,
    SSLCommerzIPNAPIView,
)

urlpatterns = [
    path("checkout/", CheckoutAPIView.as_view(), name="checkout"),

    path(
        "callback/success/",
        SSLCommerzSuccessCallbackAPIView.as_view(),
        name="sslcommerz-success",
    ),
    path(
        "callback/fail/",
        SSLCommerzFailCallbackAPIView.as_view(),
        name="sslcommerz-fail",
    ),
    path(
        "callback/cancel/",
        SSLCommerzCancelCallbackAPIView.as_view(),
        name="sslcommerz-cancel",
    ),
    path(
        "ipn/",
        SSLCommerzIPNAPIView.as_view(),
        name="sslcommerz-ipn",
    ),
]
