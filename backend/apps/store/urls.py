from django.urls import path

from . import views

urlpatterns = [
    path("store/profile", views.StoreProfileView.as_view(), name="store-profile"),
    path("store/settings", views.SettingsView.as_view(), name="store-settings"),
    path(
        "store/payment-methods", views.PaymentMethodListView.as_view(), name="payment-method-list"
    ),
    path(
        "store/payment-methods/<int:pk>",
        views.PaymentMethodDetailView.as_view(),
        name="payment-method-detail",
    ),
]
