from django.urls import path

from .views import (
    CategoryListAPIView,
    ProductListAPIView,
    VendorProductListCreateAPIView,
    VendorProductDetailAPIView,
)

urlpatterns = [
    path("categories/", CategoryListAPIView.as_view(), name="category-list"),
    path("products/", ProductListAPIView.as_view(), name="product-list"),
    path(
        "vendor/products/",
        VendorProductListCreateAPIView.as_view(),
        name="vendor-product-list-create",
    ),
    path(
        "vendor/products/<int:pk>/",
        VendorProductDetailAPIView.as_view(),
        name="vendor-product-detail",
    ),
]

