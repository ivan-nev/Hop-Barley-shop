# Hop & Barley — интернет-магазин крафтового пива

[![CI](https://github.com/ivan-nev/Hop-Barley-shop/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ivan-nev/Hop-Barley-shop/actions/workflows/ci.yml)

Учебный проект: интернет-магазин на Django с каталогом, корзиной на сессиях,
оформлением заказа с почтовыми уведомлениями, отзывами, админкой с аналитикой
и REST API на DRF.

Домен, ключи и пароли в репозитории не хранятся: они задаются в
`.env.production` на сервере, файл исключён через `.gitignore`. В примерах
используется заглушка `shop.example.com`; реальные значения подставляются
из окружения.

---

## Содержание

1. [Возможности](#возможности)
2. [Стек](#стек)
3. [Быстрый старт](#быстрый-старт)
4. [Запуск в Docker (разработка)](#запуск-в-docker-разработка)
5. [База данных](#база-данных)
6. [Продакшен: магазин за существующим Traefik](#продакшен-магазин-за-существующим-traefik)
7. [Почта через Yandex Cloud Postbox](#почта-через-yandex-cloud-postbox)
8. [Тесты и линтеры](#тесты-и-линтеры)
9. [REST API и JWT](#rest-api-и-jwt)
10. [Переменные окружения](#переменные-окружения)
11. [Структура проекта](#структура-проекта)
12. [Чек-лист реализации](#чек-лист-реализации)
13. [Диагностика типовых ошибок](#диагностика-типовых-ошибок)

---

## Возможности

| Роль | Что доступно |
|---|---|
| Покупатель | каталог с фильтрами по категории и цене, поиск, сортировка, пагинация; карточка товара с галереей и отзывами; корзина в сессии с контролем остатков и счётчиком в шапке; оформление заказа с валидацией и письмом на почту; личный кабинет: история заказов с фильтром по статусу, редактирование профиля, смена пароля; отзыв сразу после оформления заказа |
| Администратор | управление категориями, товарами, заказами и отзывами; фильтры и поиск в списках; массовые действия: оплатить, отправить, отменить, скрыть отзыв; дашборд: выручка, средний чек, топ товаров, доли статусов |
| Разработчик | REST API с JWT и Swagger (`/api/docs/`); схема OpenAPI для Postman; 139 тестов, покрытие 94 %; CI на GitHub Actions; запуск одной командой в Docker Compose |

---

## Стек

| Слой | Технологии |
|---|---|
| Язык, фреймворк | Python 3.14, Django 6.1 |
| REST API | Django REST Framework 3.18, SimpleJWT, drf-spectacular |
| База данных | PostgreSQL 16 (везде: локально в Docker и в бою), SQLite — только режим «посмотреть без Docker» |
| Фронтенд | Django-шаблоны, ванильный CSS, минимум JS |
| Изображения | Pillow (генерация демо-картинок) |
| Статика в бою | WhiteNoise |
| Сервер приложения | Gunicorn (3 воркера × 2 потока) |
| Прокси, TLS | Traefik 3 + Let's Encrypt (общий на машине) |
| Контейнеры | Docker, Docker Compose |
| Качество кода | flake8, mypy (django-stubs + drf-stubs), pytest-django |
| Почта | Yandex Cloud Postbox (SMTP) |

---

## Быстрый старт

PostgreSQL поднимается отдельным контейнером, приложение запускается из
`.venv` на хосте: так работают autoreload и отладчик.

### 1. База в Docker

```bash
git clone <repo> shop && cd shop
cp .env.example .env                 # пароль из примера демонстрационный, заменить
docker compose up -d db
docker compose ps db                 # дождаться статуса «Up (healthy)»
```

`docker-compose.yml` публикует базу только на `127.0.0.1:5432`, поэтому она
недоступна из локальной сети. Если порт занят, в `.env` задаются
`POSTGRES_HOST_PORT=5433` и `POSTGRES_PORT=5433`.

### 2. Приложение

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash)
# source .venv/bin/activate          # Linux / macOS

pip install -r requirements.txt

python manage.py migrate
python manage.py seed_catalog        # демо-каталог: 10 категорий, 16 товаров
python manage.py createsuperuser
python manage.py runserver
```

Сайт — http://127.0.0.1:8000/ , админка — http://127.0.0.1:8000/admin/ ,
Swagger — http://127.0.0.1:8000/api/docs/ .

### Если Docker недоступен: SQLite

Проект работает и без базы в контейнере: если закомментировать `POSTGRES_DB`
в `.env`, будет использован локальный `db.sqlite3`. Режим предназначен только
для быстрого ознакомления: на SQLite не работает регистронезависимый поиск
по кириллице (нет `lower()` для не-ASCII), поведение расходится с боевой
базой. Для разработки и тестов используется PostgreSQL.

---

## Запуск в Docker (разработка)

`docker-compose.yml` поднимает магазин и PostgreSQL, монтирует исходники
внутрь контейнера и засеивает демо-каталог при первом старте.

```bash
cp .env.example .env
docker compose up --build
```

* http://localhost:8000/ — сайт;
* изменения в коде применяются автоматически (runserver + монтирование);
* письма печатаются в `docker compose logs -f web`;
* данные базы хранятся в томе `shop-dev_pgdata` и сохраняются при `down`;
  удаление вместе с данными — `docker compose down -v`;
* статику в разработке собирать не нужно: `collectstatic` пропускается,
  файлы отдаёт runserver. Сборка включается сама, когда `DEBUG=False`.

Типовые команды:

```bash
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py shell
docker compose exec db psql -U shop -d shop
docker compose logs -f web
```

Тот же образ работает и в боевом режиме (gunicorn + WhiteNoise). Проверка
без остановки основного сервера на порту 8000:

```bash
docker run -d --name shop-probe --network shop-dev_default \
  -p 127.0.0.1:8010:8000 \
  -e DJANGO_DEBUG=False \
  -e DJANGO_SECRET_KEY=<любой-длинный> \
  -e DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
  -e POSTGRES_DB=shop -e POSTGRES_USER=shop -e POSTGRES_PASSWORD=<пароль-из-.env> \
  -e POSTGRES_HOST=db -e EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend \
  shop-dev-web:latest

curl -I http://127.0.0.1:8010/                       # 200, Server: gunicorn
curl -sI -H "Accept-Encoding: gzip" \
  http://127.0.0.1:8010/static/css/style.css         # Content-Encoding: gzip
docker rm -f shop-probe
```

Если требуется только контейнер с базой, а приложение запускается из
`.venv` (основной режим разработки):

```bash
docker compose up -d db            # база на 127.0.0.1:5432
python manage.py runserver         # POSTGRES_HOST=127.0.0.1 из .env
```

---

## База данных

PostgreSQL работает в контейнере, данные лежат в именованном томе
`shop-dev_pgdata`. Миграции применяются командой `migrate` (или самим
контейнером при старте — это делает `docker/entrypoint.sh`).

```bash
docker compose up -d db                      # поднять
docker compose stop db                       # остановить, данные остаются
docker compose down -v                       # удалить вместе с данными
docker compose exec db psql -U shop -d shop  # psql внутри контейнера
python manage.py showmigrations              # что применено
```

Резервная копия и восстановление:

```bash
docker compose exec -T db pg_dump -U shop shop > backup.sql
docker compose exec -T db psql -U shop -d shop < backup.sql
```

### Как данные переезжали с SQLite

Для переноса данных из SQLite (или на другой сервер) используется штатный
механизм Django — `dumpdata` и `loaddata`:

```bash
# 1. снять дамп со старой базы (POSTGRES_DB в этот момент закомментирован)
python manage.py dumpdata --exclude contenttypes --exclude auth.permission \
  --exclude admin.logentry --exclude sessions -o dump.json

# 2. включить PostgreSQL в .env и создать схему
python manage.py migrate

# 3. залить данные
python manage.py loaddata dump.json
```

`contenttypes` и `auth.permission` исключаются намеренно: они создаются
миграциями, и в дампе они только мешают. `loaddata` сам сдвигает
последовательности PostgreSQL, поэтому новые записи не пытаются занять
занятые `id`. Проверить перенос можно так:

```bash
python manage.py shell -c "
from products.models import Category, Product
from orders.models import Order
print(Category.objects.count(), Product.objects.count(), Order.objects.count())
"
```

Тесты на PostgreSQL идут на отдельной базе `shop_test` (создаётся и
удаляется автоматически, имя задаётся через `POSTGRES_TEST_DB`), рабочую
базу они не трогают. На PostgreSQL проходит на один тест больше, чем на
SQLite: поиск по кириллице без учёта регистра.

### Если Docker Hub недоступен

Образ базы задаётся переменной `POSTGRES_IMAGE` (по умолчанию
`postgres:16-alpine`). Если Docker Hub недоступен, зеркало указывается без
изменения файлов репозитория:

```dotenv
POSTGRES_IMAGE=mirror.gcr.io/library/postgres:16-alpine
```

---

## Продакшен: магазин за существующим Traefik

Traefik слушает порты 80/443 и выпускает сертификаты Let's Encrypt. Его
`docker-compose.traefik.yml` размещается на сервере и в репозиторий не входит:
файл описывает конкретную машину (пути, имя сети, e-mail для Let's Encrypt).
Магазин **не поднимает второй прокси и не публикует порты**: он подключается
к внешней сети Traefik, а маршрут задаётся метками контейнера. Такая схема
даёт единую точку входа для всех сайтов машины, централизованное управление
сертификатами и исключает конфликт за порт 443.

Единственная привязка магазина к домену — переменная `PROJECT_DOMAIN`
в `.env.production`. В коде, compose-файлах и шаблонах домена нет: он
подставляется в метки Traefik при запуске, поэтому репозиторий не раскрывает
адрес стенда.

```
Интернет --80/443--> Traefik --(сеть traefik_proxy-network)--> web:8000 --> db:5432
                       TLS, редирект http->https            gunicorn      postgres
```

### Шаг 1. DNS

A-запись `shop.example.com` → IP-адрес сервера с Traefik.
Проверка: `dig +short shop.example.com`.

### Шаг 2. Файлы на сервере

```bash
git clone <repo> /opt/shop && cd /opt/shop
cp .env.production.example .env.production
nano .env.production
```

Обязательные к замене переменные: `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`,
`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`. Ключ генерируется командой:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

### Шаг 3. Проверить имя сети Traefik

```bash
docker network ls | grep traefik
```

Ожидаемое значение — `traefik_proxy-network`. Фактическое имя задаётся
в `PROXY_NETWORK` (`.env.production`) и должно совпадать с выводом команды
посимвольно: иначе контейнер попадёт в сеть, недоступную Traefik, и сайт
вернёт 404.

### Шаг 4. Запуск

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.production -f docker-compose.prod.yml ps
docker compose --env-file .env.production -f docker-compose.prod.yml logs -f web
```

Флаг `--env-file .env.production` обязателен: из него Compose берёт значения
для подстановки `PROJECT_DOMAIN`, `PROXY_NETWORK` и паролей. Значения из
`env_file:` попадают только внутрь контейнера и на подстановку не влияют.

Что происходит при старте: `db` поднимается и ждёт `pg_isready`;
`web` собирается, в entrypoint выполняются `migrate`, `collectstatic`,
затем стартует gunicorn; Traefik видит контейнер, заказывает сертификат и
начинает проксировать запросы.

Первый запуск засеивает демо-каталог (`DJANGO_SEED_DEMO=True` в примере
окружения). После наполнения каталога через админку значение меняется на
`False`: команда идемпотентна, но при каждом старте не требуется.

Учётная запись администратора создаётся один раз вручную: пароль
в окружении не хранится.

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec web python manage.py createsuperuser
```

Перерисовка изображений наполненного каталога (например, после смены шрифта)
выполняется командой `seed_catalog --force`: она заменяет фотографии, а не
добавляет второй комплект.

### Шаг 5. Проверка

```bash
curl -I https://shop.example.com                      # 200, Strict-Transport-Security
curl -s https://shop.example.com/api/products/ | head  # JSON каталога
curl -I http://shop.example.com                       # 301 на https
docker compose --env-file .env.production -f docker-compose.prod.yml ps
```

В течение примерно 30 секунд после старта контейнер `web` переходит в состояние `healthy`:
healthcheck ходит на `/api/products/`, то есть проверяет и приложение, и базу.

### Обновление версии

```bash
cd /opt/shop
git pull
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
docker image prune -f
```

Флаг `--build` обязателен: тег образа фиксированный (`shop-web:latest`),
поэтому `up -d` без пересборки запустит прежний образ. Миграции применяются
автоматически при старте нового контейнера.

При развёртывании копированием файлов (а не через `git pull`) тот же
`--build` восстанавливает права на `docker/entrypoint.sh`: в образе
выполняется `chmod +x`.

### Резервная копия

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec -T db pg_dump -U shop shop | gzip > backup-$(date +%F).sql.gz
```

---

## Почта через Yandex Cloud Postbox

Магазин пишет клиенту письмо «заказ оформлен» и менеджеру — копию заказа.
Отправка идёт через Postbox ящиком `shop@example.com`.

### Настройка в Yandex Cloud (однократно)

1. **Подтвердить домен.** Консоль → Cloud Postbox → адрес `example.com`,
   подтверждение владения, включить DKIM и вписать в DNS выданные записи.
2. **Проверить SPF.** В TXT-записи домена должен быть `include:_spf.postbox.yandex.net`.
   Без SPF и DKIM письма попадают в спам.
3. **DMARC** — хотя бы `v=DMARC1; p=none; rua=mailto:shop@example.com`.
4. **Сервисный аккаунт.** Роль `postbox.sender` в том же каталоге, где адрес.
5. **API-ключ** для этого аккаунта с областью `yc.postbox.send`.
   Идентификатор ключа используется как логин SMTP, секрет ключа — как пароль;
   пароль почтового ящика не подходит.
6. **Адрес отправителя** обязан принадлежать подтверждённому домену, иначе
   сервер ответит `Sender address rejected`. Поэтому в
   `.env.production` стоит `DEFAULT_FROM_EMAIL="Hop & Barley <shop@example.com>"`.

### Что прописать в приложении

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=postbox.cloud.yandex.net
EMAIL_PORT=465
EMAIL_USE_SSL=True
EMAIL_USE_TLS=False
EMAIL_HOST_USER=<идентификатор API-ключа>
EMAIL_HOST_PASSWORD=<секрет API-ключа>
DEFAULT_FROM_EMAIL="Hop & Barley <shop@example.com>"
MANAGER_EMAIL=shop@example.com
```

Порт 465 — неявный TLS; альтернатива — 587 с `EMAIL_USE_SSL=False` и
`EMAIL_USE_TLS=True`. Одновременное включение обоих флагов приводит к ошибке
запуска Django.

### Проверка отправки

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec web python manage.py shell -c "
from django.core.mail import send_mail
send_mail('Тест', 'Письмо из магазина', None, ['recipient@example.com'])
"
```

После успешной отправки можно оформить тестовый заказ на сайте. Типовые
ошибки: `Authentication failed` (перепутаны ключ и секрет), `Sender address
rejected` (адрес не принадлежит подтверждённому домену), таймаут (порт 465
закрыт или провайдер блокирует исходящий SMTP — в этом случае используется
587).

### Отключение отправки почты

Значение `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend`
направляет письма в лог контейнера; заказы при этом создаются как обычно.

---

## Тесты и линтеры

```bash
pip install -r requirements-dev.txt   # зависимости приложения и инструменты

python -m pytest                                   # 139 тестов
python -m pytest --cov --cov-report=term-missing    # покрытие 94 %
python -m flake8                                    # 0 замечаний
python -m mypy .
```

Что покрыто тестами: каталог (фильтры, поиск, сортировка, пагинация,
дерево категорий), корзина на сессиях (остатки, суммы, сообщения),
оформление заказа (списание остатка, снапшот цены, письма, чужие заказы),
регистрация и вход, личный кабинет, отзывы («сразу после оформления заказа»,
отзыв на товар, модерация), REST API (JWT, корзина, заказы, отмена),
админка (выручка без отменённых заказов, топ товаров, доли статусов,
массовые действия, отсутствие N+1 в списках), боевые настройки (SMTP,
secure-куки, ALLOWED_HOSTS).

Покрытие считается только по коду приложения (`api`, `orders`, `products`,
`reviews`, `shop`, `users`): тесты и миграции из знаменателя убраны, иначе
процент растёт от самих тестов. Порог `fail_under = 90` лежит в
`setup.cfg`, поэтому `pytest --cov` завершится с ошибкой, если новый код
придёт без тестов.

Один тест помечен `skipif` для SQLite: регистронезависимый поиск по
кириллице требует `lower()` из PostgreSQL. На рабочей базе он
выполняется, поэтому на PostgreSQL проходят все 139 тестов, а на
SQLite будет «138 passed, 1 skipped».

### CI на GitHub Actions

`.github/workflows/ci.yml` запускает те же проверки на каждый пуш в
`main`/`develop` и на pull request: flake8, mypy, валидацию схемы OpenAPI
и `pytest --cov` на PostgreSQL 16 из сервиса. Успешный прогон подтверждает,
что проект собирается и проходит тесты на чистой машине, а не только
в локальном окружении.

## REST API и JWT

### Документация

| Что | Локально | На сервере |
|---|---|---|
| Swagger UI (интерактивно) | http://127.0.0.1:8000/api/docs/ | https://shop.example.com/api/docs/ |
| Схема OpenAPI 3 (YAML) | http://127.0.0.1:8000/api/schema/ | https://shop.example.com/api/schema/ |
| Админка | http://127.0.0.1:8000/admin/ | https://shop.example.com/admin/ |

Swagger UI показывает эндпоинты, их параметры и модели данных; запрос можно
отправить из браузера кнопкой «Try it out», код ответа и тело появятся там же.

Интерфейс загружается с CDN (jsDelivr) и требует доступа в интернет:
в закрытой сети страница откроется пустой. Схема при этом доступна всегда —
её генерирует сам сервер (`/api/schema/`).

**Запрос с авторизацией.** Токен получается так:

```bash
curl -s -X POST http://127.0.0.1:8000/api/users/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "<логин>", "password": "<пароль>"}'
```

Используются те же учётные данные, что и для админки (`createsuperuser`).
Значение `access` из ответа вставляется в Swagger: кнопка **Authorize**,
поле `Bearer` (префикс добавит сам Swagger). После этого защищённые
эндпоинты работают без ручной подстановки заголовков.

**Импорт в Postman/Insomnia.** Файл схемы импортируется как OpenAPI,
коллекция запросов создаётся автоматически:

```bash
curl -o openapi.yaml http://127.0.0.1:8000/api/schema/
```

**Проверка схемы.** Схема генерируется из кода и сериализаторов, поэтому
расхождения между документацией и фактическими ответами выявляются проверкой:

```bash
python manage.py spectacular --validate --fail-on-warn
```

| Метод | URL | Доступ |
|---|---|---|
| GET | `/api/products/` | все; фильтры `category`, `q`, `min_price`, `max_price`, `sort`, `page` |
| GET | `/api/products/<id>/` | все |
| GET | `/api/products/<id>/reviews/` | все (только опубликованные) |
| POST | `/api/products/<id>/reviews/` | JWT, после оформления заказа |
| GET/POST/PATCH/DELETE | `/api/cart/` | корзина в сессии |
| GET/POST | `/api/orders/` | JWT |
| GET/PATCH/DELETE | `/api/orders/<id>/` | JWT, только собственные заказы |
| POST | `/api/users/register/` | все |
| POST | `/api/users/login/` | все → `access` + `refresh` |
| POST | `/api/users/token/refresh/` | все |

```bash
# получить токены
curl -s -X POST https://shop.example.com/api/users/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "buyer", "password": "secret"}'

# каталог с фильтрами
curl -s "https://shop.example.com/api/products/?category=pivo&min_price=200&sort=price_asc"

# корзина: положить товар
curl -s -X POST https://shop.example.com/api/cart/ \
  -H "Content-Type: application/json" \
  -d '{"product_id": 1, "quantity": 2}'

# оформить заказ
curl -s -X POST https://shop.example.com/api/orders/ \
  -H "Authorization: Bearer <ACCESS>" \
  -H "Content-Type: application/json" \
  -d '{"contact_name": "Иван", "contact_phone": "+7 999 000-11-22",
       "contact_email": "buyer@mail.ru", "shipping_address": "Москва, ул. Тестовая, 1",
       "payment_method": "card_online"}'
```

Особенности реализации:

* корзина хранится в сессии, поэтому `POST /api/cart/` и `POST /api/orders/`
  должны идти с одного клиента (cookies сохраняются);
* при входе через сессию на том же хосте DRF требует CSRF-токен —
  для API-клиентов предназначен JWT;
* схему перед коммитом проверяет `python manage.py spectacular --validate --fail-on-warn`.

---

## Переменные окружения

Все настройки читаются из окружения; шаблоны — `.env.example` (разработка)
и `.env.production.example` (боевое окружение). Файлы `.env*` исключены
из репозитория.

| Переменная | Смысл |
|---|---|
| `DJANGO_SECRET_KEY` | обязательна; без неё проект не стартует |
| `DJANGO_DEBUG` | `True` локально, `False` в бою |
| `DJANGO_ALLOWED_HOSTS` | домены через запятую |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://shop.example.com` — иначе POST отклоняются |
| `DJANGO_SERVE_MEDIA` | отдавать фото товаров силами Django (в бою `True`) |
| `DJANGO_SECURE_SSL_REDIRECT` | в бою `False`: редирект делает Traefik |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | база; если `POSTGRES_DB` не задан — SQLite |
| `POSTGRES_HOST`, `POSTGRES_PORT` | где искать базу: `127.0.0.1`, если django на хосте |
| `POSTGRES_HOST_PORT` | внешний порт контейнера с базой (если 5432 занят) |
| `POSTGRES_IMAGE` | образ базы, по умолчанию `postgres:16-alpine` |
| `POSTGRES_TEST_DB` | имя тестовой базы, по умолчанию `shop_test` |
| `PROJECT_DOMAIN` | домен для меток Traefik |
| `PROXY_NETWORK` | имя внешней сети Traefik |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL`, `MANAGER_EMAIL` | почта (см. раздел про Postbox) |
| `GUNICORN_WORKERS`, `GUNICORN_THREADS` | размер пула gunicorn |
| `DJANGO_SEED_DEMO` | `True` — засеять демо-каталог при старте контейнера |

---

## Структура проекта

```
shop/
├── shop/               настройки, корневые urls, wsgi/asgi
├── users/              собственная модель User (email, телефон), кабинет
├── products/           категории-дерево, товары, изображения, каталог, сиды
├── orders/             корзина на сессии, заказ, письма, статистика
├── reviews/            отзывы с проверкой покупки и модерацией
├── api/                DRF: сериализаторы, вьюхи, схема, маршруты
├── templates/          шаблоны (base + по приложениям)
├── static/             css и img (иконки сайта: svg, png, ico)
├── tests/              pytest: conftest с фабриками + 9 файлов тестов
├── docker/entrypoint.sh    migrate + collectstatic + запуск
├── Dockerfile          образ приложения (общий для локали и боя)
├── docker-compose.yml      локальная разработка: web + db
├── docker-compose.prod.yml бой: Traefik-метки, TLS, тома
├── .github/workflows/ci.yml  линтеры и тесты на каждый пуш
├── setup.cfg           flake8, mypy, pytest, порог покрытия
├── requirements.txt        рабочие зависимости
├── requirements-dev.txt    тесты и линтеры
└── requirements-prod.txt   gunicorn поверх requirements.txt
```

---

## Чек-лист реализации

Соответствие требованиям ТЗ, раздел 10. Пункты проверены на локальном
окружении и на боевом стенде.

- [x] Модели с `__str__`, `Meta` (сортировка, индексы), миграции в git
- [x] Каталог: категории-дерево, фильтры, поиск, сортировка, пагинация
- [x] Карточка товара: галерея, характеристики, отзывы, кнопка в корзину
- [x] Корзина на сессиях: добавление, изменение, удаление, лимит по остатку, счётчик в шапке
- [x] Заказ: транзакция, списание остатка, снапшот цены, письма клиенту и менеджеру
- [x] Личный кабинет: история заказов с фильтром по статусу, профиль, смена пароля
- [x] Права: чужие заказы и отзывы недоступны (404), админка только для staff
- [x] Отзывы: после оформления заказа, один на товар, модерация
- [x] Админка: фильтры, поиск, массовые действия, статистика (выручка, топ товаров, доли статусов)
- [x] REST API: DRF, JWT, пагинация, фильтры, Swagger, схема без предупреждений
- [x] Аннотации типов и docstrings, mypy без ошибок, flake8 без замечаний
- [x] pytest-django: 139 тестов, покрытие 94 % при пороге 90 % в `setup.cfg`
- [x] CI на GitHub Actions: линтеры, схема API и тесты на PostgreSQL
- [x] PostgreSQL как основная база (данные перенесены с SQLite)
- [x] Docker Compose для локальной работы и для боя
- [x] README с установкой, запуском, JWT-примерами, тестами, структурой
- [x] Бой: HTTPS, HTTP→HTTPS, HSTS, secure-cookies, не-root в контейнере
- [x] Почта через реальный SMTP-провайдер (Postbox)

---

## Диагностика типовых ошибок

| Симптом | Причина |
|---|---|
| `400 DisallowedHost` | домена нет в `DJANGO_ALLOWED_HOSTS` |
| `403 CSRF verification failed` | в `DJANGO_CSRF_TRUSTED_ORIGINS` нет `https://`-домена |
| `301` вместо `200` у healthcheck | включён `DJANGO_SECURE_SSL_REDIRECT` внутри Django |
| `ImproperlyConfigured` про EMAIL_* и MAILERS | нельзя задавать `EMAIL_BACKEND`/`EMAIL_HOST` рядом с `MAILERS` — параметры передаются только через `OPTIONS` мейлера |
| 404 на всём сайте при работающем контейнере | Traefik не видит контейнер: не совпадает `PROXY_NETWORK` или не задан `traefik.enable=true` |
| CSS/JS 404 в бою | не выполнился `collectstatic`: смотреть лог entrypoint |
| Иконка в шапке не видна, а на вкладке есть | SVG внутри `<img>` разбирается как строгий XML: два дефиса подряд в комментарии ломают файл при коде ответа 200 |
| Фото товаров 404 | `DJANGO_SERVE_MEDIA=False` при отсутствии nginx перед приложением |
| `connection refused` к базе | `web` стартовал раньше `db`: требуется `depends_on: condition: service_healthy` |
| Письма не уходят | неверный логин или секрет API-ключа, адрес отправителя вне подтверждённого домена, отсутствуют записи SPF/DKIM |
| `exec: "/app/docker/entrypoint.sh": permission denied` | у файла потерян бит исполнения при копировании на сервер; в образе выполняется `chmod +x`, поэтому достаточно пересобрать: `up -d --build` |
| Подписи на демо-картинках — квадраты | в образе отсутствует шрифт с кириллицей (`fonts-dejavu-core` в `Dockerfile`); после правки требуются пересборка и `manage.py seed_catalog --force` |
| Сайт 404, хотя контейнер `healthy` | `.env.production` сохранён с переводами строк CRLF: `grep -c $'\r' .env.production` возвращает не `0`, и в домен и пароли попадает невидимый `\r` |
