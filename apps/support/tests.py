from decimal import Decimal

from django.contrib.auth import get_user_model

from rest_framework import status
from rest_framework.test import APITestCase

from apps.notifications.models import Notification
from apps.orders.models import Order

from .models import Ticket, ChatMessage, Dispute


User = get_user_model()


class SupportAPITestCase(APITestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email="support-customer@example.com",
            password="TestPassword123!",
            role="customer",
        )

        self.other_customer = User.objects.create_user(
            email="other-customer@example.com",
            password="TestPassword123!",
            role="customer",
        )

        self.support_staff = User.objects.create_user(
            email="support-staff@example.com",
            password="TestPassword123!",
            role="tech_support",
            is_staff=True,
        )

        self.manager = User.objects.create_user(
            email="support-manager@example.com",
            password="TestPassword123!",
            role="manager",
            is_staff=True,
        )

        self.vendor = User.objects.create_user(
            email="support-vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.order = Order.objects.create(
            user=self.customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Dhaka, Bangladesh",
            subtotal=Decimal("1000.00"),
            discount_amount=Decimal("0.00"),
            delivery_fee=Decimal("50.00"),
            tip_amount=Decimal("0.00"),
            total_amount=Decimal("1050.00"),
        )

        self.other_order = Order.objects.create(
            user=self.other_customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Gazipur, Bangladesh",
            subtotal=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            delivery_fee=Decimal("50.00"),
            tip_amount=Decimal("0.00"),
            total_amount=Decimal("550.00"),
        )

        self.ticket = Ticket.objects.create(
            user=self.customer,
            order=self.order,
            subject="Order delivery issue",
            description="My order has not arrived.",
            category=Ticket.Category.DELIVERY,
        )

    # --------------------------------------------------
    # TICKET API TESTS
    # --------------------------------------------------

    def test_unauthenticated_user_cannot_list_tickets(self):
        response = self.client.get("/api/support/tickets/")

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_customer_can_create_ticket(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/tickets/",
            {
                "subject": "Payment issue",
                "description": "Payment was deducted but order is pending.",
                "category": "payment",
                "priority": "high",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(Ticket.objects.count(), 2)
        self.assertEqual(
            Ticket.objects.latest("id").user,
            self.customer,
        )

    def test_customer_can_create_ticket_with_own_order(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/tickets/",
            {
                "order": self.order.pk,
                "subject": "Order problem",
                "description": "I need help with my order.",
                "category": "order",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            Ticket.objects.latest("id").order,
            self.order,
        )

    def test_customer_cannot_attach_another_users_order(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/tickets/",
            {
                "order": self.other_order.pk,
                "subject": "Order problem",
                "description": "I need help with this order.",
                "category": "order",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_non_customer_cannot_create_ticket(self):
        self.client.force_authenticate(self.vendor)

        response = self.client.post(
            "/api/support/tickets/",
            {
                "subject": "Vendor support",
                "description": "I need support.",
                "category": "other",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_customer_can_only_list_own_tickets(self):
        Ticket.objects.create(
            user=self.other_customer,
            subject="Other user's ticket",
            description="Private ticket.",
        )

        self.client.force_authenticate(self.customer)

        response = self.client.get("/api/support/tickets/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], self.ticket.pk)

    def test_support_staff_can_list_all_tickets(self):
        Ticket.objects.create(
            user=self.other_customer,
            subject="Other user's ticket",
            description="Another ticket.",
        )

        self.client.force_authenticate(self.support_staff)

        response = self.client.get("/api/support/tickets/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

    def test_support_staff_can_filter_tickets_by_status(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.get(
            "/api/support/tickets/?status=open"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_invalid_ticket_status_filter_returns_empty_list(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.get(
            "/api/support/tickets/?status=invalid"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    def test_customer_can_retrieve_own_ticket(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(
            f"/api/support/tickets/{self.ticket.pk}/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], self.ticket.pk)

    def test_customer_cannot_retrieve_another_users_ticket(self):
        self.client.force_authenticate(self.other_customer)

        response = self.client.get(
            f"/api/support/tickets/{self.ticket.pk}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_support_staff_can_update_ticket(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/tickets/{self.ticket.pk}/staff/",
            {
                "status": "in_progress",
                "priority": "urgent",
                "assigned_to": self.support_staff.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.ticket.refresh_from_db()
        self.assertEqual(
            self.ticket.status,
            Ticket.Status.IN_PROGRESS,
        )
        self.assertEqual(
            self.ticket.priority,
            Ticket.Priority.URGENT,
        )
        self.assertEqual(
            self.ticket.assigned_to,
            self.support_staff,
        )

    def test_customer_cannot_update_ticket_as_staff(self):
        self.client.force_authenticate(self.customer)

        response = self.client.patch(
            f"/api/support/tickets/{self.ticket.pk}/staff/",
            {"status": "resolved"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_staff_cannot_assign_ticket_to_vendor(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/tickets/{self.ticket.pk}/staff/",
            {"assigned_to": self.vendor.pk},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_ticket_resolved_timestamp_is_set(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/tickets/{self.ticket.pk}/staff/",
            {"status": "resolved"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.ticket.refresh_from_db()
        self.assertIsNotNone(self.ticket.resolved_at)
        self.assertIsNone(self.ticket.closed_at)

    # --------------------------------------------------
    # CHAT MESSAGE TESTS
    # --------------------------------------------------

    def test_customer_can_send_message_to_own_ticket(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "Please check my order."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(ChatMessage.objects.count(), 1)

        self.ticket.refresh_from_db()
        self.assertEqual(
            self.ticket.status,
            Ticket.Status.IN_PROGRESS,
        )

    def test_customer_cannot_send_message_to_another_users_ticket(self):
        self.client.force_authenticate(self.other_customer)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "Unauthorized message."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_support_staff_can_reply_to_ticket(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "We are checking your issue."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.ticket.refresh_from_db()
        self.assertEqual(
            self.ticket.status,
            Ticket.Status.WAITING_CUSTOMER,
        )

    def test_customer_message_notifies_assigned_staff(self):
        self.ticket.assigned_to = self.support_staff
        self.ticket.save(update_fields=["assigned_to"])

        self.client.force_authenticate(self.customer)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "Any update?"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.support_staff,
                title="New support message",
            ).exists()
        )

    def test_staff_message_notifies_ticket_owner(self):
        self.client.force_authenticate(self.support_staff)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "We received your complaint."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.customer,
                title="New support message",
            ).exists()
        )

    def test_closed_ticket_rejects_new_messages(self):
        self.ticket.status = Ticket.Status.CLOSED
        self.ticket.save(update_fields=["status"])

        self.client.force_authenticate(self.customer)

        response = self.client.post(
            f"/api/support/tickets/{self.ticket.pk}/messages/",
            {"message": "Can I send this?"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_customer_can_list_own_ticket_messages(self):
        ChatMessage.objects.create(
            ticket=self.ticket,
            sender=self.customer,
            message="Previous message.",
        )

        self.client.force_authenticate(self.customer)

        response = self.client.get(
            f"/api/support/tickets/{self.ticket.pk}/messages/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    # --------------------------------------------------
    # DISPUTE API TESTS
    # --------------------------------------------------

    def test_customer_can_create_dispute_for_own_order(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/disputes/",
            {
                "order": self.order.pk,
                "reason": "The delivered product was damaged.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(Dispute.objects.count(), 1)

        dispute = Dispute.objects.get()
        self.assertEqual(dispute.raised_by, self.customer)
        self.assertEqual(dispute.order, self.order)
        self.assertIsNotNone(dispute.ticket)
        self.assertEqual(
            dispute.ticket.priority,
            Ticket.Priority.HIGH,
        )

    def test_customer_cannot_create_dispute_for_another_users_order(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/disputes/",
            {
                "order": self.other_order.pk,
                "reason": "I want to dispute this order.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(Dispute.objects.count(), 0)

    def test_customer_cannot_create_duplicate_active_dispute(self):
        Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="Existing active dispute.",
        )

        self.client.force_authenticate(self.customer)

        response = self.client.post(
            "/api/support/disputes/",
            {
                "order": self.order.pk,
                "reason": "Another dispute for this order.",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(Dispute.objects.count(), 1)

    def test_customer_can_list_only_own_disputes(self):
        Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="My dispute.",
        )
        Dispute.objects.create(
            order=self.other_order,
            raised_by=self.other_customer,
            reason="Other user's dispute.",
        )

        self.client.force_authenticate(self.customer)

        response = self.client.get("/api/support/disputes/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_customer_cannot_retrieve_another_users_dispute(self):
        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="My dispute.",
        )

        self.client.force_authenticate(self.other_customer)

        response = self.client.get(
            f"/api/support/disputes/{dispute.pk}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_support_staff_can_review_dispute(self):
        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {
                "status": "under_review",
                "assigned_to": self.support_staff.pk,
                "resolution_note": "Investigation started.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        dispute.refresh_from_db()
        self.assertEqual(
            dispute.status,
            Dispute.Status.UNDER_REVIEW,
        )
        self.assertEqual(dispute.assigned_to, self.support_staff)
        self.assertEqual(
            dispute.resolution_note,
            "Investigation started.",
        )

    def test_customer_cannot_review_dispute(self):
        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.customer)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {"status": "resolved"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_resolving_dispute_resolves_linked_ticket(self):
        ticket = Ticket.objects.create(
            user=self.customer,
            order=self.order,
            subject="Dispute ticket",
            description="Damaged product.",
        )

        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            ticket=ticket,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {"status": "resolved"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        dispute.refresh_from_db()
        ticket.refresh_from_db()

        self.assertEqual(dispute.status, Dispute.Status.RESOLVED)
        self.assertIsNotNone(dispute.resolved_at)
        self.assertEqual(ticket.status, Ticket.Status.RESOLVED)
        self.assertIsNotNone(ticket.resolved_at)

    def test_rejecting_dispute_closes_linked_ticket(self):
        ticket = Ticket.objects.create(
            user=self.customer,
            order=self.order,
            subject="Dispute ticket",
            description="Dispute description.",
        )

        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            ticket=ticket,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {
                "status": "rejected",
                "resolution_note": "Claim rejected after review.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        dispute.refresh_from_db()
        ticket.refresh_from_db()

        self.assertEqual(dispute.status, Dispute.Status.REJECTED)
        self.assertIsNotNone(dispute.resolved_at)
        self.assertEqual(ticket.status, Ticket.Status.CLOSED)
        self.assertIsNotNone(ticket.closed_at)

    def test_dispute_review_notifies_customer(self):
        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.support_staff)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {"status": "under_review"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertTrue(
            Notification.objects.filter(
                user=self.customer,
                title="Dispute status updated",
            ).exists()
        )

    def test_vendor_cannot_review_dispute(self):
        dispute = Dispute.objects.create(
            order=self.order,
            raised_by=self.customer,
            reason="The product was damaged.",
        )

        self.client.force_authenticate(self.vendor)

        response = self.client.patch(
            f"/api/support/disputes/{dispute.pk}/review/",
            {"status": "resolved"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )
