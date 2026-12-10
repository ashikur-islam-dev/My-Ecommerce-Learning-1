from rest_framework import serializers

from .models import Cart, CartItem, Wishlist, Coupon


class CartItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(
        source="product.name",
        read_only=True,
    )
    variant_size = serializers.CharField(
        source="variant.size",
        read_only=True,
    )

    class Meta:
        model = CartItem
        fields = [
            "id",
            "product",
            "product_name",
            "variant",
            "variant_size",
            "quantity",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)

    class Meta:
        model = Cart
        fields = [
            "id",
            "items",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WishlistSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(
        source="product.name",
        read_only=True,
    )

    class Meta:
        model = Wishlist
        fields = [
            "id",
            "product",
            "product_name",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
        ]


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = [
            "id",
            "code",
            "discount_percentage",
            "minimum_order_amount",
            "is_active",
            "valid_from",
            "valid_until",
        ]
        read_only_fields = fields
    
