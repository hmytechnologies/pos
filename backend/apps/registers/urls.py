from django.urls import path

from . import views

urlpatterns = [
    path("registers", views.RegisterListView.as_view(), name="register-list"),
    path("register-sessions", views.SessionOpenView.as_view(), name="register-session-open"),
    path(
        "register-sessions/current",
        views.CurrentSessionView.as_view(),
        name="register-session-current",
    ),
]
