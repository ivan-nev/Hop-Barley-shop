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

    fieldsets = DjangoUserAdmin.fieldsets + (
        ("Дополнительно", {"fields": ("phone",)}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "Дополнительно",
            {
                "classes": ("wide",),
                "fields": ("email", "phone"),
            },
        ),
    )
