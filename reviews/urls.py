"""URL-маршруты приложения ``reviews``."""

from __future__ import annotations

from django.urls import path

from reviews import views

app_name = "reviews"

urlpatterns = [
    path(
        "product/<slug:slug>/review/",
        views.ReviewCreateView.as_view(),
        name="review-create",
    ),
]
