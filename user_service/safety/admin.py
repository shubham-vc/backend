from django.contrib import admin

from .models import SafetyObservation, SafetyObservationMedia


@admin.register(SafetyObservation)
class SafetyObservationAdmin(admin.ModelAdmin):
    list_display = ["id", "type", "category", "risk_level", "created_by", "created_at"]
    list_filter = ["type", "category", "risk_level"]
    search_fields = ["details", "recommendation", "location_of_breach"]


@admin.register(SafetyObservationMedia)
class SafetyObservationMediaAdmin(admin.ModelAdmin):
    list_display = ["id", "observation", "uploaded_at"]
