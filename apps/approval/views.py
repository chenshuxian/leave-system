from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Role
from apps.calendar.worktime import format_hours
from apps.leave.models import Attachment, LeaveRequest

from .workflow import WorkflowError, approve, can_act, double_signers, pending_for, reject, withdraw


def can_view(user, req: LeaveRequest) -> bool:
    if user.is_superuser or user.pk in (req.applicant_id, req.substitute_id):
        return True
    if any(user.has_role(r) for r in (Role.HR, Role.DIRECTOR, Role.DEPUTY)):
        return True
    return can_act(user, req)


def _get_viewable(request, pk) -> LeaveRequest:
    req = get_object_or_404(
        LeaveRequest.objects.select_related("leave_type", "substitute", "applicant").prefetch_related(
            "attachments", "steps__actor"
        ),
        pk=pk,
    )
    if not can_view(request.user, req):
        raise Http404
    return req


@login_required
def inbox(request):
    return render(request, "approval/inbox.html", {"requests": pending_for(request.user)})


def _flow(req: LeaveRequest, steps) -> list[dict]:
    """詳情頁上方的四格簽核章：每關的狀態與簽核人。"""
    from .models import Action, Stage
    from .workflow import STAGE_OF, is_delegated

    current = STAGE_OF.get(req.status)
    flow = []
    for stage, label in Stage.choices:
        done = [
            s
            for s in steps
            if s.stage == stage and s.action in (Action.SUBMIT, Action.APPROVE, Action.REJECT)
        ]
        last = done[-1] if done else None
        if stage == Stage.APPLICANT:
            label = "申請人送出"
        if last and last.action == Action.REJECT:
            state, mark = "rejected", "退回"
        elif last:
            state, mark = "done", last.actor.name[-2:] if last.actor.name else "核"
        elif stage == current:
            state, mark = "current", "待簽"
        else:
            state, mark = "", "未到"
        if last:
            who = last.actor.name
        elif stage == Stage.SUBSTITUTE:
            who = req.substitute.name
        elif is_delegated(req, stage):
            who = "由副總代簽"
        else:
            who = ""
        flow.append({"label": label, "state": state, "mark": mark, "who": who})
    return flow


@login_required
def detail(request, pk):
    req = _get_viewable(request, pk)
    doubles = double_signers(req)
    steps = list(req.steps.all())
    return render(
        request,
        "approval/detail.html",
        {
            "req": req,
            "hours_text": format_hours(req.hours),
            "steps": steps,
            "flow": _flow(req, steps),
            "doubles": doubles,
            "can_act": can_act(request.user, req),
            "can_withdraw": req.applicant_id == request.user.pk and req.status.startswith("pending"),
        },
    )


@require_POST
@login_required
def act(request, pk):
    req = _get_viewable(request, pk)
    action = request.POST.get("action")
    comment = request.POST.get("comment", "").strip()
    try:
        if action == "approve":
            req = approve(req, request.user, comment)
            messages.success(request, f"已核可，假單目前狀態：{req.get_status_display()}。")
        elif action == "reject":
            reject(req, request.user, comment)
            messages.success(request, "已退回假單。")
        elif action == "withdraw":
            withdraw(req, request.user, comment)
            messages.success(request, "已撤回假單，保留的時數已釋放。")
        else:
            raise WorkflowError("不明的動作。")
    except WorkflowError as exc:
        messages.error(request, str(exc))
    return redirect("leave:detail", pk=req.pk)


@login_required
def attachment(request, pk):
    att = get_object_or_404(Attachment.objects.select_related("request"), pk=pk)
    if not can_view(request.user, att.request):
        raise Http404
    return FileResponse(att.file.open("rb"), as_attachment=True, filename=att.original_name)
