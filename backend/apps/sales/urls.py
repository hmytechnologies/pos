from django.urls import path

from . import views

urlpatterns = [
    path("cart/quote", views.CartQuoteView.as_view(), name="cart-quote"),
    path("held-carts", views.HeldCartListView.as_view(), name="held-cart-list"),
    path("held-carts/<int:pk>", views.HeldCartDetailView.as_view(), name="held-cart-detail"),
    path("held-carts/<int:pk>/resume", views.HeldCartResumeView.as_view(), name="held-cart-resume"),
    path("sales", views.SaleListView.as_view(), name="sale-list"),
    path("sales/cashiers", views.SaleCashierListView.as_view(), name="sale-cashiers"),
    path("sales/checkout", views.CheckoutView.as_view(), name="sale-checkout"),
    path("sales/<int:pk>", views.SaleDetailView.as_view(), name="sale-detail"),
    path("sales/<int:pk>/void", views.SaleVoidView.as_view(), name="sale-void"),
    path("sales/<int:pk>/receipt", views.ReceiptView.as_view(), name="sale-receipt"),
    path(
        "sales/<int:pk>/receipt/reprint",
        views.ReceiptReprintView.as_view(),
        name="sale-receipt-reprint",
    ),
]
