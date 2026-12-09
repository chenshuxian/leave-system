from __future__ import annotations

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Attachment, BalanceReservation, LeaveBalance, LeaveRequest, RequestStatus
from .services import ensure_balances
from .special_rules import plan_reservations
from .validation import build_input, validate_request


class SubmissionError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("；".join(errors))
        self.errors = errors


@transaction.atomic
def submit_request(
    applicant, leave_type, start, end, substitute, reason, files=(), extra=None
) -> LeaveRequest:
    """檢核並送出假單：建立假單、存附件、保留額度。檢核不過拋出 SubmissionError。"""
    extra = extra or {}
    # 先鎖住此人該年度的全部餘額列，避免同時送出兩張假單造成超扣
    year = timezone.localtime(start).year
    ensure_balances(applicant, year)
    list(LeaveBalance.objects.select_for_update().filter(employee=applicant, year=year))

    hours, errors = validate_request(applicant, leave_type, start, end, substitute, files, extra)
    if errors:
        raise SubmissionError(errors)

    # 額度計畫要在建立假單前算，否則生理假會把這張假單本身算進已用時數
    plan = plan_reservations(build_input(applicant, leave_type, start, end, hours, extra))
    req = LeaveRequest.objects.create(
        applicant=applicant,
        leave_type=leave_type,
        start=start,
        end=end,
        hours=hours,
        reason=reason,
        substitute=substitute,
        event_date=extra.get("event_date"),
        relation=extra.get("relation") or "",
        pregnancy_weeks=extra.get("pregnancy_weeks"),
        status=RequestStatus.PENDING_SUBSTITUTE,
        submitted_at=timezone.now(),
    )
    for f in files:
        Attachment.objects.create(request=req, file=f, original_name=f.name[:200])
    for bal, h in plan:
        BalanceReservation.objects.create(request=req, balance=bal, hours=h)
        LeaveBalance.objects.filter(pk=bal.pk).update(reserved_hours=F("reserved_hours") + h)
    from apps.approval.workflow import record_submit

    record_submit(req)
    from apps.notifications.emails import notify_pending

    notify_pending(req)
    return req
