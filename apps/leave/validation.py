"""送出假單時的系統檢核（規格第 3 節）。回傳中文錯誤清單，空清單代表通過。"""

from __future__ import annotations

from datetime import datetime

from django.utils import timezone

from apps.calendar.services import load_calendar
from apps.calendar.worktime import LeaveTimeError, compute_leave_hours, format_hours

from .models import LeaveBalance, LeaveRequest, LeaveType, QuotaKind
from .services import ensure_balances, quota_for

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


def _local_naive(dt: datetime) -> datetime:
    return timezone.localtime(dt).replace(tzinfo=None) if timezone.is_aware(dt) else dt


def compute_hours(leave_type: LeaveType, start: datetime, end: datetime) -> int:
    s, e = _local_naive(start), _local_naive(end)
    cal = load_calendar(s.date(), e.date())
    return compute_leave_hours(s, e, cal, skip_non_workdays=leave_type.skip_non_workdays)


def check_time_and_hours(leave_type, start, end) -> tuple[int | None, list[str]]:
    try:
        hours = compute_hours(leave_type, start, end)
    except LeaveTimeError as exc:
        return None, [str(exc)]
    if hours == 0:
        return None, ["所選期間沒有上班時數。"]
    if not leave_type.allow_hourly and hours % 8:
        return hours, [f"{leave_type.name}須以日為單位申請。"]
    return hours, []


def check_overlap(applicant, start, end, exclude_pk=None) -> list[str]:
    qs = LeaveRequest.objects.active().overlapping(start, end).filter(applicant=applicant)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if qs.exists():
        return ["這段時間與您已申請的假單重疊。"]
    return []


def check_substitute(applicant, substitute, start, end) -> list[str]:
    errors = []
    if substitute is None:
        return ["請選擇代理人。"]
    if substitute.pk == applicant.pk:
        errors.append("代理人不能是自己。")
    elif not substitute.is_active:
        errors.append("代理人帳號已停用。")
    elif LeaveRequest.objects.active().overlapping(start, end).filter(applicant=substitute).exists():
        errors.append(f"代理人 {substitute.name} 在這段時間也請假，請改選其他代理人。")
    return errors


def balances_to_reserve(applicant, leave_type: LeaveType, year: int) -> list[LeaveBalance]:
    """送出時要保留時數的餘額列：本身有年度額度者扣本身，併入其他假別者也扣上層。"""
    if not leave_type.has_yearly_balance and not (leave_type.parent and leave_type.parent.has_yearly_balance):
        return []
    balances = ensure_balances(applicant, year)
    rows = []
    if leave_type.has_yearly_balance:
        rows.append(balances[leave_type.code])
    if leave_type.parent and leave_type.parent.code in balances:
        rows.append(balances[leave_type.parent.code])
    return rows


def check_balance(applicant, leave_type, hours, year) -> list[str]:
    errors = []
    for bal in balances_to_reserve(applicant, leave_type, year):
        if hours > bal.remaining_hours:
            errors.append(
                f"{bal.leave_type.name}剩餘 {format_hours(bal.remaining_hours)}，不足 {format_hours(hours)}。"
            )
    if (
        leave_type.quota_kind == QuotaKind.PER_EVENT
        and leave_type.quota_hours
        and hours > leave_type.quota_hours
    ):
        errors.append(f"{leave_type.name}每次最多 {format_hours(leave_type.quota_hours)}。")
    return errors


def check_eligibility(applicant, leave_type, year) -> list[str]:
    if not leave_type.is_active:
        return [f"{leave_type.name}目前未開放申請。"]
    if leave_type.gender and leave_type.gender != applicant.gender:
        return [f"{leave_type.name}不符合申請資格。"]
    if leave_type.quota_kind == QuotaKind.SENIORITY and quota_for(applicant, leave_type, year) == 0:
        return [f"您今年尚未具備{leave_type.name}資格（年資未滿）。"]
    return []


def check_attachment_files(files) -> list[str]:
    errors = []
    for f in files:
        name = f.name.lower()
        if not any(name.endswith(ext) for ext in ALLOWED_EXTENSIONS):
            errors.append(f"附件「{f.name}」格式不支援，只接受 PDF、JPG、PNG。")
        elif f.size > MAX_ATTACHMENT_BYTES:
            errors.append(f"附件「{f.name}」超過 10 MB。")
    return errors


def validate_request(applicant, leave_type, start, end, substitute, files=()) -> tuple[int | None, list[str]]:
    """執行全部基本檢核。回傳（時數, 錯誤清單）。"""
    hours, errors = check_time_and_hours(leave_type, start, end)
    if hours is None:
        return None, errors
    year = _local_naive(start).year
    errors += check_eligibility(applicant, leave_type, year)
    if _local_naive(end).year != year:
        errors.append("請假期間不可跨年度，請分成兩張假單。")
    errors += check_overlap(applicant, start, end)
    errors += check_substitute(applicant, substitute, start, end)
    errors += check_balance(applicant, leave_type, hours, year)
    errors += check_attachment_files(files)
    return hours, errors
