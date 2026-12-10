from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Role
from apps.leave.models import LeaveBalance, LeaveRequest, LeaveType, RequestStatus
from tests.factories import make_employee

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    hd = date(2020, 1, 2)
    return {
        "staff": make_employee("E001", "職員甲", hire_date=hd),
        "sub": make_employee("E002", "同事乙", hire_date=hd),
        "other": make_employee("E003", "路人丙", hire_date=hd),
        "hr": make_employee("H001", "人事丁", roles=[Role.HR], hire_date=hd),
        "director": make_employee("D001", "總幹事戊", roles=[Role.DIRECTOR], hire_date=hd),
        "deputy": make_employee("V001", "副總己", roles=[Role.DEPUTY], hire_date=hd),
    }


def apply_via_form(client, applicant, sub, **extra):
    client.force_login(applicant)
    data = {
        "leave_type": LeaveType.objects.get(code=extra.pop("code", "sick")).pk,
        "start": "2026-12-07T08:00",
        "end": "2026-12-07T17:30",
        "substitute": sub.pk,
        "reason": "看醫生",
        **extra,
    }
    resp = client.post(reverse("leave:apply"), data)
    assert resp.status_code == 302, resp.content.decode()
    return LeaveRequest.objects.latest("id")


def act(client, user, req, action, comment=""):
    client.force_login(user)
    return client.post(reverse("approval:act", args=[req.pk]), {"action": action, "comment": comment})


def test_full_flow_through_screens(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    for who in ("sub", "hr", "director"):
        client.force_login(org[who])
        inbox = client.get(reverse("approval:inbox")).content.decode()
        assert "職員甲" in inbox
        home = client.get(reverse("core:home")).content.decode()
        assert "有 1 張假單待您處理" in home
        act(client, org[who], req, "approve", "OK")
        assert "職員甲" not in client.get(reverse("approval:inbox")).content.decode()
    req.refresh_from_db()
    assert req.status == RequestStatus.APPROVED
    client.force_login(org["staff"])
    html = client.get(reverse("leave:detail", args=[req.pk])).content.decode()
    assert "已核准" in html and "人事確認" in html and "總幹事核可" in html


def test_inbox_only_shows_my_stage(client, org):
    apply_via_form(client, org["staff"], org["sub"])
    for who in ("hr", "director", "deputy", "other"):
        client.force_login(org[who])
        assert "職員甲" not in client.get(reverse("approval:inbox")).content.decode()


def test_sign_form_shown_only_to_current_signer(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    url = reverse("leave:detail", args=[req.pk])
    client.force_login(org["sub"])
    assert 'value="approve"' in client.get(url).content.decode()
    client.force_login(org["hr"])
    assert 'value="approve"' not in client.get(url).content.decode()


def test_wrong_signer_post_is_refused(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    resp = act(client, org["director"], req, "approve")
    assert resp.status_code == 302
    req.refresh_from_db()
    assert req.status == RequestStatus.PENDING_SUBSTITUTE


def test_outsider_cannot_view_or_act(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    client.force_login(org["other"])
    assert client.get(reverse("leave:detail", args=[req.pk])).status_code == 404
    assert act(client, org["other"], req, "approve").status_code == 404


def test_reject_without_reason_shows_error(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    resp = act(client, org["sub"], req, "reject")
    follow = client.get(resp.url).content.decode()
    assert "退回時請填寫原因" in follow
    act(client, org["sub"], req, "reject", "那天我也不在")
    req.refresh_from_db()
    assert req.status == RequestStatus.REJECTED


def test_applicant_withdraws_from_screen(client, org):
    req = apply_via_form(client, org["staff"], org["sub"])
    client.force_login(org["staff"])
    assert "撤回這張假單" in client.get(reverse("leave:detail", args=[req.pk])).content.decode()
    act(client, org["staff"], req, "withdraw")
    req.refresh_from_db()
    assert req.status == RequestStatus.WITHDRAWN
    bal = LeaveBalance.objects.get(employee=org["staff"], year=2026, leave_type__code="sick")
    assert bal.reserved_hours == 0


def test_deputy_sees_hr_own_leave_and_flag_when_double_signing(client, org):
    req = apply_via_form(client, org["hr"], org["deputy"])
    act(client, org["deputy"], req, "approve")
    client.force_login(org["deputy"])
    assert "人事丁" in client.get(reverse("approval:inbox")).content.decode()
    act(client, org["deputy"], req, "approve")
    client.force_login(org["hr"])
    html = client.get(reverse("leave:detail", args=[req.pk])).content.decode()
    assert "副總代簽" in html and "同一人簽兩關" in html


def test_attachment_download_permissions(client, org):
    pdf = SimpleUploadedFile("診斷.pdf", b"%PDF-1.4 test", content_type="application/pdf")
    req = apply_via_form(client, org["staff"], org["sub"], end="2026-12-08T17:30", attachments=[pdf])
    att = req.attachments.get()
    url = reverse("approval:attachment", args=[att.pk])
    client.force_login(org["hr"])
    resp = client.get(url)
    assert resp.status_code == 200
    assert b"".join(resp.streaming_content) == b"%PDF-1.4 test"
    client.force_login(org["other"])
    assert client.get(url).status_code == 404


def test_home_warns_hr_when_deputy_missing(client):
    hr = make_employee("H001", roles=[Role.HR])
    make_employee("D001", roles=[Role.DIRECTOR])
    client.force_login(hr)
    html = client.get(reverse("core:home")).content.decode()
    assert "尚未設定：副總" in html


def test_non_hr_home_has_no_role_warning(client, org):
    client.force_login(org["staff"])
    assert "尚未設定" not in client.get(reverse("core:home")).content.decode()
