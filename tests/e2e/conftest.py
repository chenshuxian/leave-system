import os

import pytest

# Playwright 的同步 API 在事件迴圈中執行，Django 需允許在此情況下存取資料庫（僅限測試）
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    """可用環境變數 PLAYWRIGHT_CHROMIUM_EXECUTABLE 指定已安裝的 Chromium。"""
    path = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    return {**browser_type_launch_args, **({"executable_path": path} if path else {})}


def pytest_collection_modifyitems(items):
    for item in items:
        if "/e2e/" in str(item.fspath):
            item.add_marker(pytest.mark.e2e)
