import pytest
from django.conf import settings
from django.urls import reverse


@pytest.mark.django_db
def test_home_page_renders_in_traditional_chinese(client):
    from tests.factories import make_employee

    client.force_login(make_employee())
    resp = client.get(reverse("core:home"))
    assert resp.status_code == 200
    assert "工策會請假系統" in resp.content.decode()


def test_healthz_returns_ok(client):
    resp = client.get(reverse("core:healthz"))
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_locale_and_timezone():
    assert settings.LANGUAGE_CODE == "zh-hant"
    assert settings.TIME_ZONE == "Asia/Taipei"
