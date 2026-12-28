from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List

import requests

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_FORECAST_DAYS = 10


def _direct_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def ensure_weather_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS weather_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cache_key TEXT UNIQUE,
            lat REAL,
            lon REAL,
            forecast_days INTEGER,
            payload_json TEXT,
            created_at TEXT
        )
        """
    )
    conn.commit()


def _cache_key(lat: float, lon: float, forecast_days: int) -> str:
    return f"{lat:.4f}:{lon:.4f}:{forecast_days}"


def _utc_now() -> str:
    return datetime.utcnow().isoformat()


def get_forecast(
    *,
    conn: sqlite3.Connection,
    lat: float,
    lon: float,
    forecast_days: int = DEFAULT_FORECAST_DAYS,
    cache_hours: int = 3,
) -> List[Dict[str, Any]]:
    ensure_weather_tables(conn)
    cur = conn.cursor()

    key = _cache_key(lat, lon, forecast_days)
    cur.execute("SELECT payload_json, created_at FROM weather_snapshots WHERE cache_key=?", (key,))
    row = cur.fetchone()
    if row and row[0] and row[1]:
        try:
            created_at = datetime.fromisoformat(row[1])
            if datetime.utcnow() - created_at < timedelta(hours=cache_hours):
                payload = json.loads(row[0])
                return payload.get("daily_forecast") or []
        except Exception:
            pass

    params = {
        "latitude": lat,
        "longitude": lon,
        "forecast_days": max(1, min(int(forecast_days), 16)),
        "timezone": "auto",
        "daily": ",".join(
            [
                "temperature_2m_max",
                "temperature_2m_min",
                "precipitation_sum",
                "precipitation_hours",
                "precipitation_probability_max",
                "wind_speed_10m_max",
                "weather_code",
            ]
        ),
    }

    try:
        with _direct_session() as session:
            response = session.get(OPEN_METEO_URL, params=params, timeout=20)
            response.raise_for_status()
            data = response.json()
    except Exception:
        if row and row[0]:
            try:
                payload = json.loads(row[0])
                return payload.get("daily_forecast") or []
            except Exception:
                return []
        return []

    daily = data.get("daily") or {}
    times = daily.get("time") or []
    out: List[Dict[str, Any]] = []
    for idx, day in enumerate(times):
        out.append(
            {
                "date": day,
                "temperature_max": _daily_value(daily, "temperature_2m_max", idx),
                "temperature_min": _daily_value(daily, "temperature_2m_min", idx),
                "precipitation_sum": _daily_value(daily, "precipitation_sum", idx),
                "precipitation_hours": _daily_value(daily, "precipitation_hours", idx),
                "precipitation_probability_max": _daily_value(daily, "precipitation_probability_max", idx),
                "wind_speed_max": _daily_value(daily, "wind_speed_10m_max", idx),
                "weather_code": int(_daily_value(daily, "weather_code", idx)),
            }
        )

    payload_json = json.dumps({"daily_forecast": out}, ensure_ascii=False)
    cur.execute(
        """
        INSERT INTO weather_snapshots (cache_key, lat, lon, forecast_days, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json=excluded.payload_json,
            created_at=excluded.created_at
        """,
        (key, lat, lon, forecast_days, payload_json, _utc_now()),
    )
    conn.commit()
    return out


def _daily_value(daily: Dict[str, Any], key: str, idx: int) -> float:
    values = daily.get(key) or []
    if idx >= len(values):
        return 0.0
    try:
        return float(values[idx] or 0.0)
    except Exception:
        return 0.0
