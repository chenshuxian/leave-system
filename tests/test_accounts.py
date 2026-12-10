import pytest
from django.urls import reverse

from apps.accounts.models import Employee, Role
from tests.factories import make_employee

pytestmark = pytest.mark.django_db


# --- 未登入 -------------------------------------------------------------


@pytest.mark.parametrize(
    "url_name",
    ["core:home", "accounts:password_change", "accounts:employee_list", "accounts:employee_create"],
)
def test_anonymous_user_is_redirected_to_login(client, url_name):
    resp = client.get(reverse(url_name))
    assert resp.status_code == 302
    assert resp.url.startswith(reverse("accounts:login"))


def test_healthz_does_not_require_login(client):
    assert client.get(reverse("core:healthz")).status_code == 200


# --- 登入與登出 ---------------------------------------------------------


def test_login_with_employee_number_and_password(client):
    make_employee("E100", password="Correct-Horse-9")
    resp = client.post(reverse("accounts:login"), {"username": "E100", "password": "Correct-Horse-9"})
    assert resp.status_code == 302
    assert resp.url == reverse("core:home")


def test_login_with_wrong_password_shows_chinese_error(client):
    make_employee("E100", password="Correct-Horse-9")
    resp = client.post(reverse("accounts:login"), {"username": "E100", "password": "wrong"})
    assert resp.status_code == 200
    assert "員工編號或密碼錯誤" in resp.content.decode()


def test_inactive_employee_cannot_login(client):
    emp = make_employee("E100", password="Correct-Horse-9")
    emp.is_active = False
    emp.save()
    resp = client.post(reverse("accounts:login"), {"username": "E100", "password": "Correct-Horse-9"})
    assert resp.status_code == 200


def test_logout_requires_post_and_ends_session(client):
    client.force_login(make_employee())
    resp = client.post(reverse("accounts:logout"))
    assert resp.status_code == 302
    assert client.get(reverse("core:home")).status_code == 302


# --- 首次登入強制改密碼 -------------------------------------------------


def test_must_change_password_redirects_every_page(client):
    client.force_login(make_employee(must_change=True))
    resp = client.get(reverse("core:home"))
    assert resp.status_code == 302
    assert resp.url == reverse("accounts:password_change")


def test_password_change_clears_flag_and_keeps_session(client):
    emp = make_employee(password="Init-Pass-123", must_change=True)
    client.force_login(emp)
    resp = client.post(
        reverse("accounts:password_change"),
        {
            "old_password": "Init-Pass-123",
            "new_password1": "Brand-New-Pass-77",
            "new_password2": "Brand-New-Pass-77",
        },
    )
    assert resp.status_code == 302
    emp.refresh_from_db()
    assert emp.must_change_password is False
    assert emp.check_password("Brand-New-Pass-77")
    assert client.get(reverse("core:home")).status_code == 200


def test_password_change_rejects_weak_password(client):
    emp = make_employee(password="Init-Pass-123", must_change=True)
    client.force_login(emp)
    client.post(
        reverse("accounts:password_change"),
        {"old_password": "Init-Pass-123", "new_password1": "12345678", "new_password2": "12345678"},
    )
    emp.refresh_from_db()
    assert emp.must_change_password is True


# --- 人事管理帳號 -------------------------------------------------------


def test_non_hr_cannot_manage_accounts(client):
    client.force_login(make_employee())
    assert client.get(reverse("accounts:employee_list")).status_code == 403
    assert client.get(reverse("accounts:employee_create")).status_code == 403


def test_hr_creates_employee_with_temp_password_and_roles(client):
    client.force_login(make_employee("H001", "人事阿美", roles=[Role.HR]))
    resp = client.post(
        reverse("accounts:employee_create"),
        {
            "username": "E200",
            "name": "林大同",
            "email": "e200@example.com",
            "department": "企劃組",
            "gender": "M",
            "hire_date": "2020-03-01",
            "roles": [Role.DEPUTY],
        },
    )
    assert resp.status_code == 200
    temp = resp.context["temp_password"]
    emp = Employee.objects.get(username="E200")
    assert emp.check_password(temp)
    assert emp.must_change_password is True
    assert emp.has_role(Role.DEPUTY)


def test_hr_edit_updates_roles(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    target = make_employee("E300", roles=[Role.DEPUTY])
    resp = client.post(
        reverse("accounts:employee_edit", args=[target.pk]),
        {"username": "E300", "name": "新名字", "email": "e300@example.com", "roles": [Role.DIRECTOR]},
    )
    assert resp.status_code == 302
    target = Employee.objects.get(pk=target.pk)
    assert target.name == "新名字"
    assert target.role_set() == {Role.DIRECTOR}


def test_hr_reset_password_forces_change(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    target = make_employee("E400", password="Old-Pass-123")
    resp = client.post(reverse("accounts:employee_reset_password", args=[target.pk]))
    target.refresh_from_db()
    assert target.check_password(resp.context["temp_password"])
    assert not target.check_password("Old-Pass-123")
    assert target.must_change_password is True


def test_reset_password_rejects_get(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    target = make_employee("E400")
    assert client.get(reverse("accounts:employee_reset_password", args=[target.pk])).status_code == 405


def test_new_employee_defaults_to_must_change_password():
    emp = Employee.objects.create_employee("E500", "測試", password="x-Pass-12345")
    assert emp.must_change_password is True


def test_superuser_can_manage_accounts_without_role(client):
    admin = Employee.objects.create_superuser("A001", "a001@example.com", "Admin-Pass-123", name="管理員")
    assert admin.must_change_password is False
    client.force_login(admin)
    assert client.get(reverse("accounts:employee_list")).status_code == 200


def test_create_form_offers_general_staff_checked_by_default(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    html = client.get(reverse("accounts:employee_create")).content.decode()
    assert "一般職員" in html
    assert (
        'value="staff" checked' in html
        or 'value="staff"\n' in html
        or "checked" in html.split('value="staff"')[1][:40]
    )


def test_general_staff_creates_no_role_and_is_listed(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    client.post(
        reverse("accounts:employee_create"),
        {"username": "E900", "name": "一般人", "email": "e900@example.com", "roles": ["staff"]},
    )
    emp = Employee.objects.get(username="E900")
    assert emp.role_set() == set()
    assert emp.role_labels == ["一般職員"]
    assert "一般職員" in client.get(reverse("accounts:employee_list")).content.decode()


def test_general_staff_plus_hr_keeps_only_hr(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    client.post(
        reverse("accounts:employee_create"),
        {"username": "E901", "name": "兼人事", "email": "e901@example.com", "roles": ["staff", Role.HR]},
    )
    assert Employee.objects.get(username="E901").role_set() == {Role.HR}


def test_create_form_defaults(client):
    from django.utils import timezone

    client.force_login(make_employee("H001", roles=[Role.HR]))
    resp = client.get(reverse("accounts:employee_create"))
    form = resp.context["form"]
    today = timezone.localdate()
    assert form["department"].value() == "工策會"
    assert form["gender"].value() == "M"
    assert form["hire_date"].value() == today
    assert form["seniority_start_date"].value() == today
    assert form["roles"].value() == ["staff"]
    html = resp.content.decode()
    assert 'list="email-suggestions"' in html and "gmail.com" in html
    assert f'value="{today:%Y-%m-%d}"' in html


def test_edit_form_keeps_existing_values(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    emp = make_employee("E500", gender="F", department="企劃組")
    form = client.get(reverse("accounts:employee_edit", args=[emp.pk])).context["form"]
    assert form["gender"].value() == "F"
    assert form["department"].value() == "企劃組"
    assert form["hire_date"].value() is None


def test_hr_cannot_edit_or_reset_superuser(client):
    root = Employee.objects.create_superuser("root", "root@example.com", "Root-Pass-123", name="管理員")
    hr = make_employee("H001", "人事", roles=[Role.HR])
    client.force_login(hr)
    assert client.get(reverse("accounts:employee_edit", args=[root.pk])).status_code == 403
    assert client.post(reverse("accounts:employee_reset_password", args=[root.pk])).status_code == 403
    root.refresh_from_db()
    assert root.check_password("Root-Pass-123")


def test_superuser_can_edit_superuser(client):
    root = Employee.objects.create_superuser("root", "root@example.com", "Root-Pass-123", name="管理員")
    client.force_login(root)
    assert client.get(reverse("accounts:employee_edit", args=[root.pk])).status_code == 200
