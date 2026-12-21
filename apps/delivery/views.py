import os

from django.contrib.auth import get_user_model
from django.http import FileResponse
from django.shortcuts import get_object_or_404

from rest_framework import generics, serializers, status
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer, OpenApiParameter
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from .models import DeliveryAssignment, DriverOffer, DriverProfile
from .permissions import IsAdmin, IsCustomer, IsDriver
from .serializers import (
    AdminDriverApplicationSerializer,
    DriverApplicationReviewSerializer,
    DriverApplicationSerializer,
    DriverAvailabilitySerializer,
    DriverKYCReviewSerializer,
    DriverOfferSerializer,
    DriverOfferResponseSerializer,
    DriverAssignmentSerializer,
    AdminDriverAssignmentSerializer,
    DriverProfileSerializer,
    DriverAssignmentStatusSerializer,
    DeliveryOTPVerifySerializer,
    DriverLocationUpdateSerializer,
)
from .services import (
    review_driver_application,
    review_driver_kyc,
    set_driver_availability,
    submit_driver_application,
    respond_to_driver_offer,
    admin_assign_driver,
    update_driver_assignment_status,
    generate_customer_delivery_otp,
    verify_delivery_otp,
    update_driver_location,
)


User = get_user_model()


class DriverApplicationCreateAPIView(generics.CreateAPIView):
    serializer_class = DriverApplicationSerializer
    permission_classes = [IsAuthenticated, IsCustomer]
    parser_classes = [MultiPartParser, FormParser]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = submit_driver_application(
            user=request.user,
            **serializer.validated_data,
        )

        return Response(
            DriverProfileSerializer(profile).data,
            status=status.HTTP_201_CREATED,
        )


class DriverMeAPIView(generics.RetrieveAPIView):
    serializer_class = DriverProfileSerializer
    permission_classes = [IsAuthenticated, IsDriver]

    def get_object(self):
        return get_object_or_404(
            DriverProfile.objects.select_related("user"),
            user=self.request.user,
        )


class DriverAvailabilityAPIView(APIView):
    permission_classes = [IsAuthenticated, IsDriver]

    @extend_schema(operation_id="delivery_driver_update_availability", request=DriverAvailabilitySerializer, responses={200: DriverProfileSerializer})
    def patch(self, request):
        serializer = DriverAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = get_object_or_404(
            DriverProfile,
            user=request.user,
        )

        profile = set_driver_availability(
            profile=profile,
            is_online=serializer.validated_data["is_online"],
        )

        return Response(
            DriverProfileSerializer(profile).data,
            status=status.HTTP_200_OK,
        )


class AdminDriverApplicationListPagination(PageNumberPagination):
    page_size = 20


class AdminDriverApplicationListAPIView(generics.ListAPIView):
    serializer_class = AdminDriverApplicationSerializer
    permission_classes = [IsAuthenticated, IsAdmin]
    pagination_class = AdminDriverApplicationListPagination

    def get_queryset(self):
        queryset = DriverProfile.objects.select_related(
            "user",
            "reviewed_by",
        )

        application_status = self.request.query_params.get("status")

        if application_status:
            if application_status not in DriverProfile.ApplicationStatus.values:
                return queryset.none()
            queryset = queryset.filter(
                application_status=application_status,
            )

        return queryset


class AdminDriverApplicationReviewAPIView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(operation_id="delivery_admin_review_application", request=DriverApplicationReviewSerializer, responses={200: AdminDriverApplicationSerializer})
    def post(self, request, pk):
        serializer = DriverApplicationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = get_object_or_404(DriverProfile, pk=pk)

        profile = review_driver_application(
            profile=profile,
            reviewer=request.user,
            approve=serializer.validated_data["approve"],
        )

        return Response(
            AdminDriverApplicationSerializer(profile).data,
            status=status.HTTP_200_OK,
        )


class AdminDriverKYCReviewAPIView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(operation_id="delivery_admin_review_kyc", request=DriverKYCReviewSerializer, responses={200: AdminDriverApplicationSerializer})
    def post(self, request, pk):
        serializer = DriverKYCReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = get_object_or_404(DriverProfile, pk=pk)

        profile = review_driver_kyc(
            profile=profile,
            reviewer=request.user,
            verify=serializer.validated_data["verify"],
        )

        return Response(
            AdminDriverApplicationSerializer(profile).data,
            status=status.HTTP_200_OK,
        )


class DriverOfferListAPIView(generics.ListAPIView):
    serializer_class = DriverOfferSerializer
    permission_classes = [IsAuthenticated, IsDriver]

    def get_queryset(self):
        return (
            DriverOffer.objects
            .select_related("assignment__order", "driver__user")
            .filter(driver__user=self.request.user)
            .order_by("-offered_at", "-pk")
        )


class DriverOfferRespondAPIView(APIView):
    permission_classes = [IsAuthenticated, IsDriver]

    @extend_schema(operation_id="delivery_driver_respond_offer", request=DriverOfferResponseSerializer, responses={200: inline_serializer(name="DriverOfferResponse", fields={"accepted": serializers.BooleanField(), "expired": serializers.BooleanField(), "next_driver_notified": serializers.BooleanField(), "offer": DriverOfferSerializer()})})
    def post(self, request, pk):
        serializer = DriverOfferResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        offer = get_object_or_404(
            DriverOffer.objects.select_related("assignment", "driver__user"),
            pk=pk,
            driver__user=request.user,
        )

        result = respond_to_driver_offer(
            offer=offer,
            driver=request.user,
            accept=serializer.validated_data["accept"],
        )

        offer.refresh_from_db()

        return Response(
            {
                "accepted": result["accepted"],
                "expired": result["expired"],
                "next_driver_notified": result["next_offer"] is not None,
                "offer": DriverOfferSerializer(offer).data,
            },
            status=status.HTTP_200_OK,
        )


class DriverAssignmentListAPIView(generics.ListAPIView):
    serializer_class = DriverAssignmentSerializer
    permission_classes = [IsAuthenticated, IsDriver]

    def get_queryset(self):
        return (
            DeliveryAssignment.objects
            .select_related("order", "driver__user")
            .filter(driver__user=self.request.user)
            .order_by("-created_at", "-pk")
        )


class AdminManualDriverAssignmentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(operation_id="delivery_admin_manual_assignment", request=AdminDriverAssignmentSerializer, responses={200: DriverAssignmentSerializer})
    def post(self, request, pk):
        serializer = AdminDriverAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        assignment = get_object_or_404(
            DeliveryAssignment,
            pk=pk,
        )
        driver_profile = get_object_or_404(
            DriverProfile,
            pk=serializer.validated_data["driver_profile_id"],
        )

        assignment = admin_assign_driver(
            assignment=assignment,
            driver_profile=driver_profile,
            reviewer=request.user,
        )

        assignment = DeliveryAssignment.objects.select_related(
            "order", "driver__user"
        ).get(pk=assignment.pk)

        return Response(
            DriverAssignmentSerializer(assignment).data,
            status=status.HTTP_200_OK,
        )


class DriverDocumentDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    DOCUMENT_FIELDS = {
        "profile_photo": "profile_photo",
        "nid_front": "nid_front",
        "nid_back": "nid_back",
        "driving_license": "driving_license",
        "vehicle_document": "vehicle_document",
    }

    @extend_schema(operation_id="delivery_driver_document_download", parameters=[OpenApiParameter(name="profile_id", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False, description="Required for admin document access.")], responses={200: OpenApiTypes.BINARY})
    def get(self, request, document_type):
        if not request.user.is_active:
            raise PermissionDenied("Inactive accounts cannot access documents.")

        field_name = self.DOCUMENT_FIELDS.get(document_type)

        if field_name is None:
            raise NotFound("Document type not found.")

        profile = get_object_or_404(
            DriverProfile.objects.select_related("user"),
            user_id=request.user.pk,
        ) if request.user.role == "driver" else None

        is_admin = (
            request.user.is_active
            and request.user.is_staff
            and request.user.role == User.Role.ADMIN
        )

        if not is_admin and profile is None:
            raise PermissionDenied(
                "You are not allowed to access this document."
            )

        if is_admin:
            profile_id = request.query_params.get("profile_id")

            if not profile_id:
                raise NotFound("profile_id is required for admin access.")

            profile = get_object_or_404(
                DriverProfile,
                pk=profile_id,
            )

        document = getattr(profile, field_name)

        if not document:
            raise NotFound("Document is not available.")

        try:
            document.open("rb")
            response = FileResponse(
                document,
                as_attachment=True,
                filename=os.path.basename(document.name),
                content_type="application/octet-stream",
            )
        except (OSError, ValueError):
            raise NotFound("Document file is unavailable.")

        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class DriverAssignmentStatusAPIView(APIView):
    permission_classes = [IsAuthenticated, IsDriver]

    @extend_schema(operation_id="delivery_driver_update_assignment_status", request=DriverAssignmentStatusSerializer, responses={200: DriverAssignmentSerializer})
    def patch(self, request, pk):
        serializer = DriverAssignmentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        assignment = get_object_or_404(
            DeliveryAssignment,
            pk=pk,
            driver__user=request.user,
        )

        assignment = update_driver_assignment_status(
            assignment=assignment,
            driver=request.user,
            new_status=serializer.validated_data["status"],
        )

        assignment = DeliveryAssignment.objects.select_related(
            "order", "driver__user"
        ).get(pk=assignment.pk)

        return Response(
            DriverAssignmentSerializer(assignment).data,
            status=status.HTTP_200_OK,
        )


class CustomerDeliveryOTPAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]

    @extend_schema(operation_id="delivery_customer_generate_otp", request=None, responses={200: inline_serializer(name="CustomerDeliveryOTPResponse", fields={"message": serializers.CharField(), "otp": serializers.CharField(), "expires_in_seconds": serializers.IntegerField()})})
    def post(self, request, order_number):
        from apps.orders.models import Order

        order = get_object_or_404(
            Order,
            order_number=order_number,
            user=request.user,
            delivery_method=Order.DeliveryMethod.DELIVERY,
        )

        assignment = get_object_or_404(
            DeliveryAssignment,
            order=order,
        )

        otp = generate_customer_delivery_otp(
            assignment=assignment,
            customer=request.user,
        )

        # OTP is returned only to the authenticated order owner.
        # It is never included in driver-facing responses.
        return Response(
            {
                "message": "Delivery OTP generated. Share it with your driver.",
                "otp": otp,
                "expires_in_seconds": 600,
            },
            status=status.HTTP_200_OK,
        )


class DriverDeliveryOTPVerifyAPIView(APIView):
    permission_classes = [IsAuthenticated, IsDriver]

    @extend_schema(operation_id="delivery_driver_verify_otp", request=DeliveryOTPVerifySerializer, responses={200: inline_serializer(name="DeliveryOTPVerifyResponse", fields={"message": serializers.CharField(), "assignment": DriverAssignmentSerializer()})})
    def post(self, request, pk):
        serializer = DeliveryOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        assignment = get_object_or_404(
            DeliveryAssignment,
            pk=pk,
            driver__user=request.user,
        )

        assignment = verify_delivery_otp(
            assignment=assignment,
            driver=request.user,
            otp=serializer.validated_data["otp"],
        )

        if assignment is None:
            from rest_framework.exceptions import ValidationError
            raise ValidationError("Incorrect delivery OTP.")

        return Response(
            {
                "message": "Delivery completed successfully.",
                "assignment": DriverAssignmentSerializer(assignment).data,
            },
            status=status.HTTP_200_OK,
        )



class DriverLocationUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsDriver]

    @extend_schema(operation_id="delivery_driver_update_location", request=DriverLocationUpdateSerializer, responses={200: inline_serializer(name="DriverLocationUpdateResponse", fields={"latitude": serializers.CharField(), "longitude": serializers.CharField(), "last_location_at": serializers.DateTimeField()})})
    def patch(self, request):
        serializer = DriverLocationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = update_driver_location(
            driver=request.user,
            latitude=serializer.validated_data["latitude"],
            longitude=serializer.validated_data["longitude"],
        )

        return Response(
            {
                "latitude": str(profile.latitude),
                "longitude": str(profile.longitude),
                "last_location_at": profile.last_location_at,
            },
            status=status.HTTP_200_OK,
        )


class CustomerDeliveryTrackingAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]

    @extend_schema(operation_id="delivery_customer_tracking", responses={200: inline_serializer(name="CustomerDeliveryTrackingResponse", fields={"order_number": serializers.UUIDField(), "order_status": serializers.CharField(), "delivery_status": serializers.CharField(), "driver_assigned": serializers.BooleanField(), "driver": inline_serializer(name="TrackingDriverLocation", fields={"vehicle_type": serializers.CharField(allow_null=True), "latitude": serializers.DecimalField(max_digits=9, decimal_places=6, allow_null=True), "longitude": serializers.DecimalField(max_digits=9, decimal_places=6, allow_null=True), "last_location_at": serializers.DateTimeField(allow_null=True)}, allow_null=True)})})
    def get(self, request, order_number):
        from apps.orders.models import Order

        order = get_object_or_404(
            Order,
            order_number=order_number,
            user=request.user,
            delivery_method=Order.DeliveryMethod.DELIVERY,
        )

        assignment = get_object_or_404(
            DeliveryAssignment.objects.select_related(
                "driver__user",
                "order",
            ),
            order=order,
        )

        active_statuses = {
            DeliveryAssignment.Status.ACCEPTED,
            DeliveryAssignment.Status.PICKED_UP,
            DeliveryAssignment.Status.ON_THE_WAY,
        }

        driver = assignment.driver
        location_is_available = (
            driver is not None
            and assignment.status in active_statuses
            and driver.latitude is not None
            and driver.longitude is not None
            and driver.last_location_at is not None
        )

        return Response(
            {
                "order_number": str(order.order_number),
                "order_status": order.status,
                "delivery_status": assignment.status,
                "driver_assigned": driver is not None,
                "driver": (
                    {
                        "vehicle_type": driver.vehicle_type,
                        "latitude": str(driver.latitude),
                        "longitude": str(driver.longitude),
                        "last_location_at": driver.last_location_at,
                    }
                    if location_is_available
                    else None
                ),
            },
            status=status.HTTP_200_OK,
        )
