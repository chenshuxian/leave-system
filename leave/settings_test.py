"""測試專用設定：提供測試金鑰，其餘沿用正式設定。"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key")

from leave.settings import *  # noqa: E402,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # 加快測試

# 測試不需先 collectstatic
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# 測試環境沒有 collectstatic 產生的目錄
WHITENOISE_AUTOREFRESH = True
WHITENOISE_USE_FINDERS = True
