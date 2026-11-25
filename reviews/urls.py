from django.urls import include, path
from .views import ReviewCreateView

app_name = "reviews"
urlpatterns = [path('product/<str>:slug/review/', ReviewCreateView.as_view(), name="review_create")]