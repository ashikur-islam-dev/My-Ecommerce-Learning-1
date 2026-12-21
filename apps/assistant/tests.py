from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from django.contrib.auth import get_user_model

from .models import AssistantUsage, ChatMessage, ChatSession
from .services import (
    AssistantProviderError,
    DAILY_REQUEST_LIMIT,
    consume_daily_usage,
    execute_tool,
    send_message,
    has_explicit_ticket_intent,
    search_products,
    get_my_orders,
    get_my_events,
    get_vendor_info,
)

User = get_user_model()


class AssistantTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="customer1@example.com",
            password="TestPassword123!",
        )
        self.other_user = User.objects.create_user(
            email="customer2@example.com",
            password="TestPassword123!",
        )
        self.session = ChatSession.objects.create(
            user=self.user,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)


class AssistantUsageTests(AssistantTestBase):
    def test_usage_is_created_and_incremented(self):
        first = consume_daily_usage(self.user)
        second = consume_daily_usage(self.user)

        self.assertEqual(first.request_count, 1)
        self.assertEqual(second.request_count, 2)

        self.assertEqual(
            AssistantUsage.objects.filter(user=self.user).count(),
            1,
        )

    def test_daily_limit_is_enforced(self):
        usage = AssistantUsage.objects.create(
            user=self.user,
            usage_date=__import__(
                "django.utils.timezone",
                fromlist=["localdate"],
            ).localdate(),
            request_count=DAILY_REQUEST_LIMIT,
        )

        with self.assertRaises(ValidationError):
            consume_daily_usage(self.user)

        usage.refresh_from_db()
        self.assertEqual(usage.request_count, DAILY_REQUEST_LIMIT)


class AssistantToolTests(AssistantTestBase):
    @patch("apps.assistant.services.search_products")
    def test_product_search_tool_is_allowlisted(self, mocked_search):
        mocked_search.return_value = {"products": []}

        result = execute_tool(
            name="search_products",
            arguments={"query": "shirt"},
            user=self.user,
        )

        self.assertEqual(result, {"products": []})
        mocked_search.assert_called_once_with(query="shirt")

    @patch("apps.assistant.services.get_my_orders")
    def test_orders_tool_receives_authenticated_user(self, mocked_orders):
        mocked_orders.return_value = {"orders": []}

        execute_tool(
            name="get_my_orders",
            arguments={"limit": 3},
            user=self.user,
        )

        mocked_orders.assert_called_once_with(
            user=self.user,
            limit=3,
        )

    @patch("apps.assistant.services.get_my_events")
    def test_events_tool_receives_authenticated_user(self, mocked_events):
        mocked_events.return_value = {
            "organized_events": [],
            "invitations": [],
        }

        execute_tool(
            name="get_my_events",
            arguments={},
            user=self.user,
        )

        mocked_events.assert_called_once_with(user=self.user)

    @patch("apps.assistant.services.create_support_ticket")
    def test_ticket_tool_uses_authenticated_user(self, mocked_ticket):
        mocked_ticket.return_value = {"ticket_id": 10}

        result = execute_tool(
            name="create_ticket",
            arguments={
                "subject": "Payment issue",
                "description": "Payment status is unclear.",
            },
            user=self.user,
            allow_ticket_creation=True,
        )

        self.assertEqual(result["ticket_id"], 10)
        mocked_ticket.assert_called_once()
        self.assertEqual(
            mocked_ticket.call_args.kwargs["user"],
            self.user,
        )

    def test_unknown_tool_is_rejected(self):
        with self.assertRaises(ValidationError):
            execute_tool(
                name="delete_all_orders",
                arguments={},
                user=self.user,
            )

    def test_tool_cannot_receive_another_user_identity(self):
        with patch(
            "apps.assistant.services.get_my_orders",
            return_value={"orders": []},
        ) as mocked_orders:
            execute_tool(
                name="get_my_orders",
                arguments={},
                user=self.user,
            )

        self.assertEqual(
            mocked_orders.call_args.kwargs["user"].id,
            self.user.id,
        )
        self.assertNotEqual(
            mocked_orders.call_args.kwargs["user"].id,
            self.other_user.id,
        )


class AssistantChatServiceTests(AssistantTestBase):
    @patch("apps.assistant.services.call_ai_provider")
    def test_send_message_saves_user_and_assistant_messages(
        self,
        mocked_provider,
    ):
        mocked_provider.return_value = "Your order is being processed."

        answer = send_message(
            user=self.user,
            session=self.session,
            message="What is my order status?",
        )

        self.assertEqual(
            answer,
            "Your order is being processed.",
        )

        messages = self.session.messages.order_by("created_at")

        self.assertEqual(messages.count(), 2)
        self.assertEqual(messages[0].role, ChatMessage.Role.USER)
        self.assertEqual(
            messages[0].content,
            "What is my order status?",
        )
        self.assertEqual(
            messages[1].role,
            ChatMessage.Role.ASSISTANT,
        )

    def test_user_cannot_send_message_to_another_users_session(self):
        with self.assertRaises(PermissionDenied):
            send_message(
                user=self.other_user,
                session=self.session,
                message="Read this conversation.",
            )

    def test_empty_message_is_rejected(self):
        with patch("apps.assistant.services.call_ai_provider"):
            with self.assertRaises(ValidationError):
                send_message(
                    user=self.user,
                    session=self.session,
                    message="   ",
                )

    def test_oversized_message_is_rejected(self):
        with patch("apps.assistant.services.call_ai_provider"):
            with self.assertRaises(ValidationError):
                send_message(
                    user=self.user,
                    session=self.session,
                    message="x" * 2001,
                )

    @patch.dict("os.environ", {"AI_API_KEY": "", "AI_MODEL": ""})
    def test_provider_key_is_required(self):
        with self.assertRaises(AssistantProviderError):
            from .services import call_ai_provider
            call_ai_provider(user=self.user, history=[])


class AssistantAPITests(AssistantTestBase):
    def test_session_list_only_returns_current_users_sessions(self):
        ChatSession.objects.create(user=self.other_user)

        response = self.client.get("/api/assistant/sessions/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["id"],
            self.session.id,
        )

    def test_session_detail_cannot_access_another_users_session(self):
        other_session = ChatSession.objects.create(
            user=self.other_user,
        )

        response = self.client.get(
            f"/api/assistant/sessions/{other_session.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_usage_endpoint_returns_daily_limit(self):
        response = self.client.get("/api/assistant/usage/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["daily_limit"],
            DAILY_REQUEST_LIMIT,
        )
        self.assertEqual(response.data["used"], 0)

    def test_chat_endpoint_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            "/api/assistant/chat/",
            {"message": "Hello"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    @patch("apps.assistant.views.send_message")
    def test_chat_endpoint_creates_new_session(self, mocked_send):
        mocked_send.return_value = "Hello. How can I help?"

        response = self.client.post(
            "/api/assistant/chat/",
            {"message": "Hello"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("session_id", response.data)
        self.assertEqual(
            response.data["answer"],
            "Hello. How can I help?",
        )

        session = ChatSession.objects.get(
            pk=response.data["session_id"]
        )
        self.assertEqual(session.user, self.user)

    @patch("apps.assistant.views.send_message")
    def test_chat_endpoint_reuses_owned_session(self, mocked_send):
        mocked_send.return_value = "Previous conversation continued."

        response = self.client.post(
            "/api/assistant/chat/",
            {
                "session_id": self.session.id,
                "message": "Continue",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["session_id"],
            self.session.id,
        )

    def test_chat_endpoint_rejects_foreign_session(self):
        foreign_session = ChatSession.objects.create(
            user=self.other_user,
        )

        response = self.client.post(
            "/api/assistant/chat/",
            {
                "session_id": foreign_session.id,
                "message": "Read another user's chat",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)


# ============================================================
# HARDENING TESTS
# ============================================================

class AssistantHardeningTests(AssistantTestBase):

    @patch("apps.assistant.services.call_ai_provider")
    def test_failed_provider_rolls_back_usage(self, mocked_provider):
        mocked_provider.side_effect = AssistantProviderError("Failed")

        with self.assertRaises(AssistantProviderError):
            send_message(
                user=self.user,
                session=self.session,
                message="Check my order",
            )

        usage = AssistantUsage.objects.get(user=self.user)

        self.assertEqual(usage.request_count, 0)
        self.assertEqual(self.session.messages.count(), 0)

    @patch.dict("os.environ", {"AI_API_KEY": "", "AI_MODEL": ""})
    def test_missing_api_key_does_not_consume_usage(self):
        with self.assertRaises(AssistantProviderError):
            send_message(
                user=self.user,
                session=self.session,
                message="Hello",
            )

        usage = AssistantUsage.objects.get(user=self.user)

        self.assertEqual(usage.request_count, 0)

    @patch("apps.assistant.services.call_ai_provider")
    def test_new_session_not_saved_after_provider_failure(self, mocked_provider):
        mocked_provider.side_effect = AssistantProviderError("Failed")

        initial_count = ChatSession.objects.filter(user=self.user).count()
        new_session = ChatSession(user=self.user)

        with self.assertRaises(AssistantProviderError):
            send_message(
                user=self.user,
                session=new_session,
                message="Hello",
            )

        self.assertEqual(
            ChatSession.objects.filter(user=self.user).count(),
            initial_count,
        )

    def test_explicit_ticket_intent_detection(self):
        self.assertTrue(
            has_explicit_ticket_intent("Please create a support ticket.")
        )

        self.assertTrue(
            has_explicit_ticket_intent("I want to talk to a human support agent.")
        )

        self.assertFalse(
            has_explicit_ticket_intent("My payment is not working.")
        )

        self.assertFalse(
            has_explicit_ticket_intent("Do not create a support ticket.")
        )

    def test_ticket_tool_rejected_without_permission(self):
        with patch("apps.assistant.services.create_support_ticket") as mocked:
            with self.assertRaises(PermissionDenied):
                execute_tool(
                    name="create_ticket",
                    arguments={
                        "subject": "Payment issue",
                        "description": "Payment is pending.",
                    },
                    user=self.user,
                )

        mocked.assert_not_called()

    def test_tool_rejects_extra_arguments(self):
        with self.assertRaises(ValidationError):
            execute_tool(
                name="get_my_orders",
                arguments={
                    "limit": 5,
                    "user_id": self.other_user.id,
                },
                user=self.user,
            )

    def test_tool_clamps_limit(self):
        with patch(
            "apps.assistant.services.get_my_orders",
            return_value={"orders": []},
        ) as mocked:
            execute_tool(
                name="get_my_orders",
                arguments={"limit": 999},
                user=self.user,
            )

        mocked.assert_called_once_with(user=self.user, limit=10)


# ============================================================
# DATABASE INTEGRATION TESTS
# ============================================================

class AssistantDatabaseToolTests(AssistantTestBase):

    def setUp(self):
        super().setUp()

        from datetime import timedelta
        from decimal import Decimal

        from django.utils import timezone

        from apps.catalog.models import Category, Product
        from apps.events.models import Event, Invitation
        from apps.orders.models import Order
        from apps.vendors.models import VendorProfile

        self.category = Category.objects.create(
            name="Test Clothing",
            slug="test-clothing",
        )

        self.vendor_user = User.objects.create_user(
            email="vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Approved Test Store",
            application_status="approved",
            kyc_status="verified",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Test Shirt",
            slug="test-shirt",
            description="Test product",
            price=Decimal("500.00"),
        )

        self.order = Order.objects.create(
            user=self.user,
            delivery_method="delivery",
            subtotal=Decimal("500.00"),
            total_amount=Decimal("500.00"),
        )

        self.other_order = Order.objects.create(
            user=self.other_user,
            delivery_method="delivery",
            subtotal=Decimal("700.00"),
            total_amount=Decimal("700.00"),
        )

        self.event = Event.objects.create(
            organizer=self.user,
            title="My Test Event",
            selected_product=self.product,
            event_date=timezone.localdate() + timedelta(days=20),
            order_deadline=timezone.now() + timedelta(days=10),
        )

        self.other_event = Event.objects.create(
            organizer=self.other_user,
            title="Private Other Event",
            selected_product=self.product,
            event_date=timezone.localdate() + timedelta(days=25),
            order_deadline=timezone.now() + timedelta(days=12),
        )

        Invitation.objects.create(
            event=self.other_event,
            email=self.user.email,
            invited_user=self.user,
        )

        Invitation.objects.create(
            event=self.event,
            email=self.other_user.email,
            invited_user=self.other_user,
        )

    def test_product_search_excludes_ineligible_products(self):
        from apps.catalog.models import Category, Product
        from apps.vendors.models import VendorProfile

        inactive_category = Category.objects.create(
            name="Inactive Category",
            slug="inactive-category",
            is_active=False,
        )

        Product.objects.create(
            vendor=self.vendor,
            category=inactive_category,
            name="Hidden Product",
            slug="hidden-product",
            price="100.00",
        )

        pending_user = User.objects.create_user(
            email="pendingvendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        pending_vendor = VendorProfile.objects.create(
            user=pending_user,
            business_name="Pending Store",
        )

        Product.objects.create(
            vendor=pending_vendor,
            category=self.category,
            name="Pending Product",
            slug="pending-product",
            price="100.00",
        )

        result = search_products(query="Test Shirt")

        self.assertEqual(
            [item["id"] for item in result["products"]],
            [self.product.id],
        )

    def test_orders_only_return_authenticated_users_orders(self):
        result = get_my_orders(user=self.user)

        numbers = [
            item["order_number"]
            for item in result["orders"]
        ]

        self.assertIn(str(self.order.order_number), numbers)
        self.assertNotIn(str(self.other_order.order_number), numbers)

    def test_events_only_return_owned_events_and_own_invitations(self):
        result = get_my_events(user=self.user)

        organized = [
            item["title"]
            for item in result["organized_events"]
        ]

        invitations = [
            item["title"]
            for item in result["invitations"]
        ]

        self.assertIn("My Test Event", organized)
        self.assertNotIn("Private Other Event", organized)

        self.assertIn("Private Other Event", invitations)
        self.assertNotIn("My Test Event", invitations)

    def test_vendor_search_excludes_unverified_vendor(self):
        from apps.vendors.models import VendorProfile

        pending_user = User.objects.create_user(
            email="unverified@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        VendorProfile.objects.create(
            user=pending_user,
            business_name="Unverified Store",
            application_status="approved",
            kyc_status="pending",
        )

        result = get_vendor_info(query="Store")

        names = [
            item["business_name"]
            for item in result["vendors"]
        ]

        self.assertIn("Approved Test Store", names)
        self.assertNotIn("Unverified Store", names)



class AssistantRoleScopedToolTests(AssistantTestBase):

    def setUp(self):
        super().setUp()

        from decimal import Decimal

        from apps.vendors.models import VendorProfile
        from apps.wallet.models import LedgerEntry

        self.vendor_user = User.objects.create_user(
            email="wallet-vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )
        self.other_vendor_user = User.objects.create_user(
            email="other-wallet-vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Wallet Owner Store",
            application_status="approved",
            kyc_status="verified",
        )
        self.other_vendor = VendorProfile.objects.create(
            user=self.other_vendor_user,
            business_name="Other Store",
            application_status="approved",
            kyc_status="verified",
        )

        self.own_ledger_entry = LedgerEntry.objects.create(
            vendor=self.vendor,
            entry_type="sale_credit",
            amount=Decimal("850.00"),
            description="Own vendor sale",
        )
        self.other_ledger_entry = LedgerEntry.objects.create(
            vendor=self.other_vendor,
            entry_type="sale_credit",
            amount=Decimal("1900.00"),
            description="Other vendor private sale",
        )

    def test_vendor_can_only_read_own_wallet(self):
        from apps.assistant.services import get_my_vendor_wallet

        result = get_my_vendor_wallet(user=self.vendor_user)

        descriptions = [
            item["description"]
            for item in result["ledger_entries"]
        ]

        self.assertIn("Own vendor sale", descriptions)
        self.assertNotIn("Other vendor private sale", descriptions)

    def test_customer_cannot_read_vendor_wallet(self):
        from apps.assistant.services import get_my_vendor_wallet

        with self.assertRaises(PermissionDenied):
            get_my_vendor_wallet(user=self.user)

    def test_admin_cannot_read_vendor_wallet_through_assistant(self):
        from apps.assistant.services import get_my_vendor_wallet

        admin = User.objects.create_user(
            email="assistant-admin@example.com",
            password="TestPassword123!",
            role="admin",
        )

        with self.assertRaises(PermissionDenied):
            get_my_vendor_wallet(user=admin)

    def test_vendor_tool_dispatch_uses_authenticated_user(self):
        from unittest.mock import patch

        with patch(
            "apps.assistant.services.get_my_vendor_wallet",
            return_value={"ledger_entries": []},
        ) as mocked:
            execute_tool(
                name="get_my_vendor_wallet",
                arguments={"limit": 3},
                user=self.vendor_user,
            )

        mocked.assert_called_once_with(
            user=self.vendor_user,
            limit=3,
        )

    def test_customer_cannot_read_driver_deliveries(self):
        from apps.assistant.services import get_my_driver_deliveries

        with self.assertRaises(PermissionDenied):
            get_my_driver_deliveries(user=self.user)

    def test_vendor_cannot_read_driver_deliveries(self):
        from apps.assistant.services import get_my_driver_deliveries

        with self.assertRaises(PermissionDenied):
            get_my_driver_deliveries(user=self.vendor_user)

    def test_admin_cannot_read_driver_deliveries_through_assistant(self):
        from apps.assistant.services import get_my_driver_deliveries

        admin = User.objects.create_user(
            email="driver-tool-admin@example.com",
            password="TestPassword123!",
            role="admin",
        )

        with self.assertRaises(PermissionDenied):
            get_my_driver_deliveries(user=admin)

    def test_driver_without_profile_gets_no_private_data(self):
        from apps.assistant.services import get_my_driver_deliveries

        driver = User.objects.create_user(
            email="driver-without-profile@example.com",
            password="TestPassword123!",
            role="driver",
        )

        self.assertEqual(
            get_my_driver_deliveries(user=driver),
            {"error": "Driver profile not found."},
        )

    def test_driver_tool_only_queries_authenticated_drivers_assignments(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        from apps.assistant.services import get_my_driver_deliveries

        driver = User.objects.create_user(
            email="delivery-driver@example.com",
            password="TestPassword123!",
            role="driver",
        )

        other_driver = User.objects.create_user(
            email="other-delivery-driver@example.com",
            password="TestPassword123!",
            role="driver",
        )

        own_profile = SimpleNamespace(user=driver)
        other_profile = SimpleNamespace(user=other_driver)

        own_assignment = SimpleNamespace(
            order=SimpleNamespace(order_number="OWN-ORDER-001"),
            status="accepted",
            assigned_at=None,
            picked_up_at=None,
            delivered_at=None,
            delivery_otp_hash="MUST_NOT_BE_RETURNED",
        )

        queryset = MagicMock()
        queryset.select_related.return_value = queryset
        queryset.order_by.return_value = [own_assignment]

        with (
            patch(
                "apps.assistant.services.DriverProfile.objects.filter"
            ) as profile_filter,
            patch(
                "apps.assistant.services.DeliveryAssignment.objects.filter",
                return_value=queryset,
            ) as assignment_filter,
        ):
            profile_filter.return_value.first.return_value = own_profile

            result = get_my_driver_deliveries(user=driver)

        profile_filter.assert_called_once_with(user=driver)
        assignment_filter.assert_called_once_with(driver=own_profile)

        self.assertEqual(len(result["assignments"]), 1)
        self.assertEqual(
            result["assignments"][0]["order_number"],
            "OWN-ORDER-001",
        )
        self.assertNotIn(
            "delivery_otp_hash",
            result["assignments"][0],
        )
        self.assertNotIn(
            "MUST_NOT_BE_RETURNED",
            str(result),
        )

    def test_execute_tool_does_not_mutate_arguments(self):
        from unittest.mock import patch

        arguments = {"limit": 25}

        with patch(
            "apps.assistant.services.get_my_orders",
            return_value={"orders": []},
        ):
            execute_tool(
                name="get_my_orders",
                arguments=arguments,
                user=self.user,
            )

        self.assertEqual(arguments, {"limit": 25})

    def test_vendor_wallet_tool_rejects_unexpected_arguments(self):
        with self.assertRaises(ValidationError):
            execute_tool(
                name="get_my_vendor_wallet",
                arguments={
                    "limit": 3,
                    "user_id": self.other_vendor_user.id,
                },
                user=self.vendor_user,
            )


# ============================================================
# PROVIDER ROUND-TRIP TESTS
# ============================================================

class AssistantProviderRoundTripTests(AssistantTestBase):

    @staticmethod
    def fake_response(payload):
        import json
        from unittest.mock import MagicMock

        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(payload).encode("utf-8")

        return response

    @patch.dict("os.environ", {
        "AI_API_KEY": "test-key",
        "AI_MODEL": "test-model",
        "AI_BASE_URL": "https://example.invalid/v1",
    })
    @patch("apps.assistant.services.urlopen")
    def test_provider_tool_call_round_trip(self, mocked_urlopen):
        from .services import call_ai_provider

        mocked_urlopen.side_effect = [
            self.fake_response({
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_test_1",
                            "type": "function",
                            "function": {
                                "name": "search_help",
                                "arguments": '{"query":"refund"}',
                            },
                        }],
                    }
                }]
            }),
            self.fake_response({
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Refund approval is handled by human staff.",
                    }
                }]
            }),
        ]

        answer = call_ai_provider(
            user=self.user,
            history=[{
                "role": "user",
                "content": "Explain refund policy.",
            }],
        )

        self.assertIn("human staff", answer)
        self.assertEqual(mocked_urlopen.call_count, 2)

    @patch.dict("os.environ", {
        "AI_API_KEY": "test-key",
        "AI_MODEL": "test-model",
        "AI_BASE_URL": "https://example.invalid/v1",
    })
    @patch("apps.assistant.services.urlopen")
    def test_provider_normal_text_response(self, mocked_urlopen):
        from .services import call_ai_provider

        mocked_urlopen.return_value = self.fake_response({
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Hello from test provider.",
                }
            }]
        })

        answer = call_ai_provider(
            user=self.user,
            history=[{"role": "user", "content": "Hello"}],
        )

        self.assertEqual(answer, "Hello from test provider.")
        mocked_urlopen.assert_called_once()
