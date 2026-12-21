from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.vendors.models import VendorProfile

from .models import CustomRequest, Measurement


def require_customer(user):
    if not user.is_authenticated or user.role != User.Role.CUSTOMER:
        raise PermissionDenied("Only customers can perform this action.")


def get_eligible_vendor(user):
    if not user.is_authenticated or user.role != User.Role.VENDOR:
        raise PermissionDenied("Only vendors can perform this action.")

    vendor = VendorProfile.objects.filter(user=user).first()
    if vendor is None:
        raise ValidationError("Vendor profile not found.")

    if (
        vendor.application_status != VendorProfile.ApplicationStatus.APPROVED
        or vendor.kyc_status != VendorProfile.KYCStatus.VERIFIED
        or not user.is_active
    ):
        raise PermissionDenied(
            "Your vendor application and KYC must both be approved."
        )
    return vendor


@transaction.atomic
def submit_quote(*, request_id, vendor_user, quote_amount,
                 estimated_completion_days, vendor_note=""):
    vendor = get_eligible_vendor(vendor_user)
    custom_request = (
        CustomRequest.objects.select_for_update()
        .filter(pk=request_id, vendor=vendor)
        .first()
    )
    if custom_request is None:
        raise ValidationError("Custom design request not found.")

    if custom_request.status != CustomRequest.Status.SUBMITTED:
        raise ValidationError("This request is no longer awaiting a quote.")

    custom_request.quote_amount = quote_amount
    custom_request.estimated_completion_days = estimated_completion_days
    custom_request.vendor_note = vendor_note
    custom_request.status = CustomRequest.Status.QUOTED
    custom_request.save(update_fields=[
        "quote_amount", "estimated_completion_days",
        "vendor_note", "status", "updated_at",
    ])
    return custom_request


@transaction.atomic
def reject_custom_request(*, request_id, vendor_user, rejection_reason):
    vendor = get_eligible_vendor(vendor_user)
    custom_request = (
        CustomRequest.objects.select_for_update()
        .filter(pk=request_id, vendor=vendor)
        .first()
    )
    if custom_request is None:
        raise ValidationError("Custom design request not found.")

    if custom_request.status != CustomRequest.Status.SUBMITTED:
        raise ValidationError("Only submitted requests can be rejected.")

    custom_request.rejection_reason = rejection_reason
    custom_request.status = CustomRequest.Status.REJECTED
    custom_request.save(update_fields=[
        "rejection_reason", "status", "updated_at",
    ])
    return custom_request


@transaction.atomic
def accept_custom_quote(*, request_id, customer, delivery_method,
                        address=None):
    custom_request = (
        CustomRequest.objects.select_for_update()
        .filter(pk=request_id, customer=customer)
        .first()
    )
    if custom_request is None:
        raise ValidationError("Custom design request not found.")

    if custom_request.status != CustomRequest.Status.QUOTED:
        raise ValidationError("This request has no pending quote.")

    if custom_request.quote_amount is None:
        raise ValidationError("Vendor quote is missing.")

    if delivery_method not in CustomRequest.DeliveryMethod.values:
        raise ValidationError("Invalid delivery method.")

    if delivery_method == CustomRequest.DeliveryMethod.DELIVERY:
        if address is None:
            raise ValidationError(
                "A delivery address is required."
            )

        if address.user_id != customer.pk:
            raise PermissionDenied(
                "You can only use your own delivery address."
            )

        if (
            not customer.phone_verified
            or not customer.phone_number
            or address.phone_number != customer.phone_number
        ):
            raise ValidationError(
                "The delivery address must use your verified account phone."
            )

        custom_request.delivery_address = (
            f"{address.full_name}, {address.address_line}, "
            f"{address.city}, {address.state}, {address.postal_code}"
        ).strip(", ")

    else:
        if address is not None:
            raise ValidationError(
                "Pickup does not accept a delivery address."
            )
        custom_request.delivery_address = ""

    custom_request.delivery_method = delivery_method

    custom_request.status = CustomRequest.Status.QUOTE_ACCEPTED
    custom_request.save(update_fields=[
        "delivery_method", "delivery_address",
        "status", "updated_at",
    ])
    return custom_request


@transaction.atomic
def update_production_status(*, request_id, vendor_user, new_status):
    vendor = get_eligible_vendor(vendor_user)

    # Lock order before custom request to keep lock ordering consistent.
    order_id = (
        CustomRequest.objects.filter(pk=request_id, vendor=vendor)
        .values_list("order_id", flat=True)
        .first()
    )

    locked_order = None

    if order_id is not None:
        from apps.orders.models import Order
        locked_order = Order.objects.select_for_update().get(pk=order_id)

    custom_request = (
        CustomRequest.objects.select_for_update()
        .filter(pk=request_id, vendor=vendor)
        .first()
    )

    if custom_request is None:
        raise ValidationError("Custom design request not found.")

    if new_status == CustomRequest.Status.IN_PROGRESS:
        if custom_request.status != CustomRequest.Status.PAID:
            raise ValidationError(
                "Production can start only after successful payment."
            )

    elif new_status == CustomRequest.Status.READY_FOR_DELIVERY:
        if custom_request.status != CustomRequest.Status.IN_PROGRESS:
            raise ValidationError(
                "Only in-progress requests can become ready for delivery."
            )

        if custom_request.delivery_method != CustomRequest.DeliveryMethod.DELIVERY:
            raise ValidationError("This request was not accepted for delivery.")

        if locked_order is None:
            raise ValidationError(
                "A paid custom design order is required before delivery."
            )

        if locked_order.delivery_method != Order.DeliveryMethod.DELIVERY:
            raise ValidationError("The linked order is not configured for delivery.")

    elif new_status == CustomRequest.Status.READY_FOR_PICKUP:
        if custom_request.status != CustomRequest.Status.IN_PROGRESS:
            raise ValidationError(
                "Only in-progress requests can become ready for pickup."
            )

        if custom_request.delivery_method != CustomRequest.DeliveryMethod.PICKUP:
            raise ValidationError("This request was not accepted for pickup.")

    else:
        raise ValidationError("Unsupported production status transition.")

    custom_request.status = new_status
    custom_request.save(update_fields=["status", "updated_at"])

    if new_status == CustomRequest.Status.READY_FOR_DELIVERY:
        from apps.delivery.services import create_delivery_assignment_for_order

        create_delivery_assignment_for_order(order=locked_order)

    return custom_request


def complete_custom_pickup(*, request_id, vendor_user):
    """
    Vendor confirms that a paid custom-design pickup order
    has physically been handed over to its customer.
    """
    from django.db import transaction
    from rest_framework.exceptions import ValidationError

    from apps.orders.models import Order
    from .models import CustomRequest

    vendor_profile = get_eligible_vendor(vendor_user)

    # Lock Order first, matching the lock order used by the
    # existing custom-design production workflow.
    order_id = (
        CustomRequest.objects
        .filter(pk=request_id, vendor=vendor_profile)
        .values_list("order_id", flat=True)
        .first()
    )

    if order_id is None:
        raise ValidationError("This custom request has no linked order.")

    with transaction.atomic():
        try:
            order = (
                Order.objects
                .select_for_update()
                .get(pk=order_id)
            )
        except Order.DoesNotExist:
            raise ValidationError("The linked order does not exist.")

        try:
            custom_request = (
                CustomRequest.objects
                .select_for_update()
                .get(pk=request_id, vendor=vendor_profile)
            )
        except CustomRequest.DoesNotExist:
            raise ValidationError("Custom request not found.")

        if custom_request.status != CustomRequest.Status.READY_FOR_PICKUP:
            raise ValidationError(
                "Only requests ready for pickup can be completed."
            )

        if custom_request.delivery_method != CustomRequest.DeliveryMethod.PICKUP:
            raise ValidationError("This request is not a pickup order.")

        if order.delivery_method != Order.DeliveryMethod.PICKUP:
            raise ValidationError("The linked order is not a pickup order.")

        if custom_request.order_id != order.pk:
            raise ValidationError("The linked order does not match.")

        if order.status == Order.Status.DELIVERED:
            raise ValidationError("This order has already been completed.")

        custom_request.status = CustomRequest.Status.COMPLETED
        custom_request.save(update_fields=["status", "updated_at"])

        order.status = Order.Status.DELIVERED
        order.save(update_fields=["status", "updated_at"])

        return custom_request
