from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("requests/", views.requests_report, name="requests"),
    path("balances/", views.balances_report, name="balances"),
]
