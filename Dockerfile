# Образ приложения: один и тот же для локальной разработки и для боя.
# Разница только в команде запуска — её задаёт docker-compose.
#
# Почему slim, а не alpine: у alpine своя libc (musl), и колёса для Pillow и
# psycopg приходится собирать из исходников. slim-образ на glibc ставит
# готовые бинарные колёса за секунды.
FROM python:3.14-slim

# PYTHONDONTWRITEBYTECODE — не мусорить __pycache__ внутри контейнера.
# PYTHONUNBUFFERED — логи видны сразу в docker logs, без буферизации.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Шрифт с кириллицей. Без него Pillow при генерации демо-картинок
# откатывается на встроенный шрифт, в котором русских букв нет, и подписи
# на витрине превращаются в перечёркнутые квадраты. В slim-образе шрифтов
# нет вообще, поэтому ставим явно.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Сначала только зависимости: этот слой кэшируется и не пересобирается,
# когда меняется код. Так повторная сборка занимает секунды, а не минуты.
COPY requirements.txt requirements-prod.txt ./
RUN pip install -r requirements-prod.txt

COPY . .

# Приложение не должно работать от root: если его взломают через дыру в коде,
# ущерб ограничен правами обычного пользователя.
# Каталоги под загрузки и собранную статику создаём заранее и отдаём app.
# chmod +x — страховка: если при клонировании потерялся бит исполнения,
# контейнер всё равно запустится, а не упадёт с «permission denied».
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/media /app/staticfiles \
    && chmod +x /app/docker/entrypoint.sh \
    && chown -R app:app /app
USER app

EXPOSE 8000

# Миграции и collectstatic выполняются при старте контейнера: код образа
# не должен зависеть от того, когда именно поднялась база.
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "shop.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "3", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
