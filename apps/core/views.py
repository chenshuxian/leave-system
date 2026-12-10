from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


@login_required
def home(request):
    from apps.accounts.models import Role
    from apps.approval.workflow import pending_for

    user = request.user
    ctx = {"pending_count": pending_for(user).count()}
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
