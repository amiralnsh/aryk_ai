using System;
using ArykVR.Core;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ArykVR.UI
{
    /// <summary>Объект, с которым работает лазерная указка (VR-контроллер или мышь).</summary>
    public interface IPointerTarget
    {
        void PointerEnter();
        void PointerExit();
        void PointerClick(Vector3 hitPoint);
        /// <summary>Короткая подсказка у кончика луча (может быть null).</summary>
        string HoverHint { get; }
    }

    /// <summary>Фабрика world-space UI для VR (uGUI + TextMeshPro), всё строится кодом.</summary>
    public static class UiKit
    {
        public static TMP_FontAsset Font;
        public const int UiLayer = 5;

        static Sprite _rounded, _roundedSmall, _circle;

        public static Sprite Rounded => _rounded ? _rounded : (_rounded = MakeRounded(64, 18));
        public static Sprite RoundedSmall => _roundedSmall ? _roundedSmall : (_roundedSmall = MakeRounded(32, 8));
        public static Sprite Circle => _circle ? _circle : (_circle = MakeRounded(64, 32));

        static Sprite MakeRounded(int size, int radius)
        {
            var tex = new Texture2D(size, size, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp, filterMode = FilterMode.Bilinear };
            var px = new Color32[size * size];
            for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                float cx = Mathf.Clamp(x + 0.5f, radius, size - radius);
                float cy = Mathf.Clamp(y + 0.5f, radius, size - radius);
                float d = Vector2.Distance(new Vector2(x + 0.5f, y + 0.5f), new Vector2(cx, cy));
                float a = Mathf.Clamp01(radius - d + 0.5f);
                px[y * size + x] = new Color32(255, 255, 255, (byte)(a * 255));
            }
            tex.SetPixels32(px);
            tex.Apply(false, true);
            float b = Mathf.Min(radius, size / 2f - 1);
            return Sprite.Create(tex, new Rect(0, 0, size, size), new Vector2(0.5f, 0.5f), 100, 0, SpriteMeshType.FullRect, new Vector4(b, b, b, b));
        }

        public static Canvas CreateCanvas(string name, Transform parent, Vector2 size, float metersPerUnit)
        {
            var go = new GameObject(name, typeof(RectTransform)) { layer = UiLayer };
            go.transform.SetParent(parent, false);
            var canvas = go.AddComponent<Canvas>();
            canvas.renderMode = RenderMode.WorldSpace;
            var rt = (RectTransform)go.transform;
            rt.sizeDelta = size;
            rt.pivot = new Vector2(0.5f, 0.5f);
            rt.localScale = Vector3.one * metersPerUnit;
            return canvas;
        }

        /// <summary>Прямоугольник, привязанный к левому верхнему углу родителя.</summary>
        public static RectTransform Rect(Transform parent, string name, float x, float y, float w, float h)
        {
            var go = new GameObject(name, typeof(RectTransform)) { layer = UiLayer };
            go.transform.SetParent(parent, false);
            var rt = (RectTransform)go.transform;
            rt.anchorMin = rt.anchorMax = new Vector2(0, 1);
            rt.pivot = new Vector2(0, 1);
            rt.anchoredPosition = new Vector2(x, -y);
            rt.sizeDelta = new Vector2(w, h);
            return rt;
        }

        public static RectTransform Stretch(Transform parent, string name, float inset = 0)
        {
            var go = new GameObject(name, typeof(RectTransform)) { layer = UiLayer };
            go.transform.SetParent(parent, false);
            var rt = (RectTransform)go.transform;
            rt.anchorMin = Vector2.zero;
            rt.anchorMax = Vector2.one;
            rt.offsetMin = new Vector2(inset, inset);
            rt.offsetMax = new Vector2(-inset, -inset);
            return rt;
        }

        public static Image Image(RectTransform rt, Color color, Sprite sprite = null)
        {
            var img = rt.gameObject.AddComponent<Image>();
            img.sprite = sprite;
            img.type = sprite != null ? UnityEngine.UI.Image.Type.Sliced : UnityEngine.UI.Image.Type.Simple;
            img.color = color;
            img.raycastTarget = false;
            return img;
        }

        public static Image Panel(Transform parent, string name, float x, float y, float w, float h, Color color, Sprite sprite = null)
        {
            var rt = Rect(parent, name, x, y, w, h);
            return Image(rt, color, sprite ?? Rounded);
        }

        public static TextMeshProUGUI Text(RectTransform rt, string text, float size, Color color,
            TextAlignmentOptions align = TextAlignmentOptions.TopLeft, FontStyles style = FontStyles.Normal)
        {
            var t = rt.gameObject.AddComponent<TextMeshProUGUI>();
            if (Font) t.font = Font;
            t.text = text;
            t.fontSize = size;
            t.color = color;
            t.alignment = align;
            t.fontStyle = style;
            t.raycastTarget = false;
            t.textWrappingMode = TextWrappingModes.Normal;
            t.overflowMode = TextOverflowModes.Ellipsis;
            t.richText = true;
            return t;
        }

        public static TextMeshProUGUI Label(Transform parent, string name, float x, float y, float w, float h, string text, float size,
            Color color, TextAlignmentOptions align = TextAlignmentOptions.TopLeft, FontStyles style = FontStyles.Normal)
        {
            return Text(Rect(parent, name, x, y, w, h), text, size, color, align, style);
        }

        public static VRButton Button(Transform parent, string name, float x, float y, float w, float h, string label,
            Action onClick, float fontSize = 24, Color? color = null)
        {
            var rt = Rect(parent, name, x, y, w, h);
            // центрированный pivot, чтобы коллайдер совпал с прямоугольником
            rt.pivot = new Vector2(0.5f, 0.5f);
            rt.anchoredPosition = new Vector2(x + w / 2f, -y - h / 2f);
            var bg = Image(rt, color ?? Palette.Button, RoundedSmall);
            var txtRt = Stretch(rt, "Label", 6);
            var txt = Text(txtRt, label, fontSize, Palette.Text, TextAlignmentOptions.Center, FontStyles.Bold);
            txt.textWrappingMode = TextWrappingModes.NoWrap;
            var col = rt.gameObject.AddComponent<BoxCollider>();
            col.size = new Vector3(w, h, 6f);
            var b = rt.gameObject.AddComponent<VRButton>();
            b.Init(bg, txt, onClick, color ?? Palette.Button);
            return b;
        }

        public static void Clear(Transform t)
        {
            for (int i = t.childCount - 1; i >= 0; i--)
            {
                var c = t.GetChild(i).gameObject;
                c.SetActive(false);
                UnityEngine.Object.Destroy(c);
            }
        }

        public static float PreferredHeight(TextMeshProUGUI t, float width)
        {
            return t.GetPreferredValues(t.text, width, 0).y;
        }
    }

    /// <summary>Кнопка для VR-указки: подсветка при наведении, «активное» состояние, клик.</summary>
    public class VRButton : MonoBehaviour, IPointerTarget
    {
        public Image Background { get; private set; }
        public TextMeshProUGUI Label { get; private set; }
        public Action OnClick;
        public string Hint;
        public bool Interactable = true;

        Color _normal;
        Color _activeColor = Palette.ButtonActive;
        bool _hovered, _active;

        public void Init(Image bg, TextMeshProUGUI label, Action onClick, Color normal)
        {
            Background = bg;
            Label = label;
            OnClick = onClick;
            _normal = normal;
            Refresh();
        }

        public void SetActive(bool active, Color? activeColor = null)
        {
            _active = active;
            if (activeColor.HasValue) _activeColor = activeColor.Value;
            Refresh();
        }

        public void SetLabel(string text)
        {
            if (Label) Label.text = text;
        }

        void Refresh()
        {
            if (!Background) return;
            Color c = _active ? _activeColor : _normal;
            if (_hovered && Interactable) c = Color.Lerp(c, Color.white, 0.18f);
            if (!Interactable) c *= 0.6f;
            Background.color = c;
            transform.localScale = _hovered && Interactable ? new Vector3(1.04f, 1.04f, 1f) : Vector3.one;
        }

        public void PointerEnter() { _hovered = true; Refresh(); }
        public void PointerExit() { _hovered = false; Refresh(); }

        public void PointerClick(Vector3 hitPoint)
        {
            if (!Interactable) return;
            UiSound.Click();
            OnClick?.Invoke();
        }

        public string HoverHint => Hint;
    }

    /// <summary>Вертикальная «колонка» с ручной раскладкой (детерминированно, без LayoutGroup).</summary>
    public class Column
    {
        readonly Transform _parent;
        readonly float _x, _width;
        public float Y;
        public float Gap = 10f;

        public Column(Transform parent, float x, float y, float width)
        {
            _parent = parent;
            _x = x;
            Y = y;
            _width = width;
        }

        public float Width => _width;
        public float X => _x;

        public TextMeshProUGUI Text(string text, float size, Color color, FontStyles style = FontStyles.Normal, float maxHeight = 0, string name = "Text")
        {
            var t = UiKit.Label(_parent, name, _x, Y, _width, 10, text, size, color, TextAlignmentOptions.TopLeft, style);
            float h = UiKit.PreferredHeight(t, _width);
            if (maxHeight > 0) h = Mathf.Min(h, maxHeight);
            t.rectTransform.sizeDelta = new Vector2(_width, h + 2);
            Y += h + Gap;
            return t;
        }

        public RectTransform Block(float height, string name = "Block")
        {
            var rt = UiKit.Rect(_parent, name, _x, Y, _width, height);
            Y += height + Gap;
            return rt;
        }

        public void Space(float h) => Y += h;

        public void Divider()
        {
            var rt = UiKit.Rect(_parent, "Divider", _x, Y + 2, _width, 2);
            UiKit.Image(rt, new Color(1, 1, 1, 0.08f));
            Y += 2 + Gap + 4;
        }
    }

    /// <summary>Короткие процедурные звуки интерфейса (без аудиофайлов).</summary>
    public static class UiSound
    {
        static AudioSource _src;
        static AudioClip _click, _alert, _whoosh;

        static AudioSource Src
        {
            get
            {
                if (_src) return _src;
                var go = new GameObject("ArykUiSound");
                UnityEngine.Object.DontDestroyOnLoad(go);
                _src = go.AddComponent<AudioSource>();
                _src.spatialBlend = 0f;
                _src.volume = 0.5f;
                return _src;
            }
        }

        static AudioClip Tone(string name, float[] freqs, float dur, float decay)
        {
            int rate = 44100, n = (int)(rate * dur);
            var data = new float[n];
            for (int i = 0; i < n; i++)
            {
                float t = i / (float)rate;
                float seg = dur / freqs.Length;
                float f = freqs[Mathf.Min(freqs.Length - 1, (int)(t / seg))];
                float env = Mathf.Exp(-decay * (t % seg)) * Mathf.Clamp01(t * 400f);
                data[i] = Mathf.Sin(2 * Mathf.PI * f * t) * env * 0.4f;
            }
            var clip = AudioClip.Create(name, n, 1, rate, false);
            clip.SetData(data, 0);
            return clip;
        }

        public static void Click() => Src.PlayOneShot(_click ? _click : (_click = Tone("click", new[] { 1400f }, 0.05f, 60f)), 0.5f);
        public static void Alert() => Src.PlayOneShot(_alert ? _alert : (_alert = Tone("alert", new[] { 880f, 1320f, 1760f }, 0.45f, 9f)), 0.8f);
        public static void Whoosh() => Src.PlayOneShot(_whoosh ? _whoosh : (_whoosh = Tone("whoosh", new[] { 320f, 260f }, 0.25f, 10f)), 0.35f);
    }
}
