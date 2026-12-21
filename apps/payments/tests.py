
import hashlib
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from requests.exceptions import Timeout

from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.accounts.models import Address
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, Variant
from apps.orders.models import Order
from apps.events.models import Event, Invitation
from apps.vendors.models import VendorProfile

from apps.payments.models import Payment, Refund, StockReservation
from .services import (
    reserve_stock,
    release_stock_reservation,
    consume_stock_reservation,
    validate_sslcommerz_payment,
    create_checkout_payment,
    create_event_checkout_payment,
    create_sslcommerz_session,
    process_successful_payment,
    verify_sslcommerz_ipn_signature,
    query_sslcommerz_transaction,
    finalize_gateway_failure,
    reconcile_sslcommerz_transaction,
)

User = get_user_model()



class PaymentModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

    def test_payment_creation(self):
        payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-TXN-001",
            amount="1500.00",
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.currency, "BDT")
        self.assertEqual(payment.gateway, Payment.Gateway.SSLCOMMERZ)
        self.assertIsNone(payment.order)
        self.assertIsNotNone(payment.idempotency_key)

    def test_payment_transaction_id_must_be_unique(self):
        Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-TXN-002",
            amount="1000.00",
        )

        with self.assertRaises(Exception):
            Payment.objects.create(
                user=self.user,
                transaction_id="RONGORA-TXN-002",
                amount="2000.00",
            )



@override_settings(
    SSLCOMMERZ_CALLBACK_BASE_URL="https://example.com",
    SSLCOMMERZ_STORE_ID="test-store",
    SSLCOMMERZ_STORE_PASSWORD="test-password",
)
class CheckoutAPIViewTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="checkout@example.com",
            password="TestPassword123!",
            phone_number="+8801700000001",
            phone_verified=True,
            role="customer",
        )

        self.vendor_user = User.objects.create_user(
            email="checkout-vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Checkout Test Showroom",
        )

        self.category = Category.objects.create(
            name="Checkout Category",
            slug="checkout-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Checkout Product",
            slug="checkout-product",
            price="100.00",
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="CHECKOUT-TEST-M",
            stock=10,
        )

        self.cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            variant=self.variant,
            quantity=2,
        )

        self.address = Address.objects.create(
            user=self.user,
            full_name="Test Customer",
            phone_number="+8801700000001",
            address_line="House 10, Road 5",
            city="Dhaka",
            state="Dhaka",
            postal_code="1207",
        )

        self.url = reverse("checkout")

        self.client.force_authenticate(user=self.user)

    def checkout_payload(self):
        return {
            "delivery_method": "delivery",
            "address_id": self.address.pk,
            "tip_amount": "0.00",
        }

    def test_unauthenticated_user_cannot_checkout(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertIn(response.status_code, [401, 403])
        self.assertEqual(Payment.objects.count(), 0)

    def test_non_customer_cannot_checkout(self):
        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Payment.objects.count(), 0)

    def test_delivery_checkout_requires_address(self):
        payload = {
            "delivery_method": "delivery",
            "tip_amount": "0.00",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)

    def test_customer_cannot_use_another_users_address(self):
        another_user = User.objects.create_user(
            email="another-checkout@example.com",
            password="TestPassword123!",
            phone_number="+8801700000002",
            role="customer",
        )

        another_address = Address.objects.create(
            user=another_user,
            full_name="Another Customer",
            phone_number="+8801700000002",
            address_line="Another Address",
            city="Dhaka",
            postal_code="1208",
        )

        payload = {
            "delivery_method": "delivery",
            "address_id": another_address.pk,
            "tip_amount": "0.00",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(Payment.objects.count(), 0)

    def test_unverified_phone_cannot_checkout(self):
        self.user.phone_verified = False
        self.user.save(update_fields=["phone_verified"])

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)


    def test_delivery_address_phone_must_match_verified_account_phone(self):
        self.address.phone_number = "+8801700000099"
        self.address.save(update_fields=["phone_number"])

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 10)



    @patch(
        "apps.payments.views.create_sslcommerz_session"
    )
    def test_successful_checkout_creates_payment_and_returns_gateway_url(
        self,
        mock_session,
    ):
        mock_session.return_value = {
            "status": "SUCCESS",
            "GatewayPageURL": (
                "https://sandbox.sslcommerz.com/gwprocess/v4/gw.php?Q=test"
            ),
            "reused": False,
        }

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        self.assertEqual(
            response.data["gateway_url"],
            mock_session.return_value["GatewayPageURL"],
        )

        payment = Payment.objects.get(
            transaction_id=response.data["transaction_id"]
        )

        self.assertEqual(payment.user, self.user)
        self.assertEqual(payment.amount, Decimal("200.00"))
        self.assertEqual(payment.status, Payment.Status.PENDING)

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 8)

        reservation = payment.stock_reservation

        self.assertEqual(
            reservation.status,
            StockReservation.Status.ACTIVE,
        )

        mock_session.assert_called_once()

    @patch(
        "apps.payments.views.create_sslcommerz_session"
    )
    def test_unknown_gateway_result_returns_502(
        self,
        mock_session,
    ):
        mock_session.return_value = {
            "status": "UNKNOWN",
            "detail": "Gateway response could not be confirmed.",
        }

        response = self.client.post(
            self.url,
            self.checkout_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 502)

        payment = Payment.objects.get(
            transaction_id=response.data["transaction_id"]
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 8)

        self.assertEqual(
            payment.stock_reservation.status,
            StockReservation.Status.ACTIVE,
        )




class RefundModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="refund@example.com",
            password="TestPassword123!",
        )

        self.payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-TXN-003",
            amount="2000.00",
            status=Payment.Status.SUCCESS,
        )

    def test_refund_creation(self):
        refund = Refund.objects.create(
            payment=self.payment,
            amount="500.00",
            reason="Product return",
        )

        self.assertEqual(refund.status, Refund.Status.PENDING)
        self.assertEqual(refund.payment, self.payment)
        self.assertIsNone(refund.reviewed_by)




class StockReservationServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="reservation@example.com",
            password="TestPassword123!",
            role="customer",
        )

        self.vendor_user = User.objects.create_user(
            email="vendor-reservation@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Test Showroom",
        )

        self.category = Category.objects.create(
            name="Reservation Category",
            slug="reservation-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Test Product",
            slug="reservation-test-product",
            price="100.00",
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="RESERVATION-TEST-M",
            stock=10,
        )

        self.cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            variant=self.variant,
            quantity=2,
        )

        self.payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-RESERVATION-001",
            amount="200.00",
        )

    @patch("apps.payments.services.requests.post")
    def test_live_gateway_url_is_rejected_in_sandbox_mode(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "SUCCESS",
            "GatewayPageURL": (
                "https://securepay.sslcommerz.com/gwprocess/v4/gw.php?Q=abc"
            ),
            "sessionkey": "SESSION-LIVE",
        }

        with override_settings(SSLCOMMERZ_IS_SANDBOX=True):
            result = create_sslcommerz_session(
                payment=self.payment,
                payload={"tran_id": self.payment.transaction_id},
            )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock, 8)
        self.assertFalse(self.payment.gateway_page_url)

    @patch("apps.payments.services.requests.post")
    def test_sandbox_gateway_url_is_rejected_in_live_mode(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "SUCCESS",
            "GatewayPageURL": (
                "https://sandbox.sslcommerz.com/gwprocess/v4/gw.php?Q=abc"
            ),
            "sessionkey": "SESSION-SANDBOX",
        }

        with override_settings(SSLCOMMERZ_IS_SANDBOX=False):
            result = create_sslcommerz_session(
                payment=self.payment,
                payload={"tran_id": self.payment.transaction_id},
            )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock, 8)
        self.assertFalse(self.payment.gateway_page_url)




    def test_reserve_stock_reduces_available_stock(self):
        reservation = reserve_stock(payment=self.payment)

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            reservation.status,
            StockReservation.Status.ACTIVE,
        )
        self.assertEqual(reservation.items.count(), 1)

    def test_release_reservation_restores_stock(self):
        reserve_stock(payment=self.payment)

        released = release_stock_reservation(
            payment=self.payment,
        )

        self.variant.refresh_from_db()
        self.payment.stock_reservation.refresh_from_db()

        self.assertTrue(released)
        self.assertEqual(self.variant.stock, 10)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.RELEASED,
        )

    def test_releasing_reservation_twice_does_not_restore_twice(self):
        reserve_stock(payment=self.payment)

        first_release = release_stock_reservation(
            payment=self.payment,
        )

        second_release = release_stock_reservation(
            payment=self.payment,
        )

        self.variant.refresh_from_db()

        self.assertTrue(first_release)
        self.assertFalse(second_release)
        self.assertEqual(self.variant.stock, 10)

    def test_consuming_reservation_does_not_reduce_stock_again(self):
        reserve_stock(payment=self.payment)

        reservation = consume_stock_reservation(
            payment=self.payment,
        )

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            reservation.status,
            StockReservation.Status.CONSUMED,
        )

    @patch("apps.payments.services.requests.post")
    def test_cancelled_session_response_keeps_stock_reserved(
        self,
        mock_post,
    ):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "CANCELLED",
        }

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.payment.stock_reservation.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.ACTIVE,
        )



    @patch("apps.payments.services.requests.post")
    def test_session_creation_is_not_repeated_after_attempt_starts(
        self,
        mock_post,
    ):
        reserve_stock(payment=self.payment)

        self.payment.session_creation_started_at = timezone.now()
        self.payment.save(
            update_fields=["session_creation_started_at"]
        )

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.assertEqual(result["status"], "UNKNOWN")
        mock_post.assert_not_called()

        self.variant.refresh_from_db()
        self.payment.stock_reservation.refresh_from_db()

        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.ACTIVE,
        )


    def test_consumed_reservation_cannot_be_released(self):
        reserve_stock(payment=self.payment)

        consume_stock_reservation(payment=self.payment)

        released = release_stock_reservation(
            payment=self.payment,
        )

        self.variant.refresh_from_db()

        self.assertFalse(released)
        self.assertEqual(self.variant.stock, 8)

    def test_insufficient_stock_does_not_create_reservation(self):
        self.variant.stock = 1
        self.variant.save(update_fields=["stock"])

        with self.assertRaises(ValidationError):
            reserve_stock(payment=self.payment)

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 1)
        self.assertFalse(
            StockReservation.objects.filter(
                payment=self.payment,
            ).exists()
        )


    def test_checkout_payment_creates_snapshot_and_reserves_stock(self):
        payment = create_checkout_payment(
            user=self.user,
            delivery_method=Order.DeliveryMethod.PICKUP,
            delivery_fee="10.00",
            tip_amount="10.00",
        )

        self.variant.refresh_from_db()

        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.amount, Decimal("220.00"))
        self.assertEqual(self.variant.stock, 8)

        self.assertEqual(
            payment.checkout_data["subtotal"],
            "200.00",
        )
        self.assertEqual(
            payment.checkout_data["total_amount"],
            "220.00",
        )
        self.assertEqual(
            len(payment.checkout_data["items"]),
            1,
        )

        self.assertEqual(
            payment.checkout_data["items"][0]["product_name"],
            "Test Product",
        )

        self.assertTrue(
            hasattr(payment, "stock_reservation")
        )

    def test_checkout_payment_rejects_invalid_coupon(self):
        with self.assertRaises(ValidationError):
            create_checkout_payment(
                user=self.user,
                delivery_method=Order.DeliveryMethod.PICKUP,
                coupon_code="INVALID-COUPON",
            )

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 10)
        self.assertEqual(Payment.objects.count(), 1)

    def test_checkout_payment_requires_delivery_address(self):
        with self.assertRaises(ValidationError):
            create_checkout_payment(
                user=self.user,
                delivery_method=Order.DeliveryMethod.DELIVERY,
                delivery_address="",
            )

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock, 10)
        self.assertEqual(Payment.objects.count(), 1)

    @patch("apps.payments.services.requests.post")
    def test_successful_session_is_saved(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "SUCCESS",
            "GatewayPageURL": "https://sandbox.sslcommerz.com/gwprocess/v4/gw.php?Q=abc",
            "sessionkey": "SESSION-001",
        }

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()

        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(
            self.payment.gateway_page_url,
            "https://sandbox.sslcommerz.com/gwprocess/v4/gw.php?Q=abc",
        )
        self.assertEqual(
            self.payment.gateway_session_key,
            "SESSION-001",
        )
        self.assertIsNotNone(self.payment.session_created_at)
        mock_post.assert_called_once()

    @patch("apps.payments.services.requests.post")
    def test_existing_session_is_reused(self, mock_post):
        reserve_stock(payment=self.payment)

        self.payment.gateway_page_url = (
            "https://sandbox.sslcommerz.com/gwprocess/v4/gw.php?Q=abc"
        )
        self.payment.gateway_session_key = "SESSION-001"
        self.payment.save(
            update_fields=[
                "gateway_page_url",
                "gateway_session_key",
            ]
        )

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(result["reused"])
        mock_post.assert_not_called()

    @patch("apps.payments.services.requests.post")
    def test_definite_gateway_rejection_releases_stock(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "FAILED",
        }

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.payment.stock_reservation.refresh_from_db()

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(
            self.payment.status,
            Payment.Status.FAILED,
        )
        self.assertEqual(self.variant.stock, 10)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.RELEASED,
        )

    @patch(
        "apps.payments.services.requests.post",
        side_effect=Timeout,
    )
    def test_gateway_timeout_keeps_payment_pending_and_stock_reserved(
        self,
        mock_post,
    ):
        reserve_stock(payment=self.payment)

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.payment.stock_reservation.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(
            self.payment.status,
            Payment.Status.PENDING,
        )
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.ACTIVE,
        )

    @patch("apps.payments.services.requests.post")
    def test_invalid_gateway_url_keeps_stock_reserved(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "SUCCESS",
            "GatewayPageURL": "https://attacker.example/fake-payment",
            "sessionkey": "SESSION-002",
        }

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(
            self.payment.status,
            Payment.Status.PENDING,
        )
        self.assertEqual(self.variant.stock, 8)
        self.assertFalse(self.payment.gateway_page_url)

    @patch("apps.payments.services.requests.post")
    def test_unknown_gateway_status_keeps_stock_reserved(self, mock_post):
        reserve_stock(payment=self.payment)

        mock_post.return_value.json.return_value = {
            "status": "PROCESSING",
        }

        result = create_sslcommerz_session(
            payment=self.payment,
            payload={"tran_id": self.payment.transaction_id},
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(
            self.payment.status,
            Payment.Status.PENDING,
        )
        self.assertEqual(self.variant.stock, 8)




class SSLCommerzValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="sslcommerz@example.com",
            password="TestPassword123!",
        )

        self.payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-SSL-TEST-001",
            amount="200.00",
            currency="BDT",
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        self.val_id = "SSL-VALIDATION-001"

        self.valid_response = {
        "status": "VALID",
        "tran_id": self.payment.transaction_id,
        "val_id": self.val_id,
        "amount": "200.00",
        "currency": "BDT",
        "risk_level": "0",
    }

    @patch("apps.payments.services.requests.get")
    def test_valid_payment_response(self, mock_get):
        mock_get.return_value.json.return_value = (
            self.valid_response
        )

        result = validate_sslcommerz_payment(
            payment=self.payment,
            val_id=self.val_id,
        )

        self.assertEqual(result["status"], "VALID")
        mock_get.assert_called_once()

    @patch("apps.payments.services.requests.get")
    def test_rejects_wrong_transaction_id(self, mock_get):
        response_data = self.valid_response.copy()
        response_data["tran_id"] = "WRONG-TRANSACTION"

        mock_get.return_value.json.return_value = response_data

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

    @patch("apps.payments.services.requests.get")
    def test_rejects_wrong_amount(self, mock_get):
        response_data = self.valid_response.copy()
        response_data["amount"] = "100.00"

        mock_get.return_value.json.return_value = response_data

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

    @patch("apps.payments.services.requests.get")
    def test_rejects_invalid_gateway_status(self, mock_get):
        response_data = self.valid_response.copy()
        response_data["status"] = "FAILED"

        mock_get.return_value.json.return_value = response_data

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )


    @patch("apps.payments.services.requests.get")
    def test_rejects_wrong_validation_id(self, mock_get):
        response_data = self.valid_response.copy()
        response_data["val_id"] = "WRONG-VALIDATION-ID"
        mock_get.return_value.json.return_value = response_data

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

    @patch("apps.payments.services.requests.get")
    def test_rejects_wrong_currency(self, mock_get):
        response_data = self.valid_response.copy()
        response_data["currency"] = "USD"
        mock_get.return_value.json.return_value = response_data

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

    @patch("apps.payments.services.requests.get")
    def test_validates_expired_payment_with_gateway(self, mock_get):
        self.payment.expires_at = timezone.now() - timedelta(minutes=1)
        self.payment.save(update_fields=["expires_at"])

        mock_get.return_value.json.return_value = self.valid_response

        result = validate_sslcommerz_payment(
            payment=self.payment,
            val_id=self.val_id,
        )

        self.assertEqual(result, self.valid_response)
        mock_get.assert_called_once()

    @patch("apps.payments.services.requests.get")
    def test_rejects_already_successful_payment(self, mock_get):
        self.payment.status = Payment.Status.SUCCESS
        self.payment.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

        mock_get.assert_not_called()

    @patch(
        "apps.payments.services.requests.get",
        side_effect=Timeout,
    )
    def test_handles_gateway_timeout(self, mock_get):
        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

        mock_get.assert_called_once()





class PaymentSuccessProcessingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="payment-success@example.com",
            password="TestPassword123!",
            role="customer",
        )

        self.vendor_user = User.objects.create_user(
            email="payment-success-vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Payment Test Showroom",
        )

        self.category = Category.objects.create(
            name="Payment Success Category",
            slug="payment-success-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Payment Test Product",
            slug="payment-test-product",
            price="100.00",
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="PAYMENT-SUCCESS-M",
            stock=10,
        )

        self.cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            variant=self.variant,
            quantity=2,
        )

        self.payment = create_checkout_payment(
            user=self.user,
            delivery_method=Order.DeliveryMethod.PICKUP,
        )

        self.val_id = "SUCCESS-VALIDATION-001"

        self.gateway_response = {
            "status": "VALID",
            "tran_id": self.payment.transaction_id,
            "val_id": self.val_id,
            "amount": "200.00",
            "currency": "BDT",
            "bank_tran_id": "BANK-TRANSACTION-001",
            "risk_level": "0",
        }

    @patch("apps.payments.services.requests.get")
    def test_successful_payment_creates_order(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        order = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(self.payment.order, order)
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.total_amount, Decimal("200.00"))
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(
            self.payment.stock_reservation.status,
            StockReservation.Status.CONSUMED,
        )
        self.assertEqual(self.cart.items.count(), 0)


    @patch("apps.payments.services.requests.get")
    def test_successful_payment_accepts_lowercase_gateway_currency(self, mock_get):
        response_data = self.gateway_response.copy()
        response_data["currency"] = "bdt"
        mock_get.return_value.json.return_value = response_data

        order = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(self.payment.order, order)


    @patch("apps.payments.services.requests.get")
    def test_successful_payment_with_multiple_items(self, mock_get):
        second_product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Second Payment Product",
            slug="second-payment-product",
            price="150.00",
            is_active=True,
        )

        second_variant = Variant.objects.create(
            product=second_product,
            size="L",
            sku="PAYMENT-SUCCESS-L",
            stock=5,
        )

        second_user = User.objects.create_user(
            email="multi-payment@example.com",
            password="TestPassword123!",
            role="customer",
        )

        second_cart = Cart.objects.create(user=second_user)

        CartItem.objects.create(
            cart=second_cart,
            product=self.product,
            variant=self.variant,
            quantity=2,
        )

        CartItem.objects.create(
            cart=second_cart,
            product=second_product,
            variant=second_variant,
            quantity=1,
        )

        payment = create_checkout_payment(
            user=second_user,
            delivery_method=Order.DeliveryMethod.PICKUP,
        )

        gateway_response = {
            "status": "VALID",
            "tran_id": payment.transaction_id,
            "val_id": "MULTI-ITEM-VALIDATION-001",
            "amount": "350.00",
            "currency": "BDT",
            "bank_tran_id": "MULTI-ITEM-BANK-001",
            "risk_level": "0",
        }

        mock_get.return_value.json.return_value = gateway_response

        order = process_successful_payment(
            payment_id=payment.pk,
            val_id="MULTI-ITEM-VALIDATION-001",
        )

        payment.refresh_from_db()
        self.variant.refresh_from_db()
        second_variant.refresh_from_db()

        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.subtotal, Decimal("350.00"))
        self.assertEqual(order.total_amount, Decimal("350.00"))

        self.assertEqual(self.variant.stock, 6)
        self.assertEqual(second_variant.stock, 4)

        self.assertEqual(
            payment.stock_reservation.status,
            StockReservation.Status.CONSUMED,
        )
        self.assertEqual(second_cart.items.count(), 0)





    @patch("apps.payments.services.requests.get")
    def test_risky_payment_goes_to_manual_review(self, mock_get):
        risky_response = {
            **self.gateway_response,
            "risk_level": "1",
        }
        mock_get.return_value.json.return_value = risky_response

        result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()

        self.assertIsNone(result)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(
            self.payment.status,
            Payment.Status.REVIEW_REQUIRED,
        )
        self.assertEqual(
            self.payment.review_reason,
            "gateway_risk_review",
        )
        self.assertEqual(self.payment.risk_level, "1")



    @patch("apps.payments.services.requests.get")
    def test_missing_reservation_goes_to_manual_review(self, mock_get):
        self.payment.stock_reservation.delete()

        mock_get.return_value.json.return_value = self.gateway_response

        result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()

        self.assertIsNone(result)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(
            self.payment.status,
            Payment.Status.REVIEW_REQUIRED,
        )
        self.assertEqual(
            self.payment.review_reason,
            "reservation_missing",
        )


    @patch("apps.payments.services.requests.get")
    def test_expired_reservation_goes_to_manual_review(self, mock_get):
        self.payment.stock_reservation.expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        self.payment.stock_reservation.save(
            update_fields=["expires_at"]
        )

        mock_get.return_value.json.return_value = self.gateway_response

        result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()

        self.assertIsNone(result)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(
            self.payment.status,
            Payment.Status.REVIEW_REQUIRED,
        )
        self.assertEqual(
            self.payment.review_reason,
            "reservation_expired",
        )

    @patch("apps.payments.services.requests.get")
    def test_review_callback_is_idempotent(self, mock_get):
        risky_response = {
            **self.gateway_response,
            "risk_level": "1",
        }
        mock_get.return_value.json.return_value = risky_response

        first_result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        second_result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()

        self.assertIsNone(first_result)
        self.assertIsNone(second_result)
        self.assertEqual(
            self.payment.status,
            Payment.Status.REVIEW_REQUIRED,
        )
        self.assertEqual(Order.objects.count(), 0)
        mock_get.assert_called_once()




    @patch("apps.payments.services.requests.get")
    def test_duplicate_callback_returns_existing_order(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        first_order = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        second_order = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.variant.refresh_from_db()

        self.assertEqual(first_order.pk, second_order.pk)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(self.variant.stock, 8)
        mock_get.assert_called_once()

    @patch("apps.payments.services.requests.get")
    def test_successful_payment_does_not_deduct_stock_twice(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        # Checkout-এর সময় stock reservation ইতিমধ্যে stock কমিয়েছে।
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 8)

        process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        # Payment success-এর সময় stock দ্বিতীয়বার কমা যাবে না।
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 8)

    @patch("apps.payments.services.requests.get")
    def test_released_reservation_goes_to_manual_review(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        release_stock_reservation(payment=self.payment)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 10)

        result = process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertIsNone(result)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(
            self.payment.status,
            Payment.Status.REVIEW_REQUIRED,
        )
        self.assertEqual(
            self.payment.review_reason,
            "reservation_not_active",
        )
        self.assertEqual(self.variant.stock, 10)

    @patch("apps.payments.services.requests.get")
    def test_modified_cart_item_is_not_deleted(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        cart_item = self.cart.items.get()
        cart_item.quantity = 3
        cart_item.save(update_fields=["quantity"])

        process_successful_payment(
            payment_id=self.payment.pk,
            val_id=self.val_id,
        )

        cart_item.refresh_from_db()

        self.assertEqual(cart_item.quantity, 3)
        self.assertEqual(self.cart.items.count(), 1)



    def create_accepted_event_invitation(self):
        event = Event.objects.create(
            organizer=self.user,
            title="Payment Integration Event",
            description="Event payment integration test",
            selected_product=self.product,
            event_date=timezone.localdate() + timedelta(days=10),
            order_deadline=timezone.now() + timedelta(days=5),
        )

        invitation = Invitation.objects.create(
            event=event,
            email=self.user.email,
            invited_user=self.user,
            status=Invitation.Status.ACCEPTED,
            accepted_at=timezone.now(),
        )
        return event, invitation

    def test_event_checkout_creates_payment_and_reserves_stock(self):
        event, invitation = self.create_accepted_event_invitation()

        payment = create_event_checkout_payment(
            user=self.user,
            invitation_token=invitation.token,
            variant_id=self.variant.pk,
            quantity=2,
            delivery_method=Order.DeliveryMethod.PICKUP,
        )

        self.variant.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.amount, Decimal("200.00"))
        self.assertEqual(payment.checkout_data["type"], "event")
        self.assertEqual(
            payment.checkout_data["invitation_id"],
            invitation.pk,
        )
        self.assertEqual(self.variant.stock, 6)
        self.assertEqual(
            payment.stock_reservation.status,
            StockReservation.Status.ACTIVE,
        )
        self.assertEqual(self.cart.items.count(), 1)
        self.assertIsNone(invitation.order)

    @patch("apps.payments.services.requests.get")
    def test_event_payment_success_creates_and_links_order(self, mock_get):
        event, invitation = self.create_accepted_event_invitation()

        payment = create_event_checkout_payment(
            user=self.user,
            invitation_token=invitation.token,
            variant_id=self.variant.pk,
            quantity=2,
            delivery_method=Order.DeliveryMethod.PICKUP,
        )

        val_id = "EVENT-PAYMENT-VALIDATION-001"
        gateway_response = {
            "status": "VALID",
            "tran_id": payment.transaction_id,
            "val_id": val_id,
            "amount": "200.00",
            "currency": "BDT",
            "bank_tran_id": "EVENT-BANK-TRANSACTION-001",
            "risk_level": "0",
        }
        mock_get.return_value.json.return_value = gateway_response

        order = process_successful_payment(
            payment_id=payment.pk,
            val_id=val_id,
        )

        payment.refresh_from_db()
        invitation.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertIsNotNone(order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertEqual(payment.order_id, order.pk)
        self.assertEqual(invitation.order_id, order.pk)
        self.assertEqual(order.user_id, self.user.pk)
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.total_amount, Decimal("200.00"))
        self.assertEqual(self.variant.stock, 6)
        self.assertEqual(
            payment.stock_reservation.status,
            StockReservation.Status.CONSUMED,
        )
        self.assertEqual(self.cart.items.count(), 1)

    def test_event_checkout_rejects_another_users_invitation(self):
        event, invitation = self.create_accepted_event_invitation()

        another_user = User.objects.create_user(
            email="another-event-user@example.com",
            password="TestPassword123!",
            role="customer",
        )

        with self.assertRaises(ValidationError):
            create_event_checkout_payment(
                user=another_user,
                invitation_token=invitation.token,
                variant_id=self.variant.pk,
                quantity=1,
                delivery_method=Order.DeliveryMethod.PICKUP,
            )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(Payment.objects.count(), 1)



class SSLCommerzSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="security@example.com",
            password="TestPassword123!",
        )

        self.payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-SECURITY-001",
            amount=Decimal("200.00"),
        )

    def build_signed_payload(self, fields):
        fields = {
            **fields,
            "store_passwd": hashlib.md5(
                b"test-store-password"
            ).hexdigest(),
        }

        hash_string = "&".join(
            f"{key}={fields[key]}"
            for key in sorted(fields)
        )

        signature = hashlib.md5(
            hash_string.encode("utf-8")
        ).hexdigest()

        return {
            **{
                key: value
                for key, value in fields.items()
                if key != "store_passwd"
            },
            "verify_key": ",".join(
                key for key in fields if key != "store_passwd"
            ),
            "verify_sign": signature,
        }

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_valid_ipn_signature(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "200.00",
            "currency": "BDT",
            "store_id": "test-store-id",
        }

        payload = self.build_signed_payload(fields)

        self.assertTrue(
            verify_sslcommerz_ipn_signature(payload)
        )

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_ipn_signature_rejects_missing_critical_signed_field(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "200.00",
            "currency": "BDT",
            "store_id": "test-store-id",
        }

        del fields["amount"]

        payload = self.build_signed_payload(fields)

        self.assertFalse(
            verify_sslcommerz_ipn_signature(payload)
        )

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_ipn_signature_rejects_tampered_status(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "200.00",
            "currency": "BDT",
            "store_id": "test-store-id",
        }

        payload = self.build_signed_payload(fields)
        payload["status"] = "FAILED"

        self.assertFalse(
            verify_sslcommerz_ipn_signature(payload)
        )

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_ipn_signature_rejects_wrong_store_id(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "200.00",
            "currency": "BDT",
            "store_id": "wrong-store-id",
        }

        payload = self.build_signed_payload(fields)

        self.assertFalse(
            verify_sslcommerz_ipn_signature(payload)
        )

    @patch("apps.payments.services.requests.get")
    def test_query_rejects_cancelled_status(self, mock_get):
        mock_get.return_value.json.return_value = {
            "APIConnect": "DONE",
            "no_of_trans_found": 1,
            "element": [
                {
                    "tran_id": self.payment.transaction_id,
                    "status": "CANCELLED",
                    "currency_type": "BDT",
                    "currency_amount": "200.00",
                }
            ],
        }

        with self.assertRaises(ValidationError):
            query_sslcommerz_transaction(
                payment=self.payment
            )

    @patch("apps.payments.services.requests.get")
    def test_query_rejects_transaction_count_mismatch(self, mock_get):
        mock_get.return_value.json.return_value = {
            "APIConnect": "DONE",
            "no_of_trans_found": 2,
            "element": [
                {
                    "tran_id": self.payment.transaction_id,
                    "status": "PENDING",
                    "currency_type": "BDT",
                    "currency_amount": "200.00",
                }
            ],
        }

        with self.assertRaises(ValidationError):
            query_sslcommerz_transaction(
                payment=self.payment
            )

    def test_failure_finalization_rejects_cancelled_status(self):
        with self.assertRaises(ValidationError):
            finalize_gateway_failure(
                payment=self.payment,
                gateway_data={"status": "CANCELLED"},
            )

        self.payment.refresh_from_db()

        self.assertEqual(
            self.payment.status,
            Payment.Status.PENDING,
        )

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_ipn_signature_rejects_non_string_signed_value(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "200.00",
            "currency": "BDT",
            "store_id": "test-store-id",
        }

        payload = self.build_signed_payload(fields)
        payload["amount"] = 200.00

        self.assertFalse(
            verify_sslcommerz_ipn_signature(payload)
        )

    @override_settings(
        SSLCOMMERZ_STORE_ID="test-store-id",
        SSLCOMMERZ_STORE_PASSWORD="test-store-password",
    )
    def test_ipn_signature_rejects_empty_critical_value(self):
        fields = {
            "tran_id": self.payment.transaction_id,
            "status": "VALID",
            "val_id": "VALIDATION-001",
            "amount": "",
            "currency": "BDT",
            "store_id": "test-store-id",
        }

        payload = self.build_signed_payload(fields)

        self.assertFalse(
            verify_sslcommerz_ipn_signature(payload)
        )

    @patch("apps.payments.services.requests.get")
    def test_query_rejects_non_list_elements(self, mock_get):
        mock_get.return_value.json.return_value = {
            "APIConnect": "DONE",
            "no_of_trans_found": 1,
            "element": None,
        }

        with self.assertRaises(ValidationError):
            query_sslcommerz_transaction(
                payment=self.payment
            )



class SSLCommerzCallbackAPIViewTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="callback@example.com",
            password="TestPassword123!",
        )

        self.payment = Payment.objects.create(
            user=self.user,
            transaction_id="RONGORA-CALLBACK-001",
            amount=Decimal("200.00"),
        )

        self.success_url = reverse("sslcommerz-success")
        self.fail_url = reverse("sslcommerz-fail")
        self.cancel_url = reverse("sslcommerz-cancel")
        self.ipn_url = reverse("sslcommerz-ipn")

    @patch("apps.payments.views.process_successful_payment")
    def test_success_callback_processes_validation_id(self, mock_process):
        mock_process.return_value = None

        response = self.client.post(
            self.success_url,
            {
                "tran_id": self.payment.transaction_id,
                "val_id": "VALIDATION-001",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "REVIEW_REQUIRED")

        mock_process.assert_called_once_with(
            payment_id=self.payment.pk,
            val_id="VALIDATION-001",
        )

    @patch("apps.payments.views.reconcile_sslcommerz_transaction")
    def test_success_callback_without_validation_id_reconciles(
        self,
        mock_reconcile,
    ):
        mock_reconcile.return_value = {
            "status": "PENDING",
            "order": None,
        }

        response = self.client.post(
            self.success_url,
            {"tran_id": self.payment.transaction_id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "PENDING")

        mock_reconcile.assert_called_once_with(
            payment=self.payment,
        )

    @patch("apps.payments.views.reconcile_sslcommerz_transaction")
    def test_fail_callback_uses_gateway_reconciliation(
        self,
        mock_reconcile,
    ):
        mock_reconcile.return_value = {
            "status": "PENDING",
            "order": None,
        }

        response = self.client.post(
            self.fail_url,
            {
                "tran_id": self.payment.transaction_id,
                "status": "FAILED",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "PENDING")

        mock_reconcile.assert_called_once_with(
            payment=self.payment,
        )

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    @patch("apps.payments.views.reconcile_sslcommerz_transaction")
    def test_cancel_callback_uses_gateway_reconciliation(
        self,
        mock_reconcile,
    ):
        mock_reconcile.return_value = {
            "status": "PENDING",
            "order": None,
        }

        response = self.client.post(
            self.cancel_url,
            {
                "tran_id": self.payment.transaction_id,
                "status": "CANCELLED",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "PENDING")

        mock_reconcile.assert_called_once_with(
            payment=self.payment,
        )

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    @patch("apps.payments.views.verify_sslcommerz_ipn_signature")
    def test_ipn_rejects_invalid_signature(self, mock_verify):
        mock_verify.return_value = False

        response = self.client.post(
            self.ipn_url,
            {
                "tran_id": self.payment.transaction_id,
                "status": "VALID",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    @patch("apps.payments.views.verify_sslcommerz_ipn_signature")
    def test_ipn_rejects_payment_reference_mismatch(self, mock_verify):
        mock_verify.return_value = True

        response = self.client.post(
            self.ipn_url,
            {
                "tran_id": self.payment.transaction_id,
                "status": "VALID",
                "val_id": "VALIDATION-001",
                "value_a": "999999",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    @patch("apps.payments.views.verify_sslcommerz_ipn_signature")
    def test_ipn_rejects_empty_payment_reference(self, mock_verify):
        mock_verify.return_value = True

        response = self.client.post(
            self.ipn_url,
            {
                "tran_id": self.payment.transaction_id,
                "status": "VALID",
                "val_id": "VALIDATION-001",
                "value_a": "",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
