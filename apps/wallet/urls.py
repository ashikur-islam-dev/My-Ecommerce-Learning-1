from django.urls import path

from .views import (
    StaffWithdrawalListAPIView,
    StaffWithdrawalPayAPIView,
    StaffWithdrawalReviewAPIView,
    VendorLedgerListAPIView,
    VendorStatementListAPIView,
    VendorWalletAPIView,
    VendorWithdrawalDetailAPIView,
    VendorWithdrawalListCreateAPIView,
)


urlpatterns = [
    path("me/", VendorWalletAPIView.as_view(), name="wallet-me"),
    path("ledger/", VendorLedgerListAPIView.as_view(), name="wallet-ledger"),
    path(
        "withdrawals/",
        VendorWithdrawalListCreateAPIView.as_view(),
        name="wallet-withdrawals",
    ),
    path(
        "withdrawals/<int:pk>/",
        VendorWithdrawalDetailAPIView.as_view(),
        name="wallet-withdrawal-detail",
    ),
    path(
        "statements/",
        VendorStatementListAPIView.as_view(),
        name="wallet-statements",
    ),
    path(
        "admin/withdrawals/",
        StaffWithdrawalListAPIView.as_view(),
        name="wallet-admin-withdrawals",
    ),
    path(
        "admin/withdrawals/<int:pk>/review/",
        StaffWithdrawalReviewAPIView.as_view(),
        name="wallet-admin-withdrawal-review",
    ),
    path(
        "admin/withdrawals/<int:pk>/pay/",
        StaffWithdrawalPayAPIView.as_view(),
        name="wallet-admin-withdrawal-pay",
    ),
]
