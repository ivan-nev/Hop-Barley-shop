from django.shortcuts import render
from .forms import ReviewForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import CreateView
from django.shortcuts import get_object_or_404
from products.models import Product
from django.contrib import messages
from django.shortcuts import redirect
from .models import Review


# Create your views here.
class ReviewCreateView(CreateView, LoginRequiredMixin):
    form_class = ReviewForm
    template_name = "reviews/review_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.product = get_object_or_404(Product.objects.active(), slug=kwargs["slug"])
        if Review.objects.filter(user=request.user, product=self.product).exists():
            messages.info(request, "Вы уже оставили отзыв на этот товар!")
            return redirect(self.product)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["product"] = self.product
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, "Спасибо за ваш отзыв!")
        return super().form_valid(form)

    def get_success_url(self):
        return self.product.get_absolute_url()

