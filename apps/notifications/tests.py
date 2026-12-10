from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from .models import Notification


class NotificationAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        self.another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123!",
        )

        self.notification = Notification.objects.create(
            user=self.user,
            notification_type="order",
            title="Order Confirmed",
            message="Your order has been confirmed.",
        )

        self.client.force_authenticate(user=self.user)

    def test_user_can_list_notifications(self):
        response = self.client.get("/api/notifications/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_user_can_retrieve_own_notification(self):
        response = self.client.get(
            f"/api/notifications/{self.notification.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_user_cannot_access_another_users_notification(self):
        self.client.force_authenticate(user=self.another_user)

        response = self.client.get(
            f"/api/notifications/{self.notification.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_can_mark_notification_as_read(self):
        response = self.client.patch(
            f"/api/notifications/{self.notification.id}/read/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)

    def test_user_can_mark_all_notifications_as_read(self):
        Notification.objects.create(
            user=self.user,
            notification_type="payment",
            title="Payment Received",
            message="Your payment was received.",
        )

        response = self.client.post(
            "/api/notifications/mark-all-read/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        unread_count = Notification.objects.filter(
            user=self.user,
            is_read=False,
        ).count()

        self.assertEqual(unread_count, 0)

    def test_user_cannot_mark_another_users_notification_as_read(self):
        self.client.force_authenticate(user=self.another_user)

        response = self.client.patch(
            f"/api/notifications/{self.notification.id}/read/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_cannot_create_notification_through_api(self):
        response = self.client.post(
            "/api/notifications/",
            {
                "notification_type": "system",
                "title": "Unauthorized",
                "message": "This should not be created.",
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

