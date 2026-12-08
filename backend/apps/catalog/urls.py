from django.urls import path

from . import views

urlpatterns = [
    path("units", views.UnitListView.as_view(), name="unit-list"),
    path("categories", views.CategoryListCreateView.as_view(), name="category-list"),
    path("categories/<int:pk>", views.CategoryDetailView.as_view(), name="category-detail"),
    path("products", views.ProductListCreateView.as_view(), name="product-list"),
    path("products/search", views.ProductSearchView.as_view(), name="product-search"),
    path("products/by-barcode", views.ProductBarcodeView.as_view(), name="product-by-barcode"),
    path("products/<int:pk>", views.ProductDetailView.as_view(), name="product-detail"),
    path(
        "products/<int:pk>/price-history",
        views.ProductPriceHistoryView.as_view(),
        name="product-price-history",
    ),
]
