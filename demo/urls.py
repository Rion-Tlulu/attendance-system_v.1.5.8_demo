from django.urls import path

from . import views

app_name = "demo"

urlpatterns = [
    path("", views.guide, name="guide"),
    path("login/", views.role_login, name="login"),
    path("reset/", views.reset, name="reset"),
]
