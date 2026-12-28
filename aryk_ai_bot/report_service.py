from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from gemini_service import generate_report_markdown


def ensure_report_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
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
    conn.commit()


def build_report_payload(conn: sqlite3.Connection, period_from: str, period_to: str) -> Dict[str, Any]:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute(
        """
        SELECT COUNT(*) as total_reports,
               SUM(CASE WHEN ai_processed_at IS NOT NULL THEN 1 ELSE 0 END) as ai_total
        FROM reports
        WHERE created_at BETWEEN ? AND ?
        """,
        (period_from, period_to),
    )
    report_stats = cur.fetchone()

    cur.execute(
        """
        SELECT COUNT(*) as total_incidents,
               SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) as open_total,
               SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) as in_progress_total,
               SUM(CASE WHEN status='resolved' THEN 1 ELSE 0 END) as resolved_total
        FROM clusters
        WHERE last_report_at BETWEEN ? AND ?
        """,
        (period_from, period_to),
    )
    incident_stats = cur.fetchone()

    cur.execute(
        """
        SELECT
            c.id as cluster_id,
            c.status,
            c.reports_count,
            c.district,
            c.address_line,
            c.centroid_lat,
            c.centroid_lon,
            r.ai_summary,
            r.ai_priority,
            r.ai_category,
            r.text
        FROM clusters c
        LEFT JOIN reports r ON r.id = (
            SELECT rr.id
            FROM reports rr
            WHERE rr.cluster_id = c.id
            ORDER BY rr.created_at DESC
            LIMIT 1
        )
        WHERE c.last_report_at BETWEEN ? AND ?
        ORDER BY c.reports_count DESC, c.last_report_at DESC
        LIMIT 12
        """,
        (period_from, period_to),
    )
    incidents = [dict(row) for row in cur.fetchall()]

    cur.execute(
        """
        SELECT
            COALESCE(NULLIF(c.district, ''), 'Район не определён') as district,
            COUNT(r.id) as reports_total,
            COUNT(DISTINCT c.id) as incidents_total,
            COUNT(DISTINCT CASE WHEN c.status='open' THEN c.id END) as open_total,
            COUNT(DISTINCT CASE WHEN c.status='in_progress' THEN c.id END) as in_progress_total,
            COUNT(DISTINCT CASE WHEN c.status='resolved' THEN c.id END) as resolved_total
        FROM reports r
        LEFT JOIN clusters c ON c.id = r.cluster_id
        WHERE r.created_at BETWEEN ? AND ?
        GROUP BY COALESCE(NULLIF(c.district, ''), 'Район не определён')
        ORDER BY reports_total DESC, district ASC
        """,
        (period_from, period_to),
    )
    district_stats = [dict(row) for row in cur.fetchall()]

    return {
        "period": {"from": period_from, "to": period_to},
        "metrics": {
            "reports_total": int(report_stats["total_reports"] or 0),
            "ai_processed_total": int(report_stats["ai_total"] or 0),
            "incidents_total": int(incident_stats["total_incidents"] or 0),
            "open_total": int(incident_stats["open_total"] or 0),
            "in_progress_total": int(incident_stats["in_progress_total"] or 0),
            "resolved_total": int(incident_stats["resolved_total"] or 0),
        },
        "district_stats": district_stats,
        "top_incidents": incidents,
    }


def generate_report_export(
    *,
    db_path: str,
    export_dir: Path,
    period_from: str,
    period_to: str,
) -> Dict[str, Any]:
    export_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_report_tables(conn)

    payload = build_report_payload(conn, period_from, period_to)
    ai_result = generate_report_markdown(payload)
    markdown = ai_result["markdown"]
    created_at = datetime.utcnow().isoformat()
    filename = f"aryk_ai_report_{created_at.replace(':', '').replace('-', '')[:15]}.md"
    path = export_dir / filename
    path.write_text(markdown, encoding="utf-8")

    summary = ""
    for line in markdown.splitlines():
        if line.strip() and not line.startswith("#"):
            summary = line.strip()
            break

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO report_exports (report_type, period_from, period_to, file_path, summary, content_markdown, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("ai_period_summary", period_from, period_to, str(path), summary, markdown, created_at),
    )
    export_id = cur.lastrowid
    conn.commit()
    conn.close()

    return {
        "id": int(export_id),
        "file_path": str(path),
        "filename": filename,
        "summary": summary,
        "created_at": created_at,
        "period_from": period_from,
        "period_to": period_to,
        "source": ai_result.get("source", "fallback"),
    }


def list_report_exports(db_path: str) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_report_tables(conn)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, report_type, period_from, period_to, file_path, summary, created_at
        FROM report_exports
        ORDER BY created_at DESC
        LIMIT 50
        """
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def get_report_export(db_path: str, export_id: int) -> Dict[str, Any] | None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_report_tables(conn)
    cur = conn.cursor()
    cur.execute("SELECT * FROM report_exports WHERE id=?", (export_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None
