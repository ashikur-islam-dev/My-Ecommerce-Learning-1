from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from .models import DriverProfile, DeliveryAssignment, DriverOffer
from apps.orders.models import Order, OrderItem
from apps.catalog.models import Category, Product, Variant
from apps.vendors.models import VendorProfile
from .services import (
    submit_driver_application,
    review_driver_application,
    review_driver_kyc,
    set_driver_availability,
    create_delivery_assignment_for_order,
    offer_next_driver,
    respond_to_driver_offer,
    expire_driver_offer,
    admin_assign_driver,
)

class DriverServiceTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email="customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="TestPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )

    def make_valid_image(self, filename):
        image = Image.new("RGB", (10, 10), color="white")
        buffer = BytesIO()
        image.save(buffer, format="JPEG")
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type="image/jpeg",
        )

    def get_application_data(self):
        return {
            "profile_photo": self.make_valid_image("photo.jpg"),
            "nid_front": self.make_valid_image("nid-front.jpg"),
            "nid_back": self.make_valid_image("nid-back.jpg"),
            "driving_license": self.make_valid_image("license.jpg"),
            "vehicle_document": self.make_valid_image("vehicle.jpg"),
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "DHAKA-METRO-12345",
        }

    def create_application(self):
        return submit_driver_application(
            user=self.customer,
            **self.get_application_data(),
        )

    def test_customer_can_submit_driver_application(self):
        profile = self.create_application()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.PENDING,
        )
        self.assertEqual(profile.kyc_status, DriverProfile.KYCStatus.PENDING)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)

    def test_duplicate_application_is_rejected(self):
        self.create_application()

        with self.assertRaises(ValidationError):
            self.create_application()

    def test_missing_documents_are_rejected(self):
        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.customer,
                vehicle_type="Motorcycle",
            )

    def test_unexpected_application_fields_are_rejected(self):
        data = self.get_application_data()
        data["is_online"] = True

        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.customer,
                **data,
            )

    def test_staff_account_cannot_apply(self):
        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.admin,
                **self.get_application_data(),
            )

    def test_vendor_account_cannot_apply(self):
        vendor = User.objects.create_user(
            email="vendor@example.com",
            password="TestPass123!",
            role=User.Role.VENDOR,
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=vendor,
                **self.get_application_data(),
            )

    def test_non_admin_cannot_review_application(self):
        profile = self.create_application()

        with self.assertRaises(ValidationError):
            review_driver_application(
                profile=profile,
                reviewer=self.customer,
                approve=True,
            )

    def test_approval_changes_user_role_to_driver(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        profile.refresh_from_db()
        self.customer.refresh_from_db()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.APPROVED,
        )
        self.assertEqual(self.customer.role, User.Role.DRIVER)

    def test_rejection_keeps_customer_role(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=False,
        )

        profile.refresh_from_db()
        self.customer.refresh_from_db()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.REJECTED,
        )
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)
        self.assertFalse(profile.is_online)

    def test_already_reviewed_application_cannot_be_reviewed_again(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            review_driver_application(
                profile=profile,
                reviewer=self.admin,
                approve=False,
            )

    def test_kyc_can_be_verified_after_application_approval(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        self.assertEqual(
            profile.kyc_status,
            DriverProfile.KYCStatus.VERIFIED,
        )

    def test_kyc_cannot_be_verified_before_application_approval(self):
        profile = self.create_application()

        with self.assertRaises(ValidationError):
            review_driver_kyc(
                profile=profile,
                reviewer=self.admin,
                verify=True,
            )

    def test_non_admin_cannot_review_kyc(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            review_driver_kyc(
                profile=profile,
                reviewer=self.customer,
                verify=True,
            )

    def test_driver_cannot_go_online_before_kyc_verification(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            set_driver_availability(
                profile=profile,
                is_online=True,
            )

    def test_verified_driver_can_go_online_and_offline(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )
        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        profile = set_driver_availability(
            profile=profile,
            is_online=True,
        )
        self.assertTrue(profile.is_online)

        profile = set_driver_availability(
            profile=profile,
            is_online=False,
        )
        self.assertFalse(profile.is_online)

    def test_invalid_availability_value_is_rejected(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )
        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        with self.assertRaises(ValidationError):
            set_driver_availability(
                profile=profile,
                is_online="yes",
            )

    def test_invalid_image_content_is_rejected(self):
        data = self.get_application_data()
        data["nid_front"] = SimpleUploadedFile(
            "fake.jpg",
            b"this-is-not-an-image",
            content_type="image/jpeg",
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(user=self.customer, **data)

    def test_oversized_profile_photo_is_rejected(self):
        data = self.get_application_data()
        data["profile_photo"] = SimpleUploadedFile(
            "large.jpg",
            b"x" * (5 * 1024 * 1024 + 1),
            content_type="image/jpeg",
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(user=self.customer, **data)


class DeliveryAssignmentServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="assignment-admin@example.com",
            password="TestPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )

        self.customer = User.objects.create_user(
            email="assignment-customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        vendor_user = User.objects.create_user(
            email="assignment-vendor@example.com",
            password="TestPass123!",
            role=User.Role.VENDOR,
        )

        self.vendor = VendorProfile.objects.create(
            user=vendor_user,
            business_name="Assignment Test Vendor",
            application_status="approved",
        )

        self.category = Category.objects.create(
            name="Assignment Category",
            slug="assignment-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Assignment Product",
            slug="assignment-product",
            description="Delivery assignment test product",
            price="100.00",
            discount_percentage="0.00",
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="ASSIGNMENT-M-001",
            stock=50,
        )

    def create_order(self, item_count=1, item_status=OrderItem.Status.SHIPPED):
        order = Order.objects.create(
            user=self.customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Dhaka, Bangladesh",
            subtotal="200.00",
            discount_amount="0.00",
            delivery_fee="50.00",
            tip_amount="0.00",
            total_amount="250.00",
        )

        for index in range(item_count):
            OrderItem.objects.create(
                order=order,
                product=self.product,
                variant=self.variant,
                product_name=f"Assignment Product {index + 1}",
                variant_size="M",
                quantity=1,
                unit_price="100.00",
                discount_percentage="0.00",
                line_total="100.00",
                status=item_status,
            )

        return order

    def create_driver(self, email, online=True):
        user = User.objects.create_user(
            email=email,
            password="TestPass123!",
            role=User.Role.DRIVER,
        )

        profile = DriverProfile.objects.create(
            user=user,
            profile_photo="",
            nid_front="",
            nid_back="",
            driving_license="",
            vehicle_document="",
            vehicle_type="Motorcycle",
            vehicle_registration_number=f"REG-{user.pk}",
            application_status=DriverProfile.ApplicationStatus.APPROVED,
            kyc_status=DriverProfile.KYCStatus.VERIFIED,
            is_online=online,
        )

        return profile

    def create_assignment(self, order=None):
        order = order or self.create_order()
        return create_delivery_assignment_for_order(order=order)

    def test_assignment_is_created_only_after_all_items_are_shipped(self):
        order = self.create_order(
            item_count=2,
            item_status=OrderItem.Status.PROCESSING,
        )

        items = list(order.items.order_by("pk"))

        from apps.orders.services import update_order_item_status

        update_order_item_status(
            order_item=items[0],
            new_status=OrderItem.Status.SHIPPED,
        )

        self.assertFalse(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

        update_order_item_status(
            order_item=items[1],
            new_status=OrderItem.Status.SHIPPED,
        )

        self.assertTrue(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

    def test_unshipped_order_cannot_be_assigned(self):
        order = self.create_order(
            item_status=OrderItem.Status.PROCESSING,
        )

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

        self.assertFalse(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

    def test_empty_order_cannot_be_assigned(self):
        order = self.create_order()
        order.items.all().delete()

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

    def test_pickup_order_cannot_be_assigned(self):
        order = self.create_order()
        order.delivery_method = Order.DeliveryMethod.PICKUP
        order.save(update_fields=["delivery_method"])

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

    def test_assignment_is_created_once_for_same_order(self):
        self.create_driver("first-assignment-driver@example.com")

        order = self.create_order()

        first = create_delivery_assignment_for_order(order=order)
        second = create_delivery_assignment_for_order(order=order)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            DeliveryAssignment.objects.filter(order=order).count(),
            1,
        )
        self.assertEqual(
            DriverOffer.objects.filter(assignment=first).count(),
            1,
        )

    def test_first_eligible_driver_receives_offer(self):
        driver = self.create_driver("first-driver@example.com")
        order = self.create_order()

        assignment = create_delivery_assignment_for_order(order=order)

        offer = DriverOffer.objects.get(assignment=assignment)

        self.assertEqual(offer.driver, driver)
        self.assertEqual(offer.status, DriverOffer.Status.PENDING)
        self.assertEqual(assignment.status, DeliveryAssignment.Status.PENDING)

    def test_rejected_offer_goes_to_next_driver(self):
        first_driver = self.create_driver("reject-driver-1@example.com")
        second_driver = self.create_driver("reject-driver-2@example.com")

        assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=first_driver,
        )

        result = respond_to_driver_offer(
            offer=first_offer,
            driver=first_driver.user,
            accept=False,
        )

        self.assertFalse(result["accepted"])
        self.assertEqual(
            result["next_offer"].driver,
            second_driver,
        )

        first_offer.refresh_from_db()
        self.assertEqual(first_offer.status, DriverOffer.Status.REJECTED)

    def test_expired_offer_goes_to_next_driver(self):
        first_driver = self.create_driver("expire-driver-1@example.com")
        second_driver = self.create_driver("expire-driver-2@example.com")

        assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=first_driver,
        )

        from django.utils import timezone
        from datetime import timedelta

        first_offer.expires_at = timezone.now() - timedelta(seconds=5)
        first_offer.save(update_fields=["expires_at"])

        next_offer = expire_driver_offer(offer_id=first_offer.pk)

        first_offer.refresh_from_db()

        self.assertEqual(first_offer.status, DriverOffer.Status.EXPIRED)
        self.assertEqual(next_offer.driver, second_driver)

    def test_driver_can_accept_own_offer(self):
        driver = self.create_driver("accept-driver@example.com")
        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        result = respond_to_driver_offer(
            offer=offer,
            driver=driver.user,
            accept=True,
        )

        assignment.refresh_from_db()
        offer.refresh_from_db()
        driver.refresh_from_db()

        self.assertTrue(result["accepted"])
        self.assertEqual(assignment.driver, driver)
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ACCEPTED,
        )
        self.assertEqual(offer.status, DriverOffer.Status.ACCEPTED)
        self.assertFalse(driver.is_online)

    def test_another_driver_cannot_accept_someone_elses_offer(self):
        driver = self.create_driver("offer-owner@example.com")
        other_driver = self.create_driver("offer-outsider@example.com")

        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        with self.assertRaises(ValidationError):
            respond_to_driver_offer(
                offer=offer,
                driver=other_driver.user,
                accept=True,
            )

        assignment.refresh_from_db()
        self.assertIsNone(assignment.driver)

    def test_driver_cannot_receive_two_active_pending_offers(self):
        first_driver = self.create_driver("exclusive-driver-1@example.com")
        second_driver = self.create_driver("exclusive-driver-2@example.com")

        first_assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=first_assignment,
            driver=first_driver,
        )
        self.assertEqual(first_offer.status, DriverOffer.Status.PENDING)

        second_order = self.create_order()
        second_assignment = create_delivery_assignment_for_order(
            order=second_order
        )

        second_offer = DriverOffer.objects.get(
            assignment=second_assignment,
        )

        self.assertEqual(second_offer.driver, second_driver)
        self.assertNotEqual(first_offer.driver, second_offer.driver)

    def test_admin_can_manually_assign_offline_eligible_driver(self):
        assignment = self.create_assignment()
        driver = self.create_driver(
            "manual-assignment-driver@example.com",
            online=False,
        )

        assigned = admin_assign_driver(
            assignment=assignment,
            driver_profile=driver,
            reviewer=self.admin,
        )

        self.assertEqual(assigned.driver, driver)
        self.assertEqual(
            assigned.status,
            DeliveryAssignment.Status.ACCEPTED,
        )

        driver.refresh_from_db()
        self.assertFalse(driver.is_online)

    def test_non_admin_cannot_manually_assign_driver(self):
        assignment = self.create_assignment()
        driver = self.create_driver("manual-reject-driver@example.com")

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=assignment,
                driver_profile=driver,
                reviewer=self.customer,
            )

    def test_admin_cannot_assign_busy_driver(self):
        driver = self.create_driver("busy-driver@example.com")

        first_assignment = self.create_assignment()
        admin_assign_driver(
            assignment=first_assignment,
            driver_profile=driver,
            reviewer=self.admin,
        )

        second_assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=second_assignment,
                driver_profile=driver,
                reviewer=self.admin,
            )

    def test_admin_cannot_assign_driver_with_another_active_offer(self):
        driver = self.create_driver("pending-offer-driver@example.com")
        self.create_driver("pending-offer-backup@example.com")

        first_assignment = self.create_assignment()
        second_assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=second_assignment,
                driver_profile=driver,
                reviewer=self.admin,
            )

        self.assertEqual(first_assignment.status, DeliveryAssignment.Status.PENDING)

    def test_expire_service_does_not_expire_active_offer_early(self):
        driver = self.create_driver("not-expired-driver@example.com")
        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        result = expire_driver_offer(offer_id=offer.pk)

        offer.refresh_from_db()

        self.assertEqual(result.pk, offer.pk)
        self.assertEqual(offer.status, DriverOffer.Status.PENDING)

    def test_offer_next_driver_rejects_invalid_timeout(self):
        assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            offer_next_driver(
                assignment=assignment,
                timeout_seconds=0,
            )


class DeliveryWorkflowAPITests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="workflow-admin@example.com",
            password="TestPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            email="workflow-customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )
        self.driver_one = self.create_driver(
            "workflow-driver-one@example.com"
        )
        self.driver_two = self.create_driver(
            "workflow-driver-two@example.com"
        )

        vendor_user = User.objects.create_user(
            email="workflow-vendor@example.com",
            password="TestPass123!",
            role=User.Role.VENDOR,
        )
        vendor = VendorProfile.objects.create(
            user=vendor_user,
            business_name="Workflow Test Vendor",
            application_status="approved",
        )
        category = Category.objects.create(
            name="Workflow Category",
            slug="workflow-category",
        )
        product = Product.objects.create(
            vendor=vendor,
            category=category,
            name="Workflow Product",
            slug="workflow-product",
            description="Workflow API test product",
            price="100.00",
            discount_percentage="0.00",
            is_active=True,
        )
        variant = Variant.objects.create(
            product=product,
            size="M",
            sku="WORKFLOW-M-001",
            stock=20,
        )

        self.order = Order.objects.create(
            user=self.customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Dhaka, Bangladesh",
            subtotal="100.00",
            discount_amount="0.00",
            delivery_fee="50.00",
            tip_amount="0.00",
            total_amount="150.00",
        )
        OrderItem.objects.create(
            order=self.order,
            product=product,
            variant=variant,
            product_name="Workflow Product",
            variant_size="M",
            quantity=1,
            unit_price="100.00",
            discount_percentage="0.00",
            line_total="100.00",
            status=OrderItem.Status.SHIPPED,
        )

    def create_driver(self, email, online=True):
        user = User.objects.create_user(
            email=email,
            password="TestPass123!",
            role=User.Role.DRIVER,
        )
        return DriverProfile.objects.create(
            user=user,
            profile_photo="",
            nid_front="",
            nid_back="",
            driving_license="",
            vehicle_document="",
            vehicle_type="Motorcycle",
            vehicle_registration_number=f"WF-{user.pk}",
            application_status=DriverProfile.ApplicationStatus.APPROVED,
            kyc_status=DriverProfile.KYCStatus.VERIFIED,
            is_online=online,
        )

    def create_assignment_with_offer(self):
        assignment = create_delivery_assignment_for_order(
            order=self.order
        )
        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=self.driver_one,
        )
        return assignment, offer

    def test_driver_can_update_location_during_active_delivery(self):
        self.prepare_on_the_way_assignment()
        self.client.force_authenticate(user=self.driver_one.user)

        response = self.client.patch(
            "/api/delivery/location/",
            {"latitude": "23.810300", "longitude": "90.412500"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["latitude"], "23.810300")
        self.assertEqual(response.data["longitude"], "90.412500")
        self.assertIsNotNone(response.data["last_location_at"])

        self.driver_one.refresh_from_db()
        self.assertEqual(str(self.driver_one.latitude), "23.810300")
        self.assertEqual(str(self.driver_one.longitude), "90.412500")

    def test_driver_without_active_delivery_cannot_update_location(self):
        self.client.force_authenticate(user=self.driver_one.user)

        response = self.client.patch(
            "/api/delivery/location/",
            {"latitude": "23.810300", "longitude": "90.412500"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_driver_location_rejects_out_of_range_coordinates(self):
        self.prepare_on_the_way_assignment()
        self.client.force_authenticate(user=self.driver_one.user)

        response = self.client.patch(
            "/api/delivery/location/",
            {"latitude": "91.000000", "longitude": "90.000000"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_customer_can_track_own_delivery(self):
        self.prepare_on_the_way_assignment()

        self.client.force_authenticate(user=self.driver_one.user)
        location_response = self.client.patch(
            "/api/delivery/location/",
            {"latitude": "23.810300", "longitude": "90.412500"},
            format="json",
        )
        self.assertEqual(location_response.status_code, 200)

        self.client.force_authenticate(user=self.customer)
        response = self.client.get(
            f"/api/delivery/customer/orders/{self.order.order_number}/tracking/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["delivery_status"],
            DeliveryAssignment.Status.ON_THE_WAY,
        )
        self.assertTrue(response.data["driver_assigned"])
        self.assertEqual(
            response.data["driver"]["latitude"],
            "23.810300",
        )
        self.assertEqual(
            response.data["driver"]["longitude"],
            "90.412500",
        )

    def test_another_customer_cannot_track_delivery(self):
        self.prepare_on_the_way_assignment()

        another_customer = User.objects.create_user(
            email="tracking-outsider@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )
        self.client.force_authenticate(user=another_customer)

        response = self.client.get(
            f"/api/delivery/customer/orders/{self.order.order_number}/tracking/"
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_tracking_hides_location_until_driver_reports_gps(self):
        self.prepare_on_the_way_assignment()
        self.client.force_authenticate(user=self.customer)

        response = self.client.get(
            f"/api/delivery/customer/orders/{self.order.order_number}/tracking/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["driver_assigned"])
        self.assertIsNone(response.data["driver"])

    def test_driver_can_list_only_own_offers(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_one.user)
        response = self.client.get("/api/delivery/offers/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], offer.pk)

    def test_another_driver_cannot_respond_to_offer(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_two.user)
        response = self.client.post(
            f"/api/delivery/offers/{offer.pk}/respond/",
            {"accept": True},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        assignment.refresh_from_db()
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.PENDING,
        )

    def test_offer_owner_can_accept_offer(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_one.user)
        response = self.client.post(
            f"/api/delivery/offers/{offer.pk}/respond/",
            {"accept": True},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["accepted"])

        assignment.refresh_from_db()
        self.assertEqual(assignment.driver_id, self.driver_one.pk)
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ACCEPTED,
        )

    def test_customer_cannot_access_driver_offers(self):
        self.client.force_authenticate(user=self.customer)
        response = self.client.get("/api/delivery/offers/")
        self.assertEqual(response.status_code, 403)

    def test_driver_assignment_list_is_scoped_to_current_driver(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_one.user)
        accept_response = self.client.post(
            f"/api/delivery/offers/{offer.pk}/respond/",
            {"accept": True},
            format="json",
        )
        self.assertEqual(accept_response.status_code, 200)

        response = self.client.get("/api/delivery/assignments/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], assignment.pk)

        self.client.force_authenticate(user=self.driver_two.user)
        response = self.client.get("/api/delivery/assignments/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_admin_can_manually_assign_eligible_driver(self):
        assignment = create_delivery_assignment_for_order(
            order=self.order
        )

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            f"/api/delivery/admin/assignments/{assignment.pk}/assign/",
            {"driver_profile_id": self.driver_two.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["driver_email"], self.driver_two.user.email)

        assignment.refresh_from_db()
        self.assertEqual(assignment.driver_id, self.driver_two.pk)
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ACCEPTED,
        )

    def test_customer_cannot_manually_assign_driver(self):
        assignment = create_delivery_assignment_for_order(
            order=self.order
        )

        self.client.force_authenticate(user=self.customer)
        response = self.client.post(
            f"/api/delivery/admin/assignments/{assignment.pk}/assign/",
            {"driver_profile_id": self.driver_two.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_assignment_rejects_ineligible_driver(self):
        assignment = create_delivery_assignment_for_order(
            order=self.order
        )
        unverified_driver = self.create_driver(
            "workflow-unverified@example.com",
            online=False,
        )
        unverified_driver.kyc_status = DriverProfile.KYCStatus.PENDING
        unverified_driver.save(update_fields=["kyc_status"])

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            f"/api/delivery/admin/assignments/{assignment.pk}/assign/",
            {"driver_profile_id": unverified_driver.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)


    def prepare_on_the_way_assignment(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_one.user)

        response = self.client.post(
            f"/api/delivery/offers/{offer.pk}/respond/",
            {"accept": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.patch(
            f"/api/delivery/assignments/{assignment.pk}/status/",
            {"status": "picked_up"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.patch(
            f"/api/delivery/assignments/{assignment.pk}/status/",
            {"status": "on_the_way"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        return assignment

    def generate_test_otp(self, assignment):
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            f"/api/delivery/customer/orders/{self.order.order_number}/delivery-otp/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["otp"]), 6)
        self.assertEqual(response.data["expires_in_seconds"], 600)

        return response.data["otp"]

    def test_customer_can_generate_delivery_otp(self):
        assignment = self.prepare_on_the_way_assignment()

        otp = self.generate_test_otp(assignment)

        assignment.refresh_from_db()
        self.assertTrue(assignment.delivery_otp_hash)
        self.assertNotEqual(assignment.delivery_otp_hash, otp)
        self.assertEqual(assignment.delivery_otp_attempts, 0)
        self.assertIsNotNone(assignment.delivery_otp_expires_at)

    def test_another_customer_cannot_generate_delivery_otp(self):
        assignment = self.prepare_on_the_way_assignment()

        another_customer = User.objects.create_user(
            email="another-workflow-customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        self.client.force_authenticate(user=another_customer)

        response = self.client.post(
            f"/api/delivery/customer/orders/{self.order.order_number}/delivery-otp/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        assignment.refresh_from_db()
        self.assertFalse(assignment.delivery_otp_hash)

    def test_driver_status_cannot_skip_delivery_steps(self):
        assignment, offer = self.create_assignment_with_offer()

        self.client.force_authenticate(user=self.driver_one.user)

        accept_response = self.client.post(
            f"/api/delivery/offers/{offer.pk}/respond/",
            {"accept": True},
            format="json",
        )
        self.assertEqual(accept_response.status_code, 200)

        response = self.client.patch(
            f"/api/delivery/assignments/{assignment.pk}/status/",
            {"status": "on_the_way"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        assignment.refresh_from_db()
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ACCEPTED,
        )

    def test_another_driver_cannot_update_assignment_status(self):
        assignment = self.prepare_on_the_way_assignment()

        self.client.force_authenticate(user=self.driver_two.user)

        response = self.client.patch(
            f"/api/delivery/assignments/{assignment.pk}/status/",
            {"status": "picked_up"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_wrong_delivery_otp_attempts_are_persisted(self):
        assignment = self.prepare_on_the_way_assignment()
        self.generate_test_otp(assignment)

        self.client.force_authenticate(user=self.driver_one.user)

        for attempt in range(1, 6):
            response = self.client.post(
                f"/api/delivery/assignments/{assignment.pk}/verify-otp/",
                {"otp": "000000"},
                format="json",
            )

            self.assertEqual(response.status_code, 400)

            assignment.refresh_from_db()
            self.assertEqual(
                assignment.delivery_otp_attempts,
                attempt,
            )

        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ON_THE_WAY,
        )

    def test_correct_otp_completes_delivery_and_locks_after_five_failures(self):
        assignment = self.prepare_on_the_way_assignment()
        otp = self.generate_test_otp(assignment)

        self.client.force_authenticate(user=self.driver_one.user)

        for _ in range(5):
            response = self.client.post(
                f"/api/delivery/assignments/{assignment.pk}/verify-otp/",
                {"otp": "000000"},
                format="json",
            )
            self.assertEqual(response.status_code, 400)

        response = self.client.post(
            f"/api/delivery/assignments/{assignment.pk}/verify-otp/",
            {"otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        assignment.refresh_from_db()
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ON_THE_WAY,
        )
        self.assertEqual(assignment.delivery_otp_attempts, 5)

    def test_correct_otp_completes_order_delivery(self):
        assignment = self.prepare_on_the_way_assignment()
        otp = self.generate_test_otp(assignment)

        self.client.force_authenticate(user=self.driver_one.user)

        response = self.client.post(
            f"/api/delivery/assignments/{assignment.pk}/verify-otp/",
            {"otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        assignment.refresh_from_db()
        self.order.refresh_from_db()
        item = OrderItem.objects.get(order=self.order)

        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.DELIVERED,
        )
        self.assertEqual(
            item.status,
            OrderItem.Status.DELIVERED,
        )
        self.assertEqual(
            self.order.status,
            Order.Status.DELIVERED,
        )
        self.assertIsNotNone(assignment.delivery_otp_verified_at)
        self.assertEqual(assignment.delivery_otp_hash, "")


from unittest.mock import AsyncMock, patch
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from channels.layers import InMemoryChannelLayer
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from config.asgi import application


@override_settings(
    CHANNEL_LAYERS={
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }
)
class WebSocketLiveTrackingTests(TransactionTestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email="ws-customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )
        self.driver = User.objects.create_user(
            email="ws-driver@example.com",
            password="TestPass123!",
            role=User.Role.DRIVER,
        )

        self.access_token = str(AccessToken.for_user(self.customer))
        self.driver_token = str(AccessToken.for_user(self.driver))
        self.refresh_token = str(RefreshToken.for_user(self.customer))

        import uuid
        self.order_number = uuid.uuid4()
        self.customer_path = (
            f"/ws/delivery/customer/{self.order_number}/"
        )
        self.driver_path = "/ws/delivery/driver/"

    def connect(self, path, token=None):
        protocols = ["access", token] if token else []

        communicator = WebsocketCommunicator(
            application,
            path,
            subprotocols=protocols,
        )
        return communicator

    def test_connection_without_token_is_rejected(self):
        async def run():
            communicator = self.connect(self.customer_path)
            connected, code = await communicator.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4401)

        async_to_sync(run)()

    def test_refresh_token_is_rejected(self):
        async def run():
            communicator = self.connect(
                self.customer_path,
                self.refresh_token,
            )
            connected, code = await communicator.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4401)

        async_to_sync(run)()

    def test_customer_cannot_connect_to_driver_socket(self):
        async def run():
            communicator = self.connect(
                self.driver_path,
                self.access_token,
            )

            with patch(
                "apps.delivery.consumers.get_driver_access",
                new=AsyncMock(return_value=False),
            ):
                connected, code = await communicator.connect()

            self.assertFalse(connected)
            self.assertEqual(code, 4403)

        async_to_sync(run)()

    def test_authorized_customer_can_join_tracking_group(self):
        async def run():
            communicator = self.connect(
                self.customer_path,
                self.access_token,
            )

            with patch(
                "apps.delivery.consumers.customer_can_track",
                new=AsyncMock(return_value=True),
            ):
                connected, _ = await communicator.connect()

                self.assertTrue(connected)
                self.assertEqual(
                    communicator.scope["subprotocols"],
                    ["access", self.access_token],
                )

                await communicator.disconnect()

        async_to_sync(run)()

    def test_driver_location_is_broadcast_to_customer(self):
        async def run():
            customer_socket = self.connect(
                self.customer_path,
                self.access_token,
            )
            driver_socket = self.connect(
                self.driver_path,
                self.driver_token,
            )

            location = {
                "group": (
                    "delivery_order_"
                    + str(self.order_number).replace("-", "")
                ),
                "order_number": str(self.order_number),
                "latitude": "23.810300",
                "longitude": "90.412500",
                "last_location_at": "2026-12-15T20:00:00+06:00",
                "vehicle_type": "Motorcycle",
            }

            with (
                patch(
                    "apps.delivery.consumers.customer_can_track",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "apps.delivery.consumers.get_driver_access",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "apps.delivery.consumers.save_location_and_get_orders",
                    new=AsyncMock(return_value=[location]),
                ),
            ):
                customer_connected, _ = await customer_socket.connect()
                driver_connected, _ = await driver_socket.connect()

                self.assertTrue(customer_connected)
                self.assertTrue(driver_connected)

                await driver_socket.send_json_to({
                    "type": "location.update",
                    "latitude": 23.8103,
                    "longitude": 90.4125,
                })

                driver_response = await driver_socket.receive_json_from()
                customer_response = await customer_socket.receive_json_from()

                self.assertEqual(
                    driver_response["type"],
                    "location.updated",
                )
                self.assertEqual(
                    customer_response["type"],
                    "location.update",
                )
                self.assertEqual(
                    customer_response["order_number"],
                    str(self.order_number),
                )
                self.assertEqual(
                    customer_response["latitude"],
                    "23.810300",
                )

                await driver_socket.disconnect()
                await customer_socket.disconnect()

        async_to_sync(run)()
