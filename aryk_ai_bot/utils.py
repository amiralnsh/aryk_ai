"""
utils.py — общие утилиты для ARYK.AI

Здесь лежат:
- guess_lang(text): простое определение языка (kk/ru/en) по символам
- haversine_m(...): расстояние между точками в метрах (geopy -> fallback на формулу)
- normalize_text(s): нормализация текста (пробелы/переводы строк)
"""

from __future__ import annotations

import math
import re
from typing import Optional

# geopy есть в requirements.txt, но делаем импорт безопасным
try:
    from geopy.distance import geodesic  # type: ignore
except Exception:  # pragma: no cover
    geodesic = None

# Буквы, которые почти однозначно указывают на казахский / русский
KAZ_LETTERS = "әғқңөұүіһ"
RUS_SPECIFIC = "ёъыэ"

_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def guess_lang(text: str) -> str:
    """
    Очень простой языковой эвристик:
    - если есть казахские специфические буквы -> kk
    - иначе если есть кириллица -> ru
    - иначе если есть латиница -> en
    - иначе ru (по умолчанию)
    """
    t = (text or "").lower()
    if any(ch in t for ch in KAZ_LETTERS):
        return "kk"
    if _CYRILLIC_RE.search(t):
        # если есть кириллица, но нет казахских — считаем русским
        return "ru"
    if _LATIN_RE.search(t):
        return "en"
    return "ru"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Расстояние между двумя координатами в метрах.
    Предпочтительно через geopy.geodesic (точнее), иначе fallback на haversine.
    """
    try:
        if geodesic is not None:
            return float(geodesic((lat1, lon1), (lat2, lon2)).meters)
    except Exception:
        # если geopy вдруг упадёт — используем fallback
        pass

    # fallback: haversine
    r = 6371000.0  # радиус Земли (м)
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


def normalize_text(s: Optional[str]) -> str:
    """
    Нормализация пользовательского текста:
    - превращает None в ""
    - trim
    - сводит любые пробелы/переводы строк к одному пробелу
    """
    if not s:
        return ""
    s = s.replace("\u200b", "")  # zero-width space
    s = s.strip()
    s = re.sub(r"\s+", " ", s)
    return s
