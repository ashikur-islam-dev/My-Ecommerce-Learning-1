from rest_framework import serializers

from apps.catalog.models import Product

from .models import Event, Invitation
from .services import (
    create_event,
    update_event,
    validate_event_data,
)


class EventSerializer(serializers.ModelSerializer):
    organizer_email = serializers.EmailField(
        source="organizer.email",
        read_only=True,
    )
    selected_product_name = serializers.CharField(
        source="selected_product.name",
        read_only=True,
    )

    selected_product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.filter(
            is_active=True,
            category__is_active=True,
            vendor__application_status="approved",
        ).select_related("category", "vendor")
    )

    class Meta:
        model = Event
        fields = [
            "id",
            "organizer",
            "organizer_email",
            "title",
            "description",
            "selected_product",
            "selected_product_name",
            "event_date",
            "order_deadline",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "organizer",
            "organizer_email",
            "selected_product_name",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        validate_event_data(attrs, instance=self.instance)
        return attrs

    def create(self, validated_data):
        return create_event(
            organizer=self.context["request"].user,
            validated_data=validated_data,
        )

    def update(self, instance, validated_data):
        return update_event(
            event=instance,
            validated_data=validated_data,
        )


class InvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class InvitationSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(
        source="event.title",
        read_only=True,
    )
    invited_user_email = serializers.EmailField(
        source="invited_user.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Invitation
        fields = [
            "id",
            "event",
            "event_title",
            "email",
            "invited_user",
            "invited_user_email",
            "token",
            "status",
            "accepted_at",
            "order",
            "created_at",
        ]
        read_only_fields = fields
