import os
import django
from decimal import Decimal as D


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "shop.settings")
django.setup()
from products.models import Product
qs = Product.objects
print(qs.search(query="упер"))

from django.contrib.sessions.models import Session
s = Session.objects.all()
for i in s:
    print(i.session_key, i.get_decoded())