"""各假別的特殊規則（規格第 4 節）。函式都回傳中文錯誤清單。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db.models import Sum
from django.utils import timezone

from apps.calendar.worktime import HOURS_PER_DAY, format_hours

from .models import BEREAVEMENT_DAYS, LeaveBalance, LeaveRequest, LeaveType, ProofRule
from .services import ensure_balances

D = HOURS_PER_DAY
MENSTRUAL_FREE_HOURS = 3 * D  # 生理假全年 3 日內不併入病假
MATERNITY_BEFORE_BIRTH_MAX = 12 * D
EXTENDED_SICK_MAX_HOURS_IN_2_YEARS = 365 * D
EXTENDED_SICK_PREREQUISITES = ("sick", "personal", "annual")


@dataclass
class RequestInput:
    applicant: object
    leave_type: LeaveType
    start: datetime  # 當地時間（不帶時區）
    end: datetime
    hours: int
    event_date: date | None = None
    relation: str = ""
    pregnancy_weeks: int | None = None
    attachment_count: int = 0
    exclude_pk: int | None = None


def _active(r: RequestInput, code: str | None = None):
    qs = LeaveRequest.objects.active().filter(
        applicant=r.applicant, leave_type__code=code or r.leave_type.code
    )
    if r.exclude_pk:
        qs = qs.exclude(pk=r.exclude_pk)
    return qs


def _sum(qs) -> int:
    return qs.aggregate(total=Sum("hours"))["total"] or 0


# --- 額度保留計畫 ---------------------------------------------------------


def plan_reservations(r: RequestInput) -> list[tuple[LeaveBalance, int]]:
    """這張假單要從哪些年度餘額保留多少時數。"""
    lt = r.leave_type
    year = r.start.year
    if lt.code == "menstrual":
        used = _sum(_active(r).filter(start__year=year))
        free = max(0, MENSTRUAL_FREE_HOURS - used)
        overflow = max(0, r.hours - free)
        return [(ensure_balances(r.applicant, year)["sick"], overflow)] if overflow else []
    plan = []
    if lt.has_yearly_balance or (lt.parent and lt.parent.has_yearly_balance):
        balances = ensure_balances(r.applicant, year)
        if lt.has_yearly_balance:
            plan.append((balances[lt.code], r.hours))
        if lt.parent and lt.parent.code in balances:
            plan.append((balances[lt.parent.code], r.hours))
    return plan


def check_balances(r: RequestInput) -> list[str]:
    errors = []
    for bal, hours in plan_reservations(r):
        if hours > bal.remaining_hours:
            errors.append(
                f"{bal.leave_type.name}剩餘 {format_hours(bal.remaining_hours)}，不足 {format_hours(hours)}。"
            )
    return errors


# --- 證明文件 -------------------------------------------------------------


def check_proof(r: RequestInput) -> list[str]:
    lt = r.leave_type
    needs = lt.proof_rule == ProofRule.ALWAYS or (
        lt.proof_rule == ProofRule.OVER_HOURS
        and lt.proof_threshold_hours
        and r.hours >= lt.proof_threshold_hours
    )
    if needs and r.attachment_count == 0:
        if lt.proof_rule == ProofRule.OVER_HOURS:
            return [f"{lt.name}達 {format_hours(lt.proof_threshold_hours)}以上須上傳證明文件。"]
        return [f"{lt.name}須上傳證明文件。"]
    return []


# --- 各假別 ---------------------------------------------------------------


def _need_event_date(r: RequestInput, label: str) -> list[str]:
    return [] if r.event_date else [f"請填寫{label}。"]


def _event_cap(r: RequestInput, cap_hours: int, label: str = "") -> list[str]:
    used = _sum(
        _active(r).filter(event_date=r.event_date, **({"relation": r.relation} if r.relation else {}))
    )
    if used + r.hours > cap_hours:
        left = max(0, cap_hours - used)
        name = label or r.leave_type.name
        return [
            f"{name}此事由共 {format_hours(cap_hours)}，"
            f"已申請 {format_hours(used)}，剩 {format_hours(left)}。"
        ]
    return []


def check_menstrual(r: RequestInput) -> list[str]:
    if (r.start.year, r.start.month) != (r.end.year, r.end.month):
        return ["生理假不可跨月申請。"]
    used = _sum(_active(r).filter(start__year=r.start.year, start__month=r.start.month))
    quota = r.leave_type.quota_hours or D
    if used + r.hours > quota:
        return [f"生理假每月 {format_hours(quota)}，本月已申請 {format_hours(used)}。"]
    return []


def check_marriage(r: RequestInput) -> list[str]:
    errors = _need_event_date(r, "結婚日")
    if errors:
        return errors
    earliest = r.event_date - timedelta(days=10)
    latest = _add_months(r.event_date, 3)
    if r.start.date() < earliest or r.end.date() > latest:
        errors.append(f"婚假應於結婚前 10 日起 3 個月內請畢（{earliest:%Y-%m-%d} 至 {latest:%Y-%m-%d}）。")
    return errors + _event_cap(r, r.leave_type.quota_hours or 14 * D)


def check_bereavement(r: RequestInput) -> list[str]:
    errors = []
    if not r.relation:
        errors.append("請選擇喪假親屬關係。")
    errors += _need_event_date(r, "死亡日期")
    if errors:
        return errors
    latest = r.event_date + timedelta(days=99)
    if r.start.date() < r.event_date or r.end.date() > latest:
        errors.append(f"喪假應於死亡日起 100 日內請畢（{r.event_date:%Y-%m-%d} 至 {latest:%Y-%m-%d}）。")
    return errors + _event_cap(r, BEREAVEMENT_DAYS[r.relation] * D)


def check_prenatal(r: RequestInput) -> list[str]:
    errors = _need_event_date(r, "預產期或分娩日")
    if errors:
        return errors
    if r.end.date() > r.event_date:
        errors.append("產前假不得保留至分娩後。")
    return errors + _event_cap(r, r.leave_type.quota_hours or 8 * D)


def check_maternity(r: RequestInput) -> list[str]:
    errors = _need_event_date(r, "預產期或分娩日")
    if errors:
        return errors
    same_event = _active(r).filter(event_date=r.event_date)
    if r.start.date() < r.event_date:
        if r.end.date() >= r.event_date:
            errors.append("分娩前先請的娩假須在分娩日前結束，分娩後的部分請另一張假單一次請畢。")
        before = _sum(same_event.filter(start__date__lt=r.event_date))
        if before + r.hours > MATERNITY_BEFORE_BIRTH_MAX:
            errors.append(f"分娩前最多先請娩假 {format_hours(MATERNITY_BEFORE_BIRTH_MAX)}。")
    elif same_event.filter(start__date__gte=r.event_date).exists():
        errors.append("分娩後的娩假應一次請畢，已有分娩後的娩假假單。")
    return errors + _event_cap(r, r.leave_type.quota_hours or 42 * D)


def miscarriage_quota_hours(weeks: int) -> int:
    if weeks >= 20:
        return 42 * D
    if weeks >= 12:
        return 21 * D
    return 14 * D


def check_miscarriage(r: RequestInput) -> list[str]:
    errors = []
    if r.pregnancy_weeks is None:
        errors.append("請填寫懷孕週數。")
    errors += _need_event_date(r, "流產日期")
    if errors:
        return errors
    if _active(r).filter(event_date=r.event_date).exists():
        return ["流產假應一次請畢，此事由已有假單。"]
    quota = miscarriage_quota_hours(r.pregnancy_weeks)
    if r.hours > quota:
        errors.append(f"懷孕 {r.pregnancy_weeks} 週的流產假為 {format_hours(quota)}。")
    return errors


def check_paternity(r: RequestInput) -> list[str]:
    errors = _need_event_date(r, "預產期或分娩日")
    return errors or _event_cap(r, r.leave_type.quota_hours or 7 * D)


def check_extended_sick(r: RequestInput) -> list[str]:
    errors = []
    balances = ensure_balances(r.applicant, r.start.year)
    left = [
        balances[c] for c in EXTENDED_SICK_PREREQUISITES if c in balances and balances[c].remaining_hours > 0
    ]
    if left:
        names = "、".join(f"{b.leave_type.name}（剩 {format_hours(b.remaining_hours)}）" for b in left)
        errors.append(f"延長病假須先請畢其他假別：{names}。")
    since = timezone.make_aware(r.start - timedelta(days=730))
    used = _sum(_active(r).filter(start__gte=since))
    if used + r.hours > EXTENDED_SICK_MAX_HOURS_IN_2_YEARS:
        errors.append("延長病假二年內合計不得超過一年。")
    return errors


SPECIAL_CHECKS = {
    "menstrual": check_menstrual,
    "marriage": check_marriage,
    "bereavement": check_bereavement,
    "prenatal": check_prenatal,
    "maternity": check_maternity,
    "miscarriage": check_miscarriage,
    "paternity": check_paternity,
    "extended_sick": check_extended_sick,
}


def check_special(r: RequestInput) -> list[str]:
    check = SPECIAL_CHECKS.get(r.leave_type.code)
    errors = check(r) if check else []
    return errors + check_proof(r)


def _add_months(d: date, months: int) -> date:
    import calendar

    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))
