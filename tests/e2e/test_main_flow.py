"""端到端測試：真實瀏覽器走完 申請 → 代理人 → 人事 → 總幹事 核可，以及人事匯出。

執行：uv run playwright install chromium && uv run pytest -m e2e
"""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone
from playwright.sync_api import Page, expect

from apps.calendar.services import load_calendar
from apps.core.management.commands.seed_demo import DEMO_PASSWORD
from apps.leave.models import LeaveRequest, RequestStatus

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)


@pytest.fixture
def demo(live_server):
    call_command("seed_demo", stdout=open("/dev/null", "w"))  # noqa: SIM115
    return live_server.url


def next_workday():
    today = timezone.localdate()
    cal = load_calendar(today, today + timedelta(days=30))
    return next(today + timedelta(days=i) for i in range(1, 30) if cal.is_workday(today + timedelta(days=i)))


def login(page: Page, base: str, no: str):
    page.context.clear_cookies()
    page.goto(f"{base}/accounts/login/")
    page.get_by_label("員工編號").fill(no)
    page.get_by_label("密碼").fill(DEMO_PASSWORD)
    page.get_by_role("button", name="登入").click()
    expect(page.get_by_role("button", name="登出")).to_be_visible()


def approve_from_inbox(page: Page, base: str, applicant: str):
    page.goto(f"{base}/approval/inbox/")
    page.get_by_role("link", name=applicant).first.click()
    page.get_by_label("意見（退回時必填）").fill("同意")
    page.get_by_role("button", name="核可").click()
    expect(page.get_by_text("同意").first).to_be_visible()


def test_apply_and_full_approval(page: Page, demo):
    day = next_workday().isoformat()

    login(page, demo, "E001")
    page.goto(f"{demo}/leave/apply/")
    page.locator("#id_leave_type").select_option(label="事假")
    page.get_by_label("開始時間").fill(f"{day}T08:00")
    page.get_by_label("結束時間").fill(f"{day}T12:00")
    page.get_by_label("代理人").select_option(label="李美華（工策會）")
    page.locator("#id_reason").fill("E2E 測試")
    page.get_by_role("button", name="送出").click()
    expect(page.get_by_text("待代理人核定").first).to_be_visible()

    for signer in ("E002", "H001", "D001"):
        login(page, demo, signer)
        approve_from_inbox(page, demo, "王小明")

    req = LeaveRequest.objects.get(applicant__username="E001", reason="E2E 測試")
    assert req.status == RequestStatus.APPROVED

    login(page, demo, "E001")
    page.goto(f"{demo}/leave/{req.pk}/")
    expect(page.get_by_text("已核准").first).to_be_visible()


def test_hr_reports_and_export(page: Page, demo):
    login(page, demo, "H001")
    page.get_by_role("link", name="請假查詢").click()
    expect(page.get_by_role("link", name="陳總幹事")).to_be_visible()
    with page.expect_download() as info:
        page.get_by_role("button", name="匯出 CSV（Excel 可開）").click()
    content = open(info.value.path(), encoding="utf-8-sig").read()  # noqa: SIM115
    assert content.startswith("員工編號,姓名")
    assert "陳總幹事" in content


def test_staff_cannot_see_reports(page: Page, demo):
    login(page, demo, "E003")
    expect(page.get_by_role("link", name="請假查詢")).to_have_count(0)
    resp = page.goto(f"{demo}/reports/requests/")
    assert resp.status == 403
