from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import cycle
from pathlib import Path
from typing import Dict, List

from address_service import ensure_address_columns, ensure_geocode_tables
from prediction_service import ensure_prediction_tables
from report_service import ensure_report_tables
from weather_service import ensure_weather_tables

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "aryk_ai_demo.db"
EXPORTS_DIR = BASE_DIR / "exports" / "reports"


@dataclass(frozen=True)
class CrewSeed:
    district: str
    name: str
    depot_lat: float
    depot_lon: float


@dataclass(frozen=True)
class ClusterSeed:
    district: str
    address_line: str
    lat: float
    lon: float
    status: str
    category: str
    priority: str
    issue: str
    summary: str
    action: str
    days_ago: int
    extra_report: bool


def create_base_schema(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS clusters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            centroid_lat REAL,
            centroid_lon REAL,
            first_report_at TEXT,
            last_report_at TEXT,
            district TEXT,
            address_line TEXT,
            source_type TEXT DEFAULT 'manual',
            status TEXT DEFAULT 'open',
            reports_count INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            text TEXT,
            lang TEXT,
            lat REAL,
            lon REAL,
            photo_file_id TEXT,
            phash TEXT,
            photo_paths TEXT,
            address_line TEXT,
            district TEXT,
            source_type TEXT DEFAULT 'manual',
            auto_sensor_id TEXT,
            ai_category TEXT,
            ai_priority TEXT,
            ai_summary TEXT,
            ai_recommended_action TEXT,
            ai_confidence REAL,
            ai_duplicate_hint INTEGER,
            ai_status TEXT,
            ai_error TEXT,
            ai_raw_json TEXT,
            ai_processed_at TEXT,
            created_at TEXT,
            cluster_id INTEGER,
            FOREIGN KEY(cluster_id) REFERENCES clusters(id)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS crews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            depot_lat REAL,
            depot_lon REAL,
            shift_start TEXT,
            shift_end TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS crew_routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crew_id INTEGER,
            planned_at TEXT,
            seq INTEGER,
            cluster_id INTEGER,
            eta_start TEXT,
            travel_sec INTEGER,
            service_sec INTEGER
        )
        """
    )
    ensure_report_tables(conn)
    ensure_weather_tables(conn)
    ensure_prediction_tables(conn)
    ensure_geocode_tables(conn)
    ensure_address_columns(conn)
    conn.commit()


def crew_seeds() -> List[CrewSeed]:
    return [
        CrewSeed("Алмалинский район", "Бригада Алмалинского района", 43.2562, 76.9284),
        CrewSeed("Ауэзовский район", "Бригада Ауэзовского района", 43.2266, 76.8415),
        CrewSeed("Бостандыкский район", "Бригада Бостандыкского района", 43.2173, 76.9157),
        CrewSeed("Жетысуский район", "Бригада Жетысуского района", 43.2778, 76.8782),
        CrewSeed("Медеуский район", "Бригада Медеуского района", 43.2444, 76.9577),
        CrewSeed("Наурызбайский район", "Бригада Наурызбайского района", 43.1815, 76.7924),
        CrewSeed("Турксибский район", "Бригада Турксибского района", 43.3346, 76.9339),
        CrewSeed("Алатауский район", "Бригада Алатауского района", 43.2711, 76.7905),
    ]


def cluster_seeds() -> List[ClusterSeed]:
    return [
        ClusterSeed("Алмалинский район", "пр. Абылай хана, 98", 43.2581, 76.9418, "open", "blockage", "critical", "Сильный засор лотка мусором и листьями.", "Есть риск перелива воды на тротуар и проезжую часть.", "Направить аварийную бригаду, выполнить механическую очистку и проверить downstream-участок.", 0, True),
        ClusterSeed("Алмалинский район", "ул. Айтеке би, 120", 43.2566, 76.9188, "in_progress", "garbage", "medium", "Скопление бытового мусора у решётки водоприёмника.", "Проблема локальная, но при осадках может быстро усилиться.", "Завершить очистку, промыть участок и поставить точку на повторный осмотр.", 2, False),
        ClusterSeed("Ауэзовский район", "пр. Момышулы, 52", 43.2252, 76.8591, "open", "overflow", "high", "Подтопление возле арыка после дождя.", "Снижен пропуск воды из-за частичного заиливания канала.", "Проверить участок в течение смены, убрать ил и освободить пропускной профиль.", 1, True),
        ClusterSeed("Ауэзовский район", "ул. Саина, 14", 43.2315, 76.8444, "resolved", "garbage", "low", "Лёгкий засор у дворового съезда.", "Проблема устранена, повторных сигналов не поступало.", "Оставить в списке контрольных точек и проверить после ближайших осадков.", 4, False),
        ClusterSeed("Бостандыкский район", "ул. Розыбакиева, 247", 43.2143, 76.9168, "in_progress", "blockage", "high", "Частичный засор у пешеходного перехода.", "Вода проходит медленно, участок остаётся чувствительным к осадкам.", "Продолжить прочистку лотка, убрать наносы и проверить соседние колодцы.", 1, True),
        ClusterSeed("Бостандыкский район", "пр. Аль-Фараби, 71", 43.2188, 76.9322, "resolved", "grate_damage", "medium", "Повреждение защитной решётки на кромке арыка.", "Текущая аварийность снята, требуется плановый контроль креплений.", "Запланировать профилактический выезд и фотофиксацию после ремонта.", 5, False),
        ClusterSeed("Жетысуский район", "пр. Суюнбая, 2/7", 43.2841, 76.9016, "open", "blockage", "critical", "Глубокий засор иловыми наносами и ветками.", "При сильных осадках ожидается быстрый выход воды на полосу движения.", "Вывести спецтехнику, прочистить участок полностью и организовать повторный замер уровня.", 0, True),
        ClusterSeed("Жетысуский район", "пр. Райымбека, 211", 43.2705, 76.8877, "in_progress", "overflow", "medium", "Периодическое переполнение у остановки.", "Сейчас вода уходит, но сценарий повторяется после каждого ливня.", "Проверить пропускную способность решётки и очистить подходы.", 3, False),
        ClusterSeed("Медеуский район", "пр. Достык, 109", 43.2394, 76.9568, "open", "overflow", "high", "Подъём уровня воды в лотке на спусковом участке.", "Есть риск выноса мусора на проезжую часть и повторного перелива.", "Организовать срочный осмотр, удалить мусор и проверить подпор ниже по течению.", 0, True),
        ClusterSeed("Медеуский район", "ул. Калдаякова, 34", 43.2498, 76.9496, "resolved", "garbage", "medium", "Засор у дворового пересечения был устранён.", "Участок стабилен, но требуется контроль перед выходными.", "Провести контрольный осмотр и обновить фотофиксацию.", 6, False),
        ClusterSeed("Наурызбайский район", "мкр. Шугыла, 340", 43.1809, 76.8044, "open", "garbage", "medium", "Мусор и пакеты перекрывают часть потока.", "Пока проблема умеренная, но к выходным ожидается накопление.", "Усилить ручную уборку и поставить участок на профилактический объезд.", 2, True),
        ClusterSeed("Наурызбайский район", "ул. Жунисова, 8", 43.1897, 76.7951, "in_progress", "blockage", "high", "Засор возле жилого массива после работ на обочине.", "Поток частично восстановлен, но остаточный риск остаётся высоким.", "Закончить очистку и проверить прилегающие вводы в ливнёвку.", 1, False),
        ClusterSeed("Турксибский район", "ул. Сейфуллина, 12", 43.3258, 76.9401, "open", "overflow", "high", "Перелив воды на край дороги у промышленной зоны.", "Необходим быстрый выезд для предотвращения повторного подтопления.", "Проверить лоток, промыть участок и выставить временный контроль.", 1, True),
        ClusterSeed("Турксибский район", "ул. Майлина, 79", 43.3404, 76.9244, "resolved", "garbage", "low", "Ранее был локальный засор у въезда во двор.", "На текущий момент поток воды нормализован.", "Сохранить участок в профилактическом списке на неделю.", 5, False),
        ClusterSeed("Алатауский район", "пр. Рыскулова, 245", 43.2737, 76.8033, "open", "blockage", "critical", "Крупный засор на пересечении с сервисной дорогой.", "Высокая вероятность быстрого выхода воды при осадках.", "Направить усиленную бригаду, очистить лоток и проверить примыкающие участки.", 0, True),
        ClusterSeed("Алатауский район", "мкр. Акбулак, 31", 43.2666, 76.7812, "in_progress", "garbage", "medium", "Скопление мусора и песка у дворового участка.", "Сценарий контролируемый, но требует доведения работ до конца.", "Дочистить участок и провести профилактический объезд вечером.", 3, False),
    ]


def seeded_weather(start_date: datetime) -> List[dict]:
    weather_rows = [
        ("rain", "Дождь", 63, 15, 7, 78, 28, 18),
        ("cloud", "Облачно", 3, 17, 6, 22, 16, 14),
        ("sun", "Солнечно", 0, 20, 8, 5, 9, 12),
        ("storm", "Гроза", 95, 16, 9, 86, 31, 21),
        ("rain", "Дождь", 61, 14, 6, 64, 24, 17),
        ("cloud", "Переменная облачность", 2, 18, 9, 12, 12, 13),
        ("sun", "Солнечно", 1, 22, 10, 0, 7, 11),
        ("rain", "Ливень", 65, 13, 5, 82, 29, 19),
        ("cloud", "Облачно", 3, 16, 7, 18, 14, 14),
        ("sun", "Ясно", 0, 19, 8, 2, 8, 12),
    ]
    forecast = []
    for index, (icon, label, code, temp_max, temp_min, precipitation_probability, wind_speed, precipitation_sum) in enumerate(weather_rows):
        forecast.append(
            {
                "date": (start_date + timedelta(days=index)).date().isoformat(),
                "temperature_max": float(temp_max),
                "temperature_min": float(temp_min),
                "precipitation_sum": float(precipitation_sum),
                "precipitation_hours": 3.0 if precipitation_sum else 0.0,
                "precipitation_probability_max": float(precipitation_probability),
                "wind_speed_max": float(wind_speed),
                "weather_code": int(code),
                "weather_label": label,
                "weather_icon": icon,
            }
        )
    return forecast


def district_stats_markdown(conn: sqlite3.Connection, period_from: str, period_to: str) -> str:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            COALESCE(NULLIF(c.district, ''), 'Район не определён') AS district,
            COUNT(r.id) AS reports_total,
            COUNT(DISTINCT c.id) AS incidents_total,
            COUNT(DISTINCT CASE WHEN c.status='open' THEN c.id END) AS open_total,
            COUNT(DISTINCT CASE WHEN c.status='in_progress' THEN c.id END) AS in_progress_total,
            COUNT(DISTINCT CASE WHEN c.status='resolved' THEN c.id END) AS resolved_total
        FROM reports r
        LEFT JOIN clusters c ON c.id = r.cluster_id
        WHERE r.created_at BETWEEN ? AND ?
        GROUP BY COALESCE(NULLIF(c.district, ''), 'Район не определён')
        ORDER BY reports_total DESC, district ASC
        """,
        (period_from, period_to),
    )
    rows = cur.fetchall()
    lines = [
        "# AI-отчёт по демонстрационной базе ARYK.AI",
        "",
        f"Период: {period_from} — {period_to}",
        "",
        "## Общая сводка",
        "- База наполнена демонстрационными инцидентами по всем 8 районам Алматы.",
        "- В отчёт включены открытые, выполняемые и уже решённые обращения.",
        "- По маршрутам уже распределены 8 бригад, по одной на район.",
        "",
        "## Статистика по районам",
    ]
    for district, reports_total, incidents_total, open_total, in_progress_total, resolved_total in rows:
        lines.append(
            f"- {district}: обращений {reports_total}, инцидентов {incidents_total}, "
            f"новых {open_total}, в работе {in_progress_total}, решённых {resolved_total}"
        )
    lines.extend(
        [
            "",
            "## Приоритетные участки",
            "- пр. Абылай хана, 98 — Алмалинский район: критический засор с риском перелива.",
            "- пр. Суюнбая, 2/7 — Жетысуский район: высокий риск выхода воды на проезжую часть.",
            "- пр. Рыскулова, 245 — Алатауский район: крупный засор и вероятный подпор при осадках.",
            "",
            "## Рекомендации",
            "- Сохранять усиленный мониторинг по участкам с критическим и высоким AI-приоритетом.",
            "- Перед днями с дождём и грозой выполнять профилактическую очистку у проблемных решёток.",
            "- Использовать районные бригады как базовое распределение, а свободный резерв переводить на критические точки.",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    journal = DB_PATH.with_suffix(DB_PATH.suffix + "-journal")
    if journal.exists():
        journal.unlink()

    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    create_base_schema(conn)
    cur = conn.cursor()

    now = datetime.utcnow().replace(microsecond=0)
    photo_cycle = cycle(
        [
            "reports/67.jpg",
            "reports/68.jpg",
            "reports/69.jpg",
            "reports/70.jpg",
            "reports/71.jpg",
            "reports/72.jpg",
            "reports/75.jpg",
            "reports/77.jpg",
            "reports/78.jpg",
            "reports/80.jpg",
            "reports/81.jpg",
            "reports/82.jpg",
            "reports/83.jpg",
            "reports/84.jpg",
            "reports/85.jpg",
        ]
    )
    usernames = cycle(
        [
            "aigerim_city",
            "askar_1998",
            "dana_live",
            "erlan_urban",
            "saltanat_kz",
            "nuraiym",
            "marat_alm",
            "alua_city",
        ]
    )

    crew_ids_by_district: Dict[str, int] = {}
    for seed in crew_seeds():
        cur.execute(
            """
            INSERT INTO crews (name, depot_lat, depot_lon, shift_start, shift_end)
            VALUES (?, ?, ?, ?, ?)
            """,
            (seed.name, seed.depot_lat, seed.depot_lon, "08:00", "20:00"),
        )
        crew_ids_by_district[seed.district] = int(cur.lastrowid)

    cluster_ids_by_district: Dict[str, List[int]] = {}
    cluster_meta: Dict[int, dict] = {}

    for index, seed in enumerate(cluster_seeds(), start=1):
        first_time = now - timedelta(days=seed.days_ago, hours=(index % 5) + 1)
        cur.execute(
            """
            INSERT INTO clusters (
                centroid_lat, centroid_lon, first_report_at, last_report_at,
                district, address_line, source_type, status, reports_count
            ) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, 0)
            """,
            (
                seed.lat,
                seed.lon,
                first_time.isoformat(),
                first_time.isoformat(),
                seed.district,
                seed.address_line,
                seed.status,
            ),
        )
        cluster_id = int(cur.lastrowid)
        cluster_ids_by_district.setdefault(seed.district, []).append(cluster_id)
        report_times = [first_time]
        if seed.extra_report:
            report_times.append(first_time + timedelta(hours=2, minutes=15))

        for report_index, report_time in enumerate(report_times):
            text = (
                f"{seed.issue} Адрес: {seed.address_line}."
                if report_index == 0
                else f"Повторное сообщение: на участке {seed.address_line} вода идёт плохо, проблема сохраняется."
            )
            confidence = 0.93 if seed.priority == "critical" else 0.86 if seed.priority == "high" else 0.77
            raw_json = {
                "category": seed.category,
                "priority": seed.priority,
                "summary": seed.summary,
                "recommended_action": seed.action,
                "duplicate_hint": report_index > 0,
                "source": "mock_seed",
            }
            cur.execute(
                """
                INSERT INTO reports (
                    user_id, username, text, lang, lat, lon, photo_file_id, phash, photo_paths,
                    address_line, district, source_type, auto_sensor_id, ai_category, ai_priority, ai_summary,
                    ai_recommended_action, ai_confidence, ai_duplicate_hint, ai_status,
                    ai_error, ai_raw_json, ai_processed_at, created_at, cluster_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    100000 + cluster_id * 10 + report_index,
                    next(usernames),
                    text,
                    "ru",
                    round(seed.lat + (0.00018 * report_index), 6),
                    round(seed.lon + (0.00012 * report_index), 6),
                    "",
                    "",
                    json.dumps([next(photo_cycle)], ensure_ascii=False),
                    seed.address_line,
                    seed.district,
                    "manual",
                    None,
                    seed.category,
                    seed.priority,
                    seed.summary,
                    seed.action,
                    confidence,
                    1 if report_index > 0 else 0,
                    "complete",
                    "",
                    json.dumps(raw_json, ensure_ascii=False),
                    (report_time + timedelta(minutes=2)).isoformat(),
                    report_time.isoformat(),
                    cluster_id,
                ),
            )

        cur.execute(
            """
            UPDATE clusters
            SET reports_count=?, first_report_at=?, last_report_at=?
            WHERE id=?
            """,
            (len(report_times), min(report_times).isoformat(), max(report_times).isoformat(), cluster_id),
        )
        cluster_meta[cluster_id] = {
            "district": seed.district,
            "address_line": seed.address_line,
            "lat": seed.lat,
            "lon": seed.lon,
            "status": seed.status,
            "priority": seed.priority,
            "issue": seed.issue,
            "summary": seed.summary,
        }

    planned_at = (now - timedelta(hours=1)).isoformat()
    for district, crew_id in crew_ids_by_district.items():
        district_cluster_ids = cluster_ids_by_district.get(district, [])
        active_cluster_ids = [cid for cid in district_cluster_ids if cluster_meta[cid]["status"] != "resolved"][:2]
        for seq, cluster_id in enumerate(active_cluster_ids):
            eta = now + timedelta(minutes=20 * (seq + 1) + (crew_id * 3))
            cur.execute(
                """
                INSERT INTO crew_routes (crew_id, planned_at, seq, cluster_id, eta_start, travel_sec, service_sec)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (crew_id, planned_at, seq, cluster_id, eta.isoformat(), 900 + (seq * 240), 1200),
            )

    start_date = now
    weather_rows = seeded_weather(start_date)
    weather_payload = [
        {
            "date": item["date"],
            "temperature_max": item["temperature_max"],
            "temperature_min": item["temperature_min"],
            "precipitation_sum": item["precipitation_sum"],
            "precipitation_hours": item["precipitation_hours"],
            "precipitation_probability_max": item["precipitation_probability_max"],
            "wind_speed_max": item["wind_speed_max"],
            "weather_code": item["weather_code"],
        }
        for item in weather_rows
    ]

    weather_points = [(43.238949, 76.889709)]
    weather_points.extend((meta["lat"], meta["lon"]) for meta in cluster_meta.values())
    for lat, lon in weather_points:
        key = f"{lat:.4f}:{lon:.4f}:10"
        cur.execute(
            """
            INSERT INTO weather_snapshots (cache_key, lat, lon, forecast_days, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (key, lat, lon, 10, json.dumps({"daily_forecast": weather_payload}, ensure_ascii=False), now.isoformat()),
        )

    risk_map = {
        weather_rows[0]["date"]: [1, 7, 15],
        weather_rows[1]["date"]: [3, 9],
        weather_rows[2]["date"]: [],
        weather_rows[3]["date"]: [1, 7, 13, 15],
        weather_rows[4]["date"]: [5, 11],
        weather_rows[5]["date"]: [],
        weather_rows[6]["date"]: [],
        weather_rows[7]["date"]: [9, 15],
        weather_rows[8]["date"]: [3],
        weather_rows[9]["date"]: [],
    }
    risk_level_score = {"medium": 58.0, "high": 74.0, "critical": 89.0}

    for day in weather_rows:
        day_sections = risk_map.get(day["date"], [])
        max_score = max([risk_level_score[cluster_meta[cid]["priority"]] for cid in day_sections], default=22.0)
        day_risk_level = "critical" if max_score >= 85 else "high" if max_score >= 70 else "low"
        day_summary = (
            "Ожидаются проблемные участки, диспетчеру стоит усилить мониторинг и профилактические выезды."
            if day_sections
            else "По текущему прогнозу существенных проблем с арыками в этот день не ожидается."
        )
        day_headline = (
            "Есть участки повышенного риска."
            if day_sections
            else "Существенных рисков не ожидается."
        )
        weather_summary = (
            f"{day['weather_label']}, до {int(day['temperature_max'])}°C, "
            f"осадки {day['precipitation_sum']:.1f} мм, ветер {day['wind_speed_max']:.0f} км/ч"
        )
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
                43.238949,
                76.889709,
                day["date"],
                max_score,
                day_risk_level,
                None,
                day_summary,
                json.dumps([], ensure_ascii=False),
                weather_summary,
                "",
                now.isoformat(),
                1,
                day_headline,
                day["weather_code"],
                day["weather_label"],
                day["weather_icon"],
            ),
        )

        for cluster_id in day_sections:
            meta = cluster_meta[cluster_id]
            score = risk_level_score[meta["priority"]]
            recommendations = [
                "Провести профилактическую очистку до начала осадков.",
                "Поставить участок на усиленный контроль районной бригады.",
                "После осадков выполнить повторный осмотр и фотофиксацию.",
            ]
            cur.execute(
                """
                INSERT INTO risk_forecasts (
                    section_key, source_cluster_id, address_line, district, lat, lon, risk_date, risk_score, risk_level,
                    possible_issue, ai_summary, recommendations_json, weather_summary, history_summary,
                    created_at, is_daily_summary, day_headline, weather_code, weather_label, weather_icon
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"cluster-{cluster_id}-{day['date']}",
                    cluster_id,
                    meta["address_line"],
                    meta["district"],
                    meta["lat"],
                    meta["lon"],
                    day["date"],
                    score,
                    meta["priority"],
                    meta["issue"],
                    meta["summary"],
                    json.dumps(recommendations, ensure_ascii=False),
                    weather_summary,
                    f"На участке уже есть активный инцидент со статусом {meta['status']}.",
                    now.isoformat(),
                    0,
                    None,
                    day["weather_code"],
                    day["weather_label"],
                    day["weather_icon"],
                ),
            )

    period_from = (now - timedelta(days=7)).isoformat()
    period_to = now.isoformat()
    markdown = district_stats_markdown(conn, period_from, period_to)
    export_path = EXPORTS_DIR / "aryk_ai_demo_report.md"
    export_path.write_text(markdown, encoding="utf-8")
    summary = "Демонстрационный AI-отчёт по обращениям за последние 7 дней."
    cur.execute(
        """
        INSERT INTO report_exports (report_type, period_from, period_to, file_path, summary, content_markdown, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("ai_period_summary", period_from, period_to, str(export_path), summary, markdown, now.isoformat()),
    )

    conn.commit()
    conn.close()

    print(f"Demo DB created: {DB_PATH}")
    print("Crews seeded: 8")
    print("Clusters seeded: 16")
    print("Reports seeded: 24")
    print("Predictions seeded: 10 days")


if __name__ == "__main__":
    main()
