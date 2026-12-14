from rest_framework import serializers

from .models import DriverProfile


class DriverApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = DriverProfile
        fields = (
            "profile_photo",
            "nid_front",
            "nid_back",
            "driving_license",
            "vehicle_document",
            "vehicle_type",
            "vehicle_registration_number",
        )

    def validate_vehicle_type(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Vehicle type is required.")
        return value

    def validate_vehicle_registration_number(self, value):
        value = value.strip().upper()

        if not value:
            raise serializers.ValidationError(
                "Vehicle registration number is required."
            )

        if DriverProfile.objects.filter(
            vehicle_registration_number=value
        ).exists():
            raise serializers.ValidationError(
                "This vehicle registration number is already registered."
            )

        return value


class DriverProfileSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(
        source="user.email",
        read_only=True,
    )

    class Meta:
        model = DriverProfile
        fields = (
            "id",
            "user_email",
            "vehicle_type",
            "vehicle_registration_number",
            "application_status",
            "kyc_status",
            "is_online",
            "latitude",
            "longitude",
            "last_location_at",
            "applied_at",
            "reviewed_at",
            "created_at",
        )
        read_only_fields = fields


class AdminDriverApplicationSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(
        source="user.email",
        read_only=True,
    )
    user_phone = serializers.CharField(
        source="user.phone_number",
        read_only=True,
    )

    class Meta:
        model = DriverProfile
        fields = (
            "id",
            "user_email",
            "user_phone",
            "vehicle_type",
            "vehicle_registration_number",
            "application_status",
            "kyc_status",
            "is_online",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
        )
        read_only_fields = fields


class DriverAvailabilitySerializer(serializers.Serializer):
    is_online = serializers.BooleanField()


class DriverApplicationReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()


class DriverKYCReviewSerializer(serializers.Serializer):
    verify = serializers.BooleanField()
