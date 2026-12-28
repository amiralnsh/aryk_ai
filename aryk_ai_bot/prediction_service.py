from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List

from gemini_service import summarize_prediction_days
from weather_service import get_forecast

ALMATY_FALLBACK = (43.238949, 76.889709)


def ensure_prediction_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS risk_forecasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section_key TEXT,
            source_cluster_id INTEGER,
            address_line TEXT,
            district TEXT,
            lat REAL,
            lon REAL,
            risk_date TEXT,
            risk_score REAL,
            risk_level TEXT,
            possible_issue TEXT,
            ai_summary TEXT,
            recommendations_json TEXT,
            weather_summary TEXT,
            history_summary TEXT,
            created_at TEXT,
            is_daily_summary INTEGER DEFAULT 0,
            day_headline TEXT,
            weather_code INTEGER,
            weather_label TEXT,
            weather_icon TEXT
        )
        """
    )

    cur.execute("PRAGMA table_info(risk_forecasts)")
    cols = {row[1] for row in cur.fetchall()}
    for name, sql in [
        ("address_line", "ALTER TABLE risk_forecasts ADD COLUMN address_line TEXT"),
        ("district", "ALTER TABLE risk_forecasts ADD COLUMN district TEXT"),
        ("is_daily_summary", "ALTER TABLE risk_forecasts ADD COLUMN is_daily_summary INTEGER DEFAULT 0"),
        ("day_headline", "ALTER TABLE risk_forecasts ADD COLUMN day_headline TEXT"),
        ("weather_code", "ALTER TABLE risk_forecasts ADD COLUMN weather_code INTEGER"),
        ("weather_label", "ALTER TABLE risk_forecasts ADD COLUMN weather_label TEXT"),
        ("weather_icon", "ALTER TABLE risk_forecasts ADD COLUMN weather_icon TEXT"),
    ]:
        if name not in cols:
            cur.execute(sql)
    conn.commit()


def rebuild_predictions(db_path: str, forecast_days: int = 10) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_prediction_tables(conn)

    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, centroid_lat, centroid_lon, reports_count, status, last_report_at, first_report_at, district, address_line
        FROM clusters
        ORDER BY last_report_at DESC
        LIMIT 20
        """
    )
    clusters = cur.fetchall()

    if not clusters:
        cur.execute("DELETE FROM risk_forecasts")
        conn.commit()
        conn.close()
        return []

    city_lat, city_lon = _city_center(clusters)
    city_forecast = get_forecast(conn=conn, lat=city_lat, lon=city_lon, forecast_days=forecast_days)
    if not city_forecast:
        city_forecast = []

    section_candidates: List[Dict[str, Any]] = []
    for cluster in clusters:
        lat = float(cluster["centroid_lat"] or 0.0)
        lon = float(cluster["centroid_lon"] or 0.0)
        if not lat or not lon:
            continue

        forecast = get_forecast(conn=conn, lat=lat, lon=lon, forecast_days=forecast_days)
        if not forecast:
            continue

        history_score = _history_score(cluster)
        history_summary = (
            f"Инцидент #{cluster['id']}, адрес: {cluster['address_line'] or 'адрес уточняется'}, "
            f"район: {cluster['district'] or 'не определён'}, обращений: {cluster['reports_count']}, "
            f"статус: {cluster['status']}, последнее обновление: {cluster['last_report_at']}"
        )

        for day in forecast:
            risk_score = round(min(history_score + _weather_score(day), 100.0), 1)
            risk_level = _risk_level(risk_score)
            if risk_level == 'low':
                continue

            weather_summary = (
                f"Осадки: {day['precipitation_sum']:.1f} мм, вероятность осадков: {day['precipitation_probability_max']:.0f}%, "
                f"ветер: {day['wind_speed_max']:.1f} км/ч"
            )
            section_candidates.append(
                {
                    "section_key": f"cluster-{cluster['id']}-{day['date']}",
                    "source_cluster_id": int(cluster["id"]),
                    "address_line": cluster["address_line"] or "",
                    "district": cluster["district"] or "",
                    "lat": lat,
                    "lon": lon,
                    "risk_date": day["date"],
                    "risk_score": risk_score,
                    "risk_level": risk_level,
                    "possible_issue": _possible_issue(day, cluster["status"]),
                    "weather_summary": weather_summary,
                    "history_summary": history_summary,
                    "weather_code": int(day.get("weather_code") or 0),
                }
            )

    section_candidates.sort(key=lambda item: (item["risk_date"], -item["risk_score"]))
    enriched_sections: Dict[str, Dict[str, Any]] = {}

    weather_by_date = {item["date"]: item for item in city_forecast}
    days_payload: List[Dict[str, Any]] = []
    grouped_sections: Dict[str, List[Dict[str, Any]]] = {}
    for item in section_candidates:
        grouped_sections.setdefault(item["risk_date"], []).append(item)

    all_dates = [item["date"] for item in city_forecast] or sorted(grouped_sections.keys())
    for date in all_dates:
        weather = weather_by_date.get(date) or {
            "date": date,
            "temperature_max": 0.0,
            "temperature_min": 0.0,
            "precipitation_sum": 0.0,
            "precipitation_probability_max": 0.0,
            "weather_code": 0,
        }
        sections = grouped_sections.get(date, [])[:8]
        days_payload.append(
            {
                "date": date,
                "weather": {
                    "code": int(weather.get("weather_code") or 0),
                    "label": _weather_label(int(weather.get("weather_code") or 0)),
                    "icon": _weather_icon(int(weather.get("weather_code") or 0)),
                    "temperature_max": weather.get("temperature_max") or 0.0,
                    "temperature_min": weather.get("temperature_min") or 0.0,
                    "precipitation_sum": weather.get("precipitation_sum") or 0.0,
                    "precipitation_probability_max": weather.get("precipitation_probability_max") or 0.0,
                },
                "sections": [
                    {
                        "cluster_id": item["source_cluster_id"],
                        "address_line": item["address_line"],
                        "district": item["district"],
                        "risk_level": item["risk_level"],
                        "risk_score": item["risk_score"],
                        "possible_issue": enriched_sections.get(item["section_key"], {}).get("possible_issue") or item["possible_issue"],
                    }
                    for item in sections
                ],
            }
        )

    day_summaries = summarize_prediction_days(days_payload)

    cur.execute("DELETE FROM risk_forecasts")
    created_at = datetime.utcnow().isoformat()

    for day in days_payload:
        weather = day["weather"]
        day_ai = day_summaries.get(day["date"], {})
        day_sections = grouped_sections.get(day["date"], [])[:8]
        max_score = max([section["risk_score"] for section in day_sections], default=0.0)
        day_risk_level = _risk_level(max_score) if day_sections else "low"

        cur.execute(
            """
            INSERT INTO risk_forecasts (
                section_key, source_cluster_id, address_line, district, lat, lon, risk_date, risk_score, risk_level,
                possible_issue, ai_summary, recommendations_json, weather_summary, history_summary,
                created_at, is_daily_summary, day_headline, weather_code, weather_label, weather_icon
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"day-{day['date']}",
                None,
                "",
                "",
                city_lat,
                city_lon,
                day["date"],
                max_score,
                day_risk_level,
                None,
                day_ai.get("summary") or "По текущему прогнозу существенных проблем с арыками в этот день не ожидается.",
                json.dumps([], ensure_ascii=False),
                f"{weather['label']}, до {weather['temperature_max']:.0f}°C, осадки {weather['precipitation_sum']:.1f} мм",
                "",
                created_at,
                1,
                day_ai.get("headline") or ("Есть участки повышенного риска." if day_sections else "Существенных рисков не ожидается."),
                weather["code"],
                weather["label"],
                weather["icon"],
            ),
        )

        for item in day_sections:
            ai_block = enriched_sections.get(item["section_key"], {})
            cur.execute(
                """
                INSERT INTO risk_forecasts (
                    section_key, source_cluster_id, address_line, district, lat, lon, risk_date, risk_score, risk_level,
                    possible_issue, ai_summary, recommendations_json, weather_summary, history_summary,
                    created_at, is_daily_summary, day_headline, weather_code, weather_label, weather_icon
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["section_key"],
                    item["source_cluster_id"],
                    item["address_line"],
                    item["district"],
                    item["lat"],
                    item["lon"],
                    item["risk_date"],
                    item["risk_score"],
                    item["risk_level"],
                    ai_block.get("possible_issue") or item["possible_issue"],
                    ai_block.get("ai_summary") or "Есть риск ухудшения состояния арыка при текущем погодном сценарии.",
                    json.dumps(ai_block.get("prevention_actions") or _default_actions(item["risk_level"]), ensure_ascii=False),
                    item["weather_summary"],
                    item["history_summary"],
                    created_at,
                    0,
                    None,
                    weather["code"],
                    weather["label"],
                    weather["icon"],
                ),
            )

    conn.commit()
    conn.close()
    return list_predictions(db_path)


def list_predictions(db_path: str) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_prediction_tables(conn)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT *
        FROM risk_forecasts
        ORDER BY risk_date ASC, is_daily_summary DESC, risk_score DESC
        """
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()

    grouped: Dict[str, Dict[str, Any]] = {}
    ordered_dates: List[str] = []
    for row in rows:
        date = row["risk_date"]
        if date not in grouped:
            grouped[date] = {
                "date": date,
                "headline": "",
                "summary": "",
                "has_risk": False,
                "weather": {
                    "code": row.get("weather_code") or 0,
                    "label": row.get("weather_label") or _weather_label(int(row.get("weather_code") or 0)),
                    "icon": row.get("weather_icon") or _weather_icon(int(row.get("weather_code") or 0)),
                    "summary": row.get("weather_summary") or "",
                },
                "sections": [],
            }
            ordered_dates.append(date)

        if row.get("is_daily_summary"):
            grouped[date]["headline"] = row.get("day_headline") or ""
            grouped[date]["summary"] = row.get("ai_summary") or ""
            grouped[date]["weather"]["summary"] = row.get("weather_summary") or grouped[date]["weather"]["summary"]
            continue

        try:
            recommendations = json.loads(row.get("recommendations_json") or "[]")
        except Exception:
            recommendations = []

        grouped[date]["has_risk"] = True
        grouped[date]["sections"].append(
            {
                "section_key": row["section_key"],
                "source_cluster_id": row["source_cluster_id"],
                "address_line": row.get("address_line") or "",
                "district": row.get("district") or "",
                "lat": row["lat"],
                "lon": row["lon"],
                "risk_score": row["risk_score"],
                "risk_level": row["risk_level"],
                "possible_issue": row["possible_issue"],
                "ai_summary": row["ai_summary"],
                "recommendations": recommendations,
                "weather_summary": row["weather_summary"],
                "history_summary": row["history_summary"],
            }
        )

    for date in ordered_dates:
        if not grouped[date]["summary"]:
            grouped[date]["summary"] = (
                "Ожидаются участки повышенного риска, диспетчеру стоит усилить мониторинг и профилактические выезды."
                if grouped[date]["sections"]
                else "По текущему прогнозу существенных проблем с арыками в этот день не ожидается."
            )
        if not grouped[date]["headline"]:
            grouped[date]["headline"] = "Есть участки повышенного риска." if grouped[date]["sections"] else "Существенных рисков не ожидается."

    return [grouped[date] for date in ordered_dates]


def _city_center(clusters: List[sqlite3.Row]) -> tuple[float, float]:
    points = [
        (float(cluster["centroid_lat"] or 0.0), float(cluster["centroid_lon"] or 0.0))
        for cluster in clusters
        if float(cluster["centroid_lat"] or 0.0) and float(cluster["centroid_lon"] or 0.0)
    ]
    if not points:
        return ALMATY_FALLBACK
    lat = sum(point[0] for point in points) / len(points)
    lon = sum(point[1] for point in points) / len(points)
    return lat, lon


def _history_score(cluster: sqlite3.Row) -> float:
    score = float(cluster["reports_count"] or 0) * 9.0
    status = str(cluster["status"] or "open")
    if status == "open":
        score += 14.0
    elif status == "in_progress":
        score += 10.0

    try:
        last_report = datetime.fromisoformat(cluster["last_report_at"])
        age_hours = max(0.0, (datetime.utcnow() - last_report).total_seconds() / 3600.0)
        score += max(0.0, 20.0 - min(age_hours, 20.0))
    except Exception:
        score += 4.0
    return score


def _weather_score(day: Dict[str, Any]) -> float:
    precipitation = float(day.get("precipitation_sum") or 0.0)
    probability = float(day.get("precipitation_probability_max") or 0.0)
    wind = float(day.get("wind_speed_max") or 0.0)
    hours = float(day.get("precipitation_hours") or 0.0)
    weather_code = int(day.get("weather_code") or 0)

    score = precipitation * 3.6
    score += probability * 0.28
    score += hours * 1.8
    score += max(0.0, wind - 20.0) * 0.35
    if weather_code in {51, 53, 55, 61, 63, 65, 66, 67, 80, 81, 82}:
        score += 8.0
    if weather_code in {71, 73, 75, 77, 85, 86}:
        score += 6.0
    return score


def _risk_level(score: float) -> str:
    if score >= 75:
        return "critical"
    if score >= 55:
        return "high"
    if score >= 35:
        return "medium"
    return "low"


def _possible_issue(day: Dict[str, Any], status: str) -> str:
    if float(day.get("precipitation_sum") or 0.0) >= 10 or float(day.get("precipitation_probability_max") or 0.0) >= 75:
        return "Вероятно быстрое переполнение или повторный засор после интенсивных осадков."
    if int(day.get("weather_code") or 0) in {71, 73, 75, 77, 85, 86}:
        return "При снегопаде и последующем таянии возможен рост уровня воды и накопление мусора."
    if status == "open":
        return "Открытый инцидент может ухудшиться даже при умеренной погодной нагрузке."
    return "Есть риск накопления мусора и ухудшения проходимости воды на участке."


def _default_actions(risk_level: str) -> List[str]:
    base = [
        "Провести профилактический осмотр участка",
        "Очистить решётки и проверить накопление мусора",
        "Подготовить бригаду к выезду в случае ухудшения ситуации",
    ]
    if risk_level in {"high", "critical"}:
        base.insert(0, "Поставить участок в приоритетный список мониторинга")
    return base


def _weather_label(code: int) -> str:
    mapping = {
        0: "Солнечно",
        1: "Преимущественно ясно",
        2: "Переменная облачность",
        3: "Пасмурно",
        45: "Туман",
        48: "Изморозь",
        51: "Небольшая морось",
        53: "Морось",
        55: "Сильная морось",
        61: "Небольшой дождь",
        63: "Дождь",
        65: "Сильный дождь",
        66: "Ледяной дождь",
        67: "Сильный ледяной дождь",
        71: "Слабый снег",
        73: "Снег",
        75: "Сильный снег",
        77: "Снежные зёрна",
        80: "Ливневый дождь",
        81: "Ливень",
        82: "Сильный ливень",
        85: "Снежный заряд",
        86: "Сильный снежный заряд",
        95: "Гроза",
        96: "Гроза с градом",
        99: "Сильная гроза с градом",
    }
    return mapping.get(code, "Погодный сценарий")


def _weather_icon(code: int) -> str:
    if code in {0, 1}:
        return "sun"
    if code in {2, 3, 45, 48}:
        return "cloud"
    if code in {51, 53, 55, 61, 63, 65, 66, 67, 80, 81, 82}:
        return "rain"
    if code in {71, 73, 75, 77, 85, 86}:
        return "snow"
    if code in {95, 96, 99}:
        return "storm"
    return "cloud"
