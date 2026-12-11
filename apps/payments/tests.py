from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone
from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.payments.models import Payment, Refund
from rest_framework.exceptions import ValidationError
from requests.exceptions import Timeout

from apps.vendors.models import VendorProfile
from apps.catalog.models import Category, Product, Variant
from apps.cart.models import Cart, CartItem

from .models import StockReservation
from .services import (
    reserve_stock,
    release_stock_reservation,
    consume_stock_reservation,
    validate_sslcommerz_payment,
    create_checkout_payment,
    process_successful_payment,
)

from apps.orders.models import Order
from decimal import Decimal
from .services import create_checkout_payment
from decimal import Decimal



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
    def test_rejects_expired_payment(self, mock_get):
        self.payment.expires_at = timezone.now() - timedelta(minutes=1)
        self.payment.save(update_fields=["expires_at"])

        with self.assertRaises(ValidationError):
            validate_sslcommerz_payment(
                payment=self.payment,
                val_id=self.val_id,
            )

        mock_get.assert_not_called()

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
    def test_released_reservation_cannot_create_order(self, mock_get):
        mock_get.return_value.json.return_value = self.gateway_response

        release_stock_reservation(payment=self.payment)

        with self.assertRaises(ValidationError):
            process_successful_payment(
                payment_id=self.payment.pk,
                val_id=self.val_id,
            )

        self.assertEqual(Order.objects.count(), 0)

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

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
