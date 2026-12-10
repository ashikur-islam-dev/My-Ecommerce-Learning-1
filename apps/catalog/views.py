from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated, AllowAny

from .models import Category, Product
from .serializers import CategorySerializer, ProductSerializer


class CategoryListAPIView(generics.ListAPIView):
    queryset = Category.objects.filter(is_active=True)
    serializer_class = CategorySerializer
    permission_classes = [AllowAny]


class ProductListAPIView(generics.ListAPIView):
    serializer_class = ProductSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = Product.objects.filter(
            is_active=True,
            category__is_active=True,
            vendor__application_status="approved",
        ).select_related(
            "category",
            "vendor",
        ).prefetch_related(
            "variants",
            "images",
        )

        category_id = self.request.query_params.get("category")
        search = self.request.query_params.get("search")
        min_price = self.request.query_params.get("min_price")
        max_price = self.request.query_params.get("max_price")

        if category_id:
            queryset = queryset.filter(category_id=category_id)

        if search:
            queryset = queryset.filter(name__icontains=search)

        if min_price:
            queryset = queryset.filter(price__gte=min_price)

        if max_price:
            queryset = queryset.filter(price__lte=max_price)

        return queryset


class VendorProductListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Product.objects.filter(
            vendor__user=self.request.user,
        ).select_related(
            "category",
            "vendor",
        ).prefetch_related(
            "variants",
            "images",
        )

    def perform_create(self, serializer):
        try:
            vendor = self.request.user.vendor_profile
        except Exception:
            raise ValidationError(
                {"detail": "You must apply as a vendor first."}
            )

        if vendor.application_status != "approved":
            raise ValidationError(
                {"detail": "Your vendor application is not approved."}
            )

        serializer.save(vendor=vendor)


class VendorProductDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Product.objects.filter(
            vendor__user=self.request.user,
        ).select_related(
            "category",
            "vendor",
        ).prefetch_related(
            "variants",
            "images",
        )
    
