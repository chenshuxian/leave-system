from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Employee, EmployeeRole


class EmployeeRoleInline(admin.TabularInline):
    model = EmployeeRole
    extra = 0


@admin.register(Employee)
class EmployeeAdmin(UserAdmin):
    inlines = [EmployeeRoleInline]
    list_display = ["username", "name", "department", "email", "is_active"]
    search_fields = ["username", "name", "email"]
    ordering = ["username"]
    fieldsets = [
        (None, {"fields": ["username", "password", "must_change_password"]}),
        (
            "基本資料",
            {"fields": ["name", "email", "department", "gender", "hire_date", "seniority_start_date"]},
        ),
        ("權限", {"fields": ["is_active", "is_staff", "is_superuser"]}),
    ]
    add_fieldsets = [(None, {"fields": ["username", "name", "email", "password1", "password2"]})]
