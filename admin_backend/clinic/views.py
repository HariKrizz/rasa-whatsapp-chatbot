from django.shortcuts import render
from rest_framework import generics
from .models import Doctor, Appointment, Specialty

from .serializers import (
    DoctorSerializer, 
    AppointmentSerializer, 
    SpecialtySerializer
)

class DoctorListView(generics.ListAPIView):
    serializer_class = DoctorSerializer

    def get_queryset(self):
        queryset = Doctor.objects.select_related("specialty").all()
        specialty = self.request.query_params.get("specialty")
        if specialty:
            queryset = queryset.filter(specialty__name__icontains=specialty.strip())
        return queryset

class AppointmentCreateView(generics.CreateAPIView):
    queryset = Appointment.objects.all()
    serializer_class = AppointmentSerializer

class SpecialtyListView(generics.ListAPIView):
    serializer_class = SpecialtySerializer
    queryset = Specialty.objects.all()