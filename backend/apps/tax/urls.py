from django.urls import path

from . import views

urlpatterns = [
    path("tax/rates", views.TaxRateListCreateView.as_view(), name="tax-rate-list"),
    path("tax/rates/<int:pk>", views.TaxRateDetailView.as_view(), name="tax-rate-detail"),
    path("tax/fiscal-codes", views.FiscalTaxCodeListView.as_view(), name="tax-fiscal-code-list"),
]
