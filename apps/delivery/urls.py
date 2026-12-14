from django.urls import path

from .views import (
    AdminDriverApplicationListAPIView,
    AdminDriverApplicationReviewAPIView,
    AdminDriverKYCReviewAPIView,
    DriverApplicationCreateAPIView,
    DriverAvailabilityAPIView,
    DriverDocumentDownloadAPIView,
    DriverMeAPIView,
)

urlpatterns = [
    path(
        "applications/",
        DriverApplicationCreateAPIView.as_view(),
        name="driver-application-create",
    ),
    path(
        "me/",
        DriverMeAPIView.as_view(),
        name="driver-me",
    ),
    path(
        "availability/",
        DriverAvailabilityAPIView.as_view(),
        name="driver-availability",
    ),
    path(
        "admin/applications/",
        AdminDriverApplicationListAPIView.as_view(),
        name="admin-driver-applications",
    ),
    path(
        "admin/applications/<int:pk>/review/",
        AdminDriverApplicationReviewAPIView.as_view(),
        name="admin-driver-application-review",
    ),
    path(
        "admin/applications/<int:pk>/kyc/",
        AdminDriverKYCReviewAPIView.as_view(),
        name="admin-driver-kyc-review",
    ),
    path(
        "documents/<str:document_type>/",
        DriverDocumentDownloadAPIView.as_view(),
        name="driver-document-download",
    ),
]
