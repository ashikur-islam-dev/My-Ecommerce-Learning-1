import secrets
import string

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel


def generate_referral_code():
    alphabet = string.ascii_uppercase + string.digits
    return "RG" + "".join(secrets.choice(alphabet) for _ in range(10))


class ReferralProfile(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="referral_profile",
    )
    code = models.CharField(max_length=20, unique=True, db_index=True)

    def save(self, *args, **kwargs):
        if not self.code:
            for _ in range(10):
                candidate = generate_referral_code()
                if not ReferralProfile.objects.filter(code=candidate).exists():
                    self.code = candidate
                    break
            if not self.code:
                raise ValueError("Could not generate a unique referral code.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user_id}: {self.code}"


class Referral(BaseModel):
    referrer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_referrals",
    )
    referred_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_referral",
    )
    referral_code = models.CharField(max_length=20)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(referrer=models.F("referred_user")),
                name="growth_no_self_referral",
            )
        ]

    def __str__(self):
        return f"{self.referrer_id} -> {self.referred_user_id}"


class GrowthSettings(BaseModel):
    referral_reward_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    return_window_days = models.PositiveSmallIntegerField(default=7)

    class Meta:
        verbose_name = "Growth Settings"
        verbose_name_plural = "Growth Settings"

    def __str__(self):
        return "RONGORA Growth Settings"


class ReferralReward(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CREDITED = "credited", "Credited"
        CANCELLED = "cancelled", "Cancelled"

    referral = models.OneToOneField(
        Referral,
        on_delete=models.PROTECT,
        related_name="reward",
    )
    beneficiary = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="referral_rewards",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    eligible_at = models.DateTimeField(null=True, blank=True)
    credited_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.beneficiary_id}: {self.amount} ({self.status})"


class TopVendorBadge(BaseModel):
    vendor = models.OneToOneField(
        "vendors.VendorProfile",
        on_delete=models.CASCADE,
        related_name="top_vendor_badge",
    )
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_top_vendor_badges",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assigned_at"]

    def __str__(self):
        return f"{self.vendor.business_name}: Top Vendor"
