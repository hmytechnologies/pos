from django.urls import path

from . import views

urlpatterns = [
    path("registers", views.RegisterListView.as_view(), name="register-list"),
    path("register-sessions", views.SessionListView.as_view(), name="register-session-list"),
    path(
        "register-sessions/cashiers",
        views.SessionCashierListView.as_view(),
        name="register-session-cashiers",
    ),
    path(
        "register-sessions/current",
        views.CurrentSessionView.as_view(),
        name="register-session-current",
    ),
    path(
        "register-sessions/<int:pk>",
        views.SessionDetailView.as_view(),
        name="register-session-detail",
    ),
    path(
        "register-sessions/<int:pk>/x-report",
        views.XReportView.as_view(),
        name="register-session-x-report",
    ),
    path(
        "register-sessions/<int:pk>/close",
        views.SessionCloseView.as_view(),
        name="register-session-close",
    ),
]
