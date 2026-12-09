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


@login_required
def detail(request, pk):
    req = _get_viewable(request, pk)
    doubles = double_signers(req)
    return render(
        request,
        "approval/detail.html",
        {
            "req": req,
            "hours_text": format_hours(req.hours),
            "steps": req.steps.all(),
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
