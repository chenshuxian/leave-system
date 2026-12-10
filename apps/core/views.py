from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


@login_required
def home(request):
    return render(request, "core/home.html")


def healthz(request):
    """供 Docker 健康檢查使用。"""
    return JsonResponse({"status": "ok"})
