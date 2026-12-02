#!/bin/sh
# Точка входа контейнера: сначала подготовить базу и статику, потом сервер.
#
# Почему не в Dockerfile: миграции требуют живой базы, а база на момент
# сборки образа ещё не существует. Старт контейнера — единственный момент,
# когда известны и код, и база, и переменные окружения.
set -eu

echo "[entrypoint] миграции"
python manage.py migrate --noinput

# Статику собираем только в боевом режиме: там её отдаёт WhiteNoise и
# DEBUG выключен. В разработке collectstatic не нужен (runserver отдаёт
# файлы сам), и он вреден: на примонтированном с Windows каталоге
# WhiteNoise не может выставить время файла и падает с
# "PermissionError: Operation not permitted: .../style.css.gz".
if [ "${DJANGO_DEBUG:-False}" = "True" ]; then
    echo "[entrypoint] DEBUG=True: статику отдаёт runserver, collectstatic пропущен"
else
    echo "[entrypoint] сборка статики"
    python manage.py collectstatic --noinput
fi

# Демо-данные только по запросу: в бою каталог наполняют через админку.
if [ "${DJANGO_SEED_DEMO:-False}" = "True" ]; then
    echo "[entrypoint] демо-каталог"
    python manage.py seed_catalog
fi

echo "[entrypoint] запуск: $*"
exec "$@"
