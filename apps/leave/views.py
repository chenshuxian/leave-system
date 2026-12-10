from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.calendar.worktime import format_hours

from .forms import LeaveApplicationForm
from .models import LeaveRequest
from .services import balance_rows, eligible_leave_types
from .submission import SubmissionError, submit_request


@login_required
def my_balances(request):
    year = timezone.localdate().year
    rows = balance_rows(request.user, year)
    for row in rows:
        for key in ("balance", "shared"):
            bal = row[key]
            row[f"{key}_text"] = format_hours(bal.remaining_hours) if bal else None
        bal = row["balance"]
        row["total_text"] = format_hours(bal.total_hours) if bal else None
        row["pct"] = round(100 * bal.remaining_hours / bal.total_hours) if bal and bal.total_hours else 0
    return render(request, "leave/my_balances.html", {"rows": rows, "year": year})


@login_required
def apply(request):
    year = timezone.localdate().year
    types = eligible_leave_types(request.user, year)
    form = LeaveApplicationForm(
        request.POST or None, request.FILES or None, applicant=request.user, leave_types=types
    )
    errors = []
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            req = submit_request(
                request.user,
                d["leave_type"],
                d["start"],
                d["end"],
                d["substitute"],
                d["reason"],
                d["attachments"],
            )
        except SubmissionError as exc:
            errors = exc.errors
        else:
            messages.success(
                request, f"假單已送出，共 {format_hours(req.hours)}，等待代理人 {req.substitute.name} 核定。"
            )
            return redirect("leave:detail", pk=req.pk)
    rows = balance_rows(request.user, year)
    remaining = {
        r["type"].pk: format_hours(r["balance"].remaining_hours) for r in rows if r["balance"] is not None
    }
    return render(
        request, "leave/apply.html", {"form": form, "errors": errors, "types": types, "remaining": remaining}
    )


@login_required
def my_requests(request):
    reqs = LeaveRequest.objects.filter(applicant=request.user).select_related("leave_type", "substitute")
    return render(request, "leave/my_requests.html", {"requests": reqs})


@login_required
def detail(request, pk):
    from apps.approval.views import detail as approval_detail

    return approval_detail(request, pk)
