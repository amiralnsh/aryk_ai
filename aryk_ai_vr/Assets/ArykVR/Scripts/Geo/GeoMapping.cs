using System;
using System.IO;
using System.Text;
using UnityEngine;

namespace ArykVR.Geo
{
    /// <summary>
    /// Перевод (широта, долгота) ↔ координаты Unity. Мир Unity — локальная плоскость ENU вокруг центра Алматы:
    /// X — восток, Z — север, Y — вверх (метры). Реализации: офлайн (OSM + DEM) и Cesium.
    /// </summary>
    public interface IGeoMapper
    {
        Vector3 GeoToWorld(double lat, double lon, float heightAboveGround = 0f);
        void WorldToGeo(Vector3 world, out double lat, out double lon);
        /// <summary>Высота земли (мировая Y) под точкой. false — рельеф здесь ещё не загружен.</summary>
        bool TryGroundY(Vector3 world, out float groundY);
        /// <summary>true — высоты известны сразу (офлайн-рельеф); false — уточняются по мере подгрузки тайлов.</summary>
        bool HeightsAreExact { get; }
        /// <summary>Высота над уровнем моря для мировой точки (для подписи в интерфейсе).</summary>
        float ElevationAsl(float worldY);
    }

    public static class GeoMap
    {
        public static IGeoMapper Current;
        public const int MapLayer = 8; // слой «ArykMap»: рельеф и тайлы (для лазера и привязки к земле)

        public static float GroundYOr(Vector3 world, float fallback)
        {
            if (Current != null && Current.TryGroundY(world, out var y)) return y;
            return fallback;
        }
    }

    /// <summary>Параметры из city_meta.json (пишет vr_tools/extract_city.py).</summary>
    [Serializable]
    public class CityMeta
    {
        public double origin_lat = 43.238;
        public double origin_lon = 76.945;
        public double meters_per_deg_lat = 111132.954;
        public double meters_per_deg_lon = 81100;
        public Extent extent_m = new Extent();

        [Serializable]
        public class Extent
        {
            public float x_min, z_min, x_max, z_max;
        }

        public static double MetersPerDegLat(double latDeg)
        {
            double p = latDeg * Math.PI / 180.0;
            return 111132.954 - 559.822 * Math.Cos(2 * p) + 1.175 * Math.Cos(4 * p);
        }

        public static double MetersPerDegLon(double latDeg)
        {
            double p = latDeg * Math.PI / 180.0;
            return 111412.84 * Math.Cos(p) - 93.5 * Math.Cos(3 * p);
        }

        public static CityMeta FromJson(string json, double fallbackLat, double fallbackLon)
        {
            CityMeta m = null;
            if (!string.IsNullOrEmpty(json)) m = JsonUtility.FromJson<CityMeta>(json);
            if (m == null || m.meters_per_deg_lon < 1)
            {
                m = new CityMeta
                {
                    origin_lat = fallbackLat,
                    origin_lon = fallbackLon,
                    meters_per_deg_lat = MetersPerDegLat(fallbackLat),
                    meters_per_deg_lon = MetersPerDegLon(fallbackLat),
                    extent_m = new Extent { x_min = -15000, z_min = -10000, x_max = 15000, z_max = 18000 },
                };
            }
            return m;
        }
    }

    /// <summary>Регулярная сетка высот (terrain.bytes / terrain_outer.bytes, пишет vr_tools/fetch_terrain.py).</summary>
    public class TerrainGrid
    {
        public int Cols, Rows;
        public double South, West, North, East;
        public float[] H; // [row * Cols + col], row 0 = юг
        public float Min, Max;

        public static TerrainGrid Load(byte[] bytes)
        {
            if (bytes == null || bytes.Length < 12) return null;
            using (var br = new BinaryReader(new MemoryStream(bytes)))
            {
                string magic = Encoding.ASCII.GetString(br.ReadBytes(4));
                if (magic != "ART1") return null;
                var g = new TerrainGrid { Cols = br.ReadInt32(), Rows = br.ReadInt32() };
                g.South = br.ReadSingle();
                g.West = br.ReadSingle();
                g.North = br.ReadSingle();
                g.East = br.ReadSingle();
                g.H = new float[g.Cols * g.Rows];
                g.Min = float.MaxValue;
                g.Max = float.MinValue;
                for (int i = 0; i < g.H.Length; i++)
                {
                    float v = br.ReadSingle();
                    g.H[i] = v;
                    if (v < g.Min) g.Min = v;
                    if (v > g.Max) g.Max = v;
                }
                return g;
            }
        }

        public bool Contains(double lat, double lon) => lat >= South && lat <= North && lon >= West && lon <= East;

        float At(int c, int r)
        {
            c = Mathf.Clamp(c, 0, Cols - 1);
            r = Mathf.Clamp(r, 0, Rows - 1);
            return H[r * Cols + c];
        }

        static float CatmullRom(float p0, float p1, float p2, float p3, float t)
        {
            float t2 = t * t, t3 = t2 * t;
            return 0.5f * (2f * p1 + (-p0 + p2) * t + (2f * p0 - 5f * p1 + 4f * p2 - p3) * t2 + (-p0 + 3f * p1 - 3f * p2 + p3) * t3);
        }

        /// <summary>Высота (м над у.м.), бикубическая интерполяция.</summary>
        public float Sample(double lat, double lon)
        {
            double fc = (lon - West) / (East - West) * (Cols - 1);
            double fr = (lat - South) / (North - South) * (Rows - 1);
            fc = Math.Max(0, Math.Min(Cols - 1, fc));
            fr = Math.Max(0, Math.Min(Rows - 1, fr));
            int c = (int)Math.Floor(fc), r = (int)Math.Floor(fr);
            float tc = (float)(fc - c), tr = (float)(fr - r);
            float[] col = new float[4];
            for (int k = -1; k <= 2; k++)
                col[k + 1] = CatmullRom(At(c - 1, r + k), At(c, r + k), At(c + 1, r + k), At(c + 2, r + k), tc);
            return CatmullRom(col[0], col[1], col[2], col[3], tr);
        }
    }

    /// <summary>
    /// Поверхность рельефа города в мировых координатах: те же высоты, что у меша земли, поэтому
    /// здания, арыки и маркеры стоят ровно на ней.
    /// </summary>
    public class TerrainSurface
    {
        public readonly int Res;          // вершин по стороне
        public readonly float XMin, ZMin, XMax, ZMax;
        public readonly float[] Y;        // мировая Y вершин [iz * Res + ix]

        public TerrainSurface(int res, float xMin, float zMin, float xMax, float zMax, Func<float, float, float> heightFn)
        {
            Res = res;
            XMin = xMin; ZMin = zMin; XMax = xMax; ZMax = zMax;
            Y = new float[res * res];
            for (int iz = 0; iz < res; iz++)
            for (int ix = 0; ix < res; ix++)
            {
                float x = Mathf.Lerp(xMin, xMax, ix / (float)(res - 1));
                float z = Mathf.Lerp(zMin, zMax, iz / (float)(res - 1));
                Y[iz * res + ix] = heightFn(x, z);
            }
        }

        public bool Contains(float x, float z) => x >= XMin && x <= XMax && z >= ZMin && z <= ZMax;

        public float HeightAt(float x, float z)
        {
            float fx = Mathf.Clamp01((x - XMin) / (XMax - XMin)) * (Res - 1);
            float fz = Mathf.Clamp01((z - ZMin) / (ZMax - ZMin)) * (Res - 1);
            int ix = Mathf.Min((int)fx, Res - 2), iz = Mathf.Min((int)fz, Res - 2);
            float tx = fx - ix, tz = fz - iz;
            // та же диагональ, что в меше (треугольники 0-2-1 / 1-2-3), чтобы совпадать с поверхностью
            float y00 = Y[iz * Res + ix], y10 = Y[iz * Res + ix + 1];
            float y01 = Y[(iz + 1) * Res + ix], y11 = Y[(iz + 1) * Res + ix + 1];
            if (tx + tz <= 1f) return y00 + (y10 - y00) * tx + (y01 - y00) * tz;
            return y11 + (y01 - y11) * (1f - tx) + (y10 - y11) * (1f - tz);
        }
    }

    /// <summary>Офлайн-картограф: равнопромежуточная проекция вокруг центра + сетка высот DEM.</summary>
    public class FlatGeoMapper : IGeoMapper
    {
        public readonly CityMeta Meta;
        public TerrainGrid City;
        public TerrainGrid Outer;
        public TerrainSurface Surface;
        public float BaseElevation; // м над у.м. в начале координат (мировая Y = 0)

        public FlatGeoMapper(CityMeta meta, TerrainGrid city, TerrainGrid outer)
        {
            Meta = meta;
            City = city;
            Outer = outer;
            BaseElevation = city != null ? city.Sample(meta.origin_lat, meta.origin_lon)
                : outer != null ? outer.Sample(meta.origin_lat, meta.origin_lon) : 0f;
        }

        public bool HeightsAreExact => true;

        public Vector2 ToLocal(double lat, double lon) =>
            new Vector2((float)((lon - Meta.origin_lon) * Meta.meters_per_deg_lon),
                (float)((lat - Meta.origin_lat) * Meta.meters_per_deg_lat));

        public void ToGeo(float x, float z, out double lat, out double lon)
        {
            lat = Meta.origin_lat + z / Meta.meters_per_deg_lat;
            lon = Meta.origin_lon + x / Meta.meters_per_deg_lon;
        }

        /// <summary>Рельеф «по данным» (без учёта меша) — для построения мешей.</summary>
        public float RawGroundY(float x, float z)
        {
            ToGeo(x, z, out var lat, out var lon);
            if (City != null && City.Contains(lat, lon)) return City.Sample(lat, lon) - BaseElevation;
            if (Outer != null && Outer.Contains(lat, lon)) return Outer.Sample(lat, lon) - BaseElevation;
            return 0f;
        }

        public float GroundY(float x, float z)
        {
            if (Surface != null && Surface.Contains(x, z)) return Surface.HeightAt(x, z);
            return RawGroundY(x, z);
        }

        public Vector3 GeoToWorld(double lat, double lon, float heightAboveGround = 0f)
        {
            var p = ToLocal(lat, lon);
            return new Vector3(p.x, GroundY(p.x, p.y) + heightAboveGround, p.y);
        }

        public void WorldToGeo(Vector3 world, out double lat, out double lon) => ToGeo(world.x, world.z, out lat, out lon);

        public bool TryGroundY(Vector3 world, out float groundY)
        {
            groundY = GroundY(world.x, world.z);
            return true;
        }

        public float ElevationAsl(float worldY) => worldY + BaseElevation;
    }
}
