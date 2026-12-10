import secrets

from django import forms
from django.contrib.auth.forms import PasswordChangeForm

from .models import Employee, EmployeeRole, Role
from .services import sync_hr_access


def generate_temp_password() -> str:
    """產生暫時密碼：12 碼、避開易混淆字元。"""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(12))


class EmployeeForm(forms.ModelForm):
    roles = forms.MultipleChoiceField(
        label="角色", choices=Role.choices, required=False, widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = Employee
        fields = ["username", "name", "email", "department", "gender", "hire_date", "seniority_start_date"]
        labels = {"username": "員工編號"}
        help_texts = {"username": "作為登入帳號，建立後請勿任意更改。"}
        widgets = {
            "hire_date": forms.DateInput(attrs={"type": "date"}),
            "seniority_start_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        if self.instance.pk:
            self.fields["roles"].initial = list(self.instance.role_set())

    def save(self, commit=True):
        employee = super().save(commit=commit)
        if commit:
            self.save_roles(employee)
        return employee

    def save_roles(self, employee):
        wanted = set(self.cleaned_data.get("roles") or [])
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
