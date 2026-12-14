from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.vendors.models import VendorProfile


class LedgerEntry(BaseModel):
    """
    Immutable financial record for a vendor's receivable ledger.
    Positive amounts are stored; entry_type determines their accounting effect.
    """

    class EntryType(models.TextChoices):
        SALE_CREDIT = "sale_credit", "Vendor Sale Credit"
        COMMISSION = "commission", "Platform Commission"
        RETURN_DEBIT = "return_debit", "Return Reversal"
        COMMISSION_REVERSAL = "commission_reversal", "Commission Reversal"
        WITHDRAWAL_DEBIT = "withdrawal_debit", "Withdrawal Debit"

    vendor = models.ForeignKey(
        VendorProfile,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    entry_type = models.CharField(
        max_length=30,
        choices=EntryType.choices,
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="wallet_entries",
    )
    return_request = models.ForeignKey(
        "orders.ReturnRequest",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="wallet_entries",
    )
    withdrawal = models.ForeignKey(
        "wallet.Withdrawal",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    available_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    description = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order_item"],
                condition=Q(entry_type="sale_credit"),
                name="unique_wallet_sale_credit",
            ),
            models.UniqueConstraint(
                fields=["order_item"],
                condition=Q(entry_type="commission"),
                name="unique_wallet_commission",
            ),
            models.UniqueConstraint(
                fields=["return_request", "entry_type"],
                condition=Q(return_request__isnull=False),
                name="unique_wallet_return_entry",
            ),
            models.UniqueConstraint(
                fields=["withdrawal"],
                condition=Q(entry_type="withdrawal_debit"),
                name="unique_wallet_withdrawal_debit",
            ),
        ]

    def __str__(self):
        return f"{self.vendor.business_name} - {self.entry_type} - {self.amount}"


class Withdrawal(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        PAID = "paid", "Paid"

    vendor = models.ForeignKey(
        VendorProfile,
        on_delete=models.PROTECT,
        related_name="withdrawals",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_vendor_withdrawals",
    )
    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    paid_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    payout_reference = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )
    rejection_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Withdrawal #{self.pk} - {self.vendor.business_name} - {self.status}"


class Statement(BaseModel):
    vendor = models.ForeignKey(
        VendorProfile,
        on_delete=models.PROTECT,
        related_name="wallet_statements",
    )
    period_start = models.DateField()
    period_end = models.DateField()

    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    sales_earnings = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    commission_deducted = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    commission_reversed = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    return_deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    withdrawals = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    closing_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    generated_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-period_start", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["vendor", "period_start", "period_end"],
                name="unique_vendor_statement_period",
            ),
        ]

    def __str__(self):
        return (
            f"{self.vendor.business_name} - "
            f"{self.period_start} to {self.period_end}"
        )
