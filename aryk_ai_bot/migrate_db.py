# migrate_db.py
# Безопасная миграция aryk_ai.db для ARYK.AI (добавляет недостающие таблицы/колонки/индексы)
#
# Запуск:
#   python migrate_db.py aryk_ai.db
#
# Рекомендация: остановите бота/сервер перед миграцией.

import sys
import sqlite3
from pathlib import Path
from datetime import datetime


def has_table(conn: sqlite3.Connection, table: str) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table,),
    )
    return cur.fetchone() is not None


def get_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    cols: set[str] = set()
    try:
        cur = conn.execute(f"PRAGMA table_info({table})")
        for row in cur.fetchall():
            # row: cid, name, type, notnull, dflt_value, pk
            cols.add(row[1])
    except sqlite3.Error:
        pass
    return cols


def ensure_table_clusters(conn: sqlite3.Connection) -> None:
    # На случай, если базы вообще нет или она пустая.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS clusters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            centroid_lat REAL,
            centroid_lon REAL,
            first_report_at TEXT,
            last_report_at TEXT,
            district TEXT,
            status TEXT DEFAULT 'open',
            reports_count INTEGER DEFAULT 0
        )
        """
    )


def ensure_table_reports(conn: sqlite3.Connection) -> None:
    conn.execute(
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

    # Миграция колонки photo_paths (для локальных фото)
    cols = get_columns(conn, "reports")
    if "photo_paths" not in cols:
        conn.execute("ALTER TABLE reports ADD COLUMN photo_paths TEXT")
    for column_sql in [
        ("ai_category", "ALTER TABLE reports ADD COLUMN ai_category TEXT"),
        ("ai_priority", "ALTER TABLE reports ADD COLUMN ai_priority TEXT"),
        ("ai_summary", "ALTER TABLE reports ADD COLUMN ai_summary TEXT"),
        ("ai_recommended_action", "ALTER TABLE reports ADD COLUMN ai_recommended_action TEXT"),
        ("ai_confidence", "ALTER TABLE reports ADD COLUMN ai_confidence REAL"),
        ("ai_duplicate_hint", "ALTER TABLE reports ADD COLUMN ai_duplicate_hint INTEGER"),
        ("ai_status", "ALTER TABLE reports ADD COLUMN ai_status TEXT"),
        ("ai_error", "ALTER TABLE reports ADD COLUMN ai_error TEXT"),
        ("ai_raw_json", "ALTER TABLE reports ADD COLUMN ai_raw_json TEXT"),
        ("ai_processed_at", "ALTER TABLE reports ADD COLUMN ai_processed_at TEXT"),
    ]:
        if column_sql[0] not in cols:
            conn.execute(column_sql[1])

    # Приведём NULL к [] чтобы фронтенд не спотыкался
    conn.execute("UPDATE reports SET photo_paths='[]' WHERE photo_paths IS NULL")
    conn.execute("UPDATE reports SET ai_status='pending' WHERE ai_status IS NULL")


def ensure_table_crews(conn: sqlite3.Connection) -> None:
    conn.execute(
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


def ensure_table_crew_routes(conn: sqlite3.Connection) -> None:
    conn.execute(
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


def ensure_table_report_exports(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS report_exports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_type TEXT,
            period_from TEXT,
            period_to TEXT,
            file_path TEXT,
            summary TEXT,
            content_markdown TEXT,
            created_at TEXT
        )
        """
    )


def ensure_table_weather_snapshots(conn: sqlite3.Connection) -> None:
    conn.execute(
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


def ensure_table_risk_forecasts(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS risk_forecasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section_key TEXT,
            source_cluster_id INTEGER,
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
            created_at TEXT
        )
        """
    )


def ensure_indexes(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_cluster_created ON reports(cluster_id, created_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_ai_processed ON reports(ai_processed_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_clusters_status_last ON clusters(status, last_report_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_crew_routes_crew_planned_seq ON crew_routes(crew_id, planned_at, seq)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_risk_forecasts_score_date ON risk_forecasts(risk_score, risk_date)"
    )


def backup_db(db_path: Path) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.with_suffix(db_path.suffix + f".bak_{ts}")
    backup_path.write_bytes(db_path.read_bytes())
    return backup_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python migrate_db.py aryk_ai.db")
        sys.exit(1)

    db_path = Path(sys.argv[1]).resolve()
    if not db_path.exists():
        print(f"DB not found: {db_path}")
        print("Create empty DB and apply schema…")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db_path.touch()

    # Бэкап
    try:
        bak = backup_db(db_path)
        print(f"Backup created: {bak}")
    except Exception as e:
        print(f"WARNING: could not create backup: {e}")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN")

        # Базовые таблицы (на случай пустой/старой БД)
        ensure_table_clusters(conn)
        ensure_table_reports(conn)

        # Таблицы маршрутов/бригад
        ensure_table_crews(conn)
        ensure_table_crew_routes(conn)
        ensure_table_report_exports(conn)
        ensure_table_weather_snapshots(conn)
        ensure_table_risk_forecasts(conn)

        # Индексы для скорости
        ensure_indexes(conn)

        conn.execute("COMMIT")
        print("Migration OK ✅")
        print("What was ensured:")
        print(" - clusters table")
        print(" - reports table + column reports.photo_paths")
        print(" - crews table")
        print(" - crew_routes table")
        print(" - indexes for faster queries")
    except Exception as e:
        conn.execute("ROLLBACK")
        print(f"Migration FAILED ❌: {e}")
        print("No changes were committed (rollback done).")
        sys.exit(2)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
