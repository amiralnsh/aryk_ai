using System;
using System.Collections;
using ArykVR.Core;
using ArykVR.Geo;
using ArykVR.UI;
using UnityEngine;

namespace ArykVR.Player
{
    /// <summary>
    /// Полёт над городом:
    ///  • левый стик — движение по направлению взгляда (горизонтально), скорость растёт с высотой;
    ///  • правый стик: вверх/вниз — высота, влево/вправо — поворот рывком (snap turn, комфортно для VR);
    ///  • левый курок — лететь туда, куда указывает левый контроллер (как в Google Earth VR);
    ///  • правый грип — «схватить» карту и тянуть её;
    ///  • левый грип — ускорение ×3;
    ///  • перелёт к точке — «моргание» (затемнение) без укачивания.
    /// </summary>
    public class FlightLocomotion : MonoBehaviour
    {
        public float SpeedMultiplier = 1f;
        public bool IsFlyingTo { get; private set; }
        public Vector3 Velocity { get; private set; }
        public float Altitude { get; private set; }
        public float TurnActivity { get; private set; }

        ArykRig _rig;
        ArykInput _input;
        ArykConfig _cfg;
        ComfortVignette _vignette;
        float _snapCooldown;
        bool _grabbing;
        Vector3 _grabPrevLocal;

        public void Init(ArykRig rig, ArykInput input, ArykConfig cfg, ComfortVignette vignette)
        {
            _rig = rig;
            _input = input;
            _cfg = cfg;
            _vignette = vignette;
        }

        float GroundUnderHead()
        {
            return GeoMap.GroundYOr(_rig.Head.position, 0f);
        }

        void Update()
        {
            if (_rig == null || _input == null) return;
            float dt = Time.unscaledDeltaTime;
            Altitude = _rig.Head.position.y - GroundUnderHead();
            if (IsFlyingTo) return;

            float speed = Mathf.Clamp(Mathf.Max(Altitude, 1f) * _cfg.speedPerAltitude, _cfg.minSpeed, _cfg.maxSpeed) * SpeedMultiplier;
            if (_input.Boost.IsPressed()) speed *= 3f;

            Vector2 mv = _input.Move.ReadValue<Vector2>();
            Vector2 rs = _input.RightStick.ReadValue<Vector2>();
            if (mv.magnitude < 0.12f) mv = Vector2.zero;

            Transform head = _rig.Head;
            Vector3 fwd = head.forward;
            fwd.y = 0;
            if (fwd.sqrMagnitude < 1e-4f) fwd = head.up;
            fwd.y = 0;
            fwd.Normalize();
            Vector3 right = Vector3.Cross(Vector3.up, fwd);

            Vector3 desired = (fwd * mv.y + right * mv.x) * speed;

            float vert = 0f;
            if (Mathf.Abs(rs.y) > 0.25f && Mathf.Abs(rs.y) > Mathf.Abs(rs.x)) vert += rs.y;
            vert += _input.KeyVertical.ReadValue<float>();
            desired.y += vert * speed * 0.8f;

            // левый курок — полёт по направлению левого контроллера
            float trig = _input.FlyTrigger.ReadValue<float>();
            if (trig > 0.08f && !_rig.DesktopMode)
            {
                Transform aim = _rig.LeftAim.localPosition.sqrMagnitude > 1e-6f ? _rig.LeftAim : _rig.LeftHand;
                desired += aim.forward * speed * 1.5f * trig;
            }

            // плавный разгон/торможение (быстрый, чтобы не укачивало)
            Velocity = Vector3.Lerp(Velocity, desired, 1f - Mathf.Exp(-10f * dt));
            if (desired == Vector3.zero && Velocity.magnitude < 0.05f) Velocity = Vector3.zero;
            transform.position += Velocity * dt;

            // «тянуть карту» правым грипом
            HandleGrab();

            // повороты
            TurnActivity = Mathf.MoveTowards(TurnActivity, 0, dt * 3f);
            _snapCooldown -= dt;
            if (Mathf.Abs(rs.x) > 0.7f && Mathf.Abs(rs.x) > Mathf.Abs(rs.y) && _snapCooldown <= 0f)
            {
                _rig.RotateAroundHead(Mathf.Sign(rs.x) * _cfg.snapTurnDegrees);
                _snapCooldown = 0.35f;
                TurnActivity = 1f;
            }
            if (Mathf.Abs(rs.x) < 0.3f) _snapCooldown = Mathf.Min(_snapCooldown, 0f);
            float keyTurn = _input.KeyTurn.ReadValue<float>();
            if (Mathf.Abs(keyTurn) > 0.01f) _rig.RotateAroundHead(keyTurn * 90f * dt);

            if (_rig.DesktopMode && _input.LookHold.IsPressed())
            {
                Vector2 look = _input.Look.ReadValue<Vector2>() * 0.15f;
                _rig.RotateAroundHead(look.x);
                _rig.DesktopPitch(look.y);
            }

            ClampAltitude();

            if (_vignette != null && _cfg.comfortVignette)
            {
                float norm = speed > 0 ? Mathf.Clamp01(Velocity.magnitude / speed) : 0;
                _vignette.SetMotion(Mathf.Max(norm * 0.75f, TurnActivity * 0.6f, _grabbing ? 0.5f : 0f));
            }
            else _vignette?.SetMotion(0);
        }

        void HandleGrab()
        {
            if (_rig.DesktopMode)
            {
                _grabbing = false;
                return;
            }
            bool pressed = _input.Grab.IsPressed();
            Vector3 local = _rig.RightHand.localPosition;
            if (pressed && !_grabbing)
            {
                _grabbing = true;
                _grabPrevLocal = local;
                ArykRig.Haptic(true, 0.3f, 0.05f);
            }
            else if (pressed)
            {
                Vector3 deltaWorld = _rig.CameraOffset.TransformVector(local - _grabPrevLocal);
                float scale = Mathf.Clamp(Altitude * 0.08f, 1f, 600f);
                transform.position -= deltaWorld * scale;
                _grabPrevLocal = local;
            }
            else _grabbing = false;
        }

        void ClampAltitude()
        {
            float ground = GroundUnderHead();
            float y = _rig.Head.position.y;
            if (y < ground + _cfg.minAltitude) transform.position += Vector3.up * (ground + _cfg.minAltitude - y);
            else if (y > ground + _cfg.maxAltitude) transform.position -= Vector3.up * (y - ground - _cfg.maxAltitude);
        }

        /// <summary>
        /// Перелёт к точке: камера окажется на расстоянии viewDistance от цели, под углом ~40° сверху,
        /// повернувшись к ней. Режим «моргание» (по умолчанию) или плавный перелёт.
        /// </summary>
        public void FlyTo(Vector3 focus, float viewDistance, Action onArrive = null)
        {
            if (!isActiveAndEnabled) return;
            StopAllCoroutines();
            StartCoroutine(FlyRoutine(focus, viewDistance, onArrive));
        }

        IEnumerator FlyRoutine(Vector3 focus, float viewDistance, Action onArrive)
        {
            IsFlyingTo = true;
            Velocity = Vector3.zero;
            UiSound.Whoosh();

            Vector3 head = _rig.Head.position;
            Vector3 back = head - focus;
            back.y = 0;
            if (back.magnitude < 1f)
            {
                back = -_rig.Head.forward;
                back.y = 0;
            }
            back.Normalize();
            Vector3 target = focus + back * (viewDistance * 0.77f) + Vector3.up * (viewDistance * 0.64f);
            float g = GeoMap.GroundYOr(target, focus.y);
            target.y = Mathf.Max(target.y, g + _cfg.minAltitude + 5f);

            if (_cfg.blinkTeleport || _rig.DesktopMode)
            {
                if (_vignette) yield return _vignette.Fade(1f, 0.16f);
                _rig.MoveHeadTo(target);
                _rig.FaceTowards(focus);
                if (_rig.DesktopMode)
                {
                    Vector3 d = focus - _rig.Head.position;
                    float pitch = Mathf.Atan2(-d.y, new Vector2(d.x, d.z).magnitude) * Mathf.Rad2Deg;
                    _rig.DesktopSetPitch(pitch);
                }
                if (_vignette) yield return _vignette.Fade(0f, 0.3f);
            }
            else
            {
                Vector3 start = _rig.Head.position;
                float dur = Mathf.Clamp(Vector3.Distance(start, target) / 3000f, 1.2f, 4f);
                Vector3 f0 = _rig.Head.forward;
                f0.y = 0;
                Vector3 f1 = focus - target;
                f1.y = 0;
                float yawTotal = Vector3.SignedAngle(f0, f1, Vector3.up), yawDone = 0;
                for (float t = 0; t < dur; t += Time.unscaledDeltaTime)
                {
                    float k = Mathf.SmoothStep(0, 1, t / dur);
                    Vector3 p = Vector3.Lerp(start, target, k);
                    p.y += Mathf.Sin(k * Mathf.PI) * Vector3.Distance(start, target) * 0.15f; // дуга
                    _rig.MoveHeadTo(p);
                    float yaw = yawTotal * k;
                    _rig.RotateAroundHead(yaw - yawDone);
                    yawDone = yaw;
                    _vignette?.SetMotion(0.85f);
                    yield return null;
                }
                _rig.MoveHeadTo(target);
                _vignette?.SetMotion(0);
            }

            IsFlyingTo = false;
            onArrive?.Invoke();
        }
    }
}
