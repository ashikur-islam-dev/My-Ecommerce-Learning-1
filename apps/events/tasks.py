from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from apps.events.models import Invitation


@shared_task(
    bind=True,
    name="apps.events.tasks.send_invitation_email",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_invitation_email(self, invitation_id):
    """
    Send an invitation email using persisted invitation data.
    """
    invitation = Invitation.objects.select_related("event").get(
        pk=invitation_id
    )

    event = invitation.event
    token = str(invitation.token)

    accept_url = (
        f"{settings.RONGORA_API_BASE_URL}"
        f"/api/events/invitations/{token}/accept/"
    )
    decline_url = (
        f"{settings.RONGORA_API_BASE_URL}"
        f"/api/events/invitations/{token}/decline/"
    )

    email_message = (
        f"You have been invited to {event.title}.\n\n"
        f"Invitation token: {token}\n\n"
        f"Accept invitation (POST): {accept_url}\n"
        f"Decline invitation (POST): {decline_url}\n\n"
        "To respond, log in using the invited email address and "
        "send an authenticated POST request to the appropriate "
        "endpoint.\n"
    )

    return send_mail(
        subject=f"You're invited to {event.title}",
        message=email_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[invitation.email],
        fail_silently=False,
    )
