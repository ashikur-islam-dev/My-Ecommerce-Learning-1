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


class DriverOfferSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(
        source="assignment.order.order_number",
        read_only=True,
    )

    class Meta:
        from .models import DriverOffer
        model = DriverOffer
        fields = (
            "id", "assignment_id", "order_number",
            "attempt_number", "status", "offered_at",
            "expires_at", "responded_at",
        )
        read_only_fields = fields


class DriverOfferResponseSerializer(serializers.Serializer):
    accept = serializers.BooleanField()


class DriverAssignmentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(
        source="order.order_number",
        read_only=True,
    )
    driver_email = serializers.EmailField(
        source="driver.user.email",
        read_only=True,
        allow_null=True,
    )
    driver_vehicle_type = serializers.CharField(
        source="driver.vehicle_type",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        from .models import DeliveryAssignment
        model = DeliveryAssignment
        fields = (
            "id", "order_number", "status",
            "driver_email", "driver_vehicle_type",
            "assigned_at", "accepted_at", "picked_up_at",
            "on_the_way_at", "delivered_at",
        )
        read_only_fields = fields


class AdminDriverAssignmentSerializer(serializers.Serializer):
    driver_profile_id = serializers.IntegerField(min_value=1)


class DriverAssignmentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=("picked_up", "on_the_way")
    )


class DeliveryOTPVerifySerializer(serializers.Serializer):
    otp = serializers.RegexField(
        regex=r"^\d{6}$",
        error_messages={
            "invalid": "Enter a valid 6-digit delivery OTP."
        },
    )



class DriverLocationUpdateSerializer(serializers.Serializer):
    latitude = serializers.DecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=-90,
        max_value=90,
    )
    longitude = serializers.DecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=-180,
        max_value=180,
    )
