from django.urls import path

from . import views

urlpatterns = [
    path("units", views.UnitListView.as_view(), name="unit-list"),
    path("categories", views.CategoryListCreateView.as_view(), name="category-list"),
    path("categories/<int:pk>", views.CategoryDetailView.as_view(), name="category-detail"),
    path("products", views.ProductListCreateView.as_view(), name="product-list"),
    path("products/search", views.ProductSearchView.as_view(), name="product-search"),
    path("products/by-barcode", views.ProductBarcodeView.as_view(), name="product-by-barcode"),
    path(
        "products/import/template",
        views.ProductImportTemplateView.as_view(),
        name="product-import-template",
    ),
    path(
        "products/import/columns",
        views.ProductImportColumnsView.as_view(),
        name="product-import-columns",
    ),
    path(
        "products/import/preview",
        views.ProductImportPreviewView.as_view(),
        name="product-import-preview",
    ),
    path(
        "products/import/confirm",
        views.ProductImportConfirmView.as_view(),
        name="product-import-confirm",
    ),
    path("products/<int:pk>", views.ProductDetailView.as_view(), name="product-detail"),
    path("products/<int:pk>/image", views.ProductImageView.as_view(), name="product-image"),
    path(
        "products/<int:pk>/price-history",
        views.ProductPriceHistoryView.as_view(),
        name="product-price-history",
    ),
]
