from django.shortcuts import get_object_or_404

from rest_framework import generics, serializers, status
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.vendors.models import VendorProfile

from .models import LedgerEntry, Statement, Withdrawal
from .permissions import IsStaff, IsVendor
from .serializers import (
    LedgerEntrySerializer,
    StatementSerializer,
    WalletBalanceSerializer,
    WithdrawalCreateSerializer,
    WithdrawalPaySerializer,
    WithdrawalReviewSerializer,
    WithdrawalSerializer,
)
from .services import (
    create_withdrawal_request,
    get_vendor_balance,
    mark_withdrawal_paid,
    review_withdrawal,
)


class VendorWalletAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVendor]

    @extend_schema(operation_id="wallet_vendor_balance", responses={200: WalletBalanceSerializer})
    def get(self, request):
        vendor = get_object_or_404(
            VendorProfile,
            user=request.user,
        )

        balance = get_vendor_balance(vendor=vendor)

        return Response(
            WalletBalanceSerializer(balance).data,
            status=status.HTTP_200_OK,
        )


class VendorLedgerListAPIView(generics.ListAPIView):
    serializer_class = LedgerEntrySerializer
    permission_classes = [IsAuthenticated, IsVendor]

    def get_queryset(self):
        return LedgerEntry.objects.filter(
            vendor__user=self.request.user,
        ).select_related(
            "vendor",
            "order_item",
            "return_request",
            "withdrawal",
        )


class VendorWithdrawalListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVendor]

    @extend_schema(operation_id="wallet_vendor_withdrawal_list", responses={200: WithdrawalSerializer(many=True)})
    def get(self, request):
        withdrawals = Withdrawal.objects.filter(
            vendor__user=request.user,
        ).select_related(
            "vendor",
            "reviewed_by",
        )

        serializer = WithdrawalSerializer(
            withdrawals,
            many=True,
        )

        return Response(serializer.data)

    @extend_schema(operation_id="wallet_vendor_withdrawal_create", request=WithdrawalCreateSerializer, responses={201: WithdrawalSerializer})
    def post(self, request):
        serializer = WithdrawalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        vendor = get_object_or_404(
            VendorProfile,
            user=request.user,
        )

        withdrawal = create_withdrawal_request(
            vendor=vendor,
            amount=serializer.validated_data["amount"],
        )

        return Response(
            WithdrawalSerializer(withdrawal).data,
            status=status.HTTP_201_CREATED,
        )


class VendorWithdrawalDetailAPIView(generics.RetrieveAPIView):
    serializer_class = WithdrawalSerializer
    permission_classes = [IsAuthenticated, IsVendor]

    def get_queryset(self):
        return Withdrawal.objects.filter(
            vendor__user=self.request.user,
        ).select_related(
            "vendor",
            "reviewed_by",
        )


class VendorStatementListAPIView(generics.ListAPIView):
    serializer_class = StatementSerializer
    permission_classes = [IsAuthenticated, IsVendor]

    def get_queryset(self):
        return Statement.objects.filter(
            vendor__user=self.request.user,
        ).select_related("vendor")


class StaffWithdrawalListAPIView(generics.ListAPIView):
    serializer_class = WithdrawalSerializer
    permission_classes = [IsAuthenticated, IsStaff]

    def get_queryset(self):
        queryset = Withdrawal.objects.select_related(
            "vendor",
            "reviewed_by",
        )

        withdrawal_status = self.request.query_params.get("status")

        if withdrawal_status:
            valid_statuses = Withdrawal.Status.values

            if withdrawal_status not in valid_statuses:
                return queryset.none()

            queryset = queryset.filter(status=withdrawal_status)

        return queryset


class StaffWithdrawalReviewAPIView(APIView):
    permission_classes = [IsAuthenticated, IsStaff]

    @extend_schema(operation_id="wallet_admin_withdrawal_review", request=WithdrawalReviewSerializer, responses={200: WithdrawalSerializer})
    def post(self, request, pk):
        serializer = WithdrawalReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        withdrawal = get_object_or_404(
            Withdrawal,
            pk=pk,
        )

        withdrawal = review_withdrawal(
            withdrawal=withdrawal,
            reviewer=request.user,
            approve=serializer.validated_data["approve"],
            rejection_reason=serializer.validated_data.get(
                "rejection_reason",
                "",
            ),
        )

        return Response(
            WithdrawalSerializer(withdrawal).data,
            status=status.HTTP_200_OK,
        )


class StaffWithdrawalPayAPIView(APIView):
    permission_classes = [IsAuthenticated, IsStaff]

    @extend_schema(operation_id="wallet_admin_withdrawal_pay", request=WithdrawalPaySerializer, responses={200: WithdrawalSerializer})
    def post(self, request, pk):
        serializer = WithdrawalPaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        withdrawal = get_object_or_404(
            Withdrawal,
            pk=pk,
        )

        withdrawal = mark_withdrawal_paid(
            withdrawal=withdrawal,
            reviewer=request.user,
            payout_reference=serializer.validated_data.get(
                "payout_reference",
                "",
            ),
        )

        return Response(
            WithdrawalSerializer(withdrawal).data,
            status=status.HTTP_200_OK,
        )
