from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.calendar.models import Holiday
from apps.leave.models import Attachment, LeaveBalance, LeaveRequest, LeaveType, RequestStatus
from apps.leave.submission import SubmissionError, submit_request
from tests.factories import make_employee

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Taipei")


def at(day: int, hhmm: str, month: int = 12, year: int = 2026) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(year, month, day, h, m, tzinfo=TZ)  # 2026-12-07 是星期一


@pytest.fixture
def people():
    applicant = make_employee("E001", "申請人", gender="F", hire_date=date(2020, 1, 2))
    sub = make_employee("E002", "代理人", hire_date=date(2020, 1, 2))
    return applicant, sub


def lt(code):
    return LeaveType.objects.get(code=code)


def balance(emp, code, year=2026):
    return LeaveBalance.objects.get(employee=emp, year=year, leave_type__code=code)


def submit(applicant, sub, code="personal", start=None, end=None, files=(), **extra):
    return submit_request(
        applicant, lt(code), start or at(7, "08:00"), end or at(7, "17:30"), sub, "家中有事", files, extra
    )


# --- 送出成功 -----------------------------------------------------------


def test_valid_request_goes_to_substitute_and_reserves_hours(people):
    applicant, sub = people
    req = submit(applicant, sub)
    assert req.status == RequestStatus.PENDING_SUBSTITUTE
    assert req.hours == 8
    assert balance(applicant, "personal").reserved_hours == 8
    assert balance(applicant, "personal").remaining_hours == 48


def test_sub_type_reserves_both_own_and_parent_balance(people):
    applicant, sub = people
    submit(applicant, sub, "family_care", at(7, "08:00"), at(7, "12:00"))
    assert balance(applicant, "family_care").reserved_hours == 4
    assert balance(applicant, "personal").reserved_hours == 4


def test_per_event_type_has_no_yearly_balance(people):
    applicant, sub = people
    req = submit(applicant, sub, "marriage", at(7, "08:00"), at(11, "17:30"), event_date=date(2026, 12, 5))
    assert req.hours == 40
    assert not LeaveBalance.objects.filter(employee=applicant, leave_type__code="marriage").exists()


# --- 檢核 ---------------------------------------------------------------


def errors_of(applicant, sub, **kw):
    with pytest.raises(SubmissionError) as exc:
        submit(applicant, sub, **kw)
    return " ".join(exc.value.errors)


def test_rejects_time_outside_office_hours(people):
    assert "開始時間必須在上班時段內" in errors_of(*people, start=at(7, "07:00"))


def test_rejects_weekend(people):
    assert "不是上班日" in errors_of(*people, start=at(12, "08:00"), end=at(12, "12:00"))


def test_rejects_range_with_no_work_hours_on_holiday(people):
    Holiday.objects.create(date=date(2026, 12, 8), name="假日", is_day_off=True)
    assert "不是上班日" in errors_of(*people, start=at(8, "08:00"), end=at(8, "17:30"))


def test_rejects_overlap_with_own_request(people):
    applicant, sub = people
    submit(applicant, sub)
    assert "重疊" in errors_of(applicant, sub, start=at(7, "13:30"), end=at(8, "12:00"))


def test_withdrawn_request_does_not_block(people):
    applicant, sub = people
    req = submit(applicant, sub)
    req.status = RequestStatus.WITHDRAWN
    req.save()
    submit(applicant, sub)


def test_rejects_insufficient_balance(people):
    applicant, sub = people
    # 事假 7 日，請 8 日
    msg = errors_of(applicant, sub, start=at(7, "08:00"), end=at(16, "17:30"))
    assert "事假剩餘 7 日，不足 8 日" in msg


def test_rejects_when_parent_balance_exhausted(people):
    applicant, sub = people
    submit(applicant, sub, "personal", at(7, "08:00"), at(11, "17:30"))  # 用掉事假 5 日
    msg = errors_of(applicant, sub, code="family_care", start=at(14, "08:00"), end=at(16, "17:30"))
    assert "事假剩餘 2 日，不足 3 日" in msg


def test_rejects_self_as_substitute(people):
    applicant, _ = people
    assert "代理人不能是自己" in errors_of(applicant, applicant)


def test_rejects_substitute_on_leave(people):
    applicant, sub = people
    other = make_employee("E003", "第三人")
    submit(sub, other)
    assert "代理人 代理人 在這段時間也請假" in errors_of(applicant, sub)


def test_rejects_female_only_type_for_male(people):
    _, sub = people
    male = make_employee("E009", gender="M", hire_date=date(2020, 1, 2))
    assert "不符合申請資格" in errors_of(male, sub, code="menstrual", end=at(7, "12:00"))


def test_rejects_annual_leave_without_seniority(people):
    _, sub = people
    newbie = make_employee("E010", hire_date=date(2026, 3, 1))
    assert "年資未滿" in errors_of(newbie, sub, code="annual")


def test_rejects_day_only_type_in_hours(people):
    assert "須以日為單位" in errors_of(
        *people, code="maternity", end=at(7, "12:00"), event_date=date(2026, 12, 1)
    )


def test_rejects_per_event_over_quota(people):
    msg = errors_of(
        *people, code="prenatal", start=at(7, "08:00"), end=at(17, "17:30"), event_date=date(2027, 1, 10)
    )
    assert "產前假每次最多 8 日" in msg


def test_rejects_cross_year(people):
    msg = errors_of(
        *people,
        code="marriage",
        start=at(31, "08:00"),
        end=at(4, "17:30", month=1, year=2027),
        event_date=date(2026, 12, 30),
    )
    assert "不可跨年度" in msg


def test_rejects_bad_attachment(people):
    bad = SimpleUploadedFile("virus.exe", b"x")
    assert "格式不支援" in errors_of(*people, files=[bad])


def test_failed_submission_leaves_no_trace(people):
    applicant, sub = people
    with pytest.raises(SubmissionError):
        submit(applicant, applicant)
    assert not LeaveRequest.objects.exists()
    assert not LeaveBalance.objects.filter(reserved_hours__gt=0).exists()


# --- 畫面 ---------------------------------------------------------------


def test_apply_page_lists_only_eligible_types(client, people):
    _, sub = people
    male = make_employee("E011", gender="M", hire_date=date(2020, 1, 2))
    client.force_login(male)
    html = client.get(reverse("leave:apply")).content.decode()
    assert "事假" in html and "生理假" not in html


def test_apply_via_form_with_attachment(client, people):
    applicant, sub = people
    client.force_login(applicant)
    resp = client.post(
        reverse("leave:apply"),
        {
            "leave_type": lt("sick").pk,
            "start": "2026-12-07T08:00",
            "end": "2026-12-08T17:30",
            "substitute": sub.pk,
            "reason": "感冒",
            "attachments": [SimpleUploadedFile("診斷證明.pdf", b"%PDF-1.4", content_type="application/pdf")],
        },
    )
    req = LeaveRequest.objects.get()
    assert resp.status_code == 302
    assert resp.url == reverse("leave:detail", args=[req.pk])
    assert req.hours == 16
    att = Attachment.objects.get()
    assert att.original_name == "診斷證明.pdf"
    assert att.file.name.endswith(".pdf") and "診斷" not in att.file.name


def test_form_shows_chinese_errors(client, people):
    applicant, sub = people
    client.force_login(applicant)
    resp = client.post(
        reverse("leave:apply"),
        {
            "leave_type": lt("personal").pk,
            "start": "2026-12-07T12:30",
            "end": "2026-12-07T17:30",
            "substitute": sub.pk,
            "reason": "x",
        },
    )
    assert resp.status_code == 200
    assert "開始時間必須在上班時段內" in resp.content.decode()


def test_detail_visible_to_applicant_substitute_and_hr_only(client, people):
    from apps.accounts.models import Role

    applicant, sub = people
    req = submit(applicant, sub)
    url = reverse("leave:detail", args=[req.pk])
    for user, code in [
        (applicant, 200),
        (sub, 200),
        (make_employee("H001", roles=[Role.HR]), 200),
        (make_employee("E099"), 404),
    ]:
        client.force_login(user)
        assert client.get(url).status_code == code


def test_my_requests_lists_own_only(client, people):
    applicant, sub = people
    submit(applicant, sub)
    client.force_login(sub)
    assert "事假" not in client.get(reverse("leave:my_requests")).content.decode()
    client.force_login(applicant)
    assert "待代理人核定" in client.get(reverse("leave:my_requests")).content.decode()
