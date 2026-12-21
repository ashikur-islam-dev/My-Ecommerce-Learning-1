from rest_framework import serializers

from django.contrib.auth import get_user_model

from apps.orders.models import Order

from .models import Ticket, ChatMessage, Dispute
from .services import SUPPORT_ROLES

User = get_user_model()


class ChatMessageSerializer(serializers.ModelSerializer):
    sender_email = serializers.EmailField(
        source="sender.email",
        read_only=True,
    )

    class Meta:
        model = ChatMessage
        fields = (
            "id", "ticket", "sender", "sender_email",
            "message", "is_read", "read_at", "created_at",
        )
        read_only_fields = (
            "id", "ticket", "sender", "sender_email",
            "is_read", "read_at", "created_at",
        )


class TicketSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(
        source="user.email",
        read_only=True,
    )
    assigned_to_email = serializers.EmailField(
        source="assigned_to.email",
        read_only=True,
        allow_null=True,
    )
    messages = ChatMessageSerializer(many=True, read_only=True)

    class Meta:
        model = Ticket
        fields = (
            "id", "user", "user_email", "order",
            "assigned_to", "assigned_to_email",
            "subject", "description", "category",
            "priority", "status", "resolved_at",
            "closed_at", "messages", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "user", "user_email",
            "assigned_to", "assigned_to_email",
            "status", "resolved_at", "closed_at",
            "messages", "created_at", "updated_at",
        )


class TicketCreateSerializer(serializers.ModelSerializer):
    order = serializers.PrimaryKeyRelatedField(
        queryset=Order.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Ticket
        fields = ("order", "subject", "description", "category", "priority")

    def validate_order(self, order):
        if order and order.user_id != self.context["request"].user.id:
            raise serializers.ValidationError(
                "You can only attach your own order."
            )
        return order


class TicketStaffUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=Ticket.Status.choices,
        required=False,
    )
    priority = serializers.ChoiceField(
        choices=Ticket.Priority.choices,
        required=False,
    )
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(
            is_active=True,
            is_staff=True,
            role__in=SUPPORT_ROLES,
        ),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "At least one field is required."
            )
        return attrs


class DisputeCreateSerializer(serializers.Serializer):
    order = serializers.PrimaryKeyRelatedField(
        queryset=Order.objects.all(),
    )
    reason = serializers.CharField(min_length=10, max_length=5000)

    def validate_order(self, order):
        if order.user_id != self.context["request"].user.id:
            raise serializers.ValidationError(
                "You can only raise a dispute for your own order."
            )
        return order


class DisputeSerializer(serializers.ModelSerializer):
    order_number = serializers.UUIDField(
        source="order.order_number",
        read_only=True,
    )
    raised_by_email = serializers.EmailField(
        source="raised_by.email",
        read_only=True,
    )
    assigned_to_email = serializers.EmailField(
        source="assigned_to.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Dispute
        fields = (
            "id", "order", "order_number", "raised_by",
            "raised_by_email", "assigned_to", "assigned_to_email",
            "ticket", "reason", "resolution_note",
            "status", "resolved_at", "created_at", "updated_at",
        )
        read_only_fields = fields


class DisputeReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=Dispute.Status.choices,
        required=False,
    )
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(
            is_active=True,
            is_staff=True,
            role__in=SUPPORT_ROLES,
        ),
        required=False,
        allow_null=True,
    )
    resolution_note = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "At least one field is required."
            )
        return attrs
