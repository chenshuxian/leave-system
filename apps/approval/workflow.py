"""簽核狀態機（規格第 3 節）。

待代理人核定 → 待人事確認 → 待總幹事核可 → 已核准
任一關可退回（結束）；核准前申請人可撤回。
人事本人請假時，人事確認由副總代簽；總幹事本人請假時，總幹事核可由副總代簽。
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q

from apps.accounts.models import Role
from apps.leave.models import PENDING_STATUSES, LeaveBalance, LeaveRequest, RequestStatus
from apps.notifications.emails import notify_pending, notify_result

from .models import Action, ApprovalStep, Stage

NEXT_STATUS = {
    RequestStatus.PENDING_SUBSTITUTE: RequestStatus.PENDING_HR,
    RequestStatus.PENDING_HR: RequestStatus.PENDING_DIRECTOR,
    RequestStatus.PENDING_DIRECTOR: RequestStatus.APPROVED,
}
STAGE_OF = {
    RequestStatus.PENDING_SUBSTITUTE: Stage.SUBSTITUTE,
    RequestStatus.PENDING_HR: Stage.HR,
    RequestStatus.PENDING_DIRECTOR: Stage.DIRECTOR,
}
STAGE_ROLE = {Stage.HR: Role.HR, Stage.DIRECTOR: Role.DIRECTOR}


class WorkflowError(Exception):
    pass


def _with_role(role):
    return get_user_model().objects.filter(is_active=True, roles__role=role).distinct()


def is_delegated(req: LeaveRequest, stage: str) -> bool:
    """這一關是否因申請人本身就是該關負責人而改由副總代簽。"""
    role = STAGE_ROLE.get(stage)
    return bool(role) and req.applicant.has_role(role)


def approvers_for(req: LeaveRequest):
    """目前這一關可以簽核的人（不含申請人本人）。"""
    stage = STAGE_OF.get(req.status)
    User = get_user_model()
    if stage is None:
        return User.objects.none()
    if stage == Stage.SUBSTITUTE:
        qs = User.objects.filter(pk=req.substitute_id, is_active=True)
    elif is_delegated(req, stage):
        qs = _with_role(Role.DEPUTY)
    else:
        qs = _with_role(STAGE_ROLE[stage])
    return qs.exclude(pk=req.applicant_id)


def can_act(user, req: LeaveRequest) -> bool:
    return approvers_for(req).filter(pk=user.pk).exists()


def pending_for(user):
    """等待 user 簽核的假單。"""
    q = Q(status=RequestStatus.PENDING_SUBSTITUTE, substitute=user)
    if user.has_role(Role.HR):
        q |= Q(status=RequestStatus.PENDING_HR) & ~Q(applicant__roles__role=Role.HR)
    if user.has_role(Role.DIRECTOR):
        q |= Q(status=RequestStatus.PENDING_DIRECTOR) & ~Q(applicant__roles__role=Role.DIRECTOR)
    if user.has_role(Role.DEPUTY):
        q |= Q(status=RequestStatus.PENDING_HR, applicant__roles__role=Role.HR)
        q |= Q(status=RequestStatus.PENDING_DIRECTOR, applicant__roles__role=Role.DIRECTOR)
    return (
        LeaveRequest.objects.filter(q)
        .exclude(applicant=user)
        .distinct()
        .select_related("applicant", "leave_type", "substitute")
        .order_by("submitted_at")
    )


def _lock(req: LeaveRequest) -> LeaveRequest:
    return LeaveRequest.objects.select_for_update().select_related("applicant").get(pk=req.pk)


def _commit_reservations(req: LeaveRequest) -> None:
    for r in req.reservations.all():
        LeaveBalance.objects.filter(pk=r.balance_id).update(
            reserved_hours=F("reserved_hours") - r.hours, used_hours=F("used_hours") + r.hours
        )


def _release_reservations(req: LeaveRequest) -> None:
    for r in req.reservations.all():
        LeaveBalance.objects.filter(pk=r.balance_id).update(reserved_hours=F("reserved_hours") - r.hours)


def record_submit(req: LeaveRequest) -> None:
    ApprovalStep.objects.create(request=req, stage=Stage.APPLICANT, actor=req.applicant, action=Action.SUBMIT)


@transaction.atomic
def approve(req: LeaveRequest, user, comment: str = "") -> LeaveRequest:
    req = _lock(req)
    if req.status not in PENDING_STATUSES:
        raise WorkflowError("這張假單已不在簽核中。")
    if not can_act(user, req):
        raise WorkflowError("您不是這一關的簽核人。")
    stage = STAGE_OF[req.status]
    ApprovalStep.objects.create(
        request=req,
        stage=stage,
        actor=user,
        action=Action.APPROVE,
        comment=comment,
        on_behalf=is_delegated(req, stage),
    )
    req.status = NEXT_STATUS[req.status]
    req.save(update_fields=["status"])
    if req.status == RequestStatus.APPROVED:
        _commit_reservations(req)
        notify_result(req)
    else:
        notify_pending(req)
    return req


@transaction.atomic
def reject(req: LeaveRequest, user, comment: str) -> LeaveRequest:
    if not comment.strip():
        raise WorkflowError("退回時請填寫原因。")
    req = _lock(req)
    if req.status not in PENDING_STATUSES:
        raise WorkflowError("這張假單已不在簽核中。")
    if not can_act(user, req):
        raise WorkflowError("您不是這一關的簽核人。")
    stage = STAGE_OF[req.status]
    ApprovalStep.objects.create(
        request=req,
        stage=stage,
        actor=user,
        action=Action.REJECT,
        comment=comment,
        on_behalf=is_delegated(req, stage),
    )
    req.status = RequestStatus.REJECTED
    req.save(update_fields=["status"])
    _release_reservations(req)
    notify_result(req)
    return req


@transaction.atomic
def withdraw(req: LeaveRequest, user, comment: str = "") -> LeaveRequest:
    req = _lock(req)
    if req.applicant_id != user.pk:
        raise WorkflowError("只有申請人可以撤回。")
    if req.status not in PENDING_STATUSES:
        raise WorkflowError("已完成簽核的假單不能撤回，請洽人事辦理銷假。")
    ApprovalStep.objects.create(
        request=req, stage=Stage.APPLICANT, actor=user, action=Action.WITHDRAW, comment=comment
    )
    req.status = RequestStatus.WITHDRAWN
    req.save(update_fields=["status"])
    _release_reservations(req)
    return req


def double_signers(req: LeaveRequest) -> set[int]:
    """同一人簽了兩關以上（例如副總同時是代理人又代簽）的人員 id，供畫面標示。"""
    seen: dict[int, int] = {}
    for step in req.steps.filter(action=Action.APPROVE):
        seen[step.actor_id] = seen.get(step.actor_id, 0) + 1
    return {actor for actor, n in seen.items() if n > 1}
