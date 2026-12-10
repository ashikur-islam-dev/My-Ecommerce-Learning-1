from rest_framework import serializers

from .models import Category, Product, ProductImage, Variant


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "is_active",
        ]
        read_only_fields = ["id"]


class VariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Variant
        fields = [
            "id",
            "size",
            "sku",
            "stock",
        ]
        read_only_fields = ["id"]


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = [
            "id",
            "image",
            "alt_text",
        ]
        read_only_fields = ["id"]


class ProductSerializer(serializers.ModelSerializer):
    variants = VariantSerializer(many=True, read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
    )
    vendor_name = serializers.CharField(
        source="vendor.business_name",
        read_only=True,
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "vendor_name",
            "category",
            "category_name",
            "name",
            "slug",
            "description",
            "price",
            "discount_percentage",
            "is_active",
            "variants",
            "images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "vendor_name",
            "created_at",
            "updated_at",
        ]

