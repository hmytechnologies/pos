from django.urls import path

from . import views

urlpatterns = [
    path("inventory/stock", views.StockOnHandView.as_view(), name="stock-on-hand"),
    path("inventory/movements", views.MovementListView.as_view(), name="stock-movement-list"),
    path("inventory/low-stock", views.LowStockView.as_view(), name="low-stock"),
    path(
        "inventory/adjustments",
        views.AdjustmentListCreateView.as_view(),
        name="stock-adjustment-list",
    ),
    path("inventory/opening-stock", views.OpeningStockView.as_view(), name="opening-stock"),
    path("inventory/receipts", views.ReceiptListCreateView.as_view(), name="receipt-list"),
    path("inventory/receipts/<int:pk>", views.ReceiptDetailView.as_view(), name="receipt-detail"),
    path(
        "inventory/receipts/<int:pk>/confirm",
        views.ReceiptConfirmView.as_view(),
        name="receipt-confirm",
    ),
]
