# planner.py
"""
ARYK.AI — планирование маршрутов бригад (VRP)

Что делает:
- Берёт активные кластеры (open, in_progress) из SQLite
- Берёт бригады (crews) и их депо
- Раздаёт кластеры по ближайшему депо (простое распределение)
- Для каждой бригады решает TSP/VRP (1 машина) через Google OR-Tools
- Записывает результат в таблицу crew_routes:
  (crew_id, planned_at, seq, cluster_id, eta_start, travel_sec, service_sec)

OSRM:
- Если задан osrm_url, для матрицы времени используется OSRM /table
- Иначе fallback: время = расстояние по прямой / speed_kmh
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import requests
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from utils import haversine_m

# -------------------- Константы по умолчанию --------------------
DEFAULT_SPEED_KMH = 25.0     # если нет OSRM
DEFAULT_SERVICE_MIN = 20     # обслуживание одной точки (мин)
DEFAULT_PLANNING_HOURS = 8   # горизонт планирования (час)


# -------------------- Утилиты --------------------
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return float(haversine_m(lat1, lon1, lat2, lon2)) / 1000.0


def build_time_matrix(
    points: List[Tuple[float, float]],
    osrm_url: Optional[str],
    speed_kmh: float = DEFAULT_SPEED_KMH,
) -> List[List[int]]:
    """
    Возвращает матрицу времени (сек) между всеми точками.
    points: [(lat, lon), ...] порядок важен.
    Если osrm_url задан, пытаемся спросить OSRM Table API; иначе считаем по прямой.
    """
    n = len(points)
    if n == 0:
        return []

    # --- OSRM table API ---
    if osrm_url:
        try:
            coords = ";".join([f"{lon:.6f},{lat:.6f}" for lat, lon in points])
            url = f"{osrm_url.rstrip('/')}/table/v1/driving/{coords}?annotations=duration"
            resp = requests.get(url, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            durations = data.get("durations")
            if durations and len(durations) == n:
                # durations[i][j] — секунды
                return [[int(max(0, d or 0)) for d in row] for row in durations]
        except Exception:
            # если OSRM недоступен — упадём в простой режим
            pass

    # --- Простой режим: время = расстояние/скорость ---
    speed = max(1e-6, float(speed_kmh))
    time_mat = [[0] * n for _ in range(n)]
    for i in range(n):
        lat1, lon1 = points[i]
        for j in range(n):
            if i == j:
                t = 0.0
            else:
                km = haversine_km(lat1, lon1, points[j][0], points[j][1])
                t = (km / speed) * 3600.0
            time_mat[i][j] = int(round(t))
    return time_mat


# -------------------- Доступ к БД --------------------
def ensure_vrp_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS crews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            depot_lat REAL,
            depot_lon REAL,
            shift_start TEXT,   -- ISO (опц.)
            shift_end TEXT      -- ISO (опц.)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS crew_routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crew_id INTEGER,
            planned_at TEXT,           -- ISO UTC
            seq INTEGER,               -- порядок
            cluster_id INTEGER,        -- посещаемая точка
            eta_start TEXT,            -- ISO UTC (прибытие на точку, ДО service)
            travel_sec INTEGER,        -- сек до точки от предыдущей
            service_sec INTEGER        -- сек обслуживания
        )
        """
    )
    conn.commit()


def fetch_crews(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM crews ORDER BY id ASC")
    return cur.fetchall()


def fetch_active_clusters(
    conn: sqlite3.Connection,
    max_age_hours: Optional[int] = None,
) -> List[sqlite3.Row]:
    """
    Берёт активные инциденты (open, in_progress).
    max_age_hours — опционально фильтр по last_report_at.
    """
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    if max_age_hours is None:
        cur.execute(
            """
            SELECT * FROM clusters
            WHERE status IN ('open','in_progress')
            """
        )
        return cur.fetchall()

    since = (datetime.utcnow() - timedelta(hours=max_age_hours)).isoformat()
    cur.execute(
        """
        SELECT * FROM clusters
        WHERE status IN ('open','in_progress') AND last_report_at >= ?
        """,
        (since,),
    )
    return cur.fetchall()


def clear_old_routes(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute("DELETE FROM crew_routes")
    conn.commit()


def insert_route_rows(conn: sqlite3.Connection, rows: List[Tuple]) -> None:
    """
    rows: (crew_id, planned_at, seq, cluster_id, eta_start, travel_sec, service_sec)
    """
    cur = conn.cursor()
    cur.executemany(
        """
        INSERT INTO crew_routes (crew_id, planned_at, seq, cluster_id, eta_start, travel_sec, service_sec)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()


# -------------------- Планировщик --------------------
def plan_routes(
    db_path: str,
    osrm_url: Optional[str] = None,
    planning_hours: int = DEFAULT_PLANNING_HOURS,
    service_min: int = DEFAULT_SERVICE_MIN,
    speed_kmh: float = DEFAULT_SPEED_KMH,
    max_age_hours: Optional[int] = 72,
) -> Dict[int, List[int]]:
    """
    Возвращает словарь {crew_id: [cluster_id,...] в порядке обхода}
    и записывает таблицу crew_routes.

    ВАЖНО:
    - service-time добавлено В ТРАНЗИТ (на входе в целевую точку),
      что обычно уменьшает число infeasible решений.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_vrp_tables(conn)

    crews = fetch_crews(conn)
    if not crews:
        conn.close()
        raise RuntimeError("Нет бригад. Добавьте хотя бы одну: /addcrew <name> <lat> <lon>")

    clusters = fetch_active_clusters(conn, max_age_hours=max_age_hours)
    if not clusters:
        clear_old_routes(conn)
        conn.close()
        return {}

    # 1) Раздаём инциденты по ближайшему депо (быстро и стабильно)
    depot_points = [(c["depot_lat"], c["depot_lon"]) for c in crews]
    crew_ids = [c["id"] for c in crews]

    assignments: Dict[int, List[sqlite3.Row]] = {cid: [] for cid in crew_ids}
    for cl in clusters:
        lat, lon = float(cl["centroid_lat"]), float(cl["centroid_lon"])
        best_idx = 0
        best_dist = 1e18
        for i, (dlat, dlon) in enumerate(depot_points):
            km = haversine_km(lat, lon, float(dlat), float(dlon))
            if km < best_dist:
                best_dist = km
                best_idx = i
        assignments[crew_ids[best_idx]].append(cl)

    # 2) Очистим предыдущее решение
    clear_old_routes(conn)

    planned_at = datetime.utcnow()
    result: Dict[int, List[int]] = {}

    service_sec = max(60, int(service_min * 60))  # не меньше минуты
    horizon_sec = max(3600, int(planning_hours) * 3600)  # минимум 1 час

    all_rows: List[Tuple] = []

    for crew_id, pts in assignments.items():
        if not pts:
            result[crew_id] = []
            continue

        depot = next(c for c in crews if c["id"] == crew_id)
        depot_lat, depot_lon = float(depot["depot_lat"]), float(depot["depot_lon"])

        # Узлы: [депо] + инциденты
        nodes: List[Tuple[float, float]] = [(depot_lat, depot_lon)]
        id_of_node: List[int] = [-1]  # node 0 = depot
        for cl in pts:
            nodes.append((float(cl["centroid_lat"]), float(cl["centroid_lon"])))
            id_of_node.append(int(cl["id"]))

        # Матрица времени
        tm = build_time_matrix(nodes, osrm_url=osrm_url, speed_kmh=speed_kmh)

        # OR-Tools: 1 vehicle, start=end=0
        manager = pywrapcp.RoutingIndexManager(len(nodes), 1, [0], [0])
        routing = pywrapcp.RoutingModel(manager)

        # travel + service_time на входе в целевую точку (кроме депо)
        def time_callback(from_index: int, to_index: int) -> int:
            i = manager.IndexToNode(from_index)
            j = manager.IndexToNode(to_index)
            base = int(tm[i][j])
            return base + (service_sec if j != 0 else 0)

        transit_cb = routing.RegisterTransitCallback(time_callback)
        routing.SetArcCostEvaluatorOfAllVehicles(transit_cb)

        routing.AddDimension(
            transit_cb,
            0,           # без ожиданий
            horizon_sec, # горизонт
            True,        # начинаем с нуля
            "Time",
        )
        time_dim = routing.GetDimensionOrDie("Time")

        search_params = pywrapcp.DefaultRoutingSearchParameters()
        search_params.time_limit.FromSeconds(10)
        search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH

        solution = routing.SolveWithParameters(search_params)
        if not solution:
            # Если не нашли решение — маршрут пустой
            result[crew_id] = []
            continue

        # Извлекаем маршрут
        order_cluster_ids: List[int] = []
        index = routing.Start(0)
        seq = 0

        while not routing.IsEnd(index):
            next_index = solution.Value(routing.NextVar(index))
            i = manager.IndexToNode(index)
            j = manager.IndexToNode(next_index)

            cumul_i = solution.Value(time_dim.CumulVar(index))
            cumul_j = solution.Value(time_dim.CumulVar(next_index))
            travel_plus_service = int(max(0, cumul_j - cumul_i))

            if j != 0:  # не депо
                cl_id = int(id_of_node[j])
                order_cluster_ids.append(cl_id)

                # cumul_j включает service на входе в j, поэтому arrival = cumul_j - service
                eta_arrival = planned_at + timedelta(seconds=max(0, cumul_j - service_sec))
                travel_only = max(0, travel_plus_service - service_sec)

                all_rows.append(
                    (
                        crew_id,
                        planned_at.isoformat(),
                        seq,
                        cl_id,
                        eta_arrival.isoformat(),
                        int(travel_only),
                        int(service_sec),
                    )
                )
                seq += 1

            index = next_index

        result[crew_id] = order_cluster_ids

    # Записываем всё одной пачкой
    if all_rows:
        insert_route_rows(conn, all_rows)

    conn.close()
    return result
