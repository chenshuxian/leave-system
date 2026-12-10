import csv

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.permissions import role_required
from apps.calendar.worktime import format_hours
from apps.leave.models import LeaveRequest, LeaveType, QuotaKind
from apps.leave.services import ensure_balances

from .forms import RequestFilterForm

VIEW_ROLES = (Role.HR, Role.DIRECTOR, Role.DEPUTY, Role.ADMIN)


def _csv_response(filename: str) -> tuple[HttpResponse, csv.writer]:
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{filename}"
    resp.write("﻿")  # BOM：讓 Excel 正確辨識 UTF-8 中文
    return resp, csv.writer(resp)


def _safe(value) -> str:
    """避免 CSV 公式注入：以 = + - @ 或定位、換行字元開頭的文字前面加單引號。"""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _local(dt) -> str:
    return timezone.localtime(dt).strftime("%Y-%m-%d %H:%M") if dt else ""


@role_required(*VIEW_ROLES)
def requests_report(request):
    form = RequestFilterForm(request.GET or None)
    qs = LeaveRequest.objects.select_related("applicant", "leave_type", "substitute").order_by("start")
    if form.is_bound and form.is_valid():
        qs = form.apply(qs)
    elif form.is_bound:
        qs = qs.none()

    if request.GET.get("export") == "csv" and (not form.is_bound or form.is_valid()):
        stamp = timezone.localdate().strftime("%Y%m%d")
        resp, w = _csv_response(f"%E8%AB%8B%E5%81%87%E6%98%8E%E7%B4%B0_{stamp}.csv")
        w.writerow(
            [
                "員工編號",
                "姓名",
                "單位",
                "假別",
                "開始",
                "結束",
                "時數",
                "日數",
                "代理人",
                "狀態",
                "事由",
                "送出時間",
            ]
        )
        for r in qs:
            w.writerow(
                [
                    _safe(r.applicant.username),
                    _safe(r.applicant.name),
                    _safe(r.applicant.department),
                    _safe(r.leave_type.name),
                    _local(r.start),
                    _local(r.end),
                    r.hours,
                    round(r.hours / 8, 3),
                    _safe(r.substitute.name),
                    r.get_status_display(),
                    _safe(r.reason),
                    _local(r.submitted_at),
                ]
            )
        return resp

    total_hours = sum(r.hours for r in qs)
    return render(
        request,
        "reports/requests.html",
        {"form": form, "requests": qs, "total_text": format_hours(total_hours), "count": len(qs)},
    )


@role_required(*VIEW_ROLES)
def balances_report(request):
    try:
        year = int(request.GET.get("year") or timezone.localdate().year)
    except ValueError:
        year = timezone.localdate().year
    types = list(
        LeaveType.objects.filter(is_active=True, quota_kind__in=[QuotaKind.ANNUAL, QuotaKind.SENIORITY])
    )
    rows = []
    for emp in get_user_model().objects.filter(is_active=True).order_by("username"):
        bals = ensure_balances(emp, year)
        rows.append({"employee": emp, "cells": [bals.get(t.code) for t in types]})

    if request.GET.get("export") == "csv":
        resp, w = _csv_response(f"%E5%81%87%E5%88%A5%E9%A4%98%E9%A1%8D_{year}.csv")
        header = ["員工編號", "姓名", "單位"]
        for t in types:
            header += [f"{t.name}額度(時)", f"{t.name}已用(時)", f"{t.name}簽核中(時)", f"{t.name}剩餘(時)"]
        w.writerow(header)
        for row in rows:
            e = row["employee"]
            line = [_safe(e.username), _safe(e.name), _safe(e.department)]
            for b in row["cells"]:
                line += (
                    [b.total_hours, b.used_hours, b.reserved_hours, b.remaining_hours]
                    if b
                    else ["", "", "", ""]
                )
            w.writerow(line)
        return resp

    return render(request, "reports/balances.html", {"rows": rows, "types": types, "year": year})
