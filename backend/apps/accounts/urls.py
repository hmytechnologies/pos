from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf", views.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login", views.LoginView.as_view(), name="auth-login"),
    path("auth/logout", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me", views.MeView.as_view(), name="auth-me"),
    path("auth/pin", views.OwnPinView.as_view(), name="auth-pin"),
    path("approvals", views.ApprovalCreateView.as_view(), name="approval-create"),
    path("approvers", views.ApproverListView.as_view(), name="approver-list"),
    path("users", views.UserListCreateView.as_view(), name="user-list"),
    path("users/<int:pk>", views.UserDetailView.as_view(), name="user-detail"),
    path("users/<int:pk>/deactivate", views.UserDeactivateView.as_view(), name="user-deactivate"),
    path("users/<int:pk>/activate", views.UserActivateView.as_view(), name="user-activate"),
    path(
        "users/<int:pk>/reset-password",
        views.UserResetPasswordView.as_view(),
        name="user-reset-password",
    ),
    path("users/<int:pk>/reset-pin", views.UserResetPinView.as_view(), name="user-reset-pin"),
]
