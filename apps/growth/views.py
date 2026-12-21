from django.db import transaction
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import GrowthSettings, Referral, ReferralReward, TopVendorBadge
from .serializers import (
    GrowthSettingsSerializer,
    ReferralProfileSerializer,
    ReferralRewardSerializer,
    ReferralSerializer,
    TopVendorToggleSerializer,
    TopVendorBadgeSerializer,
)
from .tasks import process_referral_rewards_task
from .services import (
    create_referral_profile,
    get_top_vendor_candidates,
    get_growth_settings,
    set_top_vendor,
)


def is_admin_user(user):
    return user.is_authenticated and (
        user.is_superuser or user.role == "admin"
    )


class IsRongoraAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return is_admin_user(request.user)


class MyReferralAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = create_referral_profile(user=request.user)
        referrals = Referral.objects.filter(
            referrer=request.user
        ).select_related("referred_user")

        rewards = ReferralReward.objects.filter(
            beneficiary=request.user
        )

        return Response({
            "profile": ReferralProfileSerializer(profile).data,
            "referrals": ReferralSerializer(referrals, many=True).data,
            "rewards": ReferralRewardSerializer(rewards, many=True).data,
        })


class TopVendorListAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from apps.vendors.models import VendorProfile

        vendors = (
            VendorProfile.objects.filter(
                application_status=VendorProfile.ApplicationStatus.APPROVED,
                kyc_status=VendorProfile.KYCStatus.VERIFIED,
                top_vendor_badge__is_active=True,
            )
            .select_related("user")
            .order_by("business_name")
        )

        return Response([
            {
                "vendor_id": vendor.pk,
                "business_name": vendor.business_name,
            }
            for vendor in vendors
        ])


class AdminGrowthSettingsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsRongoraAdmin]

    def get(self, request):
        return Response(
            GrowthSettingsSerializer(get_growth_settings()).data
        )

    def patch(self, request):
        settings_obj = get_growth_settings()
        serializer = GrowthSettingsSerializer(
            settings_obj,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class AdminReferralRewardsAPIView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated, IsRongoraAdmin]
    serializer_class = ReferralRewardSerializer
    queryset = ReferralReward.objects.select_related(
        "beneficiary", "referral"
    ).all()


class AdminProcessRewardsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsRongoraAdmin]

    def post(self, request):
        task = process_referral_rewards_task.delay()
        return Response(
            {
                "message": "Referral reward processing has been queued.",
                "task_id": task.id,
                "status": "queued",
            },
            status=status.HTTP_202_ACCEPTED,
        )


class AdminTopVendorCandidatesAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsRongoraAdmin]

    def get(self, request):
        return Response(get_top_vendor_candidates())


class AdminTopVendorToggleAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsRongoraAdmin]

    def post(self, request, vendor_id):
        serializer = TopVendorToggleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        badge = set_top_vendor(
            vendor_id=vendor_id,
            is_active=serializer.validated_data["is_active"],
            admin_user=request.user,
        )
        return Response(
            TopVendorBadgeSerializer(badge).data,
            status=status.HTTP_200_OK,
        )
