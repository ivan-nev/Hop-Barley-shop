from django import forms
from .models import Review
from users.models import User
from products.models import Product
from typing import Any

class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "comment"]
        widgets = {}

    def __init__(self, *args:Any, user: User, product: Product, **kwargs: Any)-> None:
        self.user = user
        self.product = product
        super().__init__(*args, **kwargs)