from django.urls import path

from .views import (
    AdminGrowthSettingsAPIView,
    AdminProcessRewardsAPIView,
    AdminReferralRewardsAPIView,
    AdminTopVendorCandidatesAPIView,
    AdminTopVendorToggleAPIView,
    MyReferralAPIView,
    TopVendorListAPIView,
)

urlpatterns = [
    path("referral/me/", MyReferralAPIView.as_view(), name="my-referral"),
    path("top-vendors/", TopVendorListAPIView.as_view(), name="top-vendors"),

    path("admin/settings/", AdminGrowthSettingsAPIView.as_view(), name="growth-settings"),
    path("admin/referral-rewards/", AdminReferralRewardsAPIView.as_view(), name="admin-referral-rewards"),
    path("admin/process-rewards/", AdminProcessRewardsAPIView.as_view(), name="admin-process-rewards"),
    path("admin/top-vendor-candidates/", AdminTopVendorCandidatesAPIView.as_view(), name="top-vendor-candidates"),
    path("admin/top-vendors/<int:vendor_id>/", AdminTopVendorToggleAPIView.as_view(), name="top-vendor-toggle"),
]
