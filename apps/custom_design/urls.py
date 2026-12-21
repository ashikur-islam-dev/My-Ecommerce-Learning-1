from django.urls import path

from .views import (
    MeasurementListCreateAPIView,
    MeasurementDetailAPIView,
    CustomRequestListCreateAPIView,
    CustomRequestDetailAPIView,
    VendorQuoteAPIView,
    VendorRejectCustomRequestAPIView,
    CustomerAcceptQuoteAPIView,
    VendorProductionStatusAPIView,
    CustomDesignCheckoutAPIView,
    VendorCompleteCustomPickupAPIView,
    CustomRequestReferenceImageAPIView,
)

urlpatterns = [
    path("measurements/", MeasurementListCreateAPIView.as_view(),
         name="measurement-list-create"),
    path("measurements/<int:pk>/", MeasurementDetailAPIView.as_view(),
         name="measurement-detail"),
    path("requests/", CustomRequestListCreateAPIView.as_view(),
         name="custom-request-list-create"),
    path("requests/<int:pk>/", CustomRequestDetailAPIView.as_view(),
         name="custom-request-detail"),
    path("requests/<int:pk>/quote/", VendorQuoteAPIView.as_view(),
         name="custom-request-quote"),
    path("requests/<int:pk>/reject/", VendorRejectCustomRequestAPIView.as_view(),
         name="custom-request-reject"),
    path("requests/<int:pk>/accept-quote/", CustomerAcceptQuoteAPIView.as_view(),
         name="custom-request-accept-quote"),
    path("requests/<int:pk>/checkout/",
         CustomDesignCheckoutAPIView.as_view(),
         name="custom-request-checkout"),
    path("requests/<int:pk>/production-status/",
         VendorProductionStatusAPIView.as_view(),
         name="custom-request-production-status"),
    path(
        "requests/<int:pk>/complete-pickup/",
        VendorCompleteCustomPickupAPIView.as_view(),
        name="custom-request-complete-pickup",
    ),
    path(
        "requests/<int:pk>/reference-image/",
        CustomRequestReferenceImageAPIView.as_view(),
        name="custom-request-reference-image",
    ),
]
