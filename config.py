"""Конфигурация сервиса статистики Vikunja.

Все параметры читаются из переменных окружения (файл .env в корне проекта).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:

    django_secret: str = field(
        default_factory=lambda: os.getenv("DJANGO_SECRET_KEY")
    )

    def __post_init__(self):
        if not self.django_secret:
            raise ValueError("DJANGO_SECRET_KEY must be set")



settings = Settings()
