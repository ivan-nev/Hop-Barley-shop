import os
import django
from decimal import Decimal as D


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "shop.settings")
django.setup()
from products.models import Product
qs = Product.objects
print(qs.search(query="упер"))