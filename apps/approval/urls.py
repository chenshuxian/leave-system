from django.urls import path

from . import views

app_name = "approval"

urlpatterns = [
    path("inbox/", views.inbox, name="inbox"),
    path("<int:pk>/act/", views.act, name="act"),
    path("attachments/<int:pk>/", views.attachment, name="attachment"),
]
