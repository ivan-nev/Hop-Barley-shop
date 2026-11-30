"""Тесты настроек боевого окружения.

Настройки проверяем в отдельном процессе: ``shop.settings`` читаются один раз
при старте, и подменить окружение «на живую» внутри теста невозможно без
хаков. Запуск ``python -c`` делает ровно то же, что делает контейнер при
старте, — а значит, проверяет настоящий путь, а не имитацию.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from django.conf import settings

BASE_DIR = Path(str(settings.BASE_DIR))

PROBE = """
import json

import shop.settings as config

print(json.dumps({
    "DEBUG": config.DEBUG,
    "ALLOWED_HOSTS": config.ALLOWED_HOSTS,
    "CSRF_TRUSTED_ORIGINS": config.CSRF_TRUSTED_ORIGINS,
    "SECURE_PROXY_SSL_HEADER": config.SECURE_PROXY_SSL_HEADER,
    "USE_X_FORWARDED_HOST": config.USE_X_FORWARDED_HOST,
    # getattr с дефолтом: в отладочном режиме эти настройки не задаются,
    # и Django берёт свои значения по умолчанию.
    "SESSION_COOKIE_SECURE": getattr(config, "SESSION_COOKIE_SECURE", False),
    "CSRF_COOKIE_SECURE": getattr(config, "CSRF_COOKIE_SECURE", False),
    "SECURE_HSTS_SECONDS": getattr(config, "SECURE_HSTS_SECONDS", 0),
    "SERVE_MEDIA": config.SERVE_MEDIA,
    "MAILERS": config.MAILERS,
    "DEFAULT_FROM_EMAIL": config.DEFAULT_FROM_EMAIL,
    "DB_ENGINE": config.DATABASES["default"]["ENGINE"],
    "MIDDLEWARE": config.MIDDLEWARE,
    "STATIC_STORAGE": config.STORAGES["staticfiles"]["BACKEND"],
}))
"""

PRODUCTION_ENV = {
    "DJANGO_SECRET_KEY": "test-only-secret-key-for-production-checks",
    "DJANGO_DEBUG": "False",
    "DJANGO_ALLOWED_HOSTS": "shop.example.com",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://shop.example.com",
    "DJANGO_SERVE_MEDIA": "True",
    "POSTGRES_DB": "shop",
    "POSTGRES_USER": "shop",
    "POSTGRES_PASSWORD": "secret",
    "POSTGRES_HOST": "db",
    "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "EMAIL_HOST": "postbox.cloud.yandex.net",
    "EMAIL_PORT": "465",
    "EMAIL_HOST_USER": "key-id",
    "EMAIL_HOST_PASSWORD": "key-secret",
    "DEFAULT_FROM_EMAIL": "Hop & Barley <shop@example.com>",
}


def read_settings(**overrides: str) -> dict[str, Any]:
    """Импортирует настройки в отдельном процессе и возвращает их значения."""
    env = {**os.environ, **overrides}
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=str(BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_debug_mode_keeps_developer_defaults() -> None:
    """Без Docker и без переменных: SQLite, консольная почта, отладка."""
    data = read_settings(
        DJANGO_DEBUG="True",
        POSTGRES_DB="",
        EMAIL_HOST="",
    )

    assert data["DEBUG"] is True
    assert data["DB_ENGINE"] == "django.db.backends.sqlite3"
    assert data["MAILERS"]["default"]["BACKEND"].endswith("console.EmailBackend")
    # Параметров SMTP нет — значит, и OPTIONS пустой.
    assert data["MAILERS"]["default"]["OPTIONS"] == {}


def test_production_settings_are_hardened() -> None:
    """Боевой режим включает защиту cookies и понимает https за прокси."""
    data = read_settings(**PRODUCTION_ENV)

    assert data["DEBUG"] is False
    assert data["ALLOWED_HOSTS"] == ["shop.example.com"]
    assert data["CSRF_TRUSTED_ORIGINS"] == ["https://shop.example.com"]
    assert data["SECURE_PROXY_SSL_HEADER"] == ["HTTP_X_FORWARDED_PROTO", "https"]
    assert data["USE_X_FORWARDED_HOST"] is True
    assert data["SESSION_COOKIE_SECURE"] is True
    assert data["CSRF_COOKIE_SECURE"] is True
    assert data["SECURE_HSTS_SECONDS"] >= 31_536_000
    assert data["DB_ENGINE"] == "django.db.backends.postgresql"


def test_static_and_media_are_served_in_production() -> None:
    """В бою CSS отдаёт WhiteNoise, а фото товаров — маршрут media."""
    data = read_settings(**PRODUCTION_ENV)

    assert data["SERVE_MEDIA"] is True
    assert "whitenoise.middleware.WhiteNoiseMiddleware" in data["MIDDLEWARE"]
    assert "whitenoise" in data["STATIC_STORAGE"]


def test_postbox_smtp_options_are_passed_to_the_backend() -> None:
    """Параметры Postbox попадают в MAILERS, а не в глобальные EMAIL_*.

    Django 6.x передаёт настройки сервера через OPTIONS конкретного мейлера.
    Если положить их не туда, письма молча уйдут в консоль.
    """
    data = read_settings(**PRODUCTION_ENV)

    mailer = data["MAILERS"]["default"]
    assert mailer["BACKEND"] == "django.core.mail.backends.smtp.EmailBackend"
    options = mailer["OPTIONS"]
    assert options["host"] == "postbox.cloud.yandex.net"
    assert options["port"] == 465
    assert options["use_ssl"] is True
    assert options["use_tls"] is False
    assert options["username"] == "key-id"
    assert options["password"] == "key-secret"
    # Адрес отправителя должен быть из подтверждённого домена.
    assert "shop@example.com" in data["DEFAULT_FROM_EMAIL"]


def test_smtp_over_starttls_uses_port_587() -> None:
    """STARTTLS — второй поддерживаемый Postbox режим, флаги несовместимы."""
    data = read_settings(
        **{
            **PRODUCTION_ENV,
            "EMAIL_PORT": "587",
            "EMAIL_USE_SSL": "False",
            "EMAIL_USE_TLS": "True",
        }
    )

    options = data["MAILERS"]["default"]["OPTIONS"]
    assert options["port"] == 587
    assert options["use_ssl"] is False
    assert options["use_tls"] is True


def test_missing_secret_key_fails_loudly() -> None:
    """Без DJANGO_SECRET_KEY проект не стартует — и говорит об этом.

    В боевом окружении это лучше, чем подняться с ключом из репозитория:
    такой ключ знает любой, кто видел исходники.
    """
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_SECRET_KEY"}
    result = subprocess.run(
        [sys.executable, "-c", "import shop.settings"],
        cwd=str(BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    # .env в репозитории может содержать ключ — тогда проверять нечего.
    if (BASE_DIR / ".env").exists():
        assert "DJANGO_SECRET_KEY" in (BASE_DIR / ".env").read_text(encoding="utf-8")
        return

    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr
