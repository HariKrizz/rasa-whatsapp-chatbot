from rest_framework import serializers
from .models import Doctor, Appointment, Specialty



class SpecialtySerializer(serializers.ModelSerializer):
    class Meta:
        model = Specialty
        fields = ["id", "name"]


class DoctorSerializer(serializers.ModelSerializer):
    # Return the specialty name (e.g., "dentist") instead of its numeric ID
    specialty = serializers.CharField(source="specialty.name", read_only=True)

    class Meta:
        model = Doctor
        fields = ["id", "name", "specialty", "available_days", "timings"]


class AppointmentSerializer(serializers.ModelSerializer):

    doctor_specialty = serializers.SlugRelatedField(
        slug_field="name",
        queryset=Specialty.objects.all()
    )
    class Meta:
        model = Appointment
        fields = [
            "id",
            "patient_name",
            "doctor_specialty",
            "appointment_date",
            "appointment_time",
            "created_at",
            "status"
        ]