from django.urls import path

from . import views

app_name = "leave"

urlpatterns = [
    path("balances/", views.my_balances, name="my_balances"),
]
