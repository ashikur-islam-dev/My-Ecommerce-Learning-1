from rest_framework import serializers

from .models import VendorProfile, Showroom


class VendorProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorProfile
        fields = (
            "id",
            "user",
            "business_name",
            "application_status",
            "kyc_status",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "user",
            "application_status",
            "kyc_status",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
            "created_at",
            "updated_at",
        )


class ShowroomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Showroom
        fields = (
            "id",
            "vendor",
            "name",
            "address",
            "opening_time",
            "closing_time",
            "application_status",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "vendor",
            "application_status",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
            "created_at",
            "updated_at",
        )
    
    