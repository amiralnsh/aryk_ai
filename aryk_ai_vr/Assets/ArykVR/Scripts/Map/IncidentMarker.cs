using System;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Geo;
using ArykVR.Rendering;
using ArykVR.UI;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ArykVR.Map
{
    /// <summary>
    /// Маркер инцидента: луч из точки на земле, пульсирующее кольцо, «сфера» и плашка с информацией над ней.
    /// Размер плашки растёт с расстоянием (угловой размер постоянный), вдали — компактный вид.
    /// </summary>
    public class IncidentMarker : MonoBehaviour, IPointerTarget
    {
        public Incident Data { get; private set; }
        public bool IsNew { get; set; }
        public Action<IncidentMarker> OnClicked;
        public Vector3 Anchor => transform.position;
        public Vector3 HeadPosition => _head ? _head.position : transform.position;

        static readonly int ColorId = Shader.PropertyToID("_Color");
        const float FullPlaqueDistance = 2200f;

        Transform _beam, _ring, _disc, _head, _orb, _plaque;
        MeshRenderer _beamR, _ringR, _discR, _orbR;
        MaterialPropertyBlock _mpb;
        Canvas _canvas;
        RectTransform _full, _compact;
        Image _fullBg, _compactBg, _stripe, _pill, _compactPill, _newBadge;
        TextMeshProUGUI _pillText, _category, _idText, _address, _meta, _summary, _compactText;
        BoxCollider _plaqueCollider;
        SphereCollider _orbCollider;
        Color _color;
        bool _hovered, _selected;
        float _phase;
        Transform _cam;
        float _groundRetry;

        public static IncidentMarker Create(Transform parent, Incident inc, ArykConfig cfg)
        {
            var go = new GameObject($"Incident #{inc.cluster_id}");
            go.transform.SetParent(parent, false);
            var m = go.AddComponent<IncidentMarker>();
            m.Build(cfg);
            m.Apply(inc);
            return m;
        }

        void Build(ArykConfig cfg)
        {
            _mpb = new MaterialPropertyBlock();
            _phase = UnityEngine.Random.value * 10f;

            _beam = Part("Beam", MeshKit.Tube, cfg.glowAdditiveMaterial, out _beamR);
            _ring = Part("Ring", MeshKit.Ring, cfg.glowAdditiveMaterial, out _ringR);
            _disc = Part("Glow", MeshKit.Disc, cfg.glowAdditiveMaterial, out _discR);
            _ring.localPosition = _disc.localPosition = Vector3.up * 0.6f;

            _head = new GameObject("Head").transform;
            _head.SetParent(transform, false);
            _orb = new GameObject("Orb").transform;
            _orb.SetParent(_head, false);
            _orb.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Sphere;
            _orbR = _orb.gameObject.AddComponent<MeshRenderer>();
            _orbR.sharedMaterial = cfg.glowMaterial;
            _orbR.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            _orbCollider = _orb.gameObject.AddComponent<SphereCollider>();
            _orbCollider.radius = 0.9f;

            BuildPlaque();
        }

        Transform Part(string name, Mesh mesh, Material mat, out MeshRenderer r)
        {
            var t = new GameObject(name).transform;
            t.SetParent(transform, false);
            t.gameObject.AddComponent<MeshFilter>().sharedMesh = mesh;
            r = t.gameObject.AddComponent<MeshRenderer>();
            r.sharedMaterial = mat;
            r.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            r.receiveShadows = false;
            return t;
        }

        void BuildPlaque()
        {
            const float W = 560, H = 212;
            _canvas = UiKit.CreateCanvas("Plaque", _head, new Vector2(W, H), 1f);
            _plaque = _canvas.transform;
            var root = (RectTransform)_plaque;
            root.pivot = new Vector2(0.5f, 0f); // плашка стоит над «сферой»

            // ---------- полный вид ----------
            _full = UiKit.Stretch(root, "Full");
            _fullBg = UiKit.Image(_full, Palette.PanelBg, UiKit.Rounded);
            _stripe = UiKit.Panel(_full, "Stripe", 0, 0, 12, H, Color.white, UiKit.RoundedSmall);

            _pill = UiKit.Panel(_full, "Pill", 28, 18, 190, 40, Color.white, UiKit.RoundedSmall);
            _pillText = UiKit.Text(UiKit.Stretch(_pill.rectTransform, "T"), "", 22, Color.black, TextAlignmentOptions.Center, FontStyles.Bold);
            _category = UiKit.Label(_full, "Category", 230, 22, 250, 36, "", 24, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            _category.textWrappingMode = TextWrappingModes.NoWrap;
            _idText = UiKit.Label(_full, "Id", W - 110, 22, 90, 36, "", 22, Palette.TextDim, TextAlignmentOptions.Right);

            _address = UiKit.Label(_full, "Address", 28, 66, W - 50, 38, "", 27, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            _address.textWrappingMode = TextWrappingModes.NoWrap;
            _meta = UiKit.Label(_full, "Meta", 28, 106, W - 50, 32, "", 21, Palette.TextDim, TextAlignmentOptions.Left);
            _meta.textWrappingMode = TextWrappingModes.NoWrap;
            _summary = UiKit.Label(_full, "Summary", 28, 140, W - 50, 60, "", 20, new Color(0.8f, 0.86f, 0.93f), TextAlignmentOptions.TopLeft);

            _newBadge = UiKit.Panel(_full, "New", W - 130, -22, 120, 38, Palette.Accent, UiKit.RoundedSmall);
            UiKit.Text(UiKit.Stretch(_newBadge.rectTransform, "T"), "НОВЫЙ", 20, Color.black, TextAlignmentOptions.Center, FontStyles.Bold);

            // ---------- компактный вид (издалека) ----------
            _compact = UiKit.Rect(root, "Compact", W / 2 - 150, H - 64, 300, 64);
            _compactBg = UiKit.Image(_compact, Palette.PanelBg, UiKit.Rounded);
            _compactPill = UiKit.Panel(_compact, "Dot", 12, 14, 36, 36, Color.white, UiKit.Circle);
            _compactText = UiKit.Label(_compact, "T", 58, 8, 232, 48, "", 26, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            _compactText.textWrappingMode = TextWrappingModes.NoWrap;

            _plaqueCollider = _canvas.gameObject.AddComponent<BoxCollider>();
            _plaqueCollider.size = new Vector3(W, H, 8f);
            _plaqueCollider.center = new Vector3(0, H / 2f, 0);
        }

        public void Apply(Incident inc)
        {
            Data = inc;
            var ai = inc.latest_ai ?? new AiInfo();
            _color = Palette.MarkerColor(ai.priority, inc.status);
            bool resolved = inc.status == "resolved";

            _stripe.color = _color;
            _pill.color = _color;
            _compactPill.color = _color;
            _pillText.text = Palette.PriorityRu(ai.priority).ToUpperInvariant();
            _category.text = Palette.CategoryRu(ai.category);
            _idText.text = $"#{inc.cluster_id}";
            _address.text = Txt.Esc(string.IsNullOrWhiteSpace(inc.address_line) ? $"{inc.centroid.lat:0.00000}, {inc.centroid.lon:0.00000}" : inc.address_line);

            string statusCol = Palette.ToHex(Palette.StatusColor(inc.status));
            string source = inc.source_type == "automatic" ? "датчик" : "житель";
            _meta.text = $"<color={statusCol}>● {Palette.StatusRu(inc.status)}</color>   сообщений: {inc.reports_count}   {TimeFmt.Ago(inc.last_report_at)}   · {source}";
            string summary = !string.IsNullOrWhiteSpace(ai.summary) ? ai.summary : inc.latest_report_text;
            _summary.text = Txt.Esc(Txt.Clip(summary, 150));
            _compactText.text = $"{Palette.CategoryRu(ai.category)}";
            _newBadge.gameObject.SetActive(IsNew);

            _fullBg.color = resolved ? new Color(0.06f, 0.08f, 0.1f, 0.8f) : Palette.PanelBg;
            ApplyColors();
        }

        public void SetSelected(bool on)
        {
            _selected = on;
            ApplyColors();
        }

        void ApplyColors()
        {
            Color c = _color;
            if (_selected) c = Color.Lerp(c, Color.white, 0.25f);
            SetColor(_beamR, new Color(c.r, c.g, c.b, _selected ? 0.9f : 0.55f));
            SetColor(_ringR, new Color(c.r, c.g, c.b, 0.9f));
            SetColor(_discR, new Color(c.r, c.g, c.b, 0.5f));
            SetColor(_orbR, new Color(c.r, c.g, c.b, 0.95f));
            if (_fullBg) _fullBg.color = _selected ? new Color(0.08f, 0.16f, 0.2f, 0.96f) : (Data?.status == "resolved" ? new Color(0.06f, 0.08f, 0.1f, 0.8f) : Palette.PanelBg);
        }

        void SetColor(Renderer r, Color c)
        {
            if (!r) return;
            r.GetPropertyBlock(_mpb);
            _mpb.SetColor(ColorId, c);
            r.SetPropertyBlock(_mpb);
        }

        public void PlaceOnGround(IGeoMapper mapper)
        {
            if (Data == null || mapper == null) return;
            transform.position = mapper.GeoToWorld(Data.centroid.lat, Data.centroid.lon);
            _groundRetry = mapper.HeightsAreExact ? float.MaxValue : Time.time + 3f;
        }

        void LateUpdate()
        {
            if (_cam == null)
            {
                var c = Camera.main;
                if (c == null) return;
                _cam = c.transform;
            }

            // Cesium: высота земли уточняется после подгрузки тайлов
            if (Time.time > _groundRetry && GeoMap.Current != null)
            {
                _groundRetry = Time.time + 4f;
                if (GeoMap.Current.TryGroundY(transform.position, out float gy)) transform.position = new Vector3(transform.position.x, gy, transform.position.z);
            }

            Vector3 camPos = _cam.position;
            Vector3 toCam = camPos - transform.position;
            float horiz = new Vector2(toCam.x, toCam.z).magnitude;
            float dist = toCam.magnitude;

            bool urgent = Data != null && Data.status != "resolved" && Palette.PriorityRank(Data.latest_ai?.priority) >= 3;
            float t = Time.time + _phase;

            // высота луча и размеры растут с расстоянием, чтобы маркер был виден из любой точки
            float beamH = Mathf.Clamp(dist * 0.07f, 28f, 600f);
            float beamR = Mathf.Clamp(dist * 0.0016f, 0.5f, 14f) * (_selected ? 1.6f : 1f);
            _beam.localScale = new Vector3(beamR, beamH, beamR);

            float ringBase = Mathf.Clamp(dist * 0.012f, 8f, 160f);
            float pulse = urgent ? 1f + 0.35f * Mathf.Repeat(t * 0.8f, 1f) : 1f + 0.06f * Mathf.Sin(t * 2f);
            if (IsNew) pulse = 1f + 0.8f * Mathf.Repeat(t * 1.2f, 1f);
            _ring.localScale = new Vector3(ringBase * pulse, 1, ringBase * pulse);
            _disc.localScale = new Vector3(ringBase * 1.6f, 1, ringBase * 1.6f);

            _head.localPosition = Vector3.up * beamH;
            float orb = Mathf.Clamp(dist * 0.011f, 1.2f, 90f) * (_hovered ? 1.25f : 1f);
            _orb.localScale = Vector3.one * orb;

            // плашка смотрит на камеру
            Vector3 look = _head.position - camPos;
            if (look.sqrMagnitude > 0.01f) _head.rotation = Quaternion.LookRotation(look, Vector3.up);
            float s = Mathf.Clamp(dist * 0.00052f, 0.006f, 12f) * (_hovered || _selected ? 1.15f : 1f);
            _plaque.localScale = Vector3.one * s;
            _plaque.localPosition = Vector3.up * (orb * 0.6f);

            bool full = dist < FullPlaqueDistance || _hovered || _selected;
            if (_full.gameObject.activeSelf != full)
            {
                _full.gameObject.SetActive(full);
                _compact.gameObject.SetActive(!full);
            }
            if (IsNew && _newBadge) _newBadge.color = Color.Lerp(Palette.Accent, Color.white, 0.5f + 0.5f * Mathf.Sin(t * 6f));
        }

        // ---------- указка ----------
        public void PointerEnter() { _hovered = true; }
        public void PointerExit() { _hovered = false; }
        public void PointerClick(Vector3 hitPoint) => OnClicked?.Invoke(this);
        public string HoverHint => Data == null ? null : $"#{Data.cluster_id} · {Palette.CategoryRu(Data.latest_ai?.category)}";
    }
}
