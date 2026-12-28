using System.Collections.Generic;
using ArykVR.Core;
using ArykVR.Rendering;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.XR;
using UnityEngine.XR;

namespace ArykVR.Player
{
    /// <summary>
    /// VR-риг, собираемый кодом: Rig → CameraOffset → (Main Camera, LeftHand, RightHand, LeftAim, RightAim).
    /// Позы берутся из OpenXR через TrackedPoseDriver (Input System). В режиме без очков — камера на высоте 1.6 м.
    /// </summary>
    [DefaultExecutionOrder(-200)]
    public class ArykRig : MonoBehaviour
    {
        public Camera Camera { get; private set; }
        public Transform Head => Camera.transform;
        public Transform CameraOffset { get; private set; }
        public Transform LeftHand { get; private set; }
        public Transform RightHand { get; private set; }
        public Transform LeftAim { get; private set; }
        public Transform RightAim { get; private set; }
        public bool DesktopMode { get; private set; }

        readonly List<TrackedPoseDriver> _drivers = new List<TrackedPoseDriver>();
        float _desktopPitch;

        void Awake()
        {
            CameraOffset = new GameObject("CameraOffset").transform;
            CameraOffset.SetParent(transform, false);

            var existing = GetComponentInChildren<Camera>();
            if (existing != null)
            {
                Camera = existing;
                Camera.transform.SetParent(CameraOffset, false);
            }
            else
            {
                var camGo = new GameObject("Main Camera");
                camGo.transform.SetParent(CameraOffset, false);
                Camera = camGo.AddComponent<Camera>();
                camGo.AddComponent<AudioListener>();
            }
            Camera.tag = "MainCamera";
            Camera.nearClipPlane = 0.05f;
            Camera.farClipPlane = 140000f;
            Camera.clearFlags = CameraClearFlags.SolidColor;
            Camera.backgroundColor = new Color(0.62f, 0.72f, 0.84f);
            Camera.allowMSAA = true;
            Camera.allowHDR = false;

            AddPose(Camera.gameObject, "<XRHMD>/centerEyePosition", "<XRHMD>/centerEyeRotation");
            LeftHand = MakeHand("LeftHand", "{LeftHand}", "devicePosition", "deviceRotation", true);
            RightHand = MakeHand("RightHand", "{RightHand}", "devicePosition", "deviceRotation", true);
            LeftAim = MakeHand("LeftAim", "{LeftHand}", "pointerPosition", "pointerRotation", false);
            RightAim = MakeHand("RightAim", "{RightHand}", "pointerPosition", "pointerRotation", false);
        }

        Transform MakeHand(string name, string usage, string pos, string rot, bool visual)
        {
            var t = new GameObject(name).transform;
            t.SetParent(CameraOffset, false);
            AddPose(t.gameObject, $"<XRController>{usage}/{pos}", $"<XRController>{usage}/{rot}");
            if (visual) BuildControllerVisual(t);
            return t;
        }

        void AddPose(GameObject go, string posBinding, string rotBinding)
        {
            var tpd = go.AddComponent<TrackedPoseDriver>();
            var posAction = new InputAction(go.name + "Pos", InputActionType.Value, posBinding, expectedControlType: "Vector3");
            var rotAction = new InputAction(go.name + "Rot", InputActionType.Value, rotBinding, expectedControlType: "Quaternion");
            tpd.positionInput = new InputActionProperty(posAction);
            tpd.rotationInput = new InputActionProperty(rotAction);
            tpd.trackingType = TrackedPoseDriver.TrackingType.RotationAndPosition;
            tpd.updateType = TrackedPoseDriver.UpdateType.UpdateAndBeforeRender;
            posAction.Enable();
            rotAction.Enable();
            _drivers.Add(tpd);
        }

        static void BuildControllerVisual(Transform hand)
        {
            var cfg = FindAnyObjectByType<App.ArykVRApp>()?.Config;
            var body = new GameObject("Body").transform;
            body.SetParent(hand, false);
            body.localScale = new Vector3(0.035f, 0.035f, 0.13f);
            body.localPosition = new Vector3(0, -0.01f, -0.03f);
            body.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Sphere;
            var r = body.gameObject.AddComponent<MeshRenderer>();
            if (cfg) r.sharedMaterial = cfg.glowMaterial;
            var mpb = new MaterialPropertyBlock();
            mpb.SetColor("_Color", new Color(0.25f, 0.35f, 0.45f, 0.9f));
            r.SetPropertyBlock(mpb);

            var ring = new GameObject("Ring").transform;
            ring.SetParent(hand, false);
            ring.localScale = Vector3.one * 0.03f;
            ring.localPosition = new Vector3(0, 0.005f, 0.035f);
            ring.gameObject.AddComponent<MeshFilter>().sharedMesh = MeshKit.Ring;
            var rr = ring.gameObject.AddComponent<MeshRenderer>();
            if (cfg) rr.sharedMaterial = cfg.glowAdditiveMaterial;
            var mpb2 = new MaterialPropertyBlock();
            mpb2.SetColor("_Color", Palette.Accent);
            rr.SetPropertyBlock(mpb2);
        }

        /// <summary>Вызывается приложением после инициализации XR (или отказа от неё).</summary>
        public void SetDesktopMode(bool desktop)
        {
            DesktopMode = desktop;
            foreach (var d in _drivers) d.enabled = !desktop;
            if (desktop)
            {
                CameraOffset.localPosition = Vector3.zero;
                Camera.transform.localPosition = new Vector3(0, 1.6f, 0);
                Camera.transform.localRotation = Quaternion.identity;
                Camera.fieldOfView = 70f;
                LeftHand.gameObject.SetActive(false);
                RightHand.gameObject.SetActive(false);
            }
            else
            {
                // трекинг «от пола»; если не поддерживается — поднимаем камеру на рост сидящего человека
                bool floor = false;
                var subsystems = new List<XRInputSubsystem>();
                SubsystemManager.GetSubsystems(subsystems);
                foreach (var s in subsystems)
                    if (s.TrySetTrackingOriginMode(TrackingOriginModeFlags.Floor)) floor = true;
                CameraOffset.localPosition = floor ? Vector3.zero : new Vector3(0, 1.3f, 0);
            }
        }

        /// <summary>Наклон камеры мышью (только режим без очков).</summary>
        public void DesktopPitch(float deltaDegrees)
        {
            _desktopPitch = Mathf.Clamp(_desktopPitch - deltaDegrees, -85f, 85f);
            Camera.transform.localRotation = Quaternion.Euler(_desktopPitch, 0, 0);
        }

        public void DesktopSetPitch(float degrees)
        {
            _desktopPitch = Mathf.Clamp(degrees, -85f, 85f);
            Camera.transform.localRotation = Quaternion.Euler(_desktopPitch, 0, 0);
        }

        /// <summary>Повернуть риг вокруг головы (snap turn), чтобы игрок не «съезжал».</summary>
        public void RotateAroundHead(float degrees)
        {
            transform.RotateAround(Head.position, Vector3.up, degrees);
        }

        /// <summary>Переместить риг так, чтобы голова оказалась в заданной точке.</summary>
        public void MoveHeadTo(Vector3 worldHeadPos)
        {
            transform.position += worldHeadPos - Head.position;
        }

        /// <summary>Повернуть риг так, чтобы взгляд (по горизонтали) смотрел на точку.</summary>
        public void FaceTowards(Vector3 point)
        {
            Vector3 f = Head.forward;
            f.y = 0;
            Vector3 to = point - Head.position;
            to.y = 0;
            if (f.sqrMagnitude < 1e-4f || to.sqrMagnitude < 1e-4f) return;
            RotateAroundHead(Vector3.SignedAngle(f, to, Vector3.up));
        }

        public static void Haptic(bool right, float amplitude, float duration)
        {
            var ctrl = (right ? XRController.rightHand : XRController.leftHand) as XRControllerWithRumble;
            ctrl?.SendImpulse(amplitude, duration);
        }
    }
}
