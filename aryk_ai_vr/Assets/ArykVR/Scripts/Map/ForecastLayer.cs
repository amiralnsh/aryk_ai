using System;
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
    /// Прогноз рисков (prediction_service.py): полупрозрачные «купола» над участками риска на выбранный день.
    /// </summary>
    public class ForecastLayer : MonoBehaviour
    {
        public event Action<ForecastSection, ForecastDay> OnZoneClicked;

        public List<ForecastDay> Days { get; private set; } = new List<ForecastDay>();
        public int DayIndex { get; private set; }
        public ForecastDay CurrentDay => Days.Count > 0 ? Days[Mathf.Clamp(DayIndex, 0, Days.Count - 1)] : null;

        ArykConfig _cfg;
        IGeoMapper _mapper;
        readonly List<GameObject> _zones = new List<GameObject>();

        public void Init(ArykConfig cfg, IGeoMapper mapper)
        {
            _cfg = cfg;
            _mapper = mapper;
        }

        public void SetData(List<ForecastDay> days)
        {
            Days = days ?? new List<ForecastDay>();
            // по умолчанию — сегодняшний день (или первый в прогнозе)
            string today = DateTime.UtcNow.AddHours(5).ToString("yyyy-MM-dd");
            int idx = Days.FindIndex(d => d.date == today);
            if (DayIndex >= Days.Count || DayIndex < 0) DayIndex = 0;
            if (idx >= 0 && _zones.Count == 0) DayIndex = idx;
            Rebuild();
        }

        public void Shift(int delta)
        {
            if (Days.Count == 0) return;
            DayIndex = (DayIndex + delta + Days.Count) % Days.Count;
            Rebuild();
        }

        void Rebuild()
        {
            foreach (var z in _zones) Destroy(z);
            _zones.Clear();
            var day = CurrentDay;
            if (day == null || _mapper == null) return;
            foreach (var s in day.sections)
            {
                if (Math.Abs(s.lat) < 0.001) continue;
                _zones.Add(ForecastZone.Create(transform, s, day, _cfg, _mapper, (sec, d) => OnZoneClicked?.Invoke(sec, d)).gameObject);
            }
        }
    }

    public class ForecastZone : MonoBehaviour, IPointerTarget
    {
        static readonly int ColorId = Shader.PropertyToID("_Color");
        ForecastSection _s;
        ForecastDay _day;
        Action<ForecastSection, ForecastDay> _onClick;
        Transform _dome, _label;
        MeshRenderer _domeR;
        Color _c;
        bool _hover;
        Transform _cam;

        public static ForecastZone Create(Transform parent, ForecastSection s, ForecastDay day, ArykConfig cfg, IGeoMapper mapper,
            Action<ForecastSection, ForecastDay> onClick)
        {
            var go = new GameObject($"Risk {s.risk_level} {s.section_key}");
            go.transform.SetParent(parent, false);
            go.transform.position = mapper.GeoToWorld(s.lat, s.lon);
            var z = go.AddComponent<ForecastZone>();
            z._s = s;
            z._day = day;
            z._onClick = onClick;
            z.Build(cfg);
            return z;
        }

        void Build(ArykConfig cfg)
        {
            _c = Palette.PriorityColor(_s.risk_level);
            float score = Mathf.Clamp((float)_s.risk_score, 0, 100);
            float radius = 70f + score * 1.8f;
            float height = 25f + score * 1.1f;

            _dome = new GameObject("Dome").transform;
            _dome.SetParent(transform, false);
            _dome.localScale = new Vector3(radius, height, radius);
            _dome.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Tube;
            _domeR = _dome.gameObject.AddComponent<MeshRenderer>();
            _domeR.sharedMaterial = cfg.glowMaterial;
            var mpb = new MaterialPropertyBlock();
            mpb.SetColor(ColorId, new Color(_c.r, _c.g, _c.b, 0.28f));
            _domeR.SetPropertyBlock(mpb);
            var col = _dome.gameObject.AddComponent<CapsuleCollider>();
            col.radius = 1f;
            col.height = 1f;
            col.center = new Vector3(0, 0.5f, 0);
            col.direction = 1;

            var floor = new GameObject("Floor").transform;
            floor.SetParent(transform, false);
            floor.localPosition = Vector3.up * 0.8f;
            floor.localScale = new Vector3(radius, 1, radius);
            floor.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Disc;
            var fr = floor.gameObject.AddComponent<MeshRenderer>();
            fr.sharedMaterial = cfg.glowMaterial;
            var mpb2 = new MaterialPropertyBlock();
            mpb2.SetColor(ColorId, new Color(_c.r, _c.g, _c.b, 0.45f));
            fr.SetPropertyBlock(mpb2);

            var canvas = UiKit.CreateCanvas("Label", transform, new Vector2(420, 96), 1f);
            _label = canvas.transform;
            _label.localPosition = Vector3.up * (height + 10f);
            var bg = UiKit.Stretch(_label, "Bg");
            UiKit.Image(bg, new Color(0.05f, 0.07f, 0.1f, 0.82f), UiKit.Rounded);
            UiKit.Label(_label, "Head", 18, 10, 384, 36,
                $"<color={Palette.ToHex(_c)}>ПРОГНОЗ · {Palette.RiskRu(_s.risk_level).ToUpperInvariant()} {_s.risk_score:0}%</color>",
                24, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            var issue = UiKit.Label(_label, "Issue", 18, 46, 384, 44, Txt.Esc(Txt.Clip(_s.possible_issue, 70)), 18, Palette.TextDim);
            issue.textWrappingMode = TextWrappingModes.Normal;
        }

        void LateUpdate()
        {
            if (_cam == null)
            {
                var c = Camera.main;
                if (c == null) return;
                _cam = c.transform;
            }
            Vector3 to = _label.position - _cam.position;
            if (to.sqrMagnitude > 0.01f) _label.rotation = Quaternion.LookRotation(to, Vector3.up);
            float d = to.magnitude;
            _label.localScale = Vector3.one * Mathf.Clamp(d * 0.00045f, 0.01f, 8f) * (_hover ? 1.2f : 1f);
            bool show = d < 9000f || _hover;
            if (_label.gameObject.activeSelf != show) _label.gameObject.SetActive(show);
        }

        public void PointerEnter() => _hover = true;
        public void PointerExit() => _hover = false;
        public void PointerClick(Vector3 hitPoint) => _onClick?.Invoke(_s, _day);
        public string HoverHint => $"Прогноз: {Palette.RiskRu(_s.risk_level)} ({_s.risk_score:0}%)";
    }
}
