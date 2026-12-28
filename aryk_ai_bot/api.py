from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv
from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from prediction_service import list_predictions, rebuild_predictions
from report_service import generate_report_export, get_report_export, list_report_exports
from gemini_service import assistant_chat_reply
from address_service import backfill_missing_addresses, ensure_address_columns, ensure_geocode_tables

load_dotenv()

DB_PATH = os.getenv("DATABASE", "aryk_ai.db")
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
EXPORTS_DIR = Path(os.getenv("EXPORTS_DIR", "exports"))
PUBLIC_MEDIA_PREFIX = os.getenv("PUBLIC_MEDIA_PREFIX", "/media").rstrip("/")
OSRM_URL = (os.getenv("OSRM_URL", "") or "").strip().rstrip("/")
if OSRM_URL in {"/", "\\"} or OSRM_URL.startswith("/"):
    OSRM_URL = ""

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="ARYK.AI Monitoring API", version="2.0")

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount(PUBLIC_MEDIA_PREFIX, StaticFiles(directory=str(MEDIA_DIR)), name="media")


def ensure_source_columns(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    for table_name, required in {
        "clusters": [
            ("source_type", "ALTER TABLE clusters ADD COLUMN source_type TEXT DEFAULT 'manual'"),
        ],
        "reports": [
            ("source_type", "ALTER TABLE reports ADD COLUMN source_type TEXT DEFAULT 'manual'"),
            ("auto_sensor_id", "ALTER TABLE reports ADD COLUMN auto_sensor_id TEXT"),
        ],
    }.items():
        cur.execute(f"PRAGMA table_info({table_name})")
        cols = {row[1] for row in cur.fetchall()}
        for name, sql in required:
            if name not in cols:
                cur.execute(sql)
    conn.commit()

with sqlite3.connect(DB_PATH) as _bootstrap_conn:
    ensure_geocode_tables(_bootstrap_conn)
    ensure_address_columns(_bootstrap_conn)
    ensure_source_columns(_bootstrap_conn)
    try:
        backfill_missing_addresses(_bootstrap_conn)
    except Exception:
        pass


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def safe_json_list(value: Optional[str]) -> List[str]:
    if not value:
        return []
    try:
        data = json.loads(value)
        if isinstance(data, list):
            out: List[str] = []
            for item in data:
                if not item:
                    continue
                normalized = str(item).replace("\\", "/").strip()
                if normalized.startswith("./"):
                    normalized = normalized[2:]
                if normalized.startswith("/"):
                    normalized = normalized.lstrip("/")
                if normalized.startswith("media/"):
                    normalized = normalized[6:]
                out.append(normalized)
            return out
    except Exception:
        pass
    return []


def safe_json_object(value: Optional[str]) -> Dict[str, Any]:
    if not value:
        return {}
    try:
        data = json.loads(value)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def safe_iso(value: Optional[str]) -> str:
    return value or ""


def latest_report_subquery() -> str:
    return """
        SELECT rr.id
        FROM reports rr
        WHERE rr.cluster_id = c.id
        ORDER BY rr.created_at DESC
        LIMIT 1
    """


def _status_list(status: str) -> List[str]:
    allowed = {"open", "in_progress", "resolved"}
    items = [part.strip() for part in (status or "").split(",") if part.strip()]
    filtered = [item for item in items if item in allowed]
    return filtered or ["open", "in_progress", "resolved"]


def _report_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "cluster_id": int(row["cluster_id"]) if row["cluster_id"] is not None else None,
        "username": row["username"] or "",
        "text": row["text"] or "",
        "lang": row["lang"] or "",
        "lat": row["lat"],
        "lon": row["lon"],
        "created_at": safe_iso(row["created_at"]),
        "photos": safe_json_list(row["photo_paths"]),
        "address_line": row["address_line"] or "",
        "district": row["district"] or "",
        "source_type": row["source_type"] or "manual",
        "auto_sensor_id": row["auto_sensor_id"] or "",
        "ai": {
            "category": row["ai_category"],
            "priority": row["ai_priority"],
            "summary": row["ai_summary"],
            "recommended_action": row["ai_recommended_action"],
            "confidence": row["ai_confidence"],
            "duplicate_hint": bool(row["ai_duplicate_hint"]) if row["ai_duplicate_hint"] is not None else None,
            "status": row["ai_status"] or "pending",
            "error": row["ai_error"],
            "raw": safe_json_object(row["ai_raw_json"]),
            "processed_at": safe_iso(row["ai_processed_at"]),
        },
    }


def _cluster_to_dict(cur: sqlite3.Cursor, row: sqlite3.Row, reports_per_incident: int) -> Dict[str, Any]:
    cid = int(row["cluster_id"])
    reports: List[Dict[str, Any]] = []
    if reports_per_incident > 0:
        cur.execute(
            """
            SELECT
                id, cluster_id, username, text, lang, lat, lon, photo_paths, address_line, district, source_type, auto_sensor_id, created_at,
                ai_category, ai_priority, ai_summary, ai_recommended_action,
                ai_confidence, ai_duplicate_hint, ai_status, ai_error, ai_raw_json, ai_processed_at
            FROM reports
            WHERE cluster_id=?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (cid, reports_per_incident),
        )
        reports = [_report_to_dict(rep) for rep in cur.fetchall()]

    latest_ai = reports[0]["ai"] if reports else {
        "category": row["ai_category"],
        "priority": row["ai_priority"],
        "summary": row["ai_summary"],
        "recommended_action": row["ai_recommended_action"],
        "confidence": row["ai_confidence"],
        "duplicate_hint": bool(row["ai_duplicate_hint"]) if row["ai_duplicate_hint"] is not None else None,
        "status": row["ai_status"] or "pending",
        "error": row["ai_error"],
        "raw": safe_json_object(row["ai_raw_json"]),
        "processed_at": safe_iso(row["ai_processed_at"]),
    }

    return {
        "cluster_id": cid,
        "status": row["status"] or "open",
        "centroid": {"lat": row["centroid_lat"], "lon": row["centroid_lon"]},
        "address_line": row["address_line"] or "",
        "district": row["district"] or "",
        "source_type": row["source_type"] or "manual",
        "first_report_at": safe_iso(row["first_report_at"]),
        "last_report_at": safe_iso(row["last_report_at"]),
        "reports_count": int(row["reports_count"] or 0),
        "latest_report_text": row["latest_text"] or "",
        "latest_ai": latest_ai,
        "reports": reports,
    }


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None

    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _period_bounds(period_from: Optional[str], period_to: Optional[str], default_days: int = 7) -> Tuple[str, str]:
    to_dt = _parse_iso_datetime(period_to) or datetime.utcnow()
    from_dt = _parse_iso_datetime(period_from) or (to_dt - timedelta(days=default_days))
    return from_dt.isoformat(), to_dt.isoformat()


_ROUTE_GEOM_CACHE: Dict[Tuple[int, str], Tuple[float, List[List[float]]]] = {}
_ROUTE_GEOM_TTL_SEC = 60


def _osrm_build_route_geometry_latlon(points_latlon: List[Tuple[float, float]]) -> List[List[float]]:
    if not OSRM_URL or len(points_latlon) < 2:
        return []

    coords = ";".join([f"{lon:.6f},{lat:.6f}" for (lat, lon) in points_latlon])
    url = f"{OSRM_URL}/route/v1/driving/{coords}"
    params = {"overview": "full", "geometries": "geojson", "steps": "false"}

    try:
        response = requests.get(url, params=params, timeout=15)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    if str(payload.get("code", "")).lower() != "ok":
        return []

    geometry = ((payload.get("routes") or [{}])[0].get("geometry") or {}).get("coordinates") or []
    return [[float(point[1]), float(point[0])] for point in geometry if isinstance(point, (list, tuple)) and len(point) >= 2]


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/index.html")
def index_html():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/style.css")
def css():
    return FileResponse(BASE_DIR / "style.css", media_type="text/css")


@app.get("/script.js")
def js():
    return FileResponse(BASE_DIR / "script.js", media_type="application/javascript")


@app.get("/api/platform/overview")
def platform_overview() -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            COUNT(*) as incidents_total,
            SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) as open_total,
            SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) as in_progress_total,
            SUM(CASE WHEN status='resolved' THEN 1 ELSE 0 END) as resolved_total
        FROM clusters
        """
    )
    incidents = cur.fetchone()

    cur.execute(
        """
        SELECT
            COUNT(*) as reports_total,
            SUM(CASE WHEN ai_processed_at IS NOT NULL THEN 1 ELSE 0 END) as ai_processed_total,
            SUM(CASE WHEN ai_priority IN ('high', 'critical') THEN 1 ELSE 0 END) as urgent_ai_total
        FROM reports
        """
    )
    reports = cur.fetchone()

    cur.execute("SELECT COUNT(*) as crews_total FROM crews")
    crews = cur.fetchone()
    conn.close()

    predictions = list_predictions(DB_PATH)
    top_prediction = None
    for day in predictions:
        if day.get("sections"):
            top_prediction = {
                "risk_date": day.get("date"),
                "risk_level": day["sections"][0].get("risk_level"),
                "risk_score": day["sections"][0].get("risk_score"),
            }
            break

    return {
        "incidents_total": int(incidents["incidents_total"] or 0),
        "open_total": int(incidents["open_total"] or 0),
        "in_progress_total": int(incidents["in_progress_total"] or 0),
        "resolved_total": int(incidents["resolved_total"] or 0),
        "reports_total": int(reports["reports_total"] or 0),
        "ai_processed_total": int(reports["ai_processed_total"] or 0),
        "urgent_ai_total": int(reports["urgent_ai_total"] or 0),
        "crews_total": int(crews["crews_total"] or 0),
        "top_prediction": top_prediction,
        "generated_at": datetime.utcnow().isoformat(),
    }


@app.get("/api/incidents")
def get_incidents(
    status: str = Query(default="open,in_progress,resolved"),
    source_type: str = Query(default="all"),
    since: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    reports_per_incident: int = Query(default=3, ge=0, le=10),
) -> List[Dict[str, Any]]:
    statuses = _status_list(status)

    conn = db()
    cur = conn.cursor()

    where = [f"c.status IN ({','.join(['?'] * len(statuses))})"]
    params: List[Any] = list(statuses)
    if source_type in {"manual", "automatic"}:
        where.append("COALESCE(c.source_type, 'manual') = ?")
        params.append(source_type)
    if since:
        where.append("c.last_report_at >= ?")
        params.append(since)

    cur.execute(
        f"""
        SELECT
            c.id as cluster_id,
            c.status,
            c.centroid_lat,
            c.centroid_lon,
            c.address_line,
            c.district,
            c.source_type,
            c.first_report_at,
            c.last_report_at,
            c.reports_count,
            r.text as latest_text,
            r.ai_category,
            r.ai_priority,
            r.ai_summary,
            r.ai_recommended_action,
            r.ai_confidence,
            r.ai_duplicate_hint,
            r.ai_status,
            r.ai_error,
            r.ai_raw_json,
            r.ai_processed_at
        FROM clusters c
        LEFT JOIN reports r ON r.id = ({latest_report_subquery()})
        WHERE {' AND '.join(where)}
        ORDER BY c.last_report_at DESC
        LIMIT ?
        """,
        (*params, limit),
    )

    rows = cur.fetchall()
    payload = [_cluster_to_dict(cur, row, reports_per_incident) for row in rows]
    conn.close()
    return payload


@app.get("/api/reports")
def get_reports(
    status: str = Query(default="open,in_progress,resolved"),
    source_type: str = Query(default="all"),
    ai_priority: str = Query(default="all"),
    ai_category: str = Query(default="all"),
    period_from: Optional[str] = Query(default=None),
    period_to: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=3000),
) -> List[Dict[str, Any]]:
    statuses = _status_list(status)
    conn = db()
    cur = conn.cursor()

    where = [f"c.status IN ({','.join(['?'] * len(statuses))})"]
    params: List[Any] = list(statuses)
    if source_type in {"manual", "automatic"}:
        where.append("COALESCE(r.source_type, c.source_type, 'manual') = ?")
        params.append(source_type)
    if ai_priority != "all":
        where.append("COALESCE(r.ai_priority, 'unknown') = ?")
        params.append(ai_priority)
    if ai_category != "all":
        where.append("COALESCE(r.ai_category, 'other') = ?")
        params.append(ai_category)
    if period_from:
        where.append("r.created_at >= ?")
        params.append(period_from)
    if period_to:
        where.append("r.created_at <= ?")
        params.append(period_to)

    cur.execute(
        f"""
        SELECT
            r.id,
            r.cluster_id,
            r.username,
            r.text,
            r.lang,
            r.lat,
            r.lon,
            r.photo_paths,
            COALESCE(r.address_line, c.address_line) as address_line,
            COALESCE(r.district, c.district) as district,
            COALESCE(r.source_type, c.source_type, 'manual') as source_type,
            r.auto_sensor_id,
            r.created_at,
            r.ai_category,
            r.ai_priority,
            r.ai_summary,
            r.ai_recommended_action,
            r.ai_confidence,
            r.ai_duplicate_hint,
            r.ai_status,
            r.ai_error,
            r.ai_raw_json,
            r.ai_processed_at,
            c.status as cluster_status,
            c.reports_count,
            c.last_report_at
        FROM reports r
        LEFT JOIN clusters c ON c.id = r.cluster_id
        WHERE {' AND '.join(where)}
        ORDER BY r.created_at DESC
        LIMIT ?
        """,
        (*params, limit),
    )

    rows = cur.fetchall()
    payload = []
    for row in rows:
        item = _report_to_dict(row)
        item["cluster_status"] = row["cluster_status"] or "open"
        item["cluster_reports_count"] = int(row["reports_count"] or 0)
        item["cluster_last_report_at"] = safe_iso(row["last_report_at"])
        payload.append(item)

    conn.close()
    return payload


@app.get("/api/crews")
def get_crews() -> List[Dict[str, Any]]:
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT id, name, depot_lat, depot_lon FROM crews ORDER BY id ASC")
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "id": int(row["id"]),
            "name": row["name"] or f"Crew {row['id']}",
            "depot": {"lat": row["depot_lat"], "lon": row["depot_lon"]},
        }
        for row in rows
    ]


@app.get("/api/route/{crew_id}")
def get_route(
    crew_id: int,
    with_geometry: int = Query(default=1),
) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()

    cur.execute("SELECT id, name, depot_lat, depot_lon FROM crews WHERE id=?", (crew_id,))
    crew = cur.fetchone()
    if not crew:
        conn.close()
        return {"crew": None, "planned_at": None, "stops": []}

    cur.execute("SELECT planned_at FROM crew_routes WHERE crew_id=? ORDER BY planned_at DESC LIMIT 1", (crew_id,))
    latest = cur.fetchone()
    if not latest:
        conn.close()
        return {
            "crew": {
                "id": int(crew["id"]),
                "name": crew["name"] or f"Crew {crew_id}",
                "depot": {"lat": crew["depot_lat"], "lon": crew["depot_lon"]},
            },
            "planned_at": None,
            "stops": [],
        }

    planned_at = latest["planned_at"]
    cur.execute(
        """
        SELECT seq, cluster_id, eta_start, travel_sec, service_sec
        FROM crew_routes
        WHERE crew_id=? AND planned_at=?
        ORDER BY seq ASC
        """,
        (crew_id, planned_at),
    )

    stops: List[Dict[str, Any]] = [
        {
            "seq": 0,
            "type": "depot",
            "lat": crew["depot_lat"],
            "lon": crew["depot_lon"],
            "eta_start": None,
        }
    ]
    for row in cur.fetchall():
        cur.execute("SELECT centroid_lat, centroid_lon, status FROM clusters WHERE id=?", (row["cluster_id"],))
        cluster = cur.fetchone()
        if not cluster:
            continue
        stops.append(
            {
                "seq": int(row["seq"]) + 1,
                "type": "cluster",
                "cluster_id": int(row["cluster_id"]),
                "lat": cluster["centroid_lat"],
                "lon": cluster["centroid_lon"],
                "status": cluster["status"] or "open",
                "eta_start": row["eta_start"],
                "travel_sec": row["travel_sec"],
                "service_sec": row["service_sec"],
            }
        )
    conn.close()

    payload: Dict[str, Any] = {
        "crew": {
            "id": int(crew["id"]),
            "name": crew["name"] or f"Crew {crew_id}",
            "depot": {"lat": crew["depot_lat"], "lon": crew["depot_lon"]},
        },
        "planned_at": planned_at,
        "stops": stops,
    }

    if with_geometry == 1:
        cache_key = (crew_id, str(planned_at))
        now = time.time()
        cached = _ROUTE_GEOM_CACHE.get(cache_key)
        if cached and now - cached[0] < _ROUTE_GEOM_TTL_SEC:
            payload["route_geometry"] = cached[1]
        else:
            points = [(float(stop["lat"]), float(stop["lon"])) for stop in stops if stop.get("lat") is not None and stop.get("lon") is not None]
            geometry = _osrm_build_route_geometry_latlon(points)
            _ROUTE_GEOM_CACHE[cache_key] = (now, geometry)
            payload["route_geometry"] = geometry

    return payload


@app.post("/api/plan_routes")
def api_plan_routes(
    planning_hours: int = Query(default=24, ge=1, le=87600),
    service_min: int = Query(default=10, ge=1, le=240),
    max_age_hours: Optional[int] = Query(default=None, ge=1, le=87600),
    speed_kmh: float = Query(default=25.0, ge=1.0, le=200.0),
) -> Dict[str, Any]:
    try:
        from planner import plan_routes
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Planner import failed: {exc}")

    try:
        routes = plan_routes(
            db_path=DB_PATH,
            osrm_url=OSRM_URL or None,
            planning_hours=int(planning_hours),
            service_min=int(service_min),
            speed_kmh=float(speed_kmh),
            max_age_hours=int(max_age_hours) if max_age_hours is not None else None,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT planned_at FROM crew_routes ORDER BY planned_at DESC LIMIT 1")
    row = cur.fetchone()
    conn.close()

    _ROUTE_GEOM_CACHE.clear()
    return {
        "ok": True,
        "planned_at": row["planned_at"] if row else None,
        "planning_hours": int(planning_hours),
        "service_min": int(service_min),
        "routes": {int(key): [int(item) for item in value] for key, value in (routes or {}).items()},
        "total_stops": int(sum(len(value) for value in (routes or {}).values())),
    }


@app.post("/api/cluster/{cluster_id}/delete")
def delete_cluster(cluster_id: int) -> Dict[str, Any]:
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM clusters WHERE id=?", (cluster_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Cluster not found")

    cur.execute("DELETE FROM reports WHERE cluster_id=?", (cluster_id,))
    cur.execute("DELETE FROM crew_routes WHERE cluster_id=?", (cluster_id,))
    cur.execute("DELETE FROM risk_forecasts WHERE source_cluster_id=?", (cluster_id,))
    cur.execute("DELETE FROM clusters WHERE id=?", (cluster_id,))
    conn.commit()
    conn.close()
    _ROUTE_GEOM_CACHE.clear()
    return {"ok": True, "deleted_cluster_id": cluster_id}


@app.post("/api/cluster/{cluster_id}/status")
def update_cluster_status(
    cluster_id: int,
    status: str = Query(...),
) -> Dict[str, Any]:
    allowed = {"open", "in_progress", "resolved"}
    if status not in allowed:
        raise HTTPException(status_code=400, detail="Unsupported status")

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM clusters WHERE id=?", (cluster_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Cluster not found")

    cur.execute("UPDATE clusters SET status=? WHERE id=?", (status, cluster_id))
    conn.commit()
    conn.close()
    return {"ok": True, "cluster_id": cluster_id, "status": status}


@app.get("/api/report_exports")
def report_exports() -> List[Dict[str, Any]]:
    return list_report_exports(DB_PATH)


@app.get("/api/report_exports/{export_id}")
def report_export_detail(export_id: int) -> Dict[str, Any]:
    export_row = get_report_export(DB_PATH, export_id)
    if not export_row:
        raise HTTPException(status_code=404, detail="Export not found")
    return export_row


@app.post("/api/reports/export")
def export_reports(
    period_from: Optional[str] = Query(default=None),
    period_to: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    period_from_iso, period_to_iso = _period_bounds(period_from, period_to, default_days=7)
    try:
        return generate_report_export(
            db_path=DB_PATH,
            export_dir=EXPORTS_DIR / "reports",
            period_from=period_from_iso,
            period_to=period_to_iso,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Export failed: {exc}")


@app.get("/api/report_exports/{export_id}/download")
def download_report_export(export_id: int):
    export_row = get_report_export(DB_PATH, export_id)
    if not export_row:
        raise HTTPException(status_code=404, detail="Export not found")

    file_path = Path(export_row["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Export file missing")

    return FileResponse(file_path, filename=file_path.name, media_type="text/markdown")


@app.get("/api/predictions")
def predictions(forecast_days: int = Query(default=10, ge=3, le=16)) -> List[Dict[str, Any]]:
    items = list_predictions(DB_PATH)
    if items:
        return items
    try:
        return rebuild_predictions(DB_PATH, forecast_days)
    except Exception:
        return []


@app.post("/api/predictions/rebuild")
def predictions_rebuild(forecast_days: int = Query(default=10, ge=3, le=16)) -> Dict[str, Any]:
    try:
        items = rebuild_predictions(DB_PATH, forecast_days)
        return {"ok": True, "count": len(items), "items": items}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Prediction rebuild failed: {exc}")


def _media_urls(photos: List[str]) -> List[str]:
    return [f"{PUBLIC_MEDIA_PREFIX}/{p}" for p in photos if p]


def _vr_incident(item: Dict[str, Any]) -> Dict[str, Any]:
    """Инцидент в компактном виде для VR-клиента (Unity, Newtonsoft.Json)."""
    for rep in item.get("reports", []):
        rep["photo_urls"] = _media_urls(rep.get("photos", []))
        rep.get("ai", {}).pop("raw", None)
    item.get("latest_ai", {}).pop("raw", None)
    photos: List[str] = []
    for rep in item.get("reports", []):
        photos.extend(rep["photo_urls"])
    item["photo_urls"] = photos
    return item


@app.get("/api/vr/scene")
def vr_scene(
    include_resolved: int = Query(default=1),
    reports_per_incident: int = Query(default=5, ge=0, le=10),
    with_route_geometry: int = Query(default=1),
) -> Dict[str, Any]:
    """Единый снимок данных для VR-карты: сводка, инциденты, прогноз рисков, бригады и маршруты."""
    status = "open,in_progress,resolved" if include_resolved else "open,in_progress"
    incidents = get_incidents(
        status=status, source_type="all", since=None, limit=5000, reports_per_incident=reports_per_incident
    )
    crews_payload: List[Dict[str, Any]] = []
    for crew in get_crews():
        try:
            route = get_route(crew["id"], with_geometry=with_route_geometry)
        except Exception:
            route = {"planned_at": None, "stops": [], "route_geometry": []}
        crews_payload.append(
            {
                **crew,
                "planned_at": route.get("planned_at"),
                "stops": route.get("stops", []),
                "route_geometry": route.get("route_geometry", []),
            }
        )
    return {
        "generated_at": datetime.utcnow().isoformat(),
        "overview": platform_overview(),
        "incidents": [_vr_incident(item) for item in incidents],
        "predictions": list_predictions(DB_PATH),
        "crews": crews_payload,
    }


@app.get("/api/vr/incident/{cluster_id}")
def vr_incident(cluster_id: int, reports_limit: int = Query(default=20, ge=1, le=100)) -> Dict[str, Any]:
    """Полная карточка инцидента: все сообщения, фото, AI-анализ и прогноз риска по этой точке."""
    items = get_incidents(
        status="open,in_progress,resolved", source_type="all", since=None, limit=5000, reports_per_incident=0
    )
    base = next((it for it in items if it["cluster_id"] == cluster_id), None)
    if not base:
        raise HTTPException(status_code=404, detail="Cluster not found")

    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            id, cluster_id, username, text, lang, lat, lon, photo_paths, address_line, district, source_type, auto_sensor_id, created_at,
            ai_category, ai_priority, ai_summary, ai_recommended_action,
            ai_confidence, ai_duplicate_hint, ai_status, ai_error, ai_raw_json, ai_processed_at
        FROM reports
        WHERE cluster_id=?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (cluster_id, reports_limit),
    )
    base["reports"] = [_report_to_dict(row) for row in cur.fetchall()]
    conn.close()

    forecast = []
    for day in list_predictions(DB_PATH):
        for section in day.get("sections", []):
            if section.get("source_cluster_id") == cluster_id:
                forecast.append({"date": day.get("date"), "weather": day.get("weather"), **section})
    base = _vr_incident(base)
    base["forecast"] = forecast
    return base


@app.post("/api/assistant/chat")
def assistant_chat(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    message = str(payload.get("message") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is required")

    history_raw = payload.get("history") or []
    history: List[Dict[str, Any]] = history_raw if isinstance(history_raw, list) else []

    try:
        return assistant_chat_reply(message=message, history=history)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Assistant chat failed: {exc}")
