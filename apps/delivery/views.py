import os

from django.contrib.auth import get_user_model
from django.http import FileResponse
from django.shortcuts import get_object_or_404

from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from .models import DriverProfile
from .permissions import IsAdmin, IsCustomer, IsDriver
from .serializers import (
    AdminDriverApplicationSerializer,
    DriverApplicationReviewSerializer,
    DriverApplicationSerializer,
    DriverAvailabilitySerializer,
    DriverKYCReviewSerializer,
    DriverProfileSerializer,
)
from .services import (
    review_driver_application,
    review_driver_kyc,
    set_driver_availability,
    submit_driver_application,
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


class DriverDocumentDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    DOCUMENT_FIELDS = {
        "profile_photo": "profile_photo",
        "nid_front": "nid_front",
        "nid_back": "nid_back",
        "driving_license": "driving_license",
        "vehicle_document": "vehicle_document",
    }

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
