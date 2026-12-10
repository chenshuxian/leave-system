from django.contrib import admin

from .models import ApprovalStep


@admin.register(ApprovalStep)
class ApprovalStepAdmin(admin.ModelAdmin):
    list_display = ["request", "stage", "actor", "action", "on_behalf", "created_at"]
    list_filter = ["stage", "action"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
