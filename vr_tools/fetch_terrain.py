"""
ARYK.AI VR — сетки высот рельефа (Copernicus DEM 90 м через Open-Meteo Elevation API, без ключа).

Две сетки:
  terrain.bytes        — город (BBOX из extract_city.py), по умолчанию 64x64
  terrain_outer.bytes  — крупный фон с горами Заилийского Алатау, 40x40

Формат: 'ART1'; int32 cols; int32 rows; float32 south, west, north, east; rows*cols float32 (м над у.м.),
строка 0 = юг, столбец 0 = запад. Параметры дописываются в city_meta.json.

Open-Meteo считает каждую точку отдельным вызовом (≈600/мин, 10 000/сутки), поэтому скрипт
идёт медленно и умеет докачивать: прогресс кэшируется в .terrain_cache_*.json.

Запуск:
  .venv\\Scripts\\python.exe fetch_terrain.py --out ..\\aryk_ai_vr\\Assets\\ArykVR\\CityData
"""
from __future__ import annotations

import argparse
import json
import struct
import time
from pathlib import Path

import requests

from extract_city import BBOX

API = "https://api.open-meteo.com/v1/elevation"
OUTER_BBOX = dict(south=42.95, north=43.55, west=76.45, east=77.40)


def fetch_grid(bbox: dict, n: int, cache_path: Path) -> list[float]:
    lats = [bbox["south"] + (bbox["north"] - bbox["south"]) * r / (n - 1) for r in range(n)]
    lons = [bbox["west"] + (bbox["east"] - bbox["west"]) * c / (n - 1) for c in range(n)]
    points = [(la, lo) for la in lats for lo in lons]

    heights: list[float] = []
    if cache_path.exists():
        cached = json.loads(cache_path.read_text())
        if cached.get("n") == n and cached.get("bbox") == bbox:
            heights = cached["heights"]
            print(f"  докачка с {len(heights)}/{len(points)}")

    session = requests.Session()
    session.headers["User-Agent"] = "aryk-vr-terrain/1.0"
    while len(heights) < len(points):
        chunk = points[len(heights):len(heights) + 100]
        params = {
            "latitude": ",".join(f"{p[0]:.5f}" for p in chunk),
            "longitude": ",".join(f"{p[1]:.5f}" for p in chunk),
        }
        try:
            r = session.get(API, params=params, timeout=60)
        except requests.RequestException as exc:
            print(f"  сеть: {exc.__class__.__name__}, повтор через 15 c")
            time.sleep(15)
            continue
        if r.status_code == 429:
            print("  лимит Open-Meteo, пауза 65 c")
            time.sleep(65)
            continue
        r.raise_for_status()
        heights.extend(float(v) for v in r.json()["elevation"])
        cache_path.write_text(json.dumps({"n": n, "bbox": bbox, "heights": heights}))
        print(f"  {len(heights)}/{len(points)}", flush=True)
        time.sleep(11)
    return heights


def write_grid(path: Path, bbox: dict, n: int, heights: list[float]) -> None:
    with path.open("wb") as f:
        f.write(b"ART1")
        f.write(struct.pack("<ii", n, n))
        f.write(struct.pack("<ffff", bbox["south"], bbox["west"], bbox["north"], bbox["east"]))
        f.write(struct.pack(f"<{len(heights)}f", *heights))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--grid", type=int, default=64)
    ap.add_argument("--outer-grid", type=int, default=40)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent

    meta_path = out / "city_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    for key, bbox, n, fname in (
        ("terrain", BBOX, args.grid, "terrain.bytes"),
        ("terrain_outer", OUTER_BBOX, args.outer_grid, "terrain_outer.bytes"),
    ):
        print(f"{key}: сетка {n}x{n}")
        heights = fetch_grid(bbox, n, here / f".terrain_cache_{key}.json")
        write_grid(out / fname, bbox, n, heights)
        meta[key] = {
            "file": fname, "cols": n, "rows": n, "bbox": bbox,
            "min": min(heights), "max": max(heights),
            "source": "Copernicus DEM GLO-90 via Open-Meteo Elevation API",
        }
        print(f"  высоты {min(heights):.0f}…{max(heights):.0f} м → {fname}")

    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
