using System;
using System.Collections.Generic;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Player;
using TMPro;
using UnityEngine;

namespace ArykVR.UI
{
    /// <summary>
    /// Главное меню: сводка платформы, слои, фильтр приоритета, день прогноза, быстрые действия и комфорт.
    /// «Плывёт» слева-спереди от пользователя (body-locked) и догоняет взгляд, если отвернуться.
    /// Кнопка «Меню» на контроллере (Tab) — показать/скрыть.
    /// </summary>
    public class MainMenu : MonoBehaviour
    {
        public enum Layer { Incidents, Resolved, Forecast, Crews, Aryks, Night }

        public event Action<Layer, bool> OnLayerToggled;
        public event Action<int> OnPriorityFilter;
        public event Action<int> OnForecastShift;
        public event Action OnNextCritical, OnOverview, OnRefresh, OnTourToggle;
        public event Action<float> OnSpeedChanged;
        public event Action<bool> OnComfortChanged, OnBlinkChanged;

        public bool IsOpen => _canvas && _canvas.gameObject.activeSelf;

        const float W = 640, H = 1010;
        Canvas _canvas;
        ArykRig _rig;
        TextMeshProUGUI _status, _open, _work, _done, _urgent, _forecastDay, _footer;
        readonly Dictionary<Layer, VRButton> _layerButtons = new Dictionary<Layer, VRButton>();
        readonly Dictionary<Layer, bool> _layerState = new Dictionary<Layer, bool>();
        readonly List<VRButton> _priorityButtons = new List<VRButton>();
        VRButton _tourBtn, _speedBtn, _comfortBtn, _blinkBtn;
        readonly float[] _speeds = { 0.5f, 1f, 2f };
        int _speedIdx = 1;
        bool _comfort, _blink;
        float _yaw;

        public void Init(ArykRig rig, ArykConfig cfg, Dictionary<Layer, bool> initial)
        {
            _rig = rig;
            _comfort = cfg.comfortVignette;
            _blink = cfg.blinkTeleport;
            foreach (var kv in initial) _layerState[kv.Key] = kv.Value;

            _canvas = UiKit.CreateCanvas("MainMenu", transform, new Vector2(W, H), 0.00062f);
            UiKit.Image(UiKit.Stretch(_canvas.transform, "Bg"), Palette.PanelBg, UiKit.Rounded);
            var blocker = _canvas.gameObject.AddComponent<BoxCollider>();
            blocker.size = new Vector3(W, H, 2);
            var c = _canvas.transform;

            UiKit.Panel(c, "Stripe", 0, 0, W, 8, Palette.Accent, UiKit.RoundedSmall);
            UiKit.Label(c, "Logo", 28, 22, 400, 52, "<color=#2EE6D6>ARYK</color>.AI", 44, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            UiKit.Label(c, "Sub", 28, 74, W - 56, 30, "VR-мониторинг арычной сети Алматы", 21, Palette.TextDim);
            _status = UiKit.Label(c, "Status", 28, 104, W - 56, 30, "● Подключение…", 20, Palette.TextDim);

            // сводка
            float ty = 144, tw = (W - 56 - 12) / 2f;
            _open = Tile(c, 28, ty, tw, "Новые", Palette.Critical);
            _work = Tile(c, 28 + tw + 12, ty, tw, "В работе", Palette.InProgress);
            _done = Tile(c, 28, ty + 92, tw, "Решено", Palette.Low);
            _urgent = Tile(c, 28 + tw + 12, ty + 92, tw, "Срочные (AI)", Palette.High);

            // слои
            float y = 340;
            UiKit.Label(c, "LayersH", 28, y, 300, 30, "СЛОИ", 20, Palette.TextDim, TextAlignmentOptions.Left, FontStyles.Bold);
            y += 34;
            var layers = new (Layer l, string name)[]
            {
                (Layer.Incidents, "Инциденты"), (Layer.Resolved, "Решённые"), (Layer.Forecast, "Прогноз рисков"),
                (Layer.Crews, "Бригады"), (Layer.Aryks, "Сеть арыков"), (Layer.Night, "Ночь"),
            };
            for (int i = 0; i < layers.Length; i++)
            {
                var (l, name) = layers[i];
                float bx = 28 + (i % 2) * (tw + 12), by = y + (i / 2) * 62;
                var b = UiKit.Button(c, "L_" + l, bx, by, tw, 54, name, () => ToggleLayer(l), 22);
                _layerButtons[l] = b;
                b.SetActive(_layerState.TryGetValue(l, out var on) && on);
            }
            y += 3 * 62 + 10;

            // приоритет
            UiKit.Label(c, "PrioH", 28, y, 400, 30, "ПРИОРИТЕТ НЕ НИЖЕ", 20, Palette.TextDim, TextAlignmentOptions.Left, FontStyles.Bold);
            y += 34;
            string[] pr = { "Все", "Средний", "Высокий", "Критич." };
            int[] ranks = { 0, 2, 3, 4 };
            float pw = (W - 56 - 3 * 8) / 4f;
            for (int i = 0; i < pr.Length; i++)
            {
                int rank = ranks[i], idx = i;
                var b = UiKit.Button(c, "P" + i, 28 + i * (pw + 8), y, pw, 50, pr[i], () => SetPriority(idx, rank), 20);
                _priorityButtons.Add(b);
            }
            _priorityButtons[0].SetActive(true);
            y += 64;

            // прогноз
            UiKit.Label(c, "FcH", 28, y, 400, 30, "ДЕНЬ ПРОГНОЗА", 20, Palette.TextDim, TextAlignmentOptions.Left, FontStyles.Bold);
            y += 34;
            UiKit.Button(c, "FcPrev", 28, y, 64, 54, "◄", () => OnForecastShift?.Invoke(-1), 24);
            UiKit.Button(c, "FcNext", W - 28 - 64, y, 64, 54, "►", () => OnForecastShift?.Invoke(1), 24);
            _forecastDay = UiKit.Label(c, "FcDay", 100, y + 2, W - 200, 52, "—", 21, Palette.Text, TextAlignmentOptions.Center, FontStyles.Bold);
            y += 68;

            // действия
            UiKit.Button(c, "NextCrit", 28, y, tw, 58, "К критическому", () => OnNextCritical?.Invoke(), 21, Palette.ButtonActive);
            UiKit.Button(c, "Overview", 28 + tw + 12, y, tw, 58, "Обзор города", () => OnOverview?.Invoke(), 21);
            y += 66;
            _tourBtn = UiKit.Button(c, "Tour", 28, y, tw, 58, "Тур по точкам", () => OnTourToggle?.Invoke(), 21);
            UiKit.Button(c, "Refresh", 28 + tw + 12, y, tw, 58, "Обновить", () => OnRefresh?.Invoke(), 21);
            y += 72;

            // комфорт
            float cw = (W - 56 - 16) / 3f;
            _speedBtn = UiKit.Button(c, "Speed", 28, y, cw, 52, "Скорость ×1", CycleSpeed, 19);
            _comfortBtn = UiKit.Button(c, "Comfort", 28 + cw + 8, y, cw, 52, "", () => { _comfort = !_comfort; RefreshComfort(); OnComfortChanged?.Invoke(_comfort); }, 19);
            _blinkBtn = UiKit.Button(c, "Blink", 28 + 2 * (cw + 8), y, cw, 52, "", () => { _blink = !_blink; RefreshComfort(); OnBlinkChanged?.Invoke(_blink); }, 19);
            RefreshComfort();
            y += 62;

            _footer = UiKit.Label(c, "Help", 28, y, W - 56, H - y - 10, "", 16, Palette.TextDim);
            _footer.text = "Левый стик — полёт · правый стик — высота/поворот\nЛевый курок — лететь по лучу · правый грип — тянуть карту\n" +
                           "Правый курок — выбрать · нажать стик — к критич./обзор";
        }

        TextMeshProUGUI Tile(Transform parent, float x, float y, float w, string label, Color color)
        {
            var p = UiKit.Panel(parent, "Tile_" + label, x, y, w, 82, Palette.PanelBg2);
            UiKit.Panel(p.transform, "Accent", 0, 0, 8, 82, color, UiKit.RoundedSmall);
            UiKit.Label(p.transform, "L", 22, 8, w - 30, 28, label, 19, Palette.TextDim);
            return UiKit.Label(p.transform, "V", 22, 34, w - 30, 44, "—", 34, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
        }

        void ToggleLayer(Layer l)
        {
            bool on = !(_layerState.TryGetValue(l, out var cur) && cur);
            _layerState[l] = on;
            _layerButtons[l].SetActive(on);
            OnLayerToggled?.Invoke(l, on);
        }

        void SetPriority(int idx, int rank)
        {
            for (int i = 0; i < _priorityButtons.Count; i++) _priorityButtons[i].SetActive(i == idx);
            OnPriorityFilter?.Invoke(rank);
        }

        void CycleSpeed()
        {
            _speedIdx = (_speedIdx + 1) % _speeds.Length;
            _speedBtn.SetLabel($"Скорость ×{_speeds[_speedIdx]:0.#}");
            OnSpeedChanged?.Invoke(_speeds[_speedIdx]);
        }

        void RefreshComfort()
        {
            _comfortBtn.SetLabel(_comfort ? "Виньетка: вкл" : "Виньетка: выкл");
            _comfortBtn.SetActive(_comfort);
            _blinkBtn.SetLabel(_blink ? "Перелёт: миг" : "Перелёт: плавно");
            _blinkBtn.SetActive(_blink);
        }

        public void SetTourActive(bool on)
        {
            _tourBtn.SetActive(on);
            _tourBtn.SetLabel(on ? "Стоп тур" : "Тур по точкам");
        }

        public void SetOverview(Overview o)
        {
            if (o == null) return;
            _open.text = o.open_total.ToString();
            _work.text = o.in_progress_total.ToString();
            _done.text = o.resolved_total.ToString();
            _urgent.text = o.urgent_ai_total.ToString();
        }

        public void SetStatus(string text, Color color)
        {
            _status.text = $"<color={Palette.ToHex(color)}>●</color> {text}";
        }

        public void SetForecastDay(ForecastDay day, int index, int count)
        {
            if (day == null)
            {
                _forecastDay.text = "нет прогноза";
                return;
            }
            int risks = day.sections?.Count ?? 0;
            string w = day.weather?.label ?? "";
            _forecastDay.text = $"{TimeFmt.ShortDate(day.date)} · {w}\n<size=17><color=#9FB0C4>участков риска: {risks}  ({index + 1}/{count})</color></size>";
        }

        public void Toggle()
        {
            if (IsOpen) _canvas.gameObject.SetActive(false);
            else Show();
        }

        public void Show()
        {
            _canvas.gameObject.SetActive(true);
            _yaw = HeadYaw();
            Place(true);
        }

        float HeadYaw()
        {
            Vector3 f = _rig.Head.forward;
            f.y = 0;
            return f.sqrMagnitude < 1e-4f ? 0 : Mathf.Atan2(f.x, f.z) * Mathf.Rad2Deg;
        }

        void Place(bool snap)
        {
            float side = _rig.DesktopMode ? -32f : -38f;
            float dist = _rig.DesktopMode ? 1.0f : 0.85f;
            var dir = Quaternion.Euler(0, _yaw + side, 0) * Vector3.forward;
            Vector3 target = _rig.Head.position + dir * dist + Vector3.down * (_rig.DesktopMode ? 0.05f : 0.28f);
            var t = _canvas.transform;
            Quaternion rot = Quaternion.LookRotation(target - _rig.Head.position, Vector3.up);
            if (snap)
            {
                t.position = target;
                t.rotation = rot;
            }
            else
            {
                // сглаживание в локальных координатах родителя (рига), чтобы меню не отставало в полёте
                var parent = t.parent;
                float k = 1f - Mathf.Exp(-6f * Time.unscaledDeltaTime);
                Vector3 localTarget = parent ? parent.InverseTransformPoint(target) : target;
                Quaternion localRot = parent ? Quaternion.Inverse(parent.rotation) * rot : rot;
                t.localPosition = Vector3.Lerp(t.localPosition, localTarget, k);
                t.localRotation = Quaternion.Slerp(t.localRotation, localRot, k);
            }
        }

        void LateUpdate()
        {
            if (!IsOpen || _rig == null) return;
            float yaw = HeadYaw();
            if (Mathf.Abs(Mathf.DeltaAngle(yaw, _yaw)) > 55f) _yaw = Mathf.MoveTowardsAngle(_yaw, yaw, 400f * Time.unscaledDeltaTime);
            Place(false);
        }
    }

    /// <summary>Всплывающие уведомления («Новый инцидент…», ошибки связи) перед пользователем.</summary>
    public class ToastView : MonoBehaviour
    {
        Canvas _canvas;
        TextMeshProUGUI _text;
        UnityEngine.UI.Image _accent;
        ArykRig _rig;
        readonly Queue<(string text, Color color, float dur)> _queue = new Queue<(string, Color, float)>();
        float _hideAt;

        public void Init(ArykRig rig)
        {
            _rig = rig;
            _canvas = UiKit.CreateCanvas("Toast", transform, new Vector2(900, 110), 0.0009f);
            UiKit.Image(UiKit.Stretch(_canvas.transform, "Bg"), new Color(0.04f, 0.06f, 0.09f, 0.94f), UiKit.Rounded);
            _accent = UiKit.Panel(_canvas.transform, "Accent", 0, 0, 14, 110, Palette.Accent, UiKit.RoundedSmall);
            _text = UiKit.Label(_canvas.transform, "T", 34, 10, 840, 90, "", 26, Palette.Text, TextAlignmentOptions.MidlineLeft);
            _canvas.sortingOrder = 50;
            _canvas.gameObject.SetActive(false);
        }

        public void Show(string text, Color color, float duration = 4.5f)
        {
            _queue.Enqueue((text, color, duration));
            if (!_canvas.gameObject.activeSelf) Next();
        }

        void Next()
        {
            if (_queue.Count == 0)
            {
                _canvas.gameObject.SetActive(false);
                return;
            }
            var (text, color, dur) = _queue.Dequeue();
            _text.text = text;
            _accent.color = color;
            _hideAt = Time.unscaledTime + dur;
            _canvas.gameObject.SetActive(true);
        }

        void LateUpdate()
        {
            if (_rig == null || !_canvas.gameObject.activeSelf) return;
            Transform h = _rig.Head;
            Vector3 f = h.forward;
            f.y = 0;
            if (f.sqrMagnitude < 1e-4f) f = Vector3.forward;
            f.Normalize();
            Vector3 target = h.position + f * 1.6f + Vector3.up * 0.32f;
            var t = _canvas.transform;
            var parent = t.parent;
            float k = 1f - Mathf.Exp(-5f * Time.unscaledDeltaTime);
            Vector3 localTarget = parent ? parent.InverseTransformPoint(target) : target;
            t.localPosition = Vector3.Distance(t.localPosition, localTarget) > 5f ? localTarget : Vector3.Lerp(t.localPosition, localTarget, k);
            t.rotation = Quaternion.LookRotation(t.position - h.position, Vector3.up);
            if (Time.unscaledTime > _hideAt) Next();
        }
    }
}
