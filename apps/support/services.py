from django.db import transaction
from django.utils import timezone

from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.notifications.models import Notification
from apps.orders.models import Order

from .models import Ticket, ChatMessage, Dispute


SUPPORT_ROLES = {"admin", "manager", "tech_support"}


def is_support_staff(user):
    return (
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.role in SUPPORT_ROLES
    )


@transaction.atomic
def create_ticket(*, user, validated_data):
    order = validated_data.get("order")

    if order and order.user_id != user.id:
        raise PermissionDenied(
            "You can only attach your own order to a ticket."
        )

    return Ticket.objects.create(
        user=user,
        **validated_data,
    )


@transaction.atomic
def create_message(*, ticket, sender, message):
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)

    if ticket.status == Ticket.Status.CLOSED:
        raise ValidationError(
            {"ticket": "Messages cannot be added to a closed ticket."}
        )

    staff_sender = is_support_staff(sender)

    if not staff_sender and ticket.user_id != sender.id:
        raise PermissionDenied(
            "You cannot send messages to another user's ticket."
        )

    chat_message = ChatMessage.objects.create(
        ticket=ticket,
        sender=sender,
        message=message,
    )

    if staff_sender:
        ticket.status = Ticket.Status.WAITING_CUSTOMER
        recipient = ticket.user
    else:
        ticket.status = Ticket.Status.IN_PROGRESS
        recipient = ticket.assigned_to

    ticket.save(update_fields=["status", "updated_at"])

    if recipient and recipient.id != sender.id:
        Notification.objects.create(
            user=recipient,
            notification_type=Notification.NotificationType.SYSTEM,
            title="New support message",
            message=f"New message on support ticket #{ticket.pk}.",
        )

    return chat_message


@transaction.atomic
def update_ticket(*, ticket, reviewer, validated_data):
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)

    if "assigned_to" in validated_data:
        assignee = validated_data["assigned_to"]

        if assignee and not is_support_staff(assignee):
            raise ValidationError(
                {"assigned_to": "Assignee must be an active support staff member."}
            )

        ticket.assigned_to = assignee

    if "priority" in validated_data:
        ticket.priority = validated_data["priority"]

    if "status" in validated_data:
        new_status = validated_data["status"]
        ticket.status = new_status

        if new_status == Ticket.Status.RESOLVED:
            ticket.resolved_at = timezone.now()
            ticket.closed_at = None
        elif new_status == Ticket.Status.CLOSED:
            ticket.closed_at = timezone.now()
            if not ticket.resolved_at:
                ticket.resolved_at = timezone.now()
        else:
            ticket.resolved_at = None
            ticket.closed_at = None

    ticket.save()
    return ticket


@transaction.atomic
def create_dispute(*, user, order, reason):
    locked_order = Order.objects.select_for_update().get(pk=order.pk)

    if locked_order.user_id != user.id:
        raise PermissionDenied(
            "You can only raise a dispute for your own order."
        )

    existing = Dispute.objects.filter(
        order=locked_order,
        raised_by=user,
        status__in=[
            Dispute.Status.OPEN,
            Dispute.Status.UNDER_REVIEW,
            Dispute.Status.WAITING_CUSTOMER,
        ],
    ).exists()

    if existing:
        raise ValidationError(
            {"order": "An active dispute already exists for this order."}
        )

    ticket = Ticket.objects.create(
        user=user,
        order=locked_order,
        subject=f"Order dispute #{locked_order.pk}",
        description=reason,
        category=Ticket.Category.ORDER,
        priority=Ticket.Priority.HIGH,
    )

    return Dispute.objects.create(
        order=locked_order,
        raised_by=user,
        ticket=ticket,
        reason=reason,
    )


@transaction.atomic
def review_dispute(*, dispute, reviewer, validated_data):
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)

    if "assigned_to" in validated_data:
        assignee = validated_data["assigned_to"]

        if assignee and not is_support_staff(assignee):
            raise ValidationError(
                {"assigned_to": "Assignee must be an active support staff member."}
            )

        dispute.assigned_to = assignee

    if "status" in validated_data:
        new_status = validated_data["status"]
        dispute.status = new_status

        if new_status in [
            Dispute.Status.RESOLVED,
            Dispute.Status.REJECTED,
        ]:
            dispute.resolved_at = timezone.now()
        else:
            dispute.resolved_at = None

    if "resolution_note" in validated_data:
        dispute.resolution_note = validated_data["resolution_note"]

    dispute.save()

    if dispute.ticket:
        if dispute.status == Dispute.Status.RESOLVED:
            dispute.ticket.status = Ticket.Status.RESOLVED
            dispute.ticket.resolved_at = timezone.now()
        elif dispute.status == Dispute.Status.REJECTED:
            dispute.ticket.status = Ticket.Status.CLOSED
            dispute.ticket.closed_at = timezone.now()
        else:
            dispute.ticket.status = Ticket.Status.IN_PROGRESS

        dispute.ticket.save(
            update_fields=[
                "status", "resolved_at", "closed_at", "updated_at",
            ]
        )

    Notification.objects.create(
        user=dispute.raised_by,
        notification_type=Notification.NotificationType.SYSTEM,
        title="Dispute status updated",
        message=f"Your dispute #{dispute.pk} is now {dispute.status}.",
    )

    return dispute
