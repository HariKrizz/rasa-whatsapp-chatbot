from django.urls import path
from .views import DoctorListView, AppointmentCreateView, SpecialtyListView

urlpatterns = [
    path("doctors/", DoctorListView.as_view(), name="doctor-list"),
    path("specialties/", SpecialtyListView.as_view(), name="specialty-list"),
    path("appointments/", AppointmentCreateView.as_view(), name="appointment-create"),
]