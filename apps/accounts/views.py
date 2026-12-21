from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .serializers import UserSerializer, AddressSerializer
from .models import Address


class CurrentUserAPIView(generics.RetrieveAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class AddressListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class AddressDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)


class RegistrationAPIView(generics.CreateAPIView):
    from .registration_serializers import RegistrationSerializer

    serializer_class = RegistrationSerializer
    permission_classes = []
    authentication_classes = []
