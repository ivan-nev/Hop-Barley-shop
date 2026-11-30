#!/bin/sh
# Точка входа контейнера: сначала подготовить базу и статику, потом сервер.
#
# Почему не в Dockerfile: миграции требуют живой базы, а база на момент
# сборки образа ещё не существует. Старт контейнера — единственный момент,
# когда известны и код, и база, и переменные окружения.
set -eu

echo "[entrypoint] миграции"
python manage.py migrate --noinput

echo "[entrypoint] сборка статики"
python manage.py collectstatic --noinput

# Демо-данные только по запросу: в бою каталог наполняют через админку.
if [ "${DJANGO_SEED_DEMO:-False}" = "True" ]; then
    echo "[entrypoint] демо-каталог"
    python manage.py seed_catalog
fi

echo "[entrypoint] запуск: $*"
exec "$@"
