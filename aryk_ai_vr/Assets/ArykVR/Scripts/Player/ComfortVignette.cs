using System.Collections;
using ArykVR.Rendering;
using UnityEngine;

namespace ArykVR.Player
{
    /// <summary>
    /// Туннельная виньетка (сужает поле зрения при движении — снижает укачивание) и затемнение для «моргания».
    /// Два квадрата перед камерой с шейдером ArykVR/Overlay (рисуется поверх всего).
    /// </summary>
    public class ComfortVignette : MonoBehaviour
    {
        static readonly int ColorId = Shader.PropertyToID("_Color");
        Material _vigMat, _fadeMat;
        float _motion, _shown, _fade;
        MeshRenderer _vigR, _fadeR;

        public void Init(Camera cam, Material overlay)
        {
            transform.SetParent(cam.transform, false);
            transform.localPosition = new Vector3(0, 0, 0.12f);
            transform.localRotation = Quaternion.identity;

            _vigMat = new Material(overlay) { mainTexture = RadialTexture(), renderQueue = 4000 };
            _fadeMat = new Material(overlay) { mainTexture = Texture2D.whiteTexture, renderQueue = 4001 };
            _vigR = MakeQuad("Vignette", _vigMat, 0.62f);
            _fadeR = MakeQuad("Fade", _fadeMat, 1.2f);
            Apply();
        }

        MeshRenderer MakeQuad(string name, Material mat, float size)
        {
            var go = new GameObject(name);
            go.transform.SetParent(transform, false);
            go.transform.localScale = new Vector3(size, size, 1);
            go.AddComponent<MeshFilter>().sharedMesh = MeshKit.Quad;
            var r = go.AddComponent<MeshRenderer>();
            r.sharedMaterial = mat;
            r.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            return r;
        }

        static Texture2D RadialTexture()
        {
            const int n = 128;
            var t = new Texture2D(n, n, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
            var px = new Color32[n * n];
            for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                float dx = (x + 0.5f) / n - 0.5f, dy = (y + 0.5f) / n - 0.5f;
                float r = Mathf.Sqrt(dx * dx + dy * dy) * 2f; // 0 в центре, 1 у края
                float a = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.32f, 0.78f, r));
                px[y * n + x] = new Color32(0, 0, 0, (byte)(a * 255));
            }
            t.SetPixels32(px);
            t.Apply();
            return t;
        }

        public void SetMotion(float m) => _motion = Mathf.Clamp01(m);

        public IEnumerator Fade(float target, float duration)
        {
            float start = _fade;
            for (float t = 0; t < duration; t += Time.unscaledDeltaTime)
            {
                _fade = Mathf.Lerp(start, target, t / duration);
                Apply();
                yield return null;
            }
            _fade = target;
            Apply();
        }

        void Update()
        {
            _shown = Mathf.MoveTowards(_shown, _motion, Time.unscaledDeltaTime * 2.5f);
            Apply();
        }

        void Apply()
        {
            if (_vigMat == null) return;
            _vigMat.SetColor(ColorId, new Color(1, 1, 1, _shown));
            _fadeMat.SetColor(ColorId, new Color(0.01f, 0.02f, 0.04f, _fade));
            _vigR.enabled = _shown > 0.01f;
            _fadeR.enabled = _fade > 0.01f;
        }
    }
}
