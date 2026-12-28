using System.Collections;
using System.Collections.Generic;
using ArykVR.Core;
using ArykVR.Geo;
using ArykVR.Rendering;
using Newtonsoft.Json;
using UnityEngine;

namespace ArykVR.City
{
    /// <summary>
    /// Сеть арыков, каналов и рек Алматы (OSM waterway=*) — светящиеся ленты с анимацией течения.
    /// Участки рядом с открытыми инцидентами перекрашиваются в цвет приоритета.
    /// </summary>
    public class ArykNetworkLayer : MonoBehaviour
    {
        public class Waterway
        {
            public long id;
            public string kind;
            public string name;
            public bool tunnel;
            public List<float[]> pts;
        }

        public struct Hotspot
        {
            public Vector2 xz;
            public Color color;
            public float radius;
        }

        class ChunkMesh
        {
            public Mesh mesh;
            public List<Vector3> v = new List<Vector3>();
            public List<Color32> baseColors = new List<Color32>();
            public List<Color32> colors = new List<Color32>();
            public List<Vector2> uv = new List<Vector2>();
            public List<int> t = new List<int>();
            public List<Vector2> centerline = new List<Vector2>(); // xz для перекраски (по 2 вершины на точку)
            public List<float> heightOffsets = new List<float>();
            public Vector3 center;
            public float lastSnapTime = -999f;
        }

        struct Segment
        {
            public Vector2 a, b;
            public int waterway;
        }

        public List<Waterway> Waterways { get; private set; } = new List<Waterway>();
        public bool IsBuilt { get; private set; }

        readonly Dictionary<long, ChunkMesh> _chunks = new Dictionary<long, ChunkMesh>();
        readonly Dictionary<long, List<Segment>> _segGrid = new Dictionary<long, List<Segment>>();
        const float SegCell = 250f;
        const float ChunkSize = 2000f;
        Material _mat;
        IGeoMapper _mapper;
        List<Hotspot> _hotspots = new List<Hotspot>();

        static long Key(int x, int z) => ((long)x << 32) ^ (uint)z;

        public IEnumerator Build(TextAsset json, Material flowMaterial, IGeoMapper mapper, CityMeta meta)
        {
            _mat = flowMaterial;
            _mapper = mapper;
            if (json == null) yield break;
            Waterways = JsonConvert.DeserializeObject<List<Waterway>>(json.text) ?? new List<Waterway>();
            yield return null;

            // Координаты в aryks.json — офлайн-проекция. Для Cesium пересчитываем через широту/долготу.
            if (!(mapper is FlatGeoMapper) && meta != null)
            {
                foreach (var ww in Waterways)
                {
                    if (ww.pts == null) continue;
                    foreach (var pt in ww.pts)
                    {
                        double lat = meta.origin_lat + pt[1] / meta.meters_per_deg_lat;
                        double lon = meta.origin_lon + pt[0] / meta.meters_per_deg_lon;
                        var w = mapper.GeoToWorld(lat, lon);
                        pt[0] = w.x;
                        pt[1] = w.z;
                    }
                }
                yield return null;
            }

            for (int w = 0; w < Waterways.Count; w++)
            {
                var ww = Waterways[w];
                if (ww.pts == null || ww.pts.Count < 2) continue;
                float width = WidthFor(ww.kind);
                Color col = ww.kind == "river" || ww.kind == "canal" || ww.kind == "stream" ? new Color(0.25f, 0.65f, 1f, 0.75f) : new Color(0.2f, 0.95f, 1f, 0.95f);
                if (ww.tunnel) col.a = 0.3f;

                var first = ww.pts[0];
                long ck = Key(Mathf.FloorToInt(first[0] / ChunkSize), Mathf.FloorToInt(first[1] / ChunkSize));
                if (!_chunks.TryGetValue(ck, out var ch))
                {
                    ch = new ChunkMesh { center = new Vector3((Mathf.Floor(first[0] / ChunkSize) + 0.5f) * ChunkSize, 0, (Mathf.Floor(first[1] / ChunkSize) + 0.5f) * ChunkSize) };
                    _chunks[ck] = ch;
                }
                AddRibbon(ch, ww, width, col);
                AddSegments(ww, w);
                if (w % 100 == 0) yield return null;
            }

            foreach (var kv in _chunks)
            {
                var ch = kv.Value;
                SnapChunk(ch);
                ch.mesh = MeshKit.FromLists("Aryks_" + kv.Key, ch.v, ch.colors, ch.t, ch.uv);
                ch.mesh.MarkDynamic();
                var go = new GameObject("Aryks_" + kv.Key);
                go.transform.SetParent(transform, false);
                go.AddComponent<MeshFilter>().sharedMesh = ch.mesh;
                var mr = go.AddComponent<MeshRenderer>();
                mr.sharedMaterial = _mat;
                mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
                mr.receiveShadows = false;
            }
            IsBuilt = true;
            ApplyHotspots();
        }

        static float WidthFor(string kind)
        {
            switch (kind)
            {
                case "river": return 10f;
                case "canal": return 6f;
                case "stream": return 4.5f;
                case "drain": return 3f;
                default: return 3f; // ditch — арык
            }
        }

        void AddRibbon(ChunkMesh ch, Waterway ww, float width, Color col)
        {
            int n = ww.pts.Count;
            float dist = 0;
            for (int i = 0; i < n; i++)
            {
                var p = new Vector2(ww.pts[i][0], ww.pts[i][1]);
                Vector2 prev = i > 0 ? new Vector2(ww.pts[i - 1][0], ww.pts[i - 1][1]) : p;
                Vector2 next = i < n - 1 ? new Vector2(ww.pts[i + 1][0], ww.pts[i + 1][1]) : p;
                Vector2 dir = (next - prev);
                if (dir.sqrMagnitude < 1e-6f) dir = Vector2.right;
                dir.Normalize();
                var side = new Vector2(-dir.y, dir.x) * (width * 0.5f);
                if (i > 0) dist += (p - prev).magnitude;

                ch.v.Add(new Vector3(p.x + side.x, 0, p.y + side.y));
                ch.v.Add(new Vector3(p.x - side.x, 0, p.y - side.y));
                ch.uv.Add(new Vector2(dist, 0));
                ch.uv.Add(new Vector2(dist, 1));
                Color32 c32 = col;
                ch.baseColors.Add(c32); ch.baseColors.Add(c32);
                ch.colors.Add(c32); ch.colors.Add(c32);
                ch.centerline.Add(p); ch.centerline.Add(p);
                float lift = ww.tunnel ? 0.6f : 1.4f;
                ch.heightOffsets.Add(lift); ch.heightOffsets.Add(lift);
                if (i > 0)
                {
                    int b = ch.v.Count - 4;
                    ch.t.Add(b); ch.t.Add(b + 2); ch.t.Add(b + 1);
                    ch.t.Add(b + 1); ch.t.Add(b + 2); ch.t.Add(b + 3);
                }
            }
        }

        void AddSegments(Waterway ww, int index)
        {
            for (int i = 0; i < ww.pts.Count - 1; i++)
            {
                var a = new Vector2(ww.pts[i][0], ww.pts[i][1]);
                var b = new Vector2(ww.pts[i + 1][0], ww.pts[i + 1][1]);
                var mid = (a + b) * 0.5f;
                long k = Key(Mathf.FloorToInt(mid.x / SegCell), Mathf.FloorToInt(mid.y / SegCell));
                if (!_segGrid.TryGetValue(k, out var list)) _segGrid[k] = list = new List<Segment>();
                list.Add(new Segment { a = a, b = b, waterway = index });
            }
        }

        bool SnapChunk(ChunkMesh ch)
        {
            bool allHit = true;
            for (int i = 0; i < ch.v.Count; i++)
            {
                var p = ch.v[i];
                if (_mapper != null && _mapper.TryGroundY(p, out float gy)) p.y = gy + ch.heightOffsets[i];
                else allHit = false;
                ch.v[i] = p;
            }
            ch.lastSnapTime = Time.time;
            return allHit;
        }

        /// <summary>Ближайший водоток к точке (для карточки инцидента и подсказки лазера).</summary>
        public bool FindNearest(Vector2 xz, float maxDist, out Waterway ww, out float distance)
        {
            ww = null;
            distance = float.MaxValue;
            int cx = Mathf.FloorToInt(xz.x / SegCell), cz = Mathf.FloorToInt(xz.y / SegCell);
            int r = Mathf.CeilToInt(maxDist / SegCell) + 1;
            for (int dx = -r; dx <= r; dx++)
            for (int dz = -r; dz <= r; dz++)
            {
                if (!_segGrid.TryGetValue(Key(cx + dx, cz + dz), out var list)) continue;
                foreach (var s in list)
                {
                    float d = DistToSegment(xz, s.a, s.b);
                    if (d < distance)
                    {
                        distance = d;
                        ww = Waterways[s.waterway];
                    }
                }
            }
            return ww != null && distance <= maxDist;
        }

        static float DistToSegment(Vector2 p, Vector2 a, Vector2 b)
        {
            var ab = b - a;
            float t = ab.sqrMagnitude < 1e-6f ? 0 : Mathf.Clamp01(Vector2.Dot(p - a, ab) / ab.sqrMagnitude);
            return (a + ab * t - p).magnitude;
        }

        public static string Describe(Waterway ww, float distance)
        {
            if (ww == null) return "—";
            string kind = Palette.WaterwayRu(ww.kind);
            string name = string.IsNullOrWhiteSpace(ww.name) ? "без названия" : $"«{ww.name}»";
            string tunnel = ww.tunnel ? ", в трубе" : "";
            return $"{kind} {name}{tunnel} · {distance:0} м";
        }

        public void SetHotspots(List<Hotspot> hotspots)
        {
            _hotspots = hotspots ?? new List<Hotspot>();
            ApplyHotspots();
        }

        void ApplyHotspots()
        {
            if (!IsBuilt) return;
            foreach (var ch in _chunks.Values)
            {
                bool changed = false;
                for (int i = 0; i < ch.v.Count; i++)
                {
                    Color32 c = ch.baseColors[i];
                    var p = ch.centerline[i];
                    float best = 0f;
                    Color hc = Color.white;
                    foreach (var h in _hotspots)
                    {
                        float d = (p - h.xz).magnitude;
                        if (d >= h.radius) continue;
                        float k = 1f - d / h.radius;
                        if (k > best) { best = k; hc = h.color; }
                    }
                    if (best > 0f)
                    {
                        var mixed = Color.Lerp(c, hc, Mathf.SmoothStep(0, 1, best * 1.6f));
                        mixed.a = 1f;
                        c = mixed;
                    }
                    if (!ch.colors[i].Equals(c)) { ch.colors[i] = c; changed = true; }
                }
                if (changed && ch.mesh) ch.mesh.SetColors(ch.colors);
            }
        }

        void Update()
        {
            // В режиме Cesium высоты уточняются по мере подгрузки тайлов
            if (!IsBuilt || _mapper == null || _mapper.HeightsAreExact) return;
            var cam = Camera.main;
            if (cam == null || Time.frameCount % 30 != 0) return;
            foreach (var ch in _chunks.Values)
            {
                if (Time.time - ch.lastSnapTime < 6f) continue;
                Vector3 d = ch.center - cam.transform.position;
                d.y = 0;
                if (d.magnitude > 6000f) continue;
                SnapChunk(ch);
                ch.mesh.SetVertices(ch.v);
                ch.mesh.RecalculateBounds();
                break; // по одному чанку за раз
            }
        }
    }
}
