from rest_framework import serializers

from .models import (
    GrowthSettings,
    Referral,
    ReferralProfile,
    ReferralReward,
    TopVendorBadge,
)


class ReferralProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReferralProfile
        fields = ["code", "created_at"]
        read_only_fields = fields


class ReferralSerializer(serializers.ModelSerializer):
    referred_email = serializers.EmailField(source="referred_user.email", read_only=True)

    class Meta:
        model = Referral
        fields = ["id", "referred_email", "referral_code", "created_at"]
        read_only_fields = fields


class ReferralRewardSerializer(serializers.ModelSerializer):
    beneficiary_email = serializers.EmailField(source="beneficiary.email", read_only=True)

    class Meta:
        model = ReferralReward
        fields = [
            "id",
            "beneficiary_email",
            "amount",
            "status",
            "eligible_at",
            "credited_at",
            "note",
            "created_at",
        ]
        read_only_fields = fields


class GrowthSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = GrowthSettings
        fields = ["referral_reward_amount", "return_window_days"]
        read_only_fields = ["id"]

    def validate_referral_reward_amount(self, value):
        if value < 0:
            raise serializers.ValidationError("Reward amount cannot be negative.")
        return value

    def validate_return_window_days(self, value):
        if value < 1:
            raise serializers.ValidationError("Return window must be at least 1 day.")
        return value


class TopVendorToggleSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class TopVendorBadgeSerializer(serializers.ModelSerializer):
    vendor_name = serializers.CharField(source="vendor.business_name", read_only=True)

    class Meta:
        model = TopVendorBadge
        fields = ["id", "vendor", "vendor_name", "is_active", "assigned_at"]
        read_only_fields = fields
