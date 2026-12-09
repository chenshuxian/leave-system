"""Email 通知。寄信失敗只記錄錯誤，不影響請假與簽核本身。"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse

from apps.calendar.worktime import format_hours

logger = logging.getLogger(__name__)


def site_url(path: str = "/") -> str:
    return settings.SITE_URL.rstrip("/") + path


def _send(to: list[str], subject: str, template: str, context: dict) -> bool:
    to = [addr for addr in to if addr]
    if not to:
        return False
    body = render_to_string(f"emails/{template}.txt", {**context, "site_url": site_url()})
    try:
        send_mail(f"[請假系統] {subject}", body, settings.DEFAULT_FROM_EMAIL, to)
    except Exception:  # 寄信伺服器問題不應中斷業務流程
        logger.exception("寄送 Email 失敗：%s → %s", subject, to)
        return False
    return True


def send_account_created(employee, temp_password: str) -> bool:
    return _send(
        [employee.email],
        "您的帳號已建立",
        "account_created",
        {
            "employee": employee,
            "temp_password": temp_password,
            "login_url": site_url(reverse("accounts:login")),
        },
    )


def send_password_reset(employee, temp_password: str) -> bool:
    return _send(
        [employee.email],
        "您的密碼已重設",
        "password_reset",
        {
            "employee": employee,
            "temp_password": temp_password,
            "login_url": site_url(reverse("accounts:login")),
        },
    )


def _request_context(req) -> dict:
    return {
        "req": req,
        "hours_text": format_hours(req.hours),
        "detail_url": site_url(reverse("leave:detail", args=[req.pk])),
    }


def notify_pending(req) -> None:
    """通知目前這一關的簽核人（交易成功後才寄）。"""
    from apps.approval.workflow import approvers_for

    def _go():
        to = [u.email for u in approvers_for(req)]
        _send(to, f"待您處理：{req.applicant.name} 的{req.leave_type.name}", "pending", _request_context(req))

    transaction.on_commit(_go)


def notify_result(req) -> None:
    """通知申請人核准或退回結果（交易成功後才寄）。"""

    def _go():
        last = req.steps.order_by("-id").first()
        ctx = {**_request_context(req), "last_step": last}
        _send([req.applicant.email], f"假單{req.get_status_display()}：{req.leave_type.name}", "result", ctx)

    transaction.on_commit(_go)
