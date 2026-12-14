from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from apps.core.models import SiteSetting
from apps.vendors.models import VendorProfile

from .models import LedgerEntry, Statement, Withdrawal


User = get_user_model()


class WalletAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.customer = User.objects.create_user(
            email="wallet_api_customer@example.com",
            password="TestPassword123!",
            role="customer",
        )

        self.vendor_user = User.objects.create_user(
            email="wallet_api_vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="API Test Vendor",
            application_status=VendorProfile.ApplicationStatus.APPROVED,
            kyc_status=VendorProfile.KYCStatus.VERIFIED,
        )

        self.other_vendor_user = User.objects.create_user(
            email="wallet_api_other@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.other_vendor = VendorProfile.objects.create(
            user=self.other_vendor_user,
            business_name="Other API Vendor",
            application_status=VendorProfile.ApplicationStatus.APPROVED,
            kyc_status=VendorProfile.KYCStatus.VERIFIED,
        )

        self.staff = User.objects.create_user(
            email="wallet_api_staff@example.com",
            password="TestPassword123!",
            role="admin",
            is_staff=True,
        )

        SiteSetting.objects.create(
            commission_percentage=Decimal("5.00"),
            payout_hold_hours=36,
            return_window_days=7,
        )

    def create_ledger_entry(
        self,
        vendor,
        amount="100.00",
        entry_type=LedgerEntry.EntryType.SALE_CREDIT,
    ):
        return LedgerEntry.objects.create(
            vendor=vendor,
            entry_type=entry_type,
            amount=Decimal(amount),
            available_at=timezone.now() - timedelta(hours=48),
        )

    def create_withdrawal(
        self,
        vendor,
        amount="40.00",
        status=Withdrawal.Status.PENDING,
    ):
        return Withdrawal.objects.create(
            vendor=vendor,
            amount=Decimal(amount),
            status=status,
        )

    def test_anonymous_users_cannot_access_wallet_endpoints(self):
        endpoints = [
            "/api/wallet/me/",
            "/api/wallet/ledger/",
            "/api/wallet/withdrawals/",
            "/api/wallet/statements/",
            "/api/wallet/admin/withdrawals/",
        ]

        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assertIn(response.status_code, (401, 403))

    def test_customer_cannot_access_vendor_wallet_endpoints(self):
        self.client.force_authenticate(user=self.customer)

        endpoints = [
            "/api/wallet/me/",
            "/api/wallet/ledger/",
            "/api/wallet/withdrawals/",
            "/api/wallet/statements/",
        ]

        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assertEqual(response.status_code, 403)

    def test_vendor_can_access_own_wallet(self):
        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.get("/api/wallet/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["total_balance"],
            "0.00",
        )

    def test_vendor_cannot_see_other_vendors_financial_records(self):
        own_entry = self.create_ledger_entry(self.vendor)
        self.create_ledger_entry(self.other_vendor)

        own_withdrawal = self.create_withdrawal(self.vendor)
        self.create_withdrawal(self.other_vendor)

        own_statement = Statement.objects.create(
            vendor=self.vendor,
            period_start="2026-12-01",
            period_end="2026-12-31",
        )

        Statement.objects.create(
            vendor=self.other_vendor,
            period_start="2026-12-01",
            period_end="2026-12-31",
        )

        self.client.force_authenticate(user=self.vendor_user)

        ledger_response = self.client.get("/api/wallet/ledger/")
        withdrawal_response = self.client.get(
            "/api/wallet/withdrawals/"
        )
        statement_response = self.client.get(
            "/api/wallet/statements/"
        )

        self.assertEqual(ledger_response.status_code, 200)
        self.assertEqual(withdrawal_response.status_code, 200)
        self.assertEqual(statement_response.status_code, 200)

        self.assertEqual(
            [item["id"] for item in ledger_response.data],
            [own_entry.id],
        )

        self.assertEqual(
            [item["id"] for item in withdrawal_response.data],
            [own_withdrawal.id],
        )

        self.assertEqual(
            [item["id"] for item in statement_response.data],
            [own_statement.id],
        )

    def test_vendor_cannot_retrieve_another_vendors_withdrawal(self):
        withdrawal = self.create_withdrawal(self.other_vendor)

        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.get(
            f"/api/wallet/withdrawals/{withdrawal.pk}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_withdrawal_request_uses_authenticated_vendor(self):
        self.create_ledger_entry(
            self.vendor,
            amount="100.00",
        )

        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.post(
            "/api/wallet/withdrawals/",
            {
                "amount": "40.00",
                "vendor": self.other_vendor.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        withdrawal = Withdrawal.objects.get(
            pk=response.data["id"]
        )

        self.assertEqual(withdrawal.vendor, self.vendor)
        self.assertEqual(withdrawal.amount, Decimal("40.00"))

    def test_vendor_cannot_access_staff_withdrawal_actions(self):
        withdrawal = self.create_withdrawal(self.vendor)

        self.client.force_authenticate(user=self.vendor_user)

        list_response = self.client.get(
            "/api/wallet/admin/withdrawals/"
        )

        review_response = self.client.post(
            f"/api/wallet/admin/withdrawals/{withdrawal.pk}/review/",
            {"approve": True},
            format="json",
        )

        pay_response = self.client.post(
            f"/api/wallet/admin/withdrawals/{withdrawal.pk}/pay/",
            {"payout_reference": "TEST-PAYOUT"},
            format="json",
        )

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(review_response.status_code, 403)
        self.assertEqual(pay_response.status_code, 403)

        withdrawal.refresh_from_db()
        self.assertEqual(
            withdrawal.status,
            Withdrawal.Status.PENDING,
        )

    def test_non_admin_staff_cannot_access_withdrawal_actions(self):
        withdrawal = self.create_withdrawal(self.vendor)

        for role in ("manager", "tech_support"):
            user = User.objects.create_user(
                email=f"wallet_api_{role}@example.com",
                password="TestPassword123!",
                role=role,
                is_staff=True,
            )

            with self.subTest(role=role):
                self.client.force_authenticate(user=user)

                responses = [
                    self.client.get("/api/wallet/admin/withdrawals/"),
                    self.client.post(
                        f"/api/wallet/admin/withdrawals/{withdrawal.pk}/review/",
                        {"approve": True},
                        format="json",
                    ),
                    self.client.post(
                        f"/api/wallet/admin/withdrawals/{withdrawal.pk}/pay/",
                        {"payout_reference": "TEST-PAYOUT"},
                        format="json",
                    ),
                ]

                for response in responses:
                    self.assertEqual(response.status_code, 403)

                withdrawal.refresh_from_db()
                self.assertEqual(
                    withdrawal.status,
                    Withdrawal.Status.PENDING,
                )

        self.client.force_authenticate(user=None)

    def test_staff_can_review_withdrawal(self):
        withdrawal = self.create_withdrawal(self.vendor)

        self.client.force_authenticate(user=self.staff)

        response = self.client.post(
            f"/api/wallet/admin/withdrawals/{withdrawal.pk}/review/",
            {"approve": True},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        withdrawal.refresh_from_db()

        self.assertEqual(
            withdrawal.status,
            Withdrawal.Status.APPROVED,
        )
        self.assertEqual(withdrawal.reviewed_by, self.staff)
        self.assertIsNotNone(withdrawal.reviewed_at)

    def test_staff_cannot_reject_withdrawal_without_reason(self):
        withdrawal = self.create_withdrawal(self.vendor)

        self.client.force_authenticate(user=self.staff)

        response = self.client.post(
            f"/api/wallet/admin/withdrawals/{withdrawal.pk}/review/",
            {"approve": False},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        withdrawal.refresh_from_db()
        self.assertEqual(
            withdrawal.status,
            Withdrawal.Status.PENDING,
        )

    def test_staff_can_mark_approved_withdrawal_as_paid(self):
        self.create_ledger_entry(
            self.vendor,
            amount="100.00",
        )

        withdrawal = self.create_withdrawal(
            self.vendor,
            amount="40.00",
            status=Withdrawal.Status.APPROVED,
        )

        self.client.force_authenticate(user=self.staff)

        response = self.client.post(
            f"/api/wallet/admin/withdrawals/{withdrawal.pk}/pay/",
            {"payout_reference": "BANK-REF-001"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        withdrawal.refresh_from_db()

        self.assertEqual(
            withdrawal.status,
            Withdrawal.Status.PAID,
        )
        self.assertEqual(
            withdrawal.payout_reference,
            "BANK-REF-001",
        )
        self.assertEqual(withdrawal.reviewed_by, self.staff)
        self.assertIsNotNone(withdrawal.paid_at)

        debit_entries = LedgerEntry.objects.filter(
            withdrawal=withdrawal,
            entry_type=LedgerEntry.EntryType.WITHDRAWAL_DEBIT,
        )

        self.assertEqual(debit_entries.count(), 1)
        self.assertEqual(
            debit_entries.first().amount,
            Decimal("40.00"),
        )

    def test_staff_withdrawal_list_can_filter_by_status(self):
        pending = self.create_withdrawal(
            self.vendor,
            status=Withdrawal.Status.PENDING,
        )
        self.create_withdrawal(
            self.other_vendor,
            status=Withdrawal.Status.APPROVED,
        )

        self.client.force_authenticate(user=self.staff)

        response = self.client.get(
            "/api/wallet/admin/withdrawals/?status=pending"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.data],
            [pending.id],
        )
