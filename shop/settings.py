"""
Настройки Django-проекта ``shop``.

Все значения, зависящие от окружения, читаются из переменных окружения
(файл ``.env`` в корне проекта). Для локальной разработки без Docker
по умолчанию используется SQLite, для запуска в Docker — PostgreSQL.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    """Читает переменную окружения как булево значение."""
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    """Читает переменную окружения как список, разделённый запятыми."""
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# --- Безопасность -----------------------------------------------------------

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")

if not SECRET_KEY:
    raise ValueError("Переменная окружения DJANGO_SECRET_KEY не задана")

DEBUG = env_bool("DJANGO_DEBUG", default=True)

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    default="localhost,127.0.0.1,[::1]" if DEBUG else "",
)

CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# Traefik стоит перед Django и терминирует TLS: до приложения запрос доходит
# по http, но с заголовком ``X-Forwarded-Proto: https``. Без этой строки
# Django считает запрос небезопасным и ломает secure-cookies, CSRF и
# редиректы (получается бесконечная петля на https).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# За прокси реальный IP клиента — в X-Forwarded-For, иначе в логах и в
# ограничении частоты запросов (throttle) все клиенты выглядят как один.
USE_X_FORWARDED_HOST = env_bool("DJANGO_USE_X_FORWARDED_HOST", default=not DEBUG)

if not DEBUG:
    # Значения для боевого режима. Осторожно с SSL_REDIRECT: у нас редирект
    # делает Traefik, поэтому по умолчанию он выключен — иначе healthcheck
    # контейнера получает 301 вместо 200.
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
    SESSION_COOKIE_SECURE = env_bool("DJANGO_SESSION_COOKIE_SECURE", default=True)
    CSRF_COOKIE_SECURE = env_bool("DJANGO_CSRF_COOKIE_SECURE", default=True)
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # Preload — необратимое решение (домен попадает в список браузеров),
    # поэтому только осознанно и вручную.
    SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    X_FRAME_OPTIONS = "DENY"


# --- Приложения -------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Сторонние приложения
    "rest_framework",
    "drf_spectacular",
    # Локальные приложения
    "users.apps.UsersConfig",
    "products.apps.ProductsConfig",
    "orders.apps.OrdersConfig",
    "reviews.apps.ReviewsConfig",
    "api.apps.ApiConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if not DEBUG:
    # Отдача собранной статики прямо из контейнера: без nginx перед
    # приложением иначе CSS/JS в бою просто не найдутся. В разработке этот
    # слой не нужен — статику отдаёт runserver и сам следит за изменениями.
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "shop.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Счётчик товаров в шапке: доступен на каждой странице.
                "orders.context_processors.cart",
            ],
        },
    },
]

WSGI_APPLICATION = "shop.wsgi.application"
ASGI_APPLICATION = "shop.asgi.application"


# --- База данных ------------------------------------------------------------

if os.getenv("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB"),
            "USER": os.getenv("POSTGRES_USER", "postgres"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
            "HOST": os.getenv("POSTGRES_HOST", "localhost"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": int(os.getenv("POSTGRES_CONN_MAX_AGE", "60")),
            # Соединение живёт между запросами и могло отвалиться на стороне
            # базы (рестарт контейнера, таймаут). Перед выдачей из пула Django
            # его проверит и при необходимости переподключится.
            "CONN_HEALTH_CHECKS": True,
            # Тесты создают отдельную базу shop_test; держим настройку явной,
            # чтобы её нельзя было случайно унаследовать от окружения.
            "TEST": {"NAME": os.getenv("POSTGRES_TEST_DB", "shop_test")},
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(BASE_DIR / "db.sqlite3"),
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Аутентификация ---------------------------------------------------------

AUTH_USER_MODEL = "users.User"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LOGIN_URL = "users:login"
LOGIN_REDIRECT_URL = "users:account"
LOGOUT_REDIRECT_URL = "products:product-list"

# Сколько живёт корзина в сессии (7 дней).
CART_SESSION_ID = "cart"


# --- REST API (шаг 10) ------------------------------------------------------

# Настройки DRF — это «политика по умолчанию» для всех вьюх. В каждой вьюхе
# их можно переопределить (мы так и делаем: AllowAny для каталога).
REST_FRAMEWORK = {
    # Порядок важен: DRF пробует аутентификаторы по очереди. JWT первым —
    # чтобы токен в заголовке Authorization не игнорировался, если у клиента
    # ещё и сессионная cookie.
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    # Безопасный дефолт: читать можно всем, менять — только вошедшим.
    # Публичные исключения объявляются явно в самих вьюхах.
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    # Тот же размер страницы, что у каталога на сайте, — клиенты не удивятся.
    "PAGE_SIZE": 12,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {
        # Заготовка под шаг 12: ограничение частоты запросов к API.
        "anon": "60/min",
        "user": "120/min",
    },
}

# JWT: короткий access (его не отозвать) + длинный refresh (его можно
# обменять на новую пару). Ротацию refresh не включаем: она требует
# приложения token_blacklist, а без него старые refresh остаются валидными.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}

# Метаданные схемы OpenAPI. Сама схема собирается из кода, здесь только
# «обложка»: заголовок, описание и версия для Swagger UI.
SPECTACULAR_SETTINGS = {
    "TITLE": "Hop & Barley API",
    "DESCRIPTION": (
        "REST API магазина крафтового пива.\n\n"
        "Авторизация: JWT. Получите пару токенов в `POST /api/users/login/` "
        "и передавайте access в заголовке `Authorization: Bearer <token>`."
    ),
    "VERSION": "1.0.0",
    # Саму схему в схему не включаем — иначе Swagger показывает лишний эндпоинт.
    "SERVE_INCLUDE_SCHEMA": False,
    # Раздельные компоненты для запроса и ответа: у create вход и выход
    # описываются разными сериализаторами.
    "COMPONENT_SPLIT_REQUEST": True,
    # Swagger UI грузится с CDN, потому что в образе нет его файлов.
    # Версию фиксируем: `@latest` однажды может приехать несовместимой
    # и оставить пустую страницу без единой ошибки в наших логах.
    "SWAGGER_UI_DIST": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5",
}


# --- Интернационализация ----------------------------------------------------

LANGUAGE_CODE = "ru-ru"

TIME_ZONE = "Europe/Moscow"

USE_I18N = True

USE_TZ = True


# --- Статика и медиа --------------------------------------------------------

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# В бою статику отдаёт WhiteNoise из STATIC_ROOT (см. MIDDLEWARE). Хранилище
# без хешей в именах: наш CSS ссылается на картинки и шрифты по обычным путям,
# а версионированные имена потребовали бы переписывать эти ссылки.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# Загруженные пользователями файлы (фото товаров, аватары) лежат в MEDIA_ROOT.
# Отдавать их силами Django в бою — компромисс: для магазина на несколько
# тысяч картинок это медленно, зато не нужен отдельный nginx. Когда проект
# вырастет, MEDIA переезжает в S3-совместимое хранилище или в nginx.
SERVE_MEDIA = env_bool("DJANGO_SERVE_MEDIA", default=DEBUG)


# --- Email ------------------------------------------------------------------

# Django 6.1: настройка EMAIL_BACKEND устарела, используется MAILERS.
# Формат: {"алиас": {"BACKEND": ..., "OPTIONS": {...}}} — параметры сервера
# передаются в BACKEND как есть, а не через глобальные EMAIL_HOST/EMAIL_PORT.
# Имена с подчёркиванием — не настройки Django, а локальные переменные.
# Django считает настройкой любой модульный UPPER_CASE и запрещает держать
# старые EMAIL_BACKEND/EMAIL_HOST рядом с MAILERS (ImproperlyConfigured).
_email_backend = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend",
)
_email_host = os.getenv("EMAIL_HOST", "")

# В локальной разработке хост не задан — письма печатаются в консоль.
# В бою используется SMTP (Yandex Cloud Postbox), для него нужны параметры.
MAILER_OPTIONS: dict[str, object] = {}
if _email_host:
    MAILER_OPTIONS = {
        "host": _email_host,
        "port": int(os.getenv("EMAIL_PORT", "465")),
        # Postbox использует в качестве логина идентификатор API-ключа,
        # а в качестве пароля — его секрет (не пароль от почтового ящика).
        "username": os.getenv("EMAIL_HOST_USER", ""),
        "password": os.getenv("EMAIL_HOST_PASSWORD", ""),
        # 465 — неявный TLS (соединение шифруется сразу), 587 — STARTTLS.
        # Ровно один из двух флагов должен быть True.
        "use_ssl": env_bool("EMAIL_USE_SSL", default=True),
        "use_tls": env_bool("EMAIL_USE_TLS", default=False),
        "timeout": int(os.getenv("EMAIL_TIMEOUT", "10")),
    }

MAILERS: dict[str, dict[str, object]] = {
    "default": {
        "BACKEND": _email_backend,
        "OPTIONS": MAILER_OPTIONS,
    },
}

DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@hopandbarley.local")
MANAGER_EMAIL = os.getenv("MANAGER_EMAIL", "manager@hopandbarley.local")


# --- Логирование ------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("DJANGO_LOG_LEVEL", "INFO"),
    },
}
