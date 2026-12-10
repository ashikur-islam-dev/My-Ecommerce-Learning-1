from datetime import timedelta
from django.utils import timezone
from rest_framework import serializers

from .models import Order, OrderItem, ReturnRequest


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = (
            "id",
            "product",
            "variant",
            "product_name",
            "variant_size",
            "quantity",
            "unit_price",
            "discount_percentage",
            "line_total",
            "status",
            "delivered_at",
            "created_at",
        )
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "status",
            "delivery_method",
            "delivery_address",
            "coupon_code",
            "subtotal",
            "discount_amount",
            "delivery_fee",
            "tip_amount",
            "total_amount",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ReturnRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReturnRequest
        fields = (
            "id",
            "order_item",
            "reason",
            "status",
            "reviewed_by",
            "reviewed_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "status",
            "reviewed_by",
            "reviewed_at",
            "created_at",
        )

    def validate_order_item(self, order_item):
        request = self.context["request"]

        if order_item.order.user != request.user:
            raise serializers.ValidationError(
                "You can only request a return for your own order."
            )

        if order_item.status != OrderItem.Status.DELIVERED:
            raise serializers.ValidationError(
                "A return can only be requested for delivered items."
            )

        if not order_item.delivered_at:
            raise serializers.ValidationError(
                "Delivery timestamp is unavailable for this item."
            )

        deadline = order_item.delivered_at + timedelta(days=7)

        if timezone.now() > deadline:
            raise serializers.ValidationError(
                "The 7-day return window has expired."
            )

        if order_item.return_requests.filter(
            status__in=[
                ReturnRequest.Status.PENDING,
                ReturnRequest.Status.APPROVED,
                ReturnRequest.Status.RECEIVED,
                ReturnRequest.Status.COMPLETED,
            ]
        ).exists():
            raise serializers.ValidationError(
                "A return request already exists for this item."
            )

        return order_item