from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.notifications.emails import send_account_created, send_password_reset

from .forms import COMMON_EMAIL_DOMAINS, EmployeeForm, FirstLoginPasswordChangeForm, generate_temp_password
from .models import Employee, Role
from .permissions import role_required


class LoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True


@login_required
def password_change(request):
    form = FirstLoginPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "密碼已更新。")
        return redirect("core:home")
    return render(
        request,
        "accounts/password_change.html",
        {"form": form, "forced": request.user.must_change_password},
    )


def _managed_employee(request, pk) -> Employee:
    """人事可管理的職員；超級管理員帳號只有超級管理員能改，避免人事改信箱後重設密碼接管。"""
    employee = get_object_or_404(Employee, pk=pk)
    if employee.is_superuser and not request.user.is_superuser:
        raise PermissionDenied("系統管理員帳號只能由系統管理員修改。")
    return employee


@role_required(Role.HR, Role.ADMIN)
def employee_list(request):
    employees = Employee.objects.prefetch_related("roles").filter(is_active=True)
    return render(request, "accounts/employee_list.html", {"employees": employees})


@role_required(Role.HR, Role.ADMIN)
def employee_create(request):
    form = EmployeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            employee = form.save(commit=False)
            temp = generate_temp_password()
            employee.set_password(temp)
            employee.must_change_password = True
            employee.save()
            form.save_roles(employee)
        sent = send_account_created(employee, temp)
        return render(
            request,
            "accounts/temp_password.html",
            {"employee": employee, "temp_password": temp, "sent": sent},
        )
    return render(
        request,
        "accounts/employee_form.html",
        {"form": form, "title": "新增職員", "email_domains": COMMON_EMAIL_DOMAINS},
    )


@role_required(Role.HR, Role.ADMIN)
def employee_edit(request, pk):
    employee = _managed_employee(request, pk)
    form = EmployeeForm(request.POST or None, instance=employee)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"已更新 {employee.name} 的資料。")
        return redirect("accounts:employee_list")
    return render(
        request,
        "accounts/employee_form.html",
        {"form": form, "title": f"編輯 {employee.name}", "email_domains": COMMON_EMAIL_DOMAINS},
    )


@require_POST
@role_required(Role.HR, Role.ADMIN)
def employee_reset_password(request, pk):
    employee = _managed_employee(request, pk)
    temp = generate_temp_password()
    employee.set_password(temp)
    employee.must_change_password = True
    employee.save(update_fields=["password", "must_change_password"])
    sent = send_password_reset(employee, temp)
    return render(
        request, "accounts/temp_password.html", {"employee": employee, "temp_password": temp, "sent": sent}
    )


@role_required(Role.HR, Role.ADMIN)
def employee_import(request):
    from django.http import HttpResponse

    from . import importing

    templates = {
        "employees": (importing.EMPLOYEE_HEADERS, importing.EMPLOYEE_SAMPLE, "employees_template.csv"),
        "usage": (importing.USAGE_HEADERS, importing.USAGE_SAMPLE, "leave_usage_template.csv"),
    }
    if request.GET.get("template") in templates:
        headers, sample, filename = templates[request.GET["template"]]
        resp = HttpResponse(importing.template_csv(headers, sample), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp

    context = {"kind": request.POST.get("kind", "employees")}
    if request.method == "POST":
        upload = request.FILES.get("file")
        kind = context["kind"]
        if kind not in templates:
            context["file_error"] = "請選擇匯入類型。"
        elif upload is None:
            context["file_error"] = "請選擇要上傳的 CSV 檔。"
        else:
            try:
                result = (importing.import_employees if kind == "employees" else importing.import_usage)(
                    upload
                )
            except importing.ImportFileError as exc:
                context["file_error"] = str(exc)
            else:
                context["result"] = result
                context["created"] = [
                    {"employee": emp, "temp_password": temp, "sent": send_account_created(emp, temp)}
                    for emp, temp in result.created
                ]
    return render(request, "accounts/employee_import.html", context)
