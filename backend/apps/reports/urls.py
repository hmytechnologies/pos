from django.urls import path

from . import views

urlpatterns = [
    path("reports/dashboard", views.DashboardView.as_view(), name="report-dashboard"),
    path("reports/daily-sales", views.DailySalesView.as_view(), name="report-daily-sales"),
    path("reports/sales-detail", views.SalesDetailView.as_view(), name="report-sales-detail"),
    path("reports/payments", views.PaymentSummaryView.as_view(), name="report-payments"),
    path("setup-checklist", views.SetupChecklistView.as_view(), name="setup-checklist"),
]
