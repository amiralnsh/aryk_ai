"""
ARYK.AI VR — подготовка офлайн-карты Алматы из OpenStreetMap.

Читает локальный дамп OSM (osrm-data/kazakhstan-*.osm.pbf), вырезает Алматы и сохраняет
в Unity-проект (Assets/ArykVR/CityData):

  city_meta.json        — начало координат, bbox, параметры проекции (Unity читает их)
  buildings.bytes       — контуры зданий + высоты (бинарный формат, см. write_buildings)
  aryks.json            — сеть арыков/каналов/рек (waterway=*) с названиями
  roads.bytes           — дороги (для подсветки и маршрутов)
  ground.png            — растровая подложка 8192x8192 (кварталы, парки, вода, дороги, арыки)

Рельеф берётся отдельным скриптом fetch_terrain.py (Open-Meteo Elevation API).

Запуск (из папки vr_tools):
  .venv\\Scripts\\python.exe extract_city.py --pbf D:/aryk_ai/osrm-data/kazakhstan-260113.osm.pbf --out ..\\aryk_ai_vr\\Assets\\ArykVR\\CityData
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import time
from pathlib import Path

import osmium
from PIL import Image, ImageDraw

# Границы Алматы (с запасом, включая Наурызбайский и Алатауский районы и предгорья)
BBOX = dict(south=43.150, north=43.400, west=76.720, east=77.120)
ORIGIN = dict(lat=43.2380, lon=76.9450)  # примерно центр (пл. Республики / Абая-Фурманова)


def meters_per_degree(lat_deg: float) -> tuple[float, float]:
    """Метров в градусе широты и долготы (WGS84, ряд). Та же формула в Unity (FlatGeoMapper)."""
    p = math.radians(lat_deg)
    m_lat = 111132.954 - 559.822 * math.cos(2 * p) + 1.175 * math.cos(4 * p)
    m_lon = 111412.84 * math.cos(p) - 93.5 * math.cos(3 * p)
    return m_lat, m_lon


M_LAT, M_LON = meters_per_degree(ORIGIN["lat"])


def to_local(lat: float, lon: float) -> tuple[float, float]:
    """(lat, lon) -> (x восток, z север) в метрах относительно ORIGIN."""
    return (lon - ORIGIN["lon"]) * M_LON, (lat - ORIGIN["lat"]) * M_LAT


def in_bbox(lat: float, lon: float) -> bool:
    return BBOX["south"] <= lat <= BBOX["north"] and BBOX["west"] <= lon <= BBOX["east"]


def parse_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value.replace(",", ".").split(";")[0].strip().rstrip("m").strip())
    except ValueError:
        return None


ROAD_WIDTH = {
    "motorway": 24, "trunk": 22, "primary": 18, "secondary": 15, "tertiary": 12,
    "motorway_link": 10, "trunk_link": 10, "primary_link": 10, "secondary_link": 9, "tertiary_link": 8,
    "residential": 8, "unclassified": 7, "living_street": 6, "service": 4.5, "pedestrian": 5,
}
ROAD_CLASS = {k: i for i, k in enumerate(ROAD_WIDTH)}

WATERWAYS = {"ditch", "drain", "canal", "stream", "river", "brook"}

LANDUSE_COLOR = {
    # (R,G,B) — приглушённая «ночная» палитра под стиль мониторинговой платформы
    "residential": (58, 62, 70),
    "commercial": (66, 62, 72),
    "retail": (66, 62, 72),
    "industrial": (64, 60, 56),
    "railway": (60, 58, 58),
    "construction": (70, 66, 58),
    "garages": (60, 60, 64),
    "park": (38, 74, 52),
    "garden": (40, 76, 52),
    "grass": (46, 80, 54),
    "meadow": (50, 82, 56),
    "forest": (30, 64, 44),
    "wood": (30, 64, 44),
    "orchard": (42, 74, 48),
    "cemetery": (48, 66, 54),
    "farmland": (70, 74, 52),
    "scrub": (44, 70, 50),
    "pitch": (44, 92, 60),
    "water": (30, 70, 110),
    "reservoir": (30, 70, 110),
}
GROUND_BASE = (50, 54, 50)


class CityHandler(osmium.SimpleHandler):
    def __init__(self) -> None:
        super().__init__()
        self.buildings: list[tuple[float, float, list[tuple[float, float]]]] = []
        self.roads: list[tuple[int, list[tuple[float, float]]]] = []
        self.waterways: list[dict] = []
        self.areas_landuse: list[tuple[str, list[list[tuple[float, float]]]]] = []
        self.water_areas: list[list[tuple[float, float]]] = []

    # ---------- линии (дороги, водотоки) ----------
    def way(self, w) -> None:
        tags = w.tags
        hw = tags.get("highway")
        ww = tags.get("waterway")
        if hw not in ROAD_WIDTH and ww not in WATERWAYS:
            return
        try:
            pts = [(n.location.lat, n.location.lon) for n in w.nodes if n.location.valid()]
        except osmium.InvalidLocationError:
            return
        if len(pts) < 2 or not any(in_bbox(a, b) for a, b in pts):
            return
        local = [to_local(a, b) for a, b in pts]
        if hw in ROAD_WIDTH:
            self.roads.append((ROAD_CLASS[hw], local))
        else:
            self.waterways.append(
                {
                    "id": w.id,
                    "kind": ww,
                    "name": tags.get("name:ru") or tags.get("name") or "",
                    "tunnel": tags.get("tunnel") in {"yes", "culvert"} or tags.get("covered") == "yes",
                    "pts": [[round(x, 1), round(z, 1)] for x, z in local],
                }
            )

    # ---------- площадные объекты (здания, землепользование, вода) ----------
    def area(self, a) -> None:
        tags = a.tags
        building = tags.get("building") or tags.get("building:part")
        landuse = tags.get("landuse") or tags.get("leisure") or tags.get("natural")
        if not building and landuse not in LANDUSE_COLOR:
            return
        rings: list[list[tuple[float, float]]] = []
        try:
            for outer in a.outer_rings():
                ring = [(n.lat, n.lon) for n in outer]
                if len(ring) >= 3:
                    rings.append(ring)
        except osmium.InvalidLocationError:
            return
        if not rings:
            return
        lat0, lon0 = rings[0][0]
        if not in_bbox(lat0, lon0):
            return
        local_rings = [[to_local(la, lo) for la, lo in ring] for ring in rings]

        if building:
            if tags.get("building") == "no" or tags.get("location") == "underground":
                return
            height = parse_float(tags.get("height"))
            levels = parse_float(tags.get("building:levels"))
            min_h = parse_float(tags.get("min_height")) or 0.0
            if height is None:
                if levels is not None:
                    height = levels * 3.2 + 1.0
                else:
                    height = default_height(tags.get("building"), local_rings[0])
            height = max(2.5, min(height, 320.0))
            for ring in local_rings:
                self.buildings.append((height, min_h, ring))
        elif landuse in ("water", "reservoir"):
            self.water_areas.extend(local_rings)
        else:
            self.areas_landuse.append((landuse, local_rings))


def polygon_area(ring: list[tuple[float, float]]) -> float:
    s = 0.0
    for i in range(len(ring)):
        x1, z1 = ring[i]
        x2, z2 = ring[(i + 1) % len(ring)]
        s += x1 * z2 - x2 * z1
    return abs(s) * 0.5


def default_height(kind: str | None, ring: list[tuple[float, float]]) -> float:
    area = polygon_area(ring)
    kind = kind or "yes"
    if kind in {"house", "detached", "bungalow", "hut", "shed", "garage", "garages", "roof", "kiosk"}:
        return 4.0 if kind in {"shed", "garage", "garages", "roof", "kiosk", "hut"} else 6.5
    if kind in {"apartments", "residential", "dormitory", "hotel"}:
        return 15.0 if area < 600 else 27.0
    if kind in {"office", "commercial", "retail", "hospital", "university", "school", "public", "government"}:
        return 14.0
    if kind in {"industrial", "warehouse", "service"}:
        return 8.0
    # building=yes — оцениваем по площади: частный сектор / многоэтажки
    if area < 150:
        return 5.0
    if area < 450:
        return 7.5
    if area < 1500:
        return 15.0
    return 21.0


def write_buildings(path: Path, buildings) -> None:
    """
    Формат buildings.bytes (little-endian):
      char[4] 'ARB1'; int32 count
      для каждого: float32 height; float32 minHeight; uint16 n; n * (float32 x, float32 z)
    """
    with path.open("wb") as f:
        f.write(b"ARB1")
        f.write(struct.pack("<i", len(buildings)))
        for height, min_h, ring in buildings:
            if len(ring) > 1 and ring[0] == ring[-1]:
                ring = ring[:-1]
            ring = ring[:65535]
            f.write(struct.pack("<ffH", height, min_h, len(ring)))
            f.write(struct.pack(f"<{len(ring) * 2}f", *[c for p in ring for c in p]))


def write_roads(path: Path, roads) -> None:
    """roads.bytes: 'ARR1'; int32 count; для каждой: uint8 class; uint16 n; n*(f32 x, f32 z)"""
    with path.open("wb") as f:
        f.write(b"ARR1")
        f.write(struct.pack("<i", len(roads)))
        for cls, pts in roads:
            pts = pts[:65535]
            f.write(struct.pack("<BH", cls, len(pts)))
            f.write(struct.pack(f"<{len(pts) * 2}f", *[c for p in pts for c in p]))


def rasterize_ground(path: Path, size: int, extent, handler: CityHandler) -> None:
    x_min, z_min, x_max, z_max = extent
    sx = size / (x_max - x_min)
    sz = size / (z_max - z_min)
    m_per_px = 1.0 / sx

    def px(p):
        x, z = p
        return ((x - x_min) * sx, (z_max - z) * sz)  # север сверху

    img = Image.new("RGB", (size, size), GROUND_BASE)
    d = ImageDraw.Draw(img)

    order = ["farmland", "meadow", "scrub", "forest", "wood", "orchard", "residential", "commercial", "retail",
             "industrial", "railway", "construction", "garages", "cemetery", "grass", "garden", "park", "pitch"]
    rank = {k: i for i, k in enumerate(order)}
    for landuse, rings in sorted(handler.areas_landuse, key=lambda it: rank.get(it[0], 0)):
        color = LANDUSE_COLOR[landuse]
        for ring in rings:
            d.polygon([px(p) for p in ring], fill=color)
    for ring in handler.water_areas:
        d.polygon([px(p) for p in ring], fill=LANDUSE_COLOR["water"])

    # дороги: сначала тёмная «обводка», потом полотно
    road_names = list(ROAD_WIDTH)
    for outline in (True, False):
        for cls, pts in sorted(handler.roads, key=lambda r: -r[0]):
            w_m = ROAD_WIDTH[road_names[cls]]
            w = max(1, int(round(w_m / m_per_px)) + (2 if outline else 0))
            col = (28, 30, 34) if outline else ((150, 140, 110) if cls <= 4 else (96, 98, 104))
            d.line([px(p) for p in pts], fill=col, width=w, joint="curve")

    # водотоки: реки шире, арыки тонкой бирюзовой линией
    for ww in handler.waterways:
        if ww["tunnel"]:
            continue
        kind = ww["kind"]
        w_m = {"river": 14, "canal": 6, "stream": 5, "brook": 3}.get(kind, 2.5)
        w = max(1, int(round(w_m / m_per_px)))
        col = (40, 120, 170) if kind in {"river", "canal", "stream"} else (70, 170, 200)
        d.line([px(p) for p in ww["pts"]], fill=col, width=w)

    img.save(path, optimize=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ground-size", type=int, default=8192)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    h = CityHandler()
    print("Чтение OSM (несколько минут)…")
    h.apply_file(args.pbf, locations=True, idx="flex_mem")
    print(f"  готово за {time.time() - t0:.0f} c: зданий {len(h.buildings)}, дорог {len(h.roads)}, "
          f"водотоков {len(h.waterways)}, зон {len(h.areas_landuse)}")

    sw = to_local(BBOX["south"], BBOX["west"])
    ne = to_local(BBOX["north"], BBOX["east"])
    extent = (sw[0], sw[1], ne[0], ne[1])

    write_buildings(out / "buildings.bytes", h.buildings)
    write_roads(out / "roads.bytes", h.roads)
    (out / "aryks.json").write_text(json.dumps(h.waterways, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print("Растеризация подложки…")
    rasterize_ground(out / "ground.png", args.ground_size, extent, h)

    meta = {
        "origin_lat": ORIGIN["lat"],
        "origin_lon": ORIGIN["lon"],
        "meters_per_deg_lat": M_LAT,
        "meters_per_deg_lon": M_LON,
        "bbox": BBOX,
        "extent_m": {"x_min": extent[0], "z_min": extent[1], "x_max": extent[2], "z_max": extent[3]},
        "counts": {"buildings": len(h.buildings), "roads": len(h.roads), "waterways": len(h.waterways)},
        "source": Path(args.pbf).name,
        "license": "© OpenStreetMap contributors, ODbL",
    }
    meta_path = out / "city_meta.json"
    if meta_path.exists():  # сохраняем данные рельефа, если fetch_terrain.py уже отработал
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        if "terrain" in old:
            meta["terrain"] = old["terrain"]
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Готово за {time.time() - t0:.0f} c → {out}")


if __name__ == "__main__":
    main()
