from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


@login_required
def home(request):
    from django.utils import timezone

    from apps.accounts.models import Role
    from apps.approval.workflow import pending_for
    from apps.calendar.worktime import format_hours
    from apps.leave.models import LeaveRequest
    from apps.leave.services import balance_rows

    user = request.user
    year = timezone.localdate().year
    balances = []
    for row in balance_rows(user, year):
        bal = row["balance"]
        if bal and not row["type"].parent and bal.total_hours:
            balances.append(
                {
                    "name": row["type"].name,
                    "remaining": format_hours(bal.remaining_hours),
                    "total": format_hours(bal.total_hours),
                    "pct": round(100 * bal.remaining_hours / bal.total_hours),
                }
            )
    ctx = {
        "pending_count": pending_for(user).count(),
        "year": year,
        "balances": balances,
        "recent": LeaveRequest.objects.filter(applicant=user)
        .select_related("leave_type", "substitute")
        .order_by("-submitted_at")[:5],
    }
    if user.is_hr or user.is_superuser:
        ctx["missing_roles"] = [
            label
            for role, label in ((Role.DIRECTOR, "總幹事"), (Role.DEPUTY, "副總"), (Role.HR, "人事"))
            if not user.__class__.objects.filter(is_active=True, roles__role=role).exists()
        ]
    return render(request, "core/home.html", ctx)


def healthz(request):
    """供 Docker 健康檢查使用。"""
    return JsonResponse({"status": "ok"})
