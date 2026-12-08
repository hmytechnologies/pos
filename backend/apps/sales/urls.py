from django.urls import path

from . import views

urlpatterns = [path("cart/quote", views.CartQuoteView.as_view(), name="cart-quote")]
