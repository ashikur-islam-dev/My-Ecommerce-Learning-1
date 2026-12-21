from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderItem, ReturnRequest
from apps.vendors.models import VendorProfile

from .models import (
    GrowthSettings,
    Referral,
    ReferralProfile,
    ReferralReward,
    TopVendorBadge,
)


def get_growth_settings():
    settings_obj = GrowthSettings.objects.order_by("pk").first()
    if settings_obj is None:
        settings_obj = GrowthSettings.objects.create()
    return settings_obj


@transaction.atomic
def create_referral_profile(*, user):
    profile, _ = ReferralProfile.objects.get_or_create(user=user)
    return profile


@transaction.atomic
def register_referral(*, referred_user, referral_code):
    if not referral_code:
        return None

    if referred_user.pk is None:
        raise ValidationError("User must be created before referral registration.")

    try:
        profile = ReferralProfile.objects.select_for_update().get(
            code=referral_code.strip().upper()
        )
    except ReferralProfile.DoesNotExist:
        raise ValidationError({"referral_code": "Invalid referral code."})

    if profile.user_id == referred_user.pk:
        raise ValidationError({"referral_code": "You cannot use your own referral code."})

    if Referral.objects.filter(referred_user=referred_user).exists():
        raise ValidationError({"referral_code": "A referral is already attached to this account."})

    referral = Referral.objects.create(
        referrer=profile.user,
        referred_user=referred_user,
        referral_code=profile.code,
    )

    reward_amount = get_growth_settings().referral_reward_amount

    ReferralReward.objects.create(
        referral=referral,
        beneficiary=profile.user,
        amount=reward_amount,
        status=ReferralReward.Status.PENDING,
        note="Awaiting the referred user's first qualifying order and return window.",
    )

    return referral


def _get_first_qualifying_order_items(referral):
    return (
        OrderItem.objects.filter(
            order__user=referral.referred_user,
            status=OrderItem.Status.DELIVERED,
            delivered_at__isnull=False,
        )
        .select_related("order")
        .order_by("delivered_at", "pk")
    )


@transaction.atomic
def process_referral_rewards(*, now=None):
    """
    Record referral rewards after the referred user's first
    non-cancelled order is fully delivered and its return window expires.

    This updates the Growth reward ledger only. It does not credit
    a customer wallet or transfer money.
    """
    now = now or timezone.now()
    settings_obj = get_growth_settings()
    window = timedelta(days=settings_obj.return_window_days)

    processed = 0
    skipped = 0

    referrals = (
        Referral.objects.select_for_update()
        .select_related("referred_user")
        .filter(reward__status=ReferralReward.Status.PENDING)
        .order_by("pk")
    )

    for referral in referrals:
        # Determine the first non-cancelled order, not the first
        # order that happens to contain a delivered item.
        first_order = (
            Order.objects.filter(user=referral.referred_user)
            .exclude(status=Order.Status.CANCELLED)
            .order_by("created_at", "pk")
            .first()
        )

        if first_order is None:
            skipped += 1
            continue

        order_items = first_order.items.all()

        if not order_items.exists():
            skipped += 1
            continue

        # Every item in the first order must be delivered.
        if order_items.exclude(
            status=OrderItem.Status.DELIVERED
        ).exists():
            skipped += 1
            continue

        delivered_times = list(
            order_items.values_list("delivered_at", flat=True)
        )

        if not delivered_times or any(value is None for value in delivered_times):
            skipped += 1
            continue

        # Start the return window after the final item is delivered.
        completed_at = max(delivered_times)
        eligible_at = completed_at + window

        reward = ReferralReward.objects.select_for_update().get(
            referral=referral
        )

        if reward.status != ReferralReward.Status.PENDING:
            continue

        if now < eligible_at:
            if reward.eligible_at != eligible_at:
                reward.eligible_at = eligible_at
                reward.save(update_fields=["eligible_at", "updated_at"])
            skipped += 1
            continue

        # Any return that has not been rejected blocks the reward.
        active_returns = ReturnRequest.objects.filter(
            order_item__order=first_order,
        ).exclude(status=ReturnRequest.Status.REJECTED)

        if active_returns.exists():
            skipped += 1
            continue

        reward.status = ReferralReward.Status.CREDITED
        reward.eligible_at = eligible_at
        reward.credited_at = now
        reward.note = (
            "Return window expired; reward recorded in Growth ledger. "
            "No customer wallet transfer has been made."
        )
        reward.save(
            update_fields=[
                "status",
                "eligible_at",
                "credited_at",
                "note",
                "updated_at",
            ]
        )

        processed += 1

    return {"processed": processed, "skipped": skipped}


def get_top_vendor_candidates(*, limit=50):
    """
    Sales and return-rate candidate list.
    There is currently no product review/rating model in Catalog.
    """
    vendors = (
        VendorProfile.objects.filter(
            application_status=VendorProfile.ApplicationStatus.APPROVED,
            kyc_status=VendorProfile.KYCStatus.VERIFIED,
        )
        .select_related("user")
        .order_by("business_name")
    )

    results = []

    for vendor in vendors:
        delivered_items = OrderItem.objects.filter(
            product__vendor=vendor,
            status=OrderItem.Status.DELIVERED,
        )

        sales_count = delivered_items.count()

        returned_item_ids = ReturnRequest.objects.filter(
            order_item__product__vendor=vendor,
            status__in=[
                ReturnRequest.Status.APPROVED,
                ReturnRequest.Status.RECEIVED,
                ReturnRequest.Status.COMPLETED,
            ],
        ).values_list("order_item_id", flat=True).distinct()

        returned_count = delivered_items.filter(
            pk__in=returned_item_ids
        ).count()

        return_rate = (
            (Decimal(returned_count) / Decimal(sales_count) * Decimal("100"))
            if sales_count else Decimal("0.00")
        )

        badge = getattr(vendor, "top_vendor_badge", None)

        results.append({
            "vendor_id": vendor.pk,
            "business_name": vendor.business_name,
            "sales_count": sales_count,
            "returned_count": returned_count,
            "return_rate": return_rate.quantize(Decimal("0.01")),
            "is_top_vendor": bool(badge and badge.is_active),
        })

    results.sort(
        key=lambda item: (
            -item["sales_count"],
            item["return_rate"],
            item["business_name"].lower(),
        )
    )
    return results[:limit]


@transaction.atomic
def set_top_vendor(*, vendor_id, is_active, admin_user):
    try:
        vendor = VendorProfile.objects.select_for_update().get(pk=vendor_id)
    except VendorProfile.DoesNotExist:
        raise ValidationError({"vendor_id": "Vendor not found."})

    # Eligibility is required when awarding a badge, not when removing it.
    if is_active:
        if vendor.application_status != VendorProfile.ApplicationStatus.APPROVED:
            raise ValidationError(
                "Only approved vendors can receive the Top Vendor badge."
            )

        if vendor.kyc_status != VendorProfile.KYCStatus.VERIFIED:
            raise ValidationError("Vendor KYC must be verified.")

    badge = TopVendorBadge.objects.select_for_update().filter(
        vendor=vendor
    ).first()

    if badge is None:
        badge = TopVendorBadge.objects.create(
            vendor=vendor,
            is_active=is_active,
            assigned_by=admin_user,
        )
        # Creating an inactive badge is not a removal transition.
        changed = bool(is_active)
    else:
        changed = badge.is_active != is_active

        if changed:
            badge.is_active = is_active
            badge.assigned_by = admin_user
            badge.save(
                update_fields=["is_active", "assigned_by", "updated_at"]
            )

    # Avoid duplicate notifications for repeated identical requests.
    if changed and is_active:
        Notification.objects.create(
            user=vendor.user,
            notification_type=Notification.NotificationType.PROMOTION,
            title="Top Vendor badge awarded",
            message="Your store has been marked as a RONGORA Top Vendor.",
        )
    elif changed:
        Notification.objects.create(
            user=vendor.user,
            notification_type=Notification.NotificationType.SYSTEM,
            title="Top Vendor badge removed",
            message="Your RONGORA Top Vendor badge has been removed.",
        )

    return badge
