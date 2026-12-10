from rest_framework import serializers

from .models import User, Address


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone_number",
            "role",
            "email_verified",
            "phone_verified",
        )
        read_only_fields = (
            "id",
            "role",
            "email_verified",
            "phone_verified",
        )


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = (
            "id",
            "user",
            "full_name",
            "phone_number",
            "address_line",
            "city",
            "state",
            "postal_code",
            "is_default",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "user",
            "created_at",
            "updated_at",
        )

