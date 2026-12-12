from decimal import Decimal
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Address

from .models import Payment
from .serializers import CheckoutSerializer
from .services import (
    create_checkout_payment,
    create_sslcommerz_session,
    release_stock_reservation,
)


class CheckoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.role != "customer":
            return Response(
                {"detail": "Only customers can checkout."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        # Validate gateway configuration before creating a Payment.
        callback_base = (
            settings.SSLCOMMERZ_CALLBACK_BASE_URL or ""
        ).rstrip("/")

        if not callback_base:
            raise ValidationError(
                "SSLCommerz callback URL is not configured."
            )

        parsed_callback = urlparse(callback_base)

        if (
            parsed_callback.scheme != "https"
            or not parsed_callback.hostname
            or parsed_callback.username
            or parsed_callback.password
            or parsed_callback.query
            or parsed_callback.fragment
        ):
            raise ValidationError(
                "SSLCommerz callback URL must be a valid HTTPS URL."
            )

        if (
            not settings.SSLCOMMERZ_STORE_ID
            or not settings.SSLCOMMERZ_STORE_PASSWORD
        ):
            raise ValidationError(
                "SSLCommerz credentials are not configured."
            )

        delivery_address = ""
        customer_address = None

        if data["delivery_method"] == "delivery":
            customer_address = get_object_or_404(
                Address,
                pk=data["address_id"],
                user=request.user,
            )

            delivery_address = ", ".join(
                value.strip()
                for value in [
                    customer_address.address_line,
                    customer_address.city,
                    customer_address.state,
                    customer_address.postal_code,
                ]
                if value and value.strip()
            )

            customer_name = customer_address.full_name
            customer_phone = customer_address.phone_number
            customer_city = customer_address.city
            customer_postcode = (
                customer_address.postal_code or "0000"
            )

        else:
            customer_name = (
                request.user.get_full_name()
                or request.user.email
            )
            customer_phone = request.user.phone_number
            customer_city = "Dhaka"
            customer_postcode = "0000"

        if not request.user.email:
            raise ValidationError("A valid email is required.")

        if not customer_phone:
            raise ValidationError(
                "A valid phone number is required for payment."
            )

        if not request.user.phone_verified:
            raise ValidationError(
                "Verify your phone number before placing an order."
            )

        # Create payment and reserve stock.
        payment = create_checkout_payment(
            user=request.user,
            delivery_method=data["delivery_method"],
            delivery_address=delivery_address,
            delivery_fee="0.00",
            tip_amount=data["tip_amount"],
            coupon_code=data.get("coupon_code", ""),
        )

        # SSLCommerz amount limits.
        if not (
            Decimal("10.00")
            <= payment.amount
            <= Decimal("500000.00")
        ):
            with transaction.atomic():
                locked_payment = (
                    Payment.objects
                    .select_for_update()
                    .get(pk=payment.pk)
                )

                locked_payment.status = Payment.Status.FAILED
                locked_payment.save(
                    update_fields=["status", "updated_at"]
                )

                release_stock_reservation(
                    payment=locked_payment
                )

            raise ValidationError(
                "SSLCommerz supports transaction amounts "
                "between BDT 10.00 and BDT 500000.00."
            )

        checkout = payment.checkout_data

        payload = {
            "store_id": settings.SSLCOMMERZ_STORE_ID,
            "store_passwd": settings.SSLCOMMERZ_STORE_PASSWORD,
            "total_amount": str(payment.amount),
            "currency": payment.currency,
            "tran_id": payment.transaction_id,

            "success_url": (
                f"{callback_base}/api/payments/callback/success/"
            ),
            "fail_url": (
                f"{callback_base}/api/payments/callback/fail/"
            ),
            "cancel_url": (
                f"{callback_base}/api/payments/callback/cancel/"
            ),
            "ipn_url": (
                f"{callback_base}/api/payments/ipn/"
            ),

            "cus_name": customer_name,
            "cus_email": request.user.email,
            "cus_add1": (
                customer_address.address_line
                if customer_address
                else "Store Pickup"
            ),
            "cus_city": customer_city,
            "cus_postcode": customer_postcode,
            "cus_country": "Bangladesh",
            "cus_phone": customer_phone,

            "shipping_method": (
                "YES" if customer_address else "NO"
            ),
            "product_name": "RONGORA Products",
            "product_category": "clothing",
            "product_profile": "physical-goods",

            "num_of_item": str(len(checkout["items"])),
            "product_amount": checkout["subtotal"],
            "discount_amount": checkout["discount_amount"],
            "value_a": str(payment.pk),
        }

        # Create and persist the SSLCommerz session.
        session_result = create_sslcommerz_session(
            payment=payment,
            payload=payload,
        )

        if session_result["status"] == "FAILED":
            return Response(
                {
                    "detail": session_result["detail"],
                    "payment_id": payment.pk,
                    "transaction_id": payment.transaction_id,
                    "status": Payment.Status.FAILED,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if session_result["status"] != "SUCCESS":
            return Response(
                {
                    "detail": session_result["detail"],
                    "payment_id": payment.pk,
                    "transaction_id": payment.transaction_id,
                    "status": Payment.Status.PENDING,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "payment_id": payment.pk,
                "transaction_id": payment.transaction_id,
                "amount": str(payment.amount),
                "currency": payment.currency,
                "status": payment.status,
                "gateway_url": session_result["GatewayPageURL"],
            },
            status=(
                status.HTTP_200_OK
                if session_result.get("reused")
                else status.HTTP_201_CREATED
            ),
        )