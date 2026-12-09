"""上班時段與請假時數計算（純函式，不碰資料庫）。

規則（規格 V1.3）：
- 上班時段 08:00–12:00、13:30–17:30，每日 8 小時，午休不計。
- 以小時為最小單位，8 小時折 1 日。
- 一般假別扣除例假日與國定假日；延長病假與公傷病公假不扣（每個日曆日都算 8 小時）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

HOURS_PER_DAY = 8
WORK_PERIODS: tuple[tuple[time, time], ...] = ((time(8, 0), time(12, 0)), (time(13, 30), time(17, 30)))


class LeaveTimeError(ValueError):
    """請假時間不合規；訊息為可直接顯示給使用者的中文。"""


@dataclass(frozen=True)
class WorkCalendar:
    day_offs: frozenset[date] = field(default_factory=frozenset)
    make_up_workdays: frozenset[date] = field(default_factory=frozenset)

    @classmethod
    def build(cls, day_offs: Iterable[date] = (), make_up_workdays: Iterable[date] = ()) -> WorkCalendar:
        return cls(frozenset(day_offs), frozenset(make_up_workdays))

    def is_workday(self, d: date) -> bool:
        if d in self.make_up_workdays:
            return True
        if d in self.day_offs:
            return False
        return d.weekday() < 5


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _valid_start(t: time) -> bool:
    return any(_minutes(s) <= _minutes(t) < _minutes(e) for s, e in WORK_PERIODS)


def _valid_end(t: time) -> bool:
    return any(_minutes(s) < _minutes(t) <= _minutes(e) for s, e in WORK_PERIODS)


def _work_minutes_in_day(start: time, end: time) -> int:
    """同一天內 [start, end) 與上班時段的重疊分鐘數。"""
    total = 0
    for s, e in WORK_PERIODS:
        lo = max(_minutes(s), _minutes(start))
        hi = min(_minutes(e), _minutes(end))
        total += max(0, hi - lo)
    return total


DAY_START = WORK_PERIODS[0][0]
DAY_END = WORK_PERIODS[-1][1]


def compute_leave_hours(
    start: datetime,
    end: datetime,
    calendar: WorkCalendar,
    *,
    skip_non_workdays: bool = True,
) -> int:
    """回傳請假時數（整數小時）。不合規時拋出 LeaveTimeError。

    start、end 應為同一時區的當地時間（Asia/Taipei）；帶時區的值請先轉成當地時間。
    skip_non_workdays=False 用於延長病假等不扣假日的假別。
    """
    if start.tzinfo is not None or end.tzinfo is not None:
        if start.tzinfo is None or end.tzinfo is None:
            raise LeaveTimeError("開始與結束時間的時區設定不一致。")
        if start.utcoffset() != end.utcoffset():
            raise LeaveTimeError("開始與結束時間的時區設定不一致。")
    if end <= start:
        raise LeaveTimeError("結束時間必須晚於開始時間。")
    if not _valid_start(start.time()):
        raise LeaveTimeError("開始時間必須在上班時段內（08:00–12:00、13:30–17:30）。")
    if not _valid_end(end.time()):
        raise LeaveTimeError("結束時間必須在上班時段內（08:00–12:00、13:30–17:30）。")

    def counts(d: date) -> bool:
        return (not skip_non_workdays) or calendar.is_workday(d)

    if skip_non_workdays:
        if not calendar.is_workday(start.date()):
            raise LeaveTimeError(f"開始日 {start.date():%Y-%m-%d} 不是上班日。")
        if not calendar.is_workday(end.date()):
            raise LeaveTimeError(f"結束日 {end.date():%Y-%m-%d} 不是上班日。")

    minutes = 0
    d = start.date()
    while d <= end.date():
        if counts(d):
            day_from = start.time() if d == start.date() else DAY_START
            day_to = end.time() if d == end.date() else DAY_END
            minutes += _work_minutes_in_day(day_from, day_to)
        d += timedelta(days=1)

    if minutes % 60:
        raise LeaveTimeError("請假時數須以整點小時為單位。")
    return minutes // 60


def format_hours(hours: int) -> str:
    """把時數轉成「N 日 M 小時」的顯示文字。"""
    days, rest = divmod(hours, HOURS_PER_DAY)
    parts = []
    if days:
        parts.append(f"{days} 日")
    if rest or not days:
        parts.append(f"{rest} 小時")
    return " ".join(parts)
