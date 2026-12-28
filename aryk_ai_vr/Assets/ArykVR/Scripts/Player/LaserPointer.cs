using System;
using ArykVR.Core;
using ArykVR.Geo;
using ArykVR.UI;
using TMPro;
using UnityEngine;
using UnityEngine.InputSystem;

namespace ArykVR.Player
{
    /// <summary>
    /// Лазерная указка правого контроллера (в режиме без очков — луч из камеры через курсор мыши).
    /// Наводится на маркеры, кнопки и землю; клик по земле — перелёт к точке.
    /// </summary>
    public class LaserPointer : MonoBehaviour
    {
        public event Action<Vector3> OnGroundClick;
        public Func<Vector3, string> GroundHint;

        ArykRig _rig;
        ArykInput _input;
        LineRenderer _line;
        Transform _reticle;
        Transform _hintRoot;
        TextMeshProUGUI _hint;
        IPointerTarget _hovered;
        Component _hoveredComponent;
        float _groundHintTimer;
        string _groundHintText;
        Vector3 _lastGroundHintPos;

        public void Init(ArykRig rig, ArykInput input, ArykConfig cfg)
        {
            _rig = rig;
            _input = input;

            _line = gameObject.AddComponent<LineRenderer>();
            _line.sharedMaterial = cfg.glowAdditiveMaterial;
            _line.positionCount = 2;
            _line.useWorldSpace = true;
            _line.widthCurve = new AnimationCurve(new Keyframe(0, 0.006f), new Keyframe(1, 0.002f));
            _line.startColor = new Color(Palette.Accent.r, Palette.Accent.g, Palette.Accent.b, 0.9f);
            _line.endColor = new Color(Palette.Accent.r, Palette.Accent.g, Palette.Accent.b, 0.15f);
            _line.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;

            _reticle = new GameObject("Reticle").transform;
            _reticle.SetParent(transform, false);
            _reticle.gameObject.AddComponent<MeshFilter>().sharedMesh = Rendering.MeshKit.Sphere;
            var rr = _reticle.gameObject.AddComponent<MeshRenderer>();
            rr.sharedMaterial = cfg.glowMaterial;
            var mpb = new MaterialPropertyBlock();
            mpb.SetColor("_Color", Palette.Accent);
            rr.SetPropertyBlock(mpb);

            var canvas = UiKit.CreateCanvas("Hint", transform, new Vector2(700, 60), 1f);
            _hintRoot = canvas.transform;
            ((RectTransform)_hintRoot).pivot = new Vector2(0f, 0f);
            var bg = UiKit.Stretch(_hintRoot, "Bg");
            UiKit.Image(bg, new Color(0.03f, 0.05f, 0.08f, 0.85f), UiKit.RoundedSmall);
            _hint = UiKit.Text(UiKit.Stretch(_hintRoot, "T", 10), "", 24, Palette.Text, TextAlignmentOptions.MidlineLeft);
            _hint.textWrappingMode = TextWrappingModes.NoWrap;
            _hint.overflowMode = TextOverflowModes.Overflow;
            canvas.sortingOrder = 100;
        }

        Ray CurrentRay(out bool valid)
        {
            valid = true;
            if (_rig.DesktopMode)
            {
                var mouse = Mouse.current;
                if (mouse == null) { valid = false; return default; }
                return _rig.Camera.ScreenPointToRay(mouse.position.ReadValue());
            }
            Transform src = _rig.RightAim.localPosition.sqrMagnitude > 1e-6f ? _rig.RightAim : _rig.RightHand;
            return new Ray(src.position, src.forward);
        }

        void Update()
        {
            if (_rig == null) return;
            var ray = CurrentRay(out bool valid);
            bool looking = _rig.DesktopMode && _input.LookHold.IsPressed();
            if (!valid || looking)
            {
                SetHover(null, null);
                _line.enabled = false;
                _reticle.gameObject.SetActive(false);
                _hintRoot.gameObject.SetActive(false);
                return;
            }

            IPointerTarget target = null;
            Component targetComp = null;
            Vector3 end;
            bool hitSomething = Physics.Raycast(ray, out var hit, 150000f, ~0, QueryTriggerInteraction.Ignore);
            bool hitGround = false;
            if (hitSomething)
            {
                end = hit.point;
                foreach (var mb in hit.collider.GetComponentsInParent<MonoBehaviour>())
                {
                    if (mb is IPointerTarget pt)
                    {
                        target = pt;
                        targetComp = mb;
                        break;
                    }
                }
                hitGround = target == null && hit.collider.gameObject.layer == GeoMap.MapLayer;
            }
            else end = ray.origin + ray.direction * 60f;

            SetHover(target, targetComp);

            // луч
            _line.enabled = !_rig.DesktopMode;
            float dist = Vector3.Distance(ray.origin, end);
            _line.SetPosition(0, ray.origin);
            _line.SetPosition(1, ray.origin + ray.direction * Mathf.Min(dist, 3000f));
            float headDist = Vector3.Distance(_rig.Head.position, end);

            _reticle.gameObject.SetActive(hitSomething);
            _reticle.position = end;
            _reticle.localScale = Vector3.one * Mathf.Clamp(headDist * 0.012f, 0.008f, 200f);

            // подсказка
            string hintText = target?.HoverHint;
            if (hintText == null && hitGround && GroundHint != null)
            {
                _groundHintTimer -= Time.unscaledDeltaTime;
                if (_groundHintTimer <= 0f || (end - _lastGroundHintPos).sqrMagnitude > 400f)
                {
                    _groundHintText = GroundHint(end);
                    _lastGroundHintPos = end;
                    _groundHintTimer = 0.25f;
                }
                hintText = _groundHintText;
            }
            bool showHint = !string.IsNullOrEmpty(hintText) && hitSomething;
            _hintRoot.gameObject.SetActive(showHint);
            if (showHint)
            {
                _hint.text = hintText;
                float w = _hint.GetPreferredValues(hintText).x + 24f;
                ((RectTransform)_hintRoot).sizeDelta = new Vector2(w, 60);
                Vector3 toCam = (_rig.Head.position - end).normalized;
                _hintRoot.position = end + toCam * Mathf.Min(headDist * 0.05f, 50f) + Vector3.up * headDist * 0.012f;
                _hintRoot.rotation = Quaternion.LookRotation(_hintRoot.position - _rig.Head.position, Vector3.up);
                _hintRoot.localScale = Vector3.one * Mathf.Clamp(headDist * 0.0005f, 0.0003f, 6f);
            }

            if (_input.Select.WasPressedThisFrame())
            {
                if (target != null)
                {
                    ArykRig.Haptic(true, 0.5f, 0.04f);
                    target.PointerClick(end);
                }
                else if (hitGround)
                {
                    OnGroundClick?.Invoke(end);
                }
            }
        }

        void SetHover(IPointerTarget t, Component comp)
        {
            if (ReferenceEquals(_hoveredComponent, comp)) return;
            if (_hovered != null && _hoveredComponent != null) _hovered.PointerExit();
            _hovered = t;
            _hoveredComponent = comp;
            if (_hovered != null)
            {
                _hovered.PointerEnter();
                ArykRig.Haptic(true, 0.15f, 0.02f);
            }
        }
    }
}
