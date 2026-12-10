from django.urls import path

from .views import (
    CartAPIView,
    CartItemListCreateAPIView,
    CartItemDetailAPIView,
    WishlistListCreateAPIView,
    WishlistDetailAPIView,
    CouponValidationAPIView,
    CouponListAPIView,
)

urlpatterns = [
    path("", CartAPIView.as_view(), name="cart-detail"),

    path(
        "items/",
        CartItemListCreateAPIView.as_view(),
        name="cart-item-list-create",
    ),
    path(
        "items/<int:pk>/",
        CartItemDetailAPIView.as_view(),
        name="cart-item-detail",
    ),

    path(
        "wishlist/",
        WishlistListCreateAPIView.as_view(),
        name="wishlist-list-create",
    ),
    path(
        "wishlist/<int:pk>/",
        WishlistDetailAPIView.as_view(),
        name="wishlist-detail",
    ),

    path(
        "coupons/",
        CouponListAPIView.as_view(),
        name="coupon-list",
    ),
    path(
        "coupons/validate/",
        CouponValidationAPIView.as_view(),
        name="coupon-validate",
    ),
]

