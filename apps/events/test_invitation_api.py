from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Category, Product
from apps.events.models import Event, Invitation
from apps.notifications.models import Notification
from apps.vendors.models import VendorProfile

User = get_user_model()


class InvitationAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizer = User.objects.create_user(
            email="invite-organizer@example.com",
            password="testpass123",
        )
        cls.invitee = User.objects.create_user(
            email="invitee@example.com",
            password="testpass123",
        )
        cls.other_user = User.objects.create_user(
            email="other-invitee@example.com",
            password="testpass123",
        )
        cls.vendor_user = User.objects.create_user(
            email="invite-vendor@example.com",
            password="testpass123",
            role=User.Role.VENDOR,
        )
        cls.vendor = VendorProfile.objects.create(
            user=cls.vendor_user,
            business_name="Invitation Fashion",
            application_status="approved",
        )
        cls.category = Category.objects.create(
            name="Invitation Category",
            slug="invitation-category",
        )
        cls.product = Product.objects.create(
            vendor=cls.vendor,
            category=cls.category,
            name="Invitation Product",
            slug="invitation-product",
            price=Decimal("1200.00"),
        )

    def setUp(self):
        self.client.force_authenticate(user=self.organizer)
        self.event = Event.objects.create(
            organizer=self.organizer,
            title="Invitation Test Event",
            selected_product=self.product,
            event_date=timezone.localdate() + timedelta(days=10),
            order_deadline=timezone.now() + timedelta(days=5),
        )
        self.list_url = f"/api/events/{self.event.pk}/invitations/"

    def test_organizer_can_create_invitation(self):
        response = self.client.post(
            self.list_url,
            {"email": self.invitee.email},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        invitation = Invitation.objects.get(event=self.event)

        self.assertEqual(invitation.email, self.invitee.email)
        self.assertEqual(invitation.invited_user, self.invitee)
        self.assertEqual(invitation.status, Invitation.Status.PENDING)

    def test_existing_invitee_receives_in_app_notification(self):
        self.client.post(
            self.list_url,
            {"email": self.invitee.email},
            format="json",
        )

        self.assertTrue(
            Notification.objects.filter(
                user=self.invitee,
                title="Event invitation",
            ).exists()
        )

    def test_duplicate_invitation_is_rejected(self):
        Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )

        response = self.client.post(
            self.list_url,
            {"email": self.invitee.email.upper()},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            Invitation.objects.filter(event=self.event).count(),
            1,
        )

    def test_organizer_can_list_event_invitations(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], invitation.pk)

    def test_another_user_cannot_list_event_invitations(self):
        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_invitee_can_accept_own_invitation(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )
        self.client.force_authenticate(user=self.invitee)

        response = self.client.post(
            f"/api/events/invitations/{invitation.token}/accept/",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        invitation.refresh_from_db()

        self.assertEqual(invitation.status, Invitation.Status.ACCEPTED)
        self.assertEqual(invitation.invited_user, self.invitee)
        self.assertIsNotNone(invitation.accepted_at)

    def test_different_user_cannot_accept_invitation(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )
        self.client.force_authenticate(user=self.other_user)

        response = self.client.post(
            f"/api/events/invitations/{invitation.token}/accept/",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, Invitation.Status.PENDING)

    def test_invitee_can_decline_own_invitation(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )
        self.client.force_authenticate(user=self.invitee)

        response = self.client.post(
            f"/api/events/invitations/{invitation.token}/decline/",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, Invitation.Status.DECLINED)

    def test_expired_invitation_cannot_be_accepted(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )
        Event.objects.filter(pk=self.event.pk).update(
            order_deadline=timezone.now() - timedelta(minutes=1),
        )
        self.client.force_authenticate(user=self.invitee)

        response = self.client.post(
            f"/api/events/invitations/{invitation.token}/accept/",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, Invitation.Status.EXPIRED)

    def test_unauthenticated_user_cannot_accept_invitation(self):
        invitation = Invitation.objects.create(
            event=self.event,
            email=self.invitee.email,
        )
        self.client.force_authenticate(user=None)

        response = self.client.post(
            f"/api/events/invitations/{invitation.token}/accept/",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
