from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from apps.calendar.models import Holiday
from apps.calendar.services import load_calendar
from apps.calendar.worktime import LeaveTimeError, WorkCalendar, compute_leave_hours, format_hours

# 2026-12-07 是星期一
MON, TUE, WED, FRI, SAT, SUN = (date(2026, 12, d) for d in (7, 8, 9, 11, 12, 13))
NEXT_MON = date(2026, 12, 14)
PLAIN = WorkCalendar()


def at(d: date, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, h, m)


@pytest.mark.parametrize(
    ("start", "end", "hours"),
    [
        (at(MON, "08:00"), at(MON, "17:30"), 8),  # 整天
        (at(MON, "08:00"), at(MON, "12:00"), 4),  # 上午
        (at(MON, "13:30"), at(MON, "17:30"), 4),  # 下午
        (at(MON, "10:00"), at(MON, "15:30"), 4),  # 跨午休，規格範例
        (at(MON, "09:00"), at(MON, "10:00"), 1),  # 一小時
        (at(MON, "11:00"), at(MON, "14:30"), 2),  # 跨午休各一小時
        (at(MON, "08:00"), at(WED, "17:30"), 24),  # 連三天
        (at(MON, "13:30"), at(TUE, "12:00"), 8),  # 下午接隔天上午
        (at(FRI, "08:00"), at(NEXT_MON, "17:30"), 16),  # 跨週末只算上班日
    ],
)
def test_hours_for_valid_ranges(start, end, hours):
    assert compute_leave_hours(start, end, PLAIN) == hours


def test_national_holiday_inside_range_is_skipped():
    cal = WorkCalendar.build(day_offs=[TUE])
    assert compute_leave_hours(at(MON, "08:00"), at(WED, "17:30"), cal) == 16


def test_make_up_workday_on_saturday_is_counted():
    cal = WorkCalendar.build(make_up_workdays=[SAT])
    assert compute_leave_hours(at(FRI, "08:00"), at(NEXT_MON, "17:30"), cal) == 24


def test_extended_sick_leave_counts_weekends_and_holidays():
    cal = WorkCalendar.build(day_offs=[TUE])
    hours = compute_leave_hours(at(FRI, "08:00"), at(NEXT_MON, "17:30"), cal, skip_non_workdays=False)
    assert hours == 32  # 五、六、日、一 共 4 天
    assert compute_leave_hours(at(MON, "08:00"), at(WED, "17:30"), cal, skip_non_workdays=False) == 24


def test_extended_sick_leave_may_start_on_weekend():
    assert compute_leave_hours(at(SAT, "08:00"), at(SUN, "17:30"), PLAIN, skip_non_workdays=False) == 16


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (at(MON, "10:00"), at(MON, "10:00"), "結束時間必須晚於開始時間"),
        (at(MON, "11:00"), at(MON, "09:00"), "結束時間必須晚於開始時間"),
        (at(MON, "07:00"), at(MON, "09:00"), "開始時間必須在上班時段內"),
        (at(MON, "12:30"), at(MON, "14:30"), "開始時間必須在上班時段內"),
        (at(MON, "17:30"), at(TUE, "09:00"), "開始時間必須在上班時段內"),
        (at(MON, "09:00"), at(MON, "13:00"), "結束時間必須在上班時段內"),
        (at(MON, "09:00"), at(MON, "18:00"), "結束時間必須在上班時段內"),
        (at(MON, "09:00"), at(MON, "09:30"), "整點小時"),
        (at(SAT, "08:00"), at(SAT, "12:00"), "不是上班日"),
        (at(FRI, "08:00"), at(SUN, "12:00"), "不是上班日"),
    ],
)
def test_invalid_ranges_raise_chinese_error(start, end, message):
    with pytest.raises(LeaveTimeError, match=message):
        compute_leave_hours(start, end, PLAIN)


def test_holiday_as_start_day_is_rejected():
    cal = WorkCalendar.build(day_offs=[MON])
    with pytest.raises(LeaveTimeError, match="2026-12-07 不是上班日"):
        compute_leave_hours(at(MON, "08:00"), at(TUE, "12:00"), cal)


def test_aware_datetimes_in_same_zone_are_accepted():
    tz = ZoneInfo("Asia/Taipei")
    start = at(MON, "08:00").replace(tzinfo=tz)
    end = at(MON, "12:00").replace(tzinfo=tz)
    assert compute_leave_hours(start, end, PLAIN) == 4


def test_mixed_naive_and_aware_datetimes_are_rejected():
    with pytest.raises(LeaveTimeError, match="時區"):
        compute_leave_hours(at(MON, "08:00").replace(tzinfo=ZoneInfo("Asia/Taipei")), at(MON, "12:00"), PLAIN)


@pytest.mark.parametrize(("hours", "text"), [(0, "0 小時"), (3, "3 小時"), (8, "1 日"), (13, "1 日 5 小時")])
def test_format_hours(hours, text):
    assert format_hours(hours) == text


@pytest.mark.django_db
def test_load_calendar_reads_holidays_and_make_up_days():
    Holiday.objects.create(date=TUE, name="測試假日", is_day_off=True)
    Holiday.objects.create(date=SAT, name="補班", is_day_off=False)
    Holiday.objects.create(date=date(2027, 1, 1), name="期間外", is_day_off=True)
    cal = load_calendar(MON, SUN)
    assert cal.day_offs == {TUE}
    assert cal.make_up_workdays == {SAT}
    assert not cal.is_workday(TUE)
    assert cal.is_workday(SAT)
