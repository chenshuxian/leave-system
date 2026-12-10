from datetime import date

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.leave.models import LeaveType, RequestStatus
from tests.factories import make_employee
from tests.test_approval_views import act, apply_via_form

pytestmark = pytest.mark.django_db

REQ_URL = "reports:requests"
BAL_URL = "reports:balances"


@pytest.fixture
def org():
    hd = date(2020, 1, 2)
    return {
        "staff": make_employee("E001", "職員甲", hire_date=hd),
        "sub": make_employee("E002", "同事乙", hire_date=hd),
        "hr": make_employee("H001", "人事丁", roles=[Role.HR], hire_date=hd),
        "director": make_employee("D001", "總幹事戊", roles=[Role.DIRECTOR], hire_date=hd),
        "deputy": make_employee("V001", "副總己", roles=[Role.DEPUTY], hire_date=hd),
    }


def _csv(resp) -> str:
    return b"".join(resp.streaming_content).decode() if resp.streaming else resp.content.decode()


@pytest.mark.parametrize("url", [REQ_URL, BAL_URL])
def test_staff_forbidden(client, org, url):
    client.force_login(org["staff"])
    assert client.get(reverse(url)).status_code == 403


@pytest.mark.parametrize("who", ["hr", "director", "deputy"])
@pytest.mark.parametrize("url", [REQ_URL, BAL_URL])
def test_managers_allowed(client, org, who, url):
    client.force_login(org[who])
    assert client.get(reverse(url)).status_code == 200


def test_nav_link_only_for_managers(client, org):
    client.force_login(org["staff"])
    assert reverse(REQ_URL) not in client.get(reverse("core:home")).content.decode()
    client.force_login(org["hr"])
    assert reverse(REQ_URL) in client.get(reverse("core:home")).content.decode()


def test_filters(client, org):
    sick = apply_via_form(client, org["staff"], org["sub"])
    personal = apply_via_form(
        client,
        org["sub"],
        org["staff"],
        code="personal",
        start="2026-12-08T08:00",
        end="2026-12-08T12:00",
        reason="家事",
    )
    act(client, org["staff"], personal, "reject", "不行")
    client.force_login(org["hr"])
    url = reverse(REQ_URL)

    def rows(**params):
        html = client.get(url, params).content.decode()
        return html[html.index("<tbody>") : html.index("</tbody>")]

    body = rows()
    assert "病假" in body and "事假" in body

    body = rows(employee=org["staff"].pk)
    assert "病假" in body and "事假" not in body

    body = rows(leave_type=LeaveType.objects.get(code="personal").pk)
    assert "事假" in body and "病假" not in body

    body = rows(status=RequestStatus.REJECTED)
    assert "事假" in body and "病假" not in body

    body = rows(date_from="2026-12-08", date_to="2026-12-31")
    assert "事假" in body and "病假" not in body
    assert sick.pk


def test_invalid_range_shows_error(client, org):
    apply_via_form(client, org["staff"], org["sub"])
    client.force_login(org["hr"])
    html = client.get(reverse(REQ_URL), {"date_from": "2026-12-31", "date_to": "2026-12-01"}).content.decode()
    assert "期間起不能晚於期間迄" in html
    assert "沒有符合條件的假單" in html


def test_requests_csv(client, org):
    apply_via_form(client, org["staff"], org["sub"], reason='=HYPERLINK("x")')
    client.force_login(org["hr"])
    resp = client.get(reverse(REQ_URL), {"export": "csv"})
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/csv")
    assert "attachment" in resp["Content-Disposition"]
    body = _csv(resp)
    assert body.startswith("﻿員工編號,姓名")
    assert "E001,職員甲" in body
    assert "'=HYPERLINK" in body
    assert "8,1.0" in body


def test_requests_csv_respects_filter(client, org):
    apply_via_form(client, org["staff"], org["sub"])
    client.force_login(org["hr"])
    body = _csv(client.get(reverse(REQ_URL), {"export": "csv", "employee": org["sub"].pk}))
    assert "職員甲" not in body


def test_balances_report_and_csv(client, org):
    apply_via_form(client, org["staff"], org["sub"])
    client.force_login(org["hr"])
    html = client.get(reverse(BAL_URL), {"year": 2026}).content.decode()
    assert "職員甲" in html and "病假" in html
    body = _csv(client.get(reverse(BAL_URL), {"year": 2026, "export": "csv"}))
    assert body.startswith("﻿員工編號,姓名,單位")
    assert "病假額度(時)" in body
    line = next(x for x in body.splitlines() if x.startswith("E001"))
    assert ",8," in line  # 病假簽核中 8 小時


def test_balances_bad_year_falls_back(client, org):
    client.force_login(org["hr"])
    assert client.get(reverse(BAL_URL), {"year": "abc"}).status_code == 200


@pytest.mark.parametrize("raw", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"])
def test_safe_guards_formula_prefixes(raw):
    from apps.reports.views import _safe

    assert _safe(raw) == "'" + raw
    assert _safe("一般事由") == "一般事由"
