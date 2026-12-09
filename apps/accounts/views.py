from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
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
    employee = get_object_or_404(Employee, pk=pk)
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
    employee = get_object_or_404(Employee, pk=pk)
    temp = generate_temp_password()
    employee.set_password(temp)
    employee.must_change_password = True
    employee.save(update_fields=["password", "must_change_password"])
    sent = send_password_reset(employee, temp)
    return render(
        request, "accounts/temp_password.html", {"employee": employee, "temp_password": temp, "sent": sent}
    )
