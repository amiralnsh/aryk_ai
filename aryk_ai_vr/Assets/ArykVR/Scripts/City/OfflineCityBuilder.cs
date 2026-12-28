using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using ArykVR.Core;
using ArykVR.Geo;
using ArykVR.Rendering;
using UnityEngine;

namespace ArykVR.City
{
    /// <summary>
    /// Строит офлайн-Алматы из данных OSM (vr_tools/extract_city.py) и DEM (vr_tools/fetch_terrain.py):
    /// рельеф города с растровой подложкой, фон гор, экструдированные здания (чанки 1 км, LOD).
    /// </summary>
    public class OfflineCityBuilder : MonoBehaviour
    {
        public const float ChunkSize = 1000f;
        const float SmallBuildingHeight = 10f;

        public FlatGeoMapper Mapper { get; private set; }
        public bool IsReady { get; private set; }
        public float Progress { get; private set; }
        public string Status { get; private set; } = "";
        public int BuildingCount { get; private set; }

        [Tooltip("Дистанция, после которой скрываются малоэтажные дома (частный сектор)")]
        public float smallBuildingsDistance = 4500f;
        [Tooltip("Дистанция видимости остальных зданий")]
        public float largeBuildingsDistance = 26000f;

        class Chunk
        {
            public Vector3 center;
            public GameObject small, large;
        }

        readonly List<Chunk> _chunks = new List<Chunk>();
        ArykConfig _cfg;
        Transform _cam;

        public IEnumerator Build(ArykConfig cfg)
        {
            _cfg = cfg;
            Status = "Чтение данных города…";
            Progress = 0.02f;

            var meta = CityMeta.FromJson(cfg.cityMeta ? cfg.cityMeta.text : null, cfg.originLatitude, cfg.originLongitude);
            var cityGrid = cfg.terrain ? TerrainGrid.Load(cfg.terrain.bytes) : null;
            var outerGrid = cfg.terrainOuter ? TerrainGrid.Load(cfg.terrainOuter.bytes) : null;
            Mapper = new FlatGeoMapper(meta, cityGrid, outerGrid);
            if (cityGrid == null) Debug.LogWarning("[ARYK] terrain.bytes не найден — рельеф города плоский (запустите vr_tools/fetch_terrain.py)");

            // --- рельеф города ---
            Status = "Рельеф…";
            var e = meta.extent_m;
            Mapper.Surface = new TerrainSurface(321, e.x_min, e.z_min, e.x_max, e.z_max, Mapper.RawGroundY);
            BuildGround(Mapper.Surface);
            Progress = 0.12f;
            yield return null;

            if (outerGrid != null) BuildOuterTerrain(outerGrid, Mapper);
            Progress = 0.18f;
            yield return null;

            // --- здания (геометрия считается в фоновом потоке) ---
            if (cfg.buildings != null)
            {
                Status = "Здания…";
                byte[] bytes = cfg.buildings.bytes;
                var surface = Mapper.Surface;
                var task = Task.Run(() => BuildingMesher.Run(bytes, surface, ChunkSize, SmallBuildingHeight));
                while (!task.IsCompleted)
                {
                    Progress = 0.18f + 0.5f * BuildingMesher.ProgressValue;
                    yield return null;
                }
                if (task.Exception != null)
                {
                    Debug.LogException(task.Exception);
                }
                else
                {
                    var result = task.Result;
                    BuildingCount = result.buildingCount;
                    int i = 0;
                    var root = new GameObject("Buildings").transform;
                    root.SetParent(transform, false);
                    foreach (var kv in result.chunks)
                    {
                        var ch = new Chunk { center = kv.Value.center };
                        ch.small = MakeChunkObject(root, $"B_{kv.Key}_s", kv.Value.small);
                        ch.large = MakeChunkObject(root, $"B_{kv.Key}_l", kv.Value.large);
                        _chunks.Add(ch);
                        if (++i % 40 == 0)
                        {
                            Progress = 0.68f + 0.3f * i / result.chunks.Count;
                            yield return null;
                        }
                    }
                }
            }

            Status = "Готово";
            Progress = 1f;
            IsReady = true;
        }

        GameObject MakeChunkObject(Transform parent, string name, BuildingMesher.MeshData data)
        {
            if (data == null || data.v.Count == 0) return null;
            var go = new GameObject(name);
            go.transform.SetParent(parent, false);
            go.AddComponent<MeshFilter>().sharedMesh = MeshKit.FromLists(name, data.v, data.c, data.t);
            var mr = go.AddComponent<MeshRenderer>();
            mr.sharedMaterial = _cfg.cityMaterial;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            mr.receiveShadows = false;
            return go;
        }

        void BuildGround(TerrainSurface s)
        {
            int n = s.Res;
            var v = new List<Vector3>(n * n);
            var uv = new List<Vector2>(n * n);
            var t = new List<int>((n - 1) * (n - 1) * 6);
            for (int iz = 0; iz < n; iz++)
            for (int ix = 0; ix < n; ix++)
            {
                float u = ix / (float)(n - 1), w = iz / (float)(n - 1);
                v.Add(new Vector3(Mathf.Lerp(s.XMin, s.XMax, u), s.Y[iz * n + ix], Mathf.Lerp(s.ZMin, s.ZMax, w)));
                uv.Add(new Vector2(u, w));
            }
            for (int iz = 0; iz < n - 1; iz++)
            for (int ix = 0; ix < n - 1; ix++)
            {
                int a = iz * n + ix, b = a + 1, c = a + n, d = c + 1;
                // диагональ b–c совпадает с TerrainSurface.HeightAt
                t.Add(a); t.Add(c); t.Add(b);
                t.Add(b); t.Add(c); t.Add(d);
            }
            // «юбка» по краю, чтобы не было щели с фоновым рельефом
            AddSkirt(v, uv, t, n);

            var mesh = MeshKit.FromLists("CityGround", v, null, t, uv, normals: true);
            var go = new GameObject("CityGround") { layer = GeoMap.MapLayer };
            go.transform.SetParent(transform, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            mr.sharedMaterial = _cfg.groundMaterial;
            if (_cfg.groundTexture && mr.sharedMaterial) mr.sharedMaterial.mainTexture = _cfg.groundTexture;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            go.AddComponent<MeshCollider>().sharedMesh = mesh;
        }

        static void AddSkirt(List<Vector3> v, List<Vector2> uv, List<int> t, int n)
        {
            var border = new List<int>();
            for (int ix = 0; ix < n; ix++) border.Add(ix);
            for (int iz = 1; iz < n; iz++) border.Add(iz * n + n - 1);
            for (int ix = n - 2; ix >= 0; ix--) border.Add((n - 1) * n + ix);
            for (int iz = n - 2; iz >= 1; iz--) border.Add(iz * n);
            int start = v.Count;
            foreach (int i in border)
            {
                v.Add(v[i] + Vector3.down * 120f);
                uv.Add(uv[i]);
            }
            for (int k = 0; k < border.Count; k++)
            {
                int a = border[k], b = border[(k + 1) % border.Count];
                int a2 = start + k, b2 = start + (k + 1) % border.Count;
                t.Add(a); t.Add(b); t.Add(a2);
                t.Add(b); t.Add(b2); t.Add(a2);
            }
        }

        void BuildOuterTerrain(TerrainGrid g, FlatGeoMapper m)
        {
            const int n = 161;
            var sw = m.ToLocal(g.South, g.West);
            var ne = m.ToLocal(g.North, g.East);
            var s = m.Surface;
            var v = new List<Vector3>(n * n);
            var t = new List<int>();
            for (int iz = 0; iz < n; iz++)
            for (int ix = 0; ix < n; ix++)
            {
                float x = Mathf.Lerp(sw.x, ne.x, ix / (float)(n - 1));
                float z = Mathf.Lerp(sw.y, ne.y, iz / (float)(n - 1));
                m.ToGeo(x, z, out var lat, out var lon);
                float y = g.Sample(lat, lon) - m.BaseElevation;
                // внутри города прячем фон под городской рельеф
                const float margin = 400f;
                if (x > s.XMin + margin && x < s.XMax - margin && z > s.ZMin + margin && z < s.ZMax - margin)
                    y = s.HeightAt(x, z) - 60f;
                else if (s.Contains(x, z))
                    y = Mathf.Min(y, s.HeightAt(x, z) - 8f);
                v.Add(new Vector3(x, y, z));
            }
            for (int iz = 0; iz < n - 1; iz++)
            for (int ix = 0; ix < n - 1; ix++)
            {
                int a = iz * n + ix, b = a + 1, c = a + n, d = c + 1;
                t.Add(a); t.Add(c); t.Add(b);
                t.Add(b); t.Add(c); t.Add(d);
            }
            var mesh = MeshKit.FromLists("OuterTerrain", v, null, t, null, normals: true);
            var go = new GameObject("OuterTerrain (Заилийский Алатау)") { layer = GeoMap.MapLayer };
            go.transform.SetParent(transform, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            mr.sharedMaterial = _cfg.outerTerrainMaterial;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            go.AddComponent<MeshCollider>().sharedMesh = mesh;
        }

        void Update()
        {
            if (!IsReady || _chunks.Count == 0) return;
            if (_cam == null)
            {
                var c = Camera.main;
                if (c == null) return;
                _cam = c.transform;
            }
            // LOD раз в несколько кадров: частный сектор пропадает издалека (его видно по подложке)
            if (Time.frameCount % 6 != 0) return;
            Vector3 p = _cam.position;
            float s2 = smallBuildingsDistance * smallBuildingsDistance;
            float l2 = largeBuildingsDistance * largeBuildingsDistance;
            foreach (var ch in _chunks)
            {
                float d2 = (ch.center - p).sqrMagnitude;
                if (ch.small) ch.small.SetActive(d2 < s2);
                if (ch.large) ch.large.SetActive(d2 < l2);
            }
        }
    }

    /// <summary>Генерация геометрии зданий без Unity API (выполняется в фоновом потоке).</summary>
    public static class BuildingMesher
    {
        public static volatile float ProgressValue;

        public class MeshData
        {
            public readonly List<Vector3> v = new List<Vector3>();
            public readonly List<Color32> c = new List<Color32>();
            public readonly List<int> t = new List<int>();
        }

        public class ChunkData
        {
            public Vector3 center;
            public MeshData small = new MeshData();
            public MeshData large = new MeshData();
        }

        public class Result
        {
            public Dictionary<string, ChunkData> chunks = new Dictionary<string, ChunkData>();
            public int buildingCount;
        }

        public static Result Run(byte[] bytes, TerrainSurface surface, float chunkSize, float smallHeight)
        {
            ProgressValue = 0;
            var res = new Result();
            var ring = new List<Vector2>(256);
            var tris = new List<int>(512);
            using (var br = new BinaryReader(new MemoryStream(bytes)))
            {
                if (Encoding.ASCII.GetString(br.ReadBytes(4)) != "ARB1") throw new InvalidDataException("buildings.bytes: неверный формат");
                int count = br.ReadInt32();
                for (int b = 0; b < count; b++)
                {
                    float height = br.ReadSingle();
                    float minH = br.ReadSingle();
                    int n = br.ReadUInt16();
                    ring.Clear();
                    for (int i = 0; i < n; i++)
                    {
                        var p = new Vector2(br.ReadSingle(), br.ReadSingle());
                        if (ring.Count == 0 || (ring[ring.Count - 1] - p).sqrMagnitude > 0.01f) ring.Add(p);
                    }
                    if (ring.Count > 2 && (ring[0] - ring[ring.Count - 1]).sqrMagnitude < 0.01f) ring.RemoveAt(ring.Count - 1);
                    if ((b & 4095) == 0) ProgressValue = b / (float)count;
                    if (ring.Count < 3) continue;

                    float area = SignedArea(ring);
                    if (Mathf.Abs(area) < 12f) continue;
                    if (area > 0) ring.Reverse(); // по часовой (вид сверху)

                    Vector2 cen = Vector2.zero;
                    foreach (var p in ring) cen += p;
                    cen /= ring.Count;

                    int cx = Mathf.FloorToInt(cen.x / chunkSize), cz = Mathf.FloorToInt(cen.y / chunkSize);
                    string key = cx + "_" + cz;
                    if (!res.chunks.TryGetValue(key, out var chunk))
                    {
                        float ccx = (cx + 0.5f) * chunkSize, ccz = (cz + 0.5f) * chunkSize;
                        chunk = new ChunkData { center = new Vector3(ccx, surface.HeightAt(ccx, ccz), ccz) };
                        res.chunks[key] = chunk;
                    }
                    var md = height < smallHeight ? chunk.small : chunk.large;
                    AddBuilding(md, ring, height, minH, surface, tris, b);
                    res.buildingCount++;
                }
            }
            ProgressValue = 1;
            return res;
        }

        static void AddBuilding(MeshData md, List<Vector2> ring, float height, float minH, TerrainSurface s, List<int> tris, int seed)
        {
            float gMin = float.MaxValue, gSum = 0;
            foreach (var p in ring)
            {
                float g = s.HeightAt(p.x, p.y);
                gMin = Mathf.Min(gMin, g);
                gSum += g;
            }
            float gAvg = gSum / ring.Count;
            float bottom = (minH > 0.1f ? gAvg + minH : gMin - 1.5f);
            float top = gAvg + Mathf.Max(height, minH + 2f);

            // цвет: частный сектор — тёплый, средняя этажность — нейтральный, высотки — «стеклянные»
            Color baseCol = height < 9f ? new Color(0.56f, 0.52f, 0.48f)
                : height < 32f ? new Color(0.60f, 0.63f, 0.69f)
                : new Color(0.50f, 0.64f, 0.80f);
            uint h = (uint)(seed * 2654435761u);
            float jitter = 0.92f + ((h >> 8) & 255) / 255f * 0.16f;
            baseCol *= jitter;
            var cBottom = (Color32)new Color(baseCol.r, baseCol.g, baseCol.b, 0f);
            var cTop = (Color32)new Color(baseCol.r, baseCol.g, baseCol.b, 1f);

            int n = ring.Count;
            int start = md.v.Count;
            for (int i = 0; i < n; i++)
            {
                md.v.Add(new Vector3(ring[i].x, bottom, ring[i].y));
                md.c.Add(cBottom);
            }
            for (int i = 0; i < n; i++)
            {
                md.v.Add(new Vector3(ring[i].x, top, ring[i].y));
                md.c.Add(cTop);
            }
            // стены (нормали считаются в шейдере по производным — вершины общие)
            for (int i = 0; i < n; i++)
            {
                int j = (i + 1) % n;
                int ab = start + i, bb = start + j, at = start + n + i, bt = start + n + j;
                md.t.Add(bb); md.t.Add(bt); md.t.Add(at);
                md.t.Add(bb); md.t.Add(at); md.t.Add(ab);
            }
            // крыша
            tris.Clear();
            Triangulator.EarClipClockwise(ring, tris);
            foreach (int k in tris) md.t.Add(start + n + k);
        }

        public static float SignedArea(List<Vector2> r)
        {
            float a = 0;
            for (int i = 0; i < r.Count; i++)
            {
                var p = r[i];
                var q = r[(i + 1) % r.Count];
                a += p.x * q.y - q.x * p.y;
            }
            return a * 0.5f;
        }
    }

    public static class Triangulator
    {
        /// <summary>Ear clipping для многоугольника, обходимого по часовой стрелке (отрицательная площадь).</summary>
        public static void EarClipClockwise(List<Vector2> pts, List<int> outTris)
        {
            int n = pts.Count;
            if (n < 3) return;
            if (n > 120)
            {
                for (int i = 1; i < n - 1; i++) { outTris.Add(0); outTris.Add(i); outTris.Add(i + 1); }
                return;
            }
            var idx = new List<int>(n);
            for (int i = 0; i < n; i++) idx.Add(i);
            int guard = 0;
            while (idx.Count > 3 && guard++ < n * 3)
            {
                bool clipped = false;
                for (int i = 0; i < idx.Count; i++)
                {
                    int a = idx[(i - 1 + idx.Count) % idx.Count], b = idx[i], c = idx[(i + 1) % idx.Count];
                    Vector2 A = pts[a], B = pts[b], C = pts[c];
                    float cross = (B.x - A.x) * (C.y - A.y) - (B.y - A.y) * (C.x - A.x);
                    if (cross >= 0f) continue; // вогнутая вершина
                    bool inside = false;
                    for (int j = 0; j < idx.Count; j++)
                    {
                        int p = idx[j];
                        if (p == a || p == b || p == c) continue;
                        if (PointInTri(pts[p], A, B, C)) { inside = true; break; }
                    }
                    if (inside) continue;
                    outTris.Add(a); outTris.Add(b); outTris.Add(c);
                    idx.RemoveAt(i);
                    clipped = true;
                    break;
                }
                if (!clipped) break;
            }
            for (int i = 1; i < idx.Count - 1; i++) { outTris.Add(idx[0]); outTris.Add(idx[i]); outTris.Add(idx[i + 1]); }
        }

        static float Sign(Vector2 p1, Vector2 p2, Vector2 p3) => (p1.x - p3.x) * (p2.y - p3.y) - (p2.x - p3.x) * (p1.y - p3.y);

        static bool PointInTri(Vector2 p, Vector2 a, Vector2 b, Vector2 c)
        {
            float d1 = Sign(p, a, b), d2 = Sign(p, b, c), d3 = Sign(p, c, a);
            bool neg = d1 < 0 || d2 < 0 || d3 < 0;
            bool pos = d1 > 0 || d2 > 0 || d3 > 0;
            return !(neg && pos);
        }
    }
}
