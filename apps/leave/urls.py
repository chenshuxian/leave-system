from django.urls import path

from . import views

app_name = "leave"

urlpatterns = [
    path("balances/", views.my_balances, name="my_balances"),
    path("apply/", views.apply, name="apply"),
    path("mine/", views.my_requests, name="my_requests"),
    path("<int:pk>/", views.detail, name="detail"),
]
