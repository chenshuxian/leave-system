import io
from datetime import date

import pytest
from django.core import mail
from django.core.management import call_command

from apps.accounts.models import Employee
from apps.calendar.models import Holiday
from apps.leave.models import LeaveRequest, RequestStatus

pytestmark = pytest.mark.django_db


def run():
    out = io.StringIO()
    call_command("seed_demo", stdout=out)
    return out.getvalue()


def test_seed_creates_people_holidays_and_all_states():
    out = run()
    assert "Demo-1234" in out and "略過" not in out
    assert Employee.objects.count() == 10
    assert Holiday.objects.filter(date=date(2027, 6, 9), name="端午節").exists()
    states = set(LeaveRequest.objects.values_list("status", flat=True))
    assert states == set(RequestStatus.values)
    assert Employee.objects.get(username="admin").is_superuser
    assert not Employee.objects.filter(must_change_password=True).exists()
    assert mail.outbox == []
    # 總幹事本人的假單由副總代簽
    req = LeaveRequest.objects.get(applicant__username="D001")
    assert req.steps.filter(actor__username="V001").count() == 2


def test_seed_is_idempotent():
    run()
    out = run()
    assert "略過建立人員與假單" in out
    assert LeaveRequest.objects.count() == 8


def test_load_holidays_only_loads_holidays():
    out = io.StringIO()
    call_command("load_holidays", stdout=out)
    call_command("load_holidays", stdout=out)
    assert "2026、2027" in out.getvalue()
    assert Holiday.objects.filter(date=date(2026, 1, 1)).count() == 1
    assert Employee.objects.count() == 0
