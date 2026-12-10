from datetime import date, datetime
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.urls import reverse

from apps.accounts.models import Employee, Role
from apps.approval.workflow import approve, reject
from apps.leave.models import LeaveType
from apps.leave.submission import submit_request
from tests.factories import make_employee

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Taipei")


@pytest.fixture(autouse=True)
def _site(settings):
    settings.SITE_URL = "https://leave.example.org"


# --- 新帳號與重設密碼 ---------------------------------------------------


def test_new_employee_receives_account_email(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    mail.outbox.clear()
    resp = client.post(
        reverse("accounts:employee_create"),
        {"username": "E200", "name": "林大同", "email": "e200@example.com", "gender": "M"},
    )
    temp = resp.context["temp_password"]
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ["e200@example.com"]
    assert "帳號已建立" in msg.subject
    assert "E200" in msg.body and temp in msg.body
    assert "https://leave.example.org/accounts/login/" in msg.body
    assert "設定新密碼" in msg.body
    assert "已寄送通知信到 e200@example.com" in resp.content.decode()
    assert Employee.objects.get(username="E200").check_password(temp)


def test_password_reset_sends_email(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    target = make_employee("E300")
    mail.outbox.clear()
    resp = client.post(reverse("accounts:employee_reset_password", args=[target.pk]))
    assert len(mail.outbox) == 1
    assert "密碼已重設" in mail.outbox[0].subject
    assert resp.context["temp_password"] in mail.outbox[0].body


def test_mail_failure_still_shows_password(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    with mock.patch("apps.notifications.emails.send_mail", side_effect=OSError("SMTP down")):
        resp = client.post(
            reverse("accounts:employee_create"),
            {"username": "E201", "name": "王", "email": "e201@example.com"},
        )
    assert resp.status_code == 200
    assert resp.context["temp_password"]
    assert "通知信沒有寄出" in resp.content.decode()


# --- 簽核通知 -----------------------------------------------------------


@pytest.fixture
def org():
    hd = date(2020, 1, 2)
    return {
        "staff": make_employee("E001", "職員甲", hire_date=hd, email="staff@example.com"),
        "sub": make_employee("E002", "同事乙", hire_date=hd, email="sub@example.com"),
        "hr": make_employee("H001", "人事丁", roles=[Role.HR], hire_date=hd, email="hr@example.com"),
        "hr2": make_employee("H002", "人事庚", roles=[Role.HR], hire_date=hd, email="hr2@example.com"),
        "director": make_employee(
            "D001", "總幹事", roles=[Role.DIRECTOR], hire_date=hd, email="dir@example.com"
        ),
        "deputy": make_employee("V001", "副總", roles=[Role.DEPUTY], hire_date=hd, email="vp@example.com"),
    }


def submit(applicant, sub):
    return submit_request(
        applicant,
        LeaveType.objects.get(code="personal"),
        datetime(2026, 12, 7, 8, tzinfo=TZ),
        datetime(2026, 12, 7, 17, 30, tzinfo=TZ),
        sub,
        "私事",
    )


def test_each_stage_notifies_next_signer_and_result(org, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        req = submit(org["staff"], org["sub"])
    assert mail.outbox[-1].to == ["sub@example.com"]
    assert "待您處理：職員甲 的事假" in mail.outbox[-1].subject
    assert f"https://leave.example.org/leave/{req.pk}/" in mail.outbox[-1].body

    with django_capture_on_commit_callbacks(execute=True):
        req = approve(req, org["sub"])
    assert sorted(mail.outbox[-1].to) == ["hr2@example.com", "hr@example.com"]

    with django_capture_on_commit_callbacks(execute=True):
        req = approve(req, org["hr"])
    assert mail.outbox[-1].to == ["dir@example.com"]

    with django_capture_on_commit_callbacks(execute=True):
        approve(req, org["director"], "准假")
    assert mail.outbox[-1].to == ["staff@example.com"]
    assert "假單已核准" in mail.outbox[-1].subject
    assert "准假" in mail.outbox[-1].body
    assert len(mail.outbox) == 4


def test_rejection_notifies_applicant_with_reason(org, django_capture_on_commit_callbacks):
    req = submit(org["staff"], org["sub"])
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        reject(req, org["sub"], "那天我也要出差")
    assert mail.outbox[0].to == ["staff@example.com"]
    assert "已退回" in mail.outbox[0].subject and "那天我也要出差" in mail.outbox[0].body


def test_hr_own_leave_notifies_deputy_not_hr(org, django_capture_on_commit_callbacks):
    req = submit(org["hr"], org["sub"])
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        approve(req, org["sub"])
    assert mail.outbox[0].to == ["vp@example.com"]


def test_no_mail_when_transaction_fails(org, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        submit(org["staff"], org["sub"])
    assert len(callbacks) == 1 and not mail.outbox
