from __future__ import annotations

from django.db import transaction

from .models import LeaveBalance, LeaveType, QuotaKind
from .rules import annual_leave_hours


def seniority_start_of(employee):
    return employee.seniority_start_date or employee.hire_date


def quota_for(employee, leave_type: LeaveType, year: int) -> int:
    if leave_type.quota_kind == QuotaKind.SENIORITY:
        return annual_leave_hours(seniority_start_of(employee), year)
    return leave_type.quota_hours or 0


def eligible_leave_types(employee, year: int) -> list[LeaveType]:
    """職員在該年度可以申請的假別（依性別、休假年資篩選）。"""
    result = []
    for lt in LeaveType.objects.filter(is_active=True).select_related("parent"):
        if lt.gender and lt.gender != employee.gender:
            continue
        if lt.quota_kind == QuotaKind.SENIORITY and quota_for(employee, lt, year) == 0:
            continue
        result.append(lt)
    return result


@transaction.atomic
def ensure_balances(employee, year: int) -> dict[str, LeaveBalance]:
    """建立或更新該年度每個有年度額度的假別餘額；人事手動設定者不重算。回傳 {代碼: 餘額}。"""
    balances = {}
    yearly_types = LeaveType.objects.filter(
        is_active=True, quota_kind__in=[QuotaKind.ANNUAL, QuotaKind.SENIORITY]
    )
    for lt in yearly_types:
        quota = quota_for(employee, lt, year)
        bal, created = LeaveBalance.objects.select_for_update().get_or_create(
            employee=employee, year=year, leave_type=lt, defaults={"quota_hours": quota}
        )
        if not created and not bal.manual_override and bal.quota_hours != quota:
            bal.quota_hours = quota
            bal.save(update_fields=["quota_hours", "updated_at"])
        balances[lt.code] = bal
    return balances


def balance_rows(employee, year: int) -> list[dict]:
    """「我的假別」頁面用：可申請假別與其剩餘時數。"""
    balances = ensure_balances(employee, year)
    rows = []
    for lt in eligible_leave_types(employee, year):
        own = balances.get(lt.code)
        shared = balances.get(lt.parent.code) if lt.parent else None
        rows.append({"type": lt, "balance": own, "shared": shared})
    return rows
