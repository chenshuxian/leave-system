from datetime import date

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Employee, Role
from apps.leave.models import LeaveBalance
from tests.factories import make_employee
from tests.test_approval_views import act, apply_via_form

pytestmark = pytest.mark.django_db

URL = "accounts:employee_import"
EMP_HEADER = "員工編號,姓名,Email,單位,性別,到職日,年資起算日,角色\n"
USE_HEADER = "員工編號,年度,假別,系統外已用時數,前年保留時數\n"


@pytest.fixture
def hr():
    return make_employee("H001", "人事丁", roles=[Role.HR], hire_date=date(2020, 1, 2))


def upload(client, user, kind, text, encoding="utf-8-sig"):
    client.force_login(user)
    f = SimpleUploadedFile("x.csv", text.encode(encoding), content_type="text/csv")
    return client.post(reverse(URL), {"kind": kind, "file": f})


def test_staff_forbidden(client):
    client.force_login(make_employee("E001", "職員甲"))
    assert client.get(reverse(URL)).status_code == 403


@pytest.mark.parametrize(
    "which,first", [("employees", "員工編號,姓名,Email"), ("usage", "員工編號,年度,假別")]
)
def test_templates_download(client, hr, which, first):
    client.force_login(hr)
    resp = client.get(reverse(URL), {"template": which})
    body = resp.content.decode()
    assert resp["Content-Type"].startswith("text/csv")
    assert body.startswith("﻿" + first)


def test_import_employees_creates_and_updates(client, hr):
    make_employee("A002", "舊名字", email="old@example.com")
    text = EMP_HEADER + (
        "A001,王小明,a001@example.com,,男,2020-03-01,,\n"
        "A002,林小美,a002@example.com,工策會,女,2018/08/01,2016-08-01,人事、副總\n"
    )
    resp = upload(client, hr, "employees", text)
    html = resp.content.decode()
    assert "匯入完成" in html and "新增 1 人，更新 1 人" in html
    a1 = Employee.objects.get(username="A001")
    assert a1.department == "工策會" and a1.must_change_password and a1.role_set() == set()
    assert a1.hire_date == date(2020, 3, 1)
    a2 = Employee.objects.get(username="A002")
    assert a2.name == "林小美" and a2.gender == "F" and a2.role_set() == {Role.HR, Role.DEPUTY}
    assert a2.check_password("Init-Pass-123")  # 既有帳號密碼不變
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["a001@example.com"]
    # 暫時密碼可登入
    temp = html.split('font-family: monospace;">')[1].split("<")[0]
    assert a1.check_password(temp)


def test_import_employees_errors_write_nothing(client, hr):
    text = EMP_HEADER + (
        "A001,王小明,a001@example.com,,男,2020-03-01,,\n"
        "A003,,bad-email,,X,2020-13-01,,老闆\n"
        "A001,重複,dup@example.com,,,,,\n"
    )
    html = upload(client, hr, "employees", text).content.decode()
    assert "未寫入任何資料" in html
    for msg in (
        "第 3 列：姓名必填",
        "Email「bad-email」格式錯誤",
        "性別請填",
        "到職日「2020-13-01」",
        "角色「老闆」不存在",
        "第 4 列：員工編號 A001 在檔案中重複",
    ):
        assert msg in html, msg
    assert not Employee.objects.filter(username="A001").exists()


def test_missing_header(client, hr):
    html = upload(client, hr, "employees", "員工編號,姓名\nA1,x\n").content.decode()
    assert "缺少欄位" in html


def test_big5_file_accepted(client, hr):
    text = EMP_HEADER + "A001,王小明,a001@example.com,工策會,男,2020-03-01,,\n"
    html = upload(client, hr, "employees", text, encoding="cp950").content.decode()
    assert "匯入完成" in html
    assert Employee.objects.get(username="A001").name == "王小明"


def test_import_usage(client, hr):
    staff = make_employee("E001", "職員甲", hire_date=date(2020, 1, 2))
    text = USE_HEADER + "E001,2026,休假,24,40\nE001,2026,personal,8,\n"
    html = upload(client, hr, "usage", text).content.decode()
    assert "已更新 2 筆" in html
    annual = LeaveBalance.objects.get(employee=staff, year=2026, leave_type__code="annual")
    assert annual.used_hours == 24 and annual.carried_over_hours == 40
    assert LeaveBalance.objects.get(employee=staff, year=2026, leave_type__code="personal").used_hours == 8


def test_import_usage_adds_in_system_approved_and_is_repeatable(client, hr):
    staff = make_employee("E001", "職員甲", hire_date=date(2020, 1, 2))
    sub = make_employee("E002", "同事乙", hire_date=date(2020, 1, 2))
    director = make_employee("D001", "總幹事戊", roles=[Role.DIRECTOR])
    req = apply_via_form(client, staff, sub)  # 病假 8 小時
    for who in (sub, hr, director):
        act(client, who, req, "approve")
    for _ in range(2):
        upload(client, hr, "usage", USE_HEADER + "E001,2026,病假,16,\n")
        sick = LeaveBalance.objects.get(employee=staff, year=2026, leave_type__code="sick")
        assert sick.used_hours == 24


def test_import_usage_errors(client, hr):
    make_employee("E001", "職員甲", hire_date=date(2020, 1, 2))
    text = USE_HEADER + (
        "E999,2026,病假,8,\n"
        "E001,26,病假,8,\n"
        "E001,2026,不存在假,8,\n"
        "E001,2026,婚假,8,\n"
        "E001,2026,事假,-1,\n"
        "E001,2026,病假,1.5,8\n"
    )
    html = upload(client, hr, "usage", text).content.decode()
    for msg in (
        "找不到員工編號「E999」",
        "年度「26」",
        "假別「不存在假」不存在",
        "婚假不是年度額度假別",
        "系統外已用時數不可為負數",
        "「1.5」須為 0 以上的整數",
        "只有休假可以填前年保留時數",
    ):
        assert msg in html, msg
    assert not LeaveBalance.objects.filter(used_hours__gt=0).exists()


def test_import_usage_over_quota_rolls_back(client, hr):
    staff = make_employee("E001", "職員甲", hire_date=date(2020, 1, 2))
    text = USE_HEADER + "E001,2026,事假,8,\nE001,2026,病假,999,\n"
    html = upload(client, hr, "usage", text).content.decode()
    assert "超過額度" in html and "未寫入任何資料" in html
    assert not LeaveBalance.objects.filter(employee=staff, used_hours__gt=0).exists()


def test_list_has_import_link(client, hr):
    client.force_login(hr)
    assert reverse(URL) in client.get(reverse("accounts:employee_list")).content.decode()


def test_import_cannot_overwrite_superuser(client, hr):
    Employee.objects.create_superuser("root", "root@example.com", "Root-Pass-123", name="管理員")
    html = upload(client, hr, "employees", EMP_HEADER + "root,改名,evil@example.com,,,,,\n").content.decode()
    assert "root 是系統管理員帳號" in html
    assert Employee.objects.get(username="root").email == "root@example.com"
