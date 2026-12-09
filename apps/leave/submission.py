from __future__ import annotations

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Attachment, LeaveBalance, LeaveRequest, RequestStatus
from .validation import balances_to_reserve, validate_request


class SubmissionError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("；".join(errors))
        self.errors = errors


@transaction.atomic
def submit_request(applicant, leave_type, start, end, substitute, reason, files=()) -> LeaveRequest:
    """檢核並送出假單：建立假單、存附件、保留額度。檢核不過拋出 SubmissionError。"""
    # 先鎖住此人的餘額列，避免同時送出兩張假單造成超扣
    year = timezone.localtime(start).year
    locked = balances_to_reserve(applicant, leave_type, year)
    LeaveBalance.objects.select_for_update().filter(pk__in=[b.pk for b in locked]).exists()

    hours, errors = validate_request(applicant, leave_type, start, end, substitute, files)
    if errors:
        raise SubmissionError(errors)

    req = LeaveRequest.objects.create(
        applicant=applicant,
        leave_type=leave_type,
        start=start,
        end=end,
        hours=hours,
        reason=reason,
        substitute=substitute,
        status=RequestStatus.PENDING_SUBSTITUTE,
        submitted_at=timezone.now(),
    )
    for f in files:
        Attachment.objects.create(request=req, file=f, original_name=f.name[:200])
    for bal in balances_to_reserve(applicant, leave_type, year):
        LeaveBalance.objects.filter(pk=bal.pk).update(reserved_hours=F("reserved_hours") + hours)
    return req
