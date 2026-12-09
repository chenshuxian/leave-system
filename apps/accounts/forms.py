import secrets

from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.utils import timezone

from .models import Employee, EmployeeRole, Role
from .services import sync_hr_access


def generate_temp_password() -> str:
    """產生暫時密碼：12 碼、避開易混淆字元。"""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(12))


COMMON_EMAIL_DOMAINS = ["gmail.com", "yahoo.com.tw", "hotmail.com", "outlook.com", "icloud.com"]
DEFAULT_DEPARTMENT = "工策會"

STAFF = "staff"  # 一般職員：畫面選項，不另存角色（沒有其他角色的人就是一般職員）


class EmployeeForm(forms.ModelForm):
    roles = forms.MultipleChoiceField(
        label="角色",
        choices=[(STAFF, "一般職員"), *Role.choices],
        required=False,
        initial=[STAFF],
        widget=forms.CheckboxSelectMultiple,
        help_text="所有人都可以請假；人事、總幹事、副總、系統管理員可複選。",
    )

    class Meta:
        model = Employee
        fields = ["username", "name", "email", "department", "gender", "hire_date", "seniority_start_date"]
        labels = {"username": "員工編號"}
        help_texts = {"username": "作為登入帳號，建立後請勿任意更改。"}
        widgets = {
            "email": forms.EmailInput(attrs={"list": "email-suggestions", "autocomplete": "off"}),
            "hire_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "seniority_start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["email"].help_text = "輸入 @ 前的帳號後，可從清單選常用網域。"
        if not self.instance.pk:
            today = timezone.localdate()
            self.fields["department"].initial = DEFAULT_DEPARTMENT
            self.fields["gender"].initial = "M"
            self.fields["hire_date"].initial = today
            self.fields["seniority_start_date"].initial = today
        if self.instance.pk:
            self.fields["roles"].initial = list(self.instance.role_set()) or [STAFF]

    def save(self, commit=True):
        employee = super().save(commit=commit)
        if commit:
            self.save_roles(employee)
        return employee

    def save_roles(self, employee):
        wanted = set(self.cleaned_data.get("roles") or []) - {STAFF}
        EmployeeRole.objects.filter(employee=employee).exclude(role__in=wanted).delete()
        for role in wanted - set(employee.roles.values_list("role", flat=True)):
            EmployeeRole.objects.create(employee=employee, role=role)
        employee.__dict__.pop("_role_cache", None)
        sync_hr_access(employee)


class FirstLoginPasswordChangeForm(PasswordChangeForm):
    def save(self, commit=True):
        user = super().save(commit=False)
        user.must_change_password = False
        if commit:
            user.save()
        return user
