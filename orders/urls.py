"""URL-маршруты заказов и корзины. Подключается в ``shop/urls.py`` под ``/``."""

from __future__ import annotations

from django.urls import path

from orders import views

app_name = "orders"

urlpatterns = [
    path("cart/", views.CartDetailView.as_view(), name="cart-detail"),
    path("cart/add/<slug:slug>/", views.CartAddView.as_view(), name="cart-add"),
    path(
        "cart/update/<slug:slug>/",
        views.CartUpdateView.as_view(),
        name="cart-update",
    ),
    path(
        "cart/remove/<slug:slug>/",
        views.CartRemoveView.as_view(),
        name="cart-remove",
    ),
    path("checkout/", views.CheckoutView.as_view(), name="checkout"),
    path(
        "checkout/done/<int:pk>/",
        views.CheckoutDoneView.as_view(),
        name="checkout-done",
    ),
    path("orders/<int:pk>/", views.OrderDetailView.as_view(), name="order-detail"),
]
