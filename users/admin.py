"""Регистрация пользователей в админке."""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from users.models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Стандартная админка пользователя + email и телефон."""

    list_display = ("username", "email", "first_name", "last_name", "phone", "is_staff")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("username", "email", "first_name", "last_name", "phone")

    # ``or ()``: в стабах Django fieldsets объявлены как «кортеж или None»,
    # а None + кортеж — TypeError. В рантайме там всегда кортеж.
    fieldsets = tuple(DjangoUserAdmin.fieldsets or ()) + (
        ("Дополнительно", {"fields": ("phone",)}),
    )
    add_fieldsets = tuple(DjangoUserAdmin.add_fieldsets or ()) + (
        (
            "Дополнительно",
            {
                "classes": ("wide",),
                "fields": ("email", "phone"),
            },
        ),
    )
