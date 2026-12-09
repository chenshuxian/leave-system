"""規格第 4 節假別表：每一列至少一個測試。"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.leave.models import BalanceReservation, LeaveBalance, LeaveType
from apps.leave.special_rules import miscarriage_quota_hours
from apps.leave.submission import SubmissionError, submit_request
from tests.factories import make_employee

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Taipei")


def at(month: int, day: int, hhmm: str = "08:00", year: int = 2026) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(year, month, day, h, m, tzinfo=TZ)


def proof():
    return [SimpleUploadedFile("證明.pdf", b"%PDF", content_type="application/pdf")]


@pytest.fixture
def emp():
    return make_employee("E001", "申請人", gender="F", hire_date=date(2020, 1, 2))


@pytest.fixture
def sub():
    return make_employee("E002", "代理人", gender="M", hire_date=date(2020, 1, 2))


def submit(emp, sub, code, start, end, files=(), **extra):
    lt = LeaveType.objects.get(code=code)
    return submit_request(emp, lt, start, end, sub, "事由", files, extra)


def errors(emp, sub, code, start, end, files=(), **extra):
    with pytest.raises(SubmissionError) as exc:
        submit(emp, sub, code, start, end, files, **extra)
    return " ".join(exc.value.errors)


def bal(emp, code, year=2026):
    return LeaveBalance.objects.get(employee=emp, year=year, leave_type__code=code)


# 2026 年：12/7 一、12/14 一、11/2 一、10/5 一、9/7 一

# --- 事假、家庭照顧假、身心調適假 ---------------------------------------


def test_mental_health_leave_capped_at_3_days(emp, sub):
    submit(emp, sub, "mental_health", at(12, 7), at(12, 9, "17:30"))
    assert "身心調適假剩餘 0 小時" in errors(emp, sub, "mental_health", at(12, 10), at(12, 10, "12:00"))


def test_family_care_capped_at_7_days(emp, sub):
    msg = errors(emp, sub, "family_care", at(12, 7), at(12, 16, "17:30"))
    assert "家庭照顧假剩餘 7 日" in msg


# --- 病假 ---------------------------------------------------------------


def test_sick_leave_one_day_needs_no_proof(emp, sub):
    submit(emp, sub, "sick", at(12, 7), at(12, 7, "17:30"))


def test_sick_leave_two_days_needs_proof(emp, sub):
    assert "病假達 2 日以上須上傳證明文件" in errors(emp, sub, "sick", at(12, 7), at(12, 8, "17:30"))
    submit(emp, sub, "sick", at(12, 7), at(12, 8, "17:30"), proof())


# --- 生理假 -------------------------------------------------------------


def test_menstrual_one_day_per_month(emp, sub):
    submit(emp, sub, "menstrual", at(12, 7), at(12, 7, "12:00"))
    assert "生理假每月 1 日，本月已申請 4 小時" in errors(
        emp, sub, "menstrual", at(12, 8), at(12, 8, "17:30")
    )
    submit(emp, sub, "menstrual", at(12, 8), at(12, 8, "12:00"))


def test_menstrual_cannot_span_months(emp, sub):
    assert "不可跨月" in errors(emp, sub, "menstrual", at(11, 30), at(12, 1, "12:00"))


def test_menstrual_first_3_days_do_not_touch_sick_then_overflow(emp, sub):
    for month, day in [(9, 7), (10, 5), (11, 2)]:
        submit(emp, sub, "menstrual", at(month, day), at(month, day, "17:30"))
    assert bal(emp, "sick").reserved_hours == 0
    req = submit(emp, sub, "menstrual", at(12, 7), at(12, 7, "17:30"))
    assert bal(emp, "sick").reserved_hours == 8
    assert BalanceReservation.objects.get(request=req).balance.leave_type.code == "sick"


def test_menstrual_overflow_blocked_when_sick_exhausted(emp, sub):
    b = bal_after_ensure(emp, "sick")
    b.used_hours = b.quota_hours
    b.save()
    for month, day in [(9, 7), (10, 5), (11, 2)]:
        submit(emp, sub, "menstrual", at(month, day), at(month, day, "17:30"))
    assert "病假剩餘 0 小時" in errors(emp, sub, "menstrual", at(12, 7), at(12, 7, "17:30"))


def bal_after_ensure(emp, code):
    from apps.leave.services import ensure_balances

    return ensure_balances(emp, 2026)[code]


# --- 延長病假 -----------------------------------------------------------


def test_extended_sick_requires_other_leave_used_up(emp, sub):
    msg = errors(emp, sub, "extended_sick", at(12, 7), at(12, 7, "17:30"), proof())
    assert "延長病假須先請畢其他假別" in msg and "病假" in msg and "休假" in msg


def test_extended_sick_counts_weekends_once_prerequisites_used(emp, sub):
    for b in LeaveBalance.objects.filter(employee=emp):
        b.used_hours = b.quota_hours
        b.save()
    bal_after_ensure(emp, "sick")
    for code in ("sick", "personal", "annual"):
        b = bal(emp, code)
        b.used_hours = b.quota_hours
        b.save()
    req = submit(emp, sub, "extended_sick", at(12, 11), at(12, 14, "17:30"), proof())
    assert req.hours == 32  # 五六日一


def test_extended_sick_requires_proof(emp, sub):
    assert "延長病假須上傳證明文件" in errors(emp, sub, "extended_sick", at(12, 7), at(12, 7, "17:30"))


# --- 婚假 ---------------------------------------------------------------


def test_marriage_requires_date_and_window(emp, sub):
    assert "請填寫結婚日" in errors(emp, sub, "marriage", at(12, 7), at(12, 7, "17:30"))
    msg = errors(emp, sub, "marriage", at(12, 7), at(12, 7, "17:30"), event_date=date(2026, 12, 31))
    assert "結婚前 10 日起 3 個月內" in msg
    msg = errors(emp, sub, "marriage", at(12, 7), at(12, 7, "17:30"), event_date=date(2026, 8, 1))
    assert "2026-07-22 至 2026-11-01" in msg
    submit(emp, sub, "marriage", at(12, 7), at(12, 7, "17:30"), event_date=date(2026, 12, 15))


def test_marriage_total_14_days_across_requests(emp, sub):
    d = date(2026, 11, 20)
    submit(emp, sub, "marriage", at(11, 16), at(11, 27, "17:30"), event_date=d)  # 10 日
    msg = errors(emp, sub, "marriage", at(11, 30), at(12, 4, "17:30"), event_date=d)  # 再 5 日
    assert "已申請 10 日，剩 4 日" in msg


# --- 產前假 -------------------------------------------------------------


def test_prenatal_cannot_extend_past_birth(emp, sub):
    msg = errors(emp, sub, "prenatal", at(12, 7), at(12, 8, "17:30"), event_date=date(2026, 12, 7))
    assert "不得保留至分娩後" in msg
    submit(emp, sub, "prenatal", at(12, 7), at(12, 7, "12:00"), event_date=date(2027, 1, 15))


def test_prenatal_total_8_days(emp, sub):
    d = date(2027, 1, 15)
    submit(emp, sub, "prenatal", at(12, 7), at(12, 11, "17:30"), event_date=d)
    assert "剩 3 日" in errors(emp, sub, "prenatal", at(12, 14), at(12, 17, "17:30"), event_date=d)


# --- 娩假 ---------------------------------------------------------------


def test_maternity_before_birth_max_12_days(emp, sub):
    d = date(2026, 12, 31)
    msg = errors(emp, sub, "maternity", at(12, 7), at(12, 23, "17:30"), proof(), event_date=d)  # 13 日
    assert "分娩前最多先請娩假 12 日" in msg


def test_maternity_after_birth_once(emp, sub):
    d = date(2026, 9, 1)
    submit(emp, sub, "maternity", at(9, 1), at(9, 30, "17:30"), proof(), event_date=d)
    msg = errors(emp, sub, "maternity", at(10, 5), at(10, 5, "17:30"), proof(), event_date=d)
    assert "應一次請畢" in msg


def test_maternity_requires_proof(emp, sub):
    msg = errors(emp, sub, "maternity", at(12, 7), at(12, 7, "17:30"), event_date=date(2026, 12, 7))
    assert "娩假須上傳證明文件" in msg


# --- 流產假 -------------------------------------------------------------


@pytest.mark.parametrize(("weeks", "days"), [(8, 14), (12, 21), (19, 21), (20, 42), (30, 42)])
def test_miscarriage_quota_by_weeks(weeks, days):
    assert miscarriage_quota_hours(weeks) == days * 8


def test_miscarriage_needs_weeks_and_respects_quota(emp, sub):
    d = date(2026, 12, 4)
    assert "請填寫懷孕週數" in errors(
        emp, sub, "miscarriage", at(12, 7), at(12, 7, "17:30"), proof(), event_date=d
    )
    msg = errors(
        emp, sub, "miscarriage", at(12, 7), at(12, 25, "17:30"), proof(), event_date=d, pregnancy_weeks=8
    )
    assert "懷孕 8 週的流產假為 14 日" in msg
    submit(emp, sub, "miscarriage", at(12, 7), at(12, 24, "17:30"), proof(), event_date=d, pregnancy_weeks=8)
    msg = errors(
        emp, sub, "miscarriage", at(12, 28), at(12, 28, "17:30"), proof(), event_date=d, pregnancy_weeks=8
    )
    assert "應一次請畢" in msg


# --- 陪產檢及陪產假 -----------------------------------------------------


def test_paternity_needs_proof_date_and_cap(emp, sub):
    d = date(2026, 12, 20)
    assert "請填寫預產期或分娩日" in errors(sub, emp, "paternity", at(12, 7), at(12, 7, "17:30"), proof())
    submit(sub, emp, "paternity", at(12, 7), at(12, 11, "17:30"), proof(), event_date=d)
    assert "剩 2 日" in errors(sub, emp, "paternity", at(12, 14), at(12, 16, "17:30"), proof(), event_date=d)


# --- 喪假 ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("relation", "days"), [("parent_spouse", 15), ("step_parent_child", 10), ("grandparent_sibling", 5)]
)
def test_bereavement_quota_by_relation(emp, sub, relation, days):
    d = date(2026, 11, 1)
    # 申請 days + 1 日應被擋
    starts = {
        15: (at(11, 2), at(11, 23, "17:30")),
        10: (at(11, 2), at(11, 16, "17:30")),
        5: (at(11, 2), at(11, 9, "17:30")),
    }
    start, end = starts[days]
    msg = errors(emp, sub, "bereavement", start, end, event_date=d, relation=relation)
    assert f"此事由共 {days} 日" in msg


def test_bereavement_within_100_days_and_requires_relation(emp, sub):
    assert "請選擇喪假親屬關係" in errors(
        emp, sub, "bereavement", at(12, 7), at(12, 7, "17:30"), event_date=date(2026, 12, 1)
    )
    msg = errors(
        emp,
        sub,
        "bereavement",
        at(12, 7),
        at(12, 7, "17:30"),
        event_date=date(2026, 8, 1),
        relation="parent_spouse",
    )
    assert "死亡日起 100 日內" in msg
    submit(
        emp,
        sub,
        "bereavement",
        at(12, 7),
        at(12, 7, "17:30"),
        event_date=date(2026, 9, 1),
        relation="parent_spouse",
    )


# --- 捐贈骨髓或器官假、休假、公假 ---------------------------------------


def test_organ_donation_requires_proof(emp, sub):
    assert "須上傳證明文件" in errors(emp, sub, "organ_donation", at(12, 7), at(12, 7, "17:30"))
    submit(emp, sub, "organ_donation", at(12, 7), at(12, 7, "17:30"), proof())


def test_annual_leave_uses_seniority_balance(emp, sub):
    submit(emp, sub, "annual", at(12, 7), at(12, 7, "12:00"))
    assert bal(emp, "annual").reserved_hours == 4


def test_official_leave_has_no_balance(emp, sub):
    req = submit(emp, sub, "official", at(12, 7), at(12, 11, "17:30"))
    assert not req.reservations.exists()
