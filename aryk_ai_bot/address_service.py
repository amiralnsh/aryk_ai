from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict

import requests

NOMINATIM_REVERSE_URL = os.getenv("GEOCODER_REVERSE_URL", "https://nominatim.openstreetmap.org/reverse")
GEOCODER_USER_AGENT = os.getenv("GEOCODER_USER_AGENT", "ARYK.AI/1.0 (local deployment)")

KNOWN_DISTRICTS = {
    "алмалин": "Алмалинский район",
    "aлмалин": "Алмалинский район",
    "ауэзов": "Ауэзовский район",
    "auezov": "Ауэзовский район",
    "бостандык": "Бостандыкский район",
    "жетысу": "Жетысуский район",
    "жетісу": "Жетысуский район",
    "medeu": "Медеуский район",
    "медеу": "Медеуский район",
    "наурызбай": "Наурызбайский район",
    "nauryzbay": "Наурызбайский район",
    "турксиб": "Турксибский район",
}


def _direct_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def ensure_geocode_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS geocode_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cache_key TEXT UNIQUE,
            lat REAL,
            lon REAL,
            payload_json TEXT,
            created_at TEXT
        )
        """
    )
    conn.commit()


def ensure_address_columns(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    for table_name, required in {
        "clusters": [
            ("address_line", "ALTER TABLE clusters ADD COLUMN address_line TEXT"),
        ],
        "reports": [
            ("address_line", "ALTER TABLE reports ADD COLUMN address_line TEXT"),
            ("district", "ALTER TABLE reports ADD COLUMN district TEXT"),
        ],
    }.items():
        cur.execute(f"PRAGMA table_info({table_name})")
        cols = {row[1] for row in cur.fetchall()}
        for name, sql in required:
            if name not in cols:
                cur.execute(sql)
    conn.commit()


def reverse_geocode(
    *,
    conn: sqlite3.Connection,
    lat: float,
    lon: float,
    cache_days: int = 120,
) -> Dict[str, Any]:
    ensure_geocode_tables(conn)
    ensure_address_columns(conn)
    key = f"{lat:.5f}:{lon:.5f}"
    cur = conn.cursor()
    cur.execute("SELECT payload_json, created_at FROM geocode_cache WHERE cache_key=?", (key,))
    row = cur.fetchone()
    if row and row[0] and row[1]:
        try:
            created_at = datetime.fromisoformat(row[1])
            if datetime.utcnow() - created_at < timedelta(days=cache_days):
                return json.loads(row[0])
        except Exception:
            pass

    payload = _fetch_reverse_geocode(lat=lat, lon=lon)
    if not payload and row and row[0]:
        try:
            return json.loads(row[0])
        except Exception:
            return _empty_address(lat, lon)

    parsed = _parse_reverse_payload(payload, lat=lat, lon=lon)
    cur.execute(
        """
        INSERT INTO geocode_cache (cache_key, lat, lon, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json=excluded.payload_json,
            created_at=excluded.created_at
        """,
        (key, lat, lon, json.dumps(parsed, ensure_ascii=False), datetime.utcnow().isoformat()),
    )
    conn.commit()
    return parsed


def backfill_missing_addresses(conn: sqlite3.Connection, limit: int = 300) -> None:
    ensure_geocode_tables(conn)
    ensure_address_columns(conn)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id, lat, lon
        FROM reports
        WHERE COALESCE(address_line, '') = ''
          AND lat IS NOT NULL
          AND lon IS NOT NULL
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    )
    reports = cur.fetchall()
    for row in reports:
        resolved = reverse_geocode(conn=conn, lat=float(row[1]), lon=float(row[2]))
        cur.execute(
            "UPDATE reports SET address_line=?, district=? WHERE id=?",
            (resolved.get("address_line") or "Адрес уточняется", resolved.get("district") or "", int(row[0])),
        )

    cur.execute(
        """
        SELECT id, centroid_lat, centroid_lon
        FROM clusters
        WHERE COALESCE(address_line, '') = ''
          AND centroid_lat IS NOT NULL
          AND centroid_lon IS NOT NULL
        ORDER BY last_report_at DESC
        LIMIT ?
        """,
        (limit,),
    )
    clusters = cur.fetchall()
    for row in clusters:
        resolved = reverse_geocode(conn=conn, lat=float(row[1]), lon=float(row[2]))
        cur.execute(
            "UPDATE clusters SET address_line=?, district=? WHERE id=?",
            (resolved.get("address_line") or "Адрес уточняется", resolved.get("district") or "", int(row[0])),
        )

    conn.commit()


def _fetch_reverse_geocode(*, lat: float, lon: float) -> Dict[str, Any]:
    params = {
        "format": "jsonv2",
        "lat": lat,
        "lon": lon,
        "zoom": 18,
        "addressdetails": 1,
        "accept-language": "ru",
    }
    headers = {"User-Agent": GEOCODER_USER_AGENT}
    try:
        with _direct_session() as session:
            response = session.get(NOMINATIM_REVERSE_URL, params=params, headers=headers, timeout=20)
            response.raise_for_status()
            return response.json()
    except Exception:
        return {}


def _parse_reverse_payload(payload: Dict[str, Any], *, lat: float, lon: float) -> Dict[str, Any]:
    if not payload:
        return _empty_address(lat, lon)

    address = payload.get("address") or {}
    street = (
        address.get("road")
        or address.get("pedestrian")
        or address.get("footway")
        or address.get("residential")
        or address.get("path")
        or address.get("cycleway")
        or address.get("street")
        or ""
    ).strip()
    house_number = (
        address.get("house_number")
        or address.get("house")
        or address.get("building")
        or ""
    ).strip()
    district_raw = (
        address.get("city_district")
        or address.get("borough")
        or address.get("suburb")
        or address.get("district")
        or address.get("county")
        or payload.get("display_name")
        or ""
    )
    district = _normalize_district(str(district_raw))

    if street and house_number:
        address_line = f"{street}, {house_number}"
    elif street:
        address_line = street
    else:
        display_name = str(payload.get("display_name") or "").strip()
        address_line = ", ".join([part.strip() for part in display_name.split(",")[:2] if part.strip()]) or "Адрес уточняется"

    full_address = f"{address_line}, {district}" if district and district not in address_line else address_line
    return {
        "address_line": address_line,
        "district": district,
        "full_address": full_address,
        "street": street,
        "house_number": house_number,
        "lat": lat,
        "lon": lon,
    }


def _normalize_district(raw: str) -> str:
    value = (raw or "").strip()
    low = value.lower()
    for needle, normalized in KNOWN_DISTRICTS.items():
        if needle in low:
            return normalized
    return value


def _empty_address(lat: float, lon: float) -> Dict[str, Any]:
    return {
        "address_line": "Адрес уточняется",
        "district": "",
        "full_address": "Адрес уточняется",
        "street": "",
        "house_number": "",
        "lat": lat,
        "lon": lon,
    }
