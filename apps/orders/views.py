from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .models import Order, OrderItem, ReturnRequest
from .serializers import (
    OrderSerializer,
    OrderItemSerializer,
    ReturnRequestSerializer,
)
from .permissions import (
    IsOrderOwnerOrStaff,
    IsOrderItemOwnerOrVendor,
    IsReturnRequestOwnerOrStaff,
)
from .services import update_order_item_status


class OrderListAPIView(generics.ListAPIView):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Order.objects.filter(user=self.request.user)
            .prefetch_related("items")
            .order_by("-created_at")
        )


class OrderDetailAPIView(generics.RetrieveAPIView):
    serializer_class = OrderSerializer
    permission_classes = [
        IsAuthenticated,
        IsOrderOwnerOrStaff,
    ]
    lookup_field = "order_number"

    def get_queryset(self):
        queryset = Order.objects.prefetch_related("items")

        if self.request.user.is_staff:
            return queryset

        return queryset.filter(user=self.request.user)


class VendorOrderItemListAPIView(generics.ListAPIView):
    serializer_class = OrderItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        if user.is_staff:
            return OrderItem.objects.select_related(
                "order", "product", "variant"
            ).order_by("-created_at")

        return OrderItem.objects.filter(
            product__vendor__user=user
        ).select_related(
            "order", "product", "variant"
        ).order_by("-created_at")


class VendorOrderItemStatusUpdateAPIView(generics.UpdateAPIView):
    serializer_class = OrderItemSerializer
    permission_classes = [
        IsAuthenticated,
        IsOrderItemOwnerOrVendor,
    ]
    http_method_names = ["patch"]

    def get_queryset(self):
        return OrderItem.objects.select_related(
            "order", "product", "variant", "product__vendor"
        )

    def update(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Use the dedicated status update endpoint."
        )

    def partial_update(self, request, *args, **kwargs):
        order_item = self.get_object()

        if order_item.product.vendor.user_id != request.user.id:
            if not request.user.is_staff:
                raise PermissionDenied(
                    "You can only update your own products' order items."
                )

        new_status = request.data.get("status")

        if not new_status:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"status": "This field is required."})

        order_item = update_order_item_status(
            order_item=order_item,
            new_status=new_status,
        )

        return Response(
            self.get_serializer(order_item).data
        )


class ReturnRequestListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ReturnRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = ReturnRequest.objects.select_related(
            "order_item", "user", "reviewed_by"
        ).order_by("-created_at")

        if self.request.user.is_staff:
            return queryset

        return queryset.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ReturnRequestDetailAPIView(generics.RetrieveAPIView):
    serializer_class = ReturnRequestSerializer
    permission_classes = [
        IsAuthenticated,
        IsReturnRequestOwnerOrStaff,
    ]

    def get_queryset(self):
        queryset = ReturnRequest.objects.select_related(
            "order_item", "user", "reviewed_by"
        )

        if self.request.user.is_staff:
            return queryset

        return queryset.filter(user=self.request.user)