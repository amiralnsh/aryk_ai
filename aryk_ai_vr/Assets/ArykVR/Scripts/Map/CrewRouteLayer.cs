using System.Collections.Generic;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Geo;
using ArykVR.Rendering;
using ArykVR.UI;
using TMPro;
using UnityEngine;

namespace ArykVR.Map
{
    /// <summary>
    /// Бригады и маршруты (planner.py + OSRM): линия маршрута над дорогами, база бригады и
    /// анимированная «машина», которая едет по маршруту.
    /// </summary>
    public class CrewRouteLayer : MonoBehaviour
    {
        ArykConfig _cfg;
        IGeoMapper _mapper;
        readonly List<CrewRoute> _routes = new List<CrewRoute>();

        public int CrewCount => _routes.Count;

        public void Init(ArykConfig cfg, IGeoMapper mapper)
        {
            _cfg = cfg;
            _mapper = mapper;
        }

        public void SetData(List<Crew> crews)
        {
            foreach (var r in _routes) Destroy(r.gameObject);
            _routes.Clear();
            if (crews == null) return;
            for (int i = 0; i < crews.Count; i++)
            {
                var color = Palette.CrewColors[i % Palette.CrewColors.Length];
                _routes.Add(CrewRoute.Create(transform, crews[i], color, _cfg, _mapper));
            }
        }
    }

    public class CrewRoute : MonoBehaviour, IPointerTarget
    {
        static readonly int ColorId = Shader.PropertyToID("_Color");
        Crew _crew;
        LineRenderer _line;
        Transform _vehicle, _label, _depot;
        readonly List<Vector3> _path = new List<Vector3>();
        float _length, _t;
        Transform _cam;
        IGeoMapper _mapper;
        float _nextResnap;

        public static CrewRoute Create(Transform parent, Crew crew, Color color, ArykConfig cfg, IGeoMapper mapper)
        {
            var go = new GameObject($"Crew {crew.name}");
            go.transform.SetParent(parent, false);
            var r = go.AddComponent<CrewRoute>();
            r._crew = crew;
            r._mapper = mapper;
            r.Build(color, cfg);
            return r;
        }

        void Build(Color color, ArykConfig cfg)
        {
            BuildPath();

            _line = gameObject.AddComponent<LineRenderer>();
            _line.sharedMaterial = cfg.glowAdditiveMaterial;
            _line.startColor = _line.endColor = new Color(color.r, color.g, color.b, 0.9f);
            _line.widthMultiplier = 6f;
            _line.numCornerVertices = 2;
            _line.numCapVertices = 2;
            _line.alignment = LineAlignment.View;
            _line.positionCount = _path.Count;
            _line.SetPositions(_path.ToArray());
            _line.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;

            // база
            _depot = new GameObject("Depot").transform;
            _depot.SetParent(transform, false);
            _depot.position = _mapper.GeoToWorld(_crew.depot.lat, _crew.depot.lon);
            var pin = new GameObject("Pin").transform;
            pin.SetParent(_depot, false);
            pin.localScale = new Vector3(6, 60, 6);
            pin.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Tube;
            var pr = pin.gameObject.AddComponent<MeshRenderer>();
            pr.sharedMaterial = cfg.glowAdditiveMaterial;
            var mpb = new MaterialPropertyBlock();
            mpb.SetColor(ColorId, new Color(color.r, color.g, color.b, 0.8f));
            pr.SetPropertyBlock(mpb);

            var canvas = UiKit.CreateCanvas("Label", _depot, new Vector2(360, 70), 1f);
            _label = canvas.transform;
            _label.localPosition = Vector3.up * 70f;
            UiKit.Image(UiKit.Stretch(_label, "Bg"), new Color(0.05f, 0.07f, 0.1f, 0.85f), UiKit.Rounded);
            int stops = Mathf.Max(0, _crew.stops.Count - 1);
            UiKit.Label(_label, "T", 16, 8, 330, 54, $"<color={Palette.ToHex(color)}>■</color> {Txt.Esc(_crew.name)} · точек: {stops}", 24,
                Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            var col = canvas.gameObject.AddComponent<BoxCollider>();
            col.size = new Vector3(360, 70, 6);

            // «машина»
            _vehicle = new GameObject("Vehicle").transform;
            _vehicle.SetParent(transform, false);
            _vehicle.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Sphere;
            var vr = _vehicle.gameObject.AddComponent<MeshRenderer>();
            vr.sharedMaterial = cfg.glowMaterial;
            var mpb2 = new MaterialPropertyBlock();
            mpb2.SetColor(ColorId, Color.Lerp(color, Color.white, 0.4f));
            vr.SetPropertyBlock(mpb2);
            _nextResnap = Time.time + 5f;
        }

        void BuildPath()
        {
            _path.Clear();
            var geo = new List<(double lat, double lon)>();
            if (_crew.route_geometry != null && _crew.route_geometry.Count >= 2)
            {
                foreach (var p in _crew.route_geometry)
                    if (p != null && p.Count >= 2) geo.Add((p[0], p[1]));
            }
            else
            {
                foreach (var s in _crew.stops)
                    if (s.lat.HasValue && s.lon.HasValue) geo.Add((s.lat.Value, s.lon.Value));
            }

            // густим прямые отрезки, чтобы линия повторяла рельеф
            Vector3 prev = Vector3.zero;
            for (int i = 0; i < geo.Count; i++)
            {
                var w = _mapper.GeoToWorld(geo[i].lat, geo[i].lon, 8f);
                if (i > 0)
                {
                    float d = Vector3.Distance(prev, w);
                    int steps = Mathf.Min(60, Mathf.FloorToInt(d / 150f));
                    for (int k = 1; k < steps; k++)
                    {
                        var p = Vector3.Lerp(prev, w, k / (float)steps);
                        p.y = GeoMap.GroundYOr(p, p.y - 8f) + 8f;
                        _path.Add(p);
                    }
                }
                _path.Add(w);
                prev = w;
            }
            _length = 0;
            for (int i = 1; i < _path.Count; i++) _length += Vector3.Distance(_path[i - 1], _path[i]);
        }

        void Update()
        {
            if (_path.Count < 2) return;
            if (_cam == null)
            {
                var c = Camera.main;
                if (c == null) return;
                _cam = c.transform;
            }
            // Cesium: пересчёт высот, когда тайлы подгрузились
            if (!_mapper.HeightsAreExact && Time.time > _nextResnap)
            {
                _nextResnap = Time.time + 8f;
                for (int i = 0; i < _path.Count; i++)
                {
                    var p = _path[i];
                    p.y = GeoMap.GroundYOr(p, p.y - 8f) + 8f;
                    _path[i] = p;
                }
                _line.SetPositions(_path.ToArray());
            }

            float camAlt = Mathf.Max(10f, _cam.position.y - GeoMap.GroundYOr(_cam.position, 0));
            _line.widthMultiplier = Mathf.Clamp(camAlt * 0.006f, 2.5f, 45f);

            // машина едет по маршруту (полный круг ~60 c)
            _t = (_t + Time.deltaTime / 60f) % 1f;
            float target = _t * _length, acc = 0;
            for (int i = 1; i < _path.Count; i++)
            {
                float seg = Vector3.Distance(_path[i - 1], _path[i]);
                if (acc + seg >= target)
                {
                    _vehicle.position = Vector3.Lerp(_path[i - 1], _path[i], seg > 0 ? (target - acc) / seg : 0);
                    break;
                }
                acc += seg;
            }
            float vd = Vector3.Distance(_vehicle.position, _cam.position);
            _vehicle.localScale = Vector3.one * Mathf.Clamp(vd * 0.012f, 4f, 120f);

            Vector3 to = _label.position - _cam.position;
            if (to.sqrMagnitude > 0.01f) _label.rotation = Quaternion.LookRotation(to, Vector3.up);
            _label.localScale = Vector3.one * Mathf.Clamp(to.magnitude * 0.00045f, 0.02f, 8f);
        }

        public void PointerEnter() { }
        public void PointerExit() { }
        public void PointerClick(Vector3 hitPoint) { }
        public string HoverHint => $"{_crew.name}: маршрут {_length / 1000f:0.0} км, план {TimeFmt.Local(_crew.planned_at)}";
    }
}
