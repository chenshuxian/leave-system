from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("leave/", include("apps.leave.urls")),
    path("approval/", include("apps.approval.urls")),
    path("reports/", include("apps.reports.urls")),
    path("", include("apps.core.urls")),
]
