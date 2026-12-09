"""假別額度規則（純函式）。依據《公務人員請假規則》114-09-18 修正版。"""

from __future__ import annotations

from datetime import date

from apps.calendar.worktime import HOURS_PER_DAY

# 第 7 條：至年終連續服務滿 N 年者，次年起每年休假日數
SENIORITY_TABLE: tuple[tuple[int, int], ...] = ((14, 30), (9, 28), (6, 21), (3, 14), (1, 7))
FIRST_YEAR_BASE_DAYS = 7


def completed_service_years(seniority_start: date, year: int) -> int:
    """到 year 前一年年終為止，視同連續服務滿幾年。

    1 月到職者當年視為服務滿一年（次年起給全額 7 日）；2 月以後到職者當年不算滿一年。
    """
    years = year - seniority_start.year
    if seniority_start.month > 1:
        years -= 1
    return max(years, 0)


def annual_leave_hours(seniority_start: date | None, year: int) -> int:
    """回傳 year 年度應給的休假時數。

    - 到職當年：0。
    - 2 月以後到職者的次年：以 7 日按到職當年在職月數（含到職月）比例計算，四捨五入到整小時。
    - 其後依第 7 條年資對照表。
    """
    if seniority_start is None or year <= seniority_start.year:
        return 0
    if seniority_start.month > 1 and year == seniority_start.year + 1:
        months = 12 - seniority_start.month + 1
        return round(FIRST_YEAR_BASE_DAYS * HOURS_PER_DAY * months / 12)
    years = completed_service_years(seniority_start, year)
    for min_years, days in SENIORITY_TABLE:
        if years >= min_years:
            return days * HOURS_PER_DAY
    return 0
