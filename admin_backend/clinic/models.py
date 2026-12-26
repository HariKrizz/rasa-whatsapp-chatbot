from django.db import models


class Specialty(models.Model):
    name = models.CharField(max_length=80, unique=True, null=False, blank=False)

    class Meta:
        verbose_name_plural = "Specialties"

    def __str__(self):
        return self.name


class Doctor(models.Model):
    name = models.CharField(max_length=120, null=False, blank=False)
    specialty = models.ForeignKey(Specialty, on_delete=models.PROTECT, related_name="doctors")
    available_days = models.CharField(max_length=120, default="Mon-Sat")
    timings = models.CharField(max_length=80, null=False, blank=False)    # e.g., 10 AM - 2 PM

    def __str__(self):
        return f"{self.name} ({self.specialty.name})"


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"
        ABSENT = "absent", "Absent"

    patient_name = models.CharField(max_length=120, null=False, blank=False)
    doctor_specialty = models.ForeignKey(Specialty, on_delete=models.PROTECT, related_name="appointments")
    appointment_date = models.DateField(null=False, blank=False)
    appointment_time = models.TimeField(null=False, blank=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    def __str__(self):
        return f"Appointment for {self.patient_name} with {self.doctor_specialty.name} on {self.appointment_date} at {self.appointment_time}"