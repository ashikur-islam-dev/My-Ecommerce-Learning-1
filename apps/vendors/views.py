from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

from .models import VendorProfile, Showroom
from .serializers import VendorProfileSerializer, ShowroomSerializer


class VendorApplicationCreateAPIView(generics.CreateAPIView):
    serializer_class = VendorProfileSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        if VendorProfile.objects.filter(user=self.request.user).exists():
            raise ValidationError(
                {"detail": "You already have a vendor profile."}
            )

        serializer.save(user=self.request.user)


class VendorProfileAPIView(generics.RetrieveAPIView):
    serializer_class = VendorProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        try:
            return VendorProfile.objects.get(user=self.request.user)
        except VendorProfile.DoesNotExist:
            raise ValidationError(
                {"detail": "Vendor profile not found."}
            )


class ShowroomListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ShowroomSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Showroom.objects.filter(
            vendor__user=self.request.user
        )

    def perform_create(self, serializer):
        try:
            vendor = VendorProfile.objects.get(user=self.request.user)
        except VendorProfile.DoesNotExist:
            raise ValidationError(
                {"detail": "You must apply as a vendor first."}
            )

        serializer.save(vendor=vendor)


class ShowroomDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ShowroomSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Showroom.objects.filter(
            vendor__user=self.request.user
        )
    
