from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError


from apps.catalog.models import Category, Product, Variant
from apps.core.models import SiteSetting
from apps.orders.models import Order, OrderItem, ReturnRequest
from apps.vendors.models import VendorProfile


from .models import LedgerEntry, Withdrawal, Statement
from .services import (
    create_vendor_earning,
    create_withdrawal_request,
    get_item_financial_breakdown,
    get_vendor_balance,
    generate_vendor_statement,
    reverse_vendor_earning,
)


User = get_user_model()


class WalletServiceTests(TestCase):

    def setUp(self):
        self.customer = User.objects.create_user(
            email="walletcustomer@example.com",
            password="TestPassword123!",
        )

        self.vendor_user = User.objects.create_user(
            email="walletvendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Wallet Test Vendor",
            application_status=VendorProfile.ApplicationStatus.APPROVED,
            kyc_status=VendorProfile.KYCStatus.VERIFIED,
        )

        self.category = Category.objects.create(
            name="Wallet Category",
            slug="wallet-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Wallet Product",
            slug="wallet-product",
            description="Wallet test product",
            price=Decimal("100.00"),
            discount_percentage=Decimal("0.00"),
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="WALLET-M-001",
            stock=100,
        )

        self.order = Order.objects.create(
            user=self.customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Dhaka, Bangladesh",
            subtotal=Decimal("100.00"),
            discount_amount=Decimal("0.00"),
            delivery_fee=Decimal("50.00"),
            tip_amount=Decimal("10.00"),
            total_amount=Decimal("160.00"),
        )

        self.item = self.create_item(
            line_total=Decimal("100.00"),
            unit_price=Decimal("100.00"),
        )

        SiteSetting.objects.create(
            commission_percentage=Decimal("5.00"),
            payout_hold_hours=36,
            return_window_days=7,
        )

    def create_item(self, *, line_total, unit_price):
        return OrderItem.objects.create(
            order=self.order,
            product=self.product,
            variant=self.variant,
            product_name=self.product.name,
            variant_size=self.variant.size,
            quantity=1,
            unit_price=unit_price,
            discount_percentage=Decimal("0.00"),
            line_total=line_total,
            status=OrderItem.Status.DELIVERED,
            delivered_at=timezone.now(),
        )

    def create_ledger_entry(self, entry_type, amount, **kwargs):
        return LedgerEntry.objects.create(
            vendor=self.vendor,
            entry_type=entry_type,
            amount=Decimal(amount),
            **kwargs,
        )

    def test_commission_and_vendor_earning_are_calculated_correctly(self):
        result = get_item_financial_breakdown(self.item)

        self.assertEqual(result["eligible_amount"], Decimal("100.00"))
        self.assertEqual(result["commission"], Decimal("5.00"))
        self.assertEqual(result["vendor_earning"], Decimal("95.00"))

    def test_delivery_fee_and_tip_are_excluded_from_commission(self):
        result = get_item_financial_breakdown(self.item)

        self.assertEqual(result["eligible_amount"], Decimal("100.00"))
        self.assertNotEqual(result["eligible_amount"], self.order.total_amount)

    def test_coupon_discount_is_allocated_proportionally(self):
        second_item = self.create_item(
            line_total=Decimal("200.00"),
            unit_price=Decimal("200.00"),
        )

        self.order.subtotal = Decimal("300.00")
        self.order.discount_amount = Decimal("30.00")
        self.order.total_amount = Decimal("330.00")
        self.order.save()

        first_result = get_item_financial_breakdown(self.item)
        second_result = get_item_financial_breakdown(second_item)

        self.assertEqual(
            first_result["eligible_amount"],
            Decimal("90.00"),
        )
        self.assertEqual(
            second_result["eligible_amount"],
            Decimal("180.00"),
        )
        self.assertEqual(
            first_result["eligible_amount"]
            + second_result["eligible_amount"],
            Decimal("270.00"),
        )

    def test_delivered_item_creates_vendor_credit_and_commission(self):
        result = create_vendor_earning(order_item=self.item)

        self.assertTrue(result["created"])

        sale_credit = LedgerEntry.objects.get(
            order_item=self.item,
            entry_type=LedgerEntry.EntryType.SALE_CREDIT,
        )
        commission = LedgerEntry.objects.get(
            order_item=self.item,
            entry_type=LedgerEntry.EntryType.COMMISSION,
        )

        self.assertEqual(sale_credit.amount, Decimal("95.00"))
        self.assertEqual(commission.amount, Decimal("5.00"))

    def test_earning_is_not_created_twice(self):
        first_result = create_vendor_earning(order_item=self.item)
        second_result = create_vendor_earning(order_item=self.item)

        self.assertTrue(first_result["created"])
        self.assertFalse(second_result["created"])

        self.assertEqual(
            LedgerEntry.objects.filter(
                order_item=self.item,
                entry_type=LedgerEntry.EntryType.SALE_CREDIT,
            ).count(),
            1,
        )

    def test_earning_is_unavailable_before_36_hour_hold_expires(self):
        create_vendor_earning(order_item=self.item)

        balance = get_vendor_balance(
            vendor=self.vendor,
            at=self.item.delivered_at + timedelta(hours=35),
        )

        self.assertEqual(
            balance["available_balance"],
            Decimal("0.00"),
        )

    def test_earning_becomes_available_after_36_hour_hold(self):
        create_vendor_earning(order_item=self.item)

        balance = get_vendor_balance(
            vendor=self.vendor,
            at=self.item.delivered_at + timedelta(hours=36),
        )

        self.assertEqual(
            balance["available_balance"],
            Decimal("95.00"),
        )

    def test_negative_balance_is_offset_by_future_earnings(self):
        now = timezone.now()

        self.create_ledger_entry(
            LedgerEntry.EntryType.SALE_CREDIT,
            "100.00",
            available_at=now - timedelta(hours=48),
        )

        self.create_ledger_entry(
            LedgerEntry.EntryType.RETURN_DEBIT,
            "150.00",
        )

        self.create_ledger_entry(
            LedgerEntry.EntryType.SALE_CREDIT,
            "100.00",
            available_at=now - timedelta(hours=1),
        )

        balance = get_vendor_balance(
            vendor=self.vendor,
            at=now,
        )

        self.assertEqual(balance["total_balance"], Decimal("50.00"))
        self.assertEqual(balance["available_balance"], Decimal("50.00"))

    def test_withdrawal_request_reserves_available_balance(self):
        now = timezone.now()

        self.create_ledger_entry(
            LedgerEntry.EntryType.SALE_CREDIT,
            "95.00",
            available_at=now - timedelta(hours=48),
        )

        withdrawal = create_withdrawal_request(
            vendor=self.vendor,
            amount=Decimal("40.00"),
        )

        balance = get_vendor_balance(vendor=self.vendor)

        self.assertEqual(withdrawal.status, Withdrawal.Status.PENDING)
        self.assertEqual(balance["pending_withdrawals"], Decimal("40.00"))
        self.assertEqual(balance["available_balance"], Decimal("55.00"))

    def test_withdrawal_cannot_exceed_available_balance(self):
        now = timezone.now()

        self.create_ledger_entry(
            LedgerEntry.EntryType.SALE_CREDIT,
            "95.00",
            available_at=now - timedelta(hours=48),
        )

        with self.assertRaises(ValidationError):
            create_withdrawal_request(
                vendor=self.vendor,
                amount=Decimal("100.00"),
            )

        self.assertEqual(Withdrawal.objects.count(), 0)

    def test_approved_return_reverses_vendor_earning_and_commission(self):
        create_vendor_earning(order_item=self.item)

        return_request = ReturnRequest.objects.create(
            order_item=self.item,
            user=self.customer,
            reason="Product return test",
            status=ReturnRequest.Status.APPROVED,
        )

        result = reverse_vendor_earning(
            return_request=return_request,
        )

        self.assertTrue(result["created"])
        self.assertEqual(
            result["return_debit"].amount,
            Decimal("95.00"),
        )
        self.assertEqual(
            result["commission_reversal"].amount,
            Decimal("5.00"),
        )

        balance = get_vendor_balance(vendor=self.vendor)

        self.assertEqual(balance["total_balance"], Decimal("0.00"))

    def test_return_reversal_is_idempotent(self):
        create_vendor_earning(order_item=self.item)

        return_request = ReturnRequest.objects.create(
            order_item=self.item,
            user=self.customer,
            reason="Duplicate reversal test",
            status=ReturnRequest.Status.APPROVED,
        )

        first_result = reverse_vendor_earning(
            return_request=return_request,
        )
        second_result = reverse_vendor_earning(
            return_request=return_request,
        )

        self.assertTrue(first_result["created"])
        self.assertFalse(second_result["created"])

        self.assertEqual(
            LedgerEntry.objects.filter(
                return_request=return_request,
                entry_type=LedgerEntry.EntryType.RETURN_DEBIT,
            ).count(),
            1,
        )


    def test_return_reversal_is_idempotent_with_100_percent_commission(self):
        setting = SiteSetting.objects.first()
        setting.commission_percentage = Decimal("100.00")
        setting.save(update_fields=["commission_percentage"])

        create_vendor_earning(order_item=self.item)

        self.assertFalse(
            LedgerEntry.objects.filter(
                order_item=self.item,
                entry_type=LedgerEntry.EntryType.SALE_CREDIT,
            ).exists()
        )

        return_request = ReturnRequest.objects.create(
            order_item=self.item,
            user=self.customer,
            reason="100 percent commission return",
            status=ReturnRequest.Status.APPROVED,
        )

        first = reverse_vendor_earning(return_request=return_request)
        second = reverse_vendor_earning(return_request=return_request)

        self.assertTrue(first["created"])
        self.assertIsNone(first["return_debit"])
        self.assertIsNotNone(first["commission_reversal"])
        self.assertFalse(second["created"])

    def test_return_reversal_is_idempotent_with_zero_percent_commission(self):
        setting = SiteSetting.objects.first()
        setting.commission_percentage = Decimal("0.00")
        setting.save(update_fields=["commission_percentage"])

        create_vendor_earning(order_item=self.item)

        self.assertFalse(
            LedgerEntry.objects.filter(
                order_item=self.item,
                entry_type=LedgerEntry.EntryType.COMMISSION,
            ).exists()
        )

        return_request = ReturnRequest.objects.create(
            order_item=self.item,
            user=self.customer,
            reason="Zero percent commission return",
            status=ReturnRequest.Status.APPROVED,
        )

        first = reverse_vendor_earning(return_request=return_request)
        second = reverse_vendor_earning(return_request=return_request)

        self.assertTrue(first["created"])
        self.assertIsNotNone(first["return_debit"])
        self.assertIsNone(first["commission_reversal"])
        self.assertFalse(second["created"])

    def test_invalid_commission_setting_is_rejected(self):
        setting = SiteSetting.objects.first()
        setting.commission_percentage = Decimal("100.01")
        setting.save(update_fields=["commission_percentage"])

        with self.assertRaises(ValidationError):
            get_item_financial_breakdown(self.item)


    def test_statement_records_gross_sales_commission_and_return(self):
        create_vendor_earning(order_item=self.item)

        return_request = ReturnRequest.objects.create(
            order_item=self.item,
            user=self.customer,
            reason="Statement return",
            status=ReturnRequest.Status.APPROVED,
        )
        reverse_vendor_earning(return_request=return_request)

        today = timezone.localdate()
        result = generate_vendor_statement(
            vendor=self.vendor,
            period_start=today,
            period_end=today,
        )

        statement = result["statement"]
        self.assertTrue(result["created"])
        self.assertEqual(statement.opening_balance, Decimal("0.00"))
        self.assertEqual(statement.sales_earnings, Decimal("100.00"))
        self.assertEqual(statement.commission_deducted, Decimal("5.00"))
        self.assertEqual(statement.commission_reversed, Decimal("5.00"))
        self.assertEqual(statement.return_deductions, Decimal("95.00"))
        self.assertEqual(statement.closing_balance, Decimal("0.00"))

    def test_statement_generation_is_idempotent(self):
        today = timezone.localdate()

        first = generate_vendor_statement(
            vendor=self.vendor,
            period_start=today,
            period_end=today,
        )
        second = generate_vendor_statement(
            vendor=self.vendor,
            period_start=today,
            period_end=today,
        )

        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(Statement.objects.filter(vendor=self.vendor).count(), 1)

    def test_statement_rejects_invalid_period(self):
        today = timezone.localdate()

        with self.assertRaises(ValidationError):
            generate_vendor_statement(
                vendor=self.vendor,
                period_start=today,
                period_end=today - timedelta(days=1),
            )
