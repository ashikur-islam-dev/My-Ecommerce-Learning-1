from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, Variant

from .models import Cart, CartItem, Wishlist, Coupon
from .serializers import (
    CartSerializer,
    CartItemSerializer,
    WishlistSerializer,
    CouponSerializer,
)
from .services import calculate_cart_total

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer



class CartAPIView(generics.RetrieveAPIView):
    serializer_class = CartSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        cart, created = Cart.objects.get_or_create(
            user=self.request.user
        )
        return cart


class CartItemListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        cart, created = Cart.objects.get_or_create(
            user=self.request.user
        )
        return CartItem.objects.filter(cart=cart).select_related(
            "product",
            "variant",
        )

    def perform_create(self, serializer):
        cart, created = Cart.objects.get_or_create(
            user=self.request.user
        )

        product = serializer.validated_data["product"]
        variant = serializer.validated_data["variant"]
        quantity = serializer.validated_data["quantity"]

        if variant.product_id != product.id:
            raise ValidationError(
                {"variant": "This variant does not belong to the selected product."}
            )

        if not product.is_active:
            raise ValidationError(
                {"product": "This product is not available."}
            )

        if variant.stock < quantity:
            raise ValidationError(
                {"quantity": "Requested quantity exceeds available stock."}
            )

        item, created = CartItem.objects.get_or_create(
            cart=cart,
            variant=variant,
            defaults={
                "product": product,
                "quantity": quantity,
            },
        )

        if not created:
            new_quantity = item.quantity + quantity

            if variant.stock < new_quantity:
                raise ValidationError(
                    {"quantity": "Requested quantity exceeds available stock."}
                )

            item.quantity = new_quantity
            item.save(update_fields=["quantity", "updated_at"])


class CartItemDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return CartItem.objects.filter(
            cart__user=self.request.user
        ).select_related("product", "variant")

    def perform_update(self, serializer):
        item = self.get_object()
        quantity = serializer.validated_data.get(
            "quantity",
            item.quantity,
        )

        if quantity < 1:
            raise ValidationError(
                {"quantity": "Quantity must be at least 1."}
            )

        if item.variant.stock < quantity:
            raise ValidationError(
                {"quantity": "Requested quantity exceeds available stock."}
            )

        serializer.save()


class WishlistListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = WishlistSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Wishlist.objects.filter(
            user=self.request.user
        ).select_related("product")

    def perform_create(self, serializer):
        product = serializer.validated_data["product"]

        if not product.is_active:
            raise ValidationError(
                {"product": "This product is not available."}
            )

        if Wishlist.objects.filter(
            user=self.request.user,
            product=product,
        ).exists():
            raise ValidationError(
                {"product": "This product is already in your wishlist."}
            )

        serializer.save(user=self.request.user)


class WishlistDetailAPIView(generics.DestroyAPIView):
    serializer_class = WishlistSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Wishlist.objects.filter(
            user=self.request.user
        )


class CouponValidationAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="cart_validate_coupon",
        request=inline_serializer(
            name="CouponValidationRequest",
            fields={"code": serializers.CharField()},
        ),
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        coupon_code = request.data.get("code")

        if not coupon_code:
            raise ValidationError(
                {"code": "Coupon code is required."}
            )

        cart = get_object_or_404(
            Cart,
            user=request.user,
        )

        result = calculate_cart_total(
            cart,
            coupon_code=coupon_code,
        )

        if result["coupon_discount"] == 0:
            return Response(
                {"detail": "Coupon is invalid or does not meet the requirements."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "code": coupon_code,
            "subtotal": result["subtotal"],
            "coupon_discount": result["coupon_discount"],
            "total": result["total"],
        })


class CouponListAPIView(generics.ListAPIView):
    serializer_class = CouponSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Coupon.objects.filter(is_active=True)

