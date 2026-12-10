from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.payments.models import Payment, Refund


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
    
    