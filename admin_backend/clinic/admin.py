from django.contrib import admin
from .models import Appointment, Specialty, Doctor

# Register your models here.
admin.site.register(Specialty)
admin.site.register(Doctor)
admin.site.register(Appointment)