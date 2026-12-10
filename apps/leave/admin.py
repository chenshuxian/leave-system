from django.contrib import admin

from .models import LeaveBalance, LeaveType


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ["name", "quota_kind", "quota_hours", "parent", "allow_hourly", "proof_rule", "is_active"]
    list_editable = ["is_active"]
    readonly_fields = ["code"]

    def has_add_permission(self, request):
        # 假別與程式規則綁定，只開放調整數值，不開放新增或刪除
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = [
        "employee",
        "year",
        "leave_type",
        "quota_hours",
        "carried_over_hours",
        "used_hours",
        "reserved_hours",
        "remaining_hours",
        "manual_override",
    ]
    list_filter = ["year", "leave_type"]
    search_fields = ["employee__username", "employee__name"]
    readonly_fields = ["reserved_hours"]

    @admin.display(description="剩餘（小時）")
    def remaining_hours(self, obj):
        return obj.remaining_hours
