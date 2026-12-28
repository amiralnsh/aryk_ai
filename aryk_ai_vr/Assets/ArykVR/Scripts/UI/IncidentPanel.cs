using System;
using System.Collections.Generic;
using System.Linq;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Player;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace ArykVR.UI
{
    /// <summary>
    /// Большая карточка перед пользователем: всё об инциденте (или о прогнозе риска), смена статуса,
    /// фото из Telegram-бота, последние сообщения, прогноз по точке, ближайший арык.
    /// </summary>
    public class IncidentPanel : MonoBehaviour
    {
        public event Action<int, string> OnStatusRequested;
        public event Action<Vector3> OnFlyTo;
        public event Action OnNext;
        public event Action OnOverview;
        public event Action<int> OnOpenIncident;
        public event Action OnClosed;

        public bool IsOpen => _canvas && _canvas.gameObject.activeSelf;
        public int CurrentIncidentId { get; private set; } = -1;

        const float W = 1500, H = 900;
        Canvas _canvas;
        RectTransform _content;
        ArykRig _rig;
        ArykApiClient _api;
        Func<Vector3, string> _nearestWaterway;
        Func<int, Vector3?> _incidentPosition;

        // фото
        RawImage _photo;
        TextMeshProUGUI _photoInfo;
        List<string> _photoUrls = new List<string>();
        int _photoIndex;
        Incident _incident;

        public void Init(ArykRig rig, ArykApiClient api, Func<Vector3, string> nearestWaterway, Func<int, Vector3?> incidentPosition)
        {
            _rig = rig;
            _api = api;
            _nearestWaterway = nearestWaterway;
            _incidentPosition = incidentPosition;
            _canvas = UiKit.CreateCanvas("IncidentPanel", transform, new Vector2(W, H), 0.00095f);
            var bgRt = UiKit.Stretch(_canvas.transform, "Bg");
            UiKit.Image(bgRt, Palette.PanelBg, UiKit.Rounded);
            var blocker = _canvas.gameObject.AddComponent<BoxCollider>(); // луч не проходит сквозь панель
            blocker.size = new Vector3(W, H, 2);
            _content = UiKit.Stretch(_canvas.transform, "Content");
            _canvas.gameObject.SetActive(false);
        }

        void Place()
        {
            Transform head = _rig.Head;
            Vector3 fwd = head.forward;
            fwd.y = 0;
            if (fwd.sqrMagnitude < 1e-4f) fwd = Vector3.forward;
            fwd.Normalize();
            float dist = _rig.DesktopMode ? 1.25f : 1.45f;
            Vector3 pos = head.position + fwd * dist + Vector3.down * (_rig.DesktopMode ? 0.0f : 0.12f);
            _canvas.transform.position = pos;
            _canvas.transform.rotation = Quaternion.LookRotation(pos - head.position, Vector3.up);
        }

        void Open(bool forcePlace)
        {
            bool wasOpen = IsOpen;
            _canvas.gameObject.SetActive(true);
            if (!wasOpen || forcePlace || Vector3.Distance(_canvas.transform.position, _rig.Head.position) > 3f) Place();
        }

        public void Hide()
        {
            if (!IsOpen) return;
            _canvas.gameObject.SetActive(false);
            CurrentIncidentId = -1;
            OnClosed?.Invoke();
        }

        void Header(string title, Color accent, string pill, Color pillColor)
        {
            UiKit.Panel(_content, "Stripe", 0, 0, W, 10, accent, UiKit.RoundedSmall);
            var p = UiKit.Panel(_content, "Pill", 34, 32, 230, 50, pillColor, UiKit.RoundedSmall);
            UiKit.Text(UiKit.Stretch(p.rectTransform, "T"), pill, 24, Color.black, TextAlignmentOptions.Center, FontStyles.Bold);
            var t = UiKit.Label(_content, "Title", 285, 30, W - 470, 56, title, 38, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            t.textWrappingMode = TextWrappingModes.NoWrap;
            UiKit.Button(_content, "Close", W - 110, 28, 76, 60, "×", Hide, 32);
        }

        // =====================================================================
        public void ShowIncident(Incident inc, bool forcePlace = false)
        {
            _incident = inc;
            CurrentIncidentId = inc.cluster_id;
            UiKit.Clear(_content);
            Open(forcePlace);

            var ai = inc.latest_ai ?? new AiInfo();
            Color pc = Palette.PriorityColor(ai.priority);
            Header($"#{inc.cluster_id} · {Palette.CategoryRu(ai.category)}", pc, Palette.PriorityRu(ai.priority).ToUpperInvariant(), pc);

            // ---------- левая колонка ----------
            var L = new Column(_content, 34, 110, 800) { Gap = 8 };
            string address = string.IsNullOrWhiteSpace(inc.address_line) ? "Адрес уточняется" : inc.address_line;
            L.Text(Txt.Esc(address), 34, Palette.Text, FontStyles.Bold, 84);
            L.Text($"{Txt.OrDash(inc.district)}   ·   {inc.centroid.lat:0.00000}, {inc.centroid.lon:0.00000}", 22, Palette.TextDim);
            L.Space(6);

            // статус
            var row = L.Block(56, "StatusRow");
            UiKit.Label(row, "Lbl", 0, 10, 120, 40, "Статус:", 24, Palette.TextDim);
            string[] st = { "open", "in_progress", "resolved" };
            for (int i = 0; i < st.Length; i++)
            {
                string s = st[i];
                var b = UiKit.Button(row, "St_" + s, 125 + i * 215, 0, 205, 54, Palette.StatusRu(s), () => OnStatusRequested?.Invoke(inc.cluster_id, s), 24);
                b.SetActive(inc.status == s, Palette.StatusColor(s) * 0.85f);
            }
            L.Space(6);

            // сетка фактов
            var grid = L.Block(150, "Facts");
            Fact(grid, 0, 0, "Источник", Palette.SourceRu(inc.source_type) + (string.IsNullOrEmpty(inc.reports.FirstOrDefault()?.auto_sensor_id) ? "" : $" ({inc.reports[0].auto_sensor_id})"));
            Fact(grid, 1, 0, "Сообщений", inc.reports_count.ToString());
            Fact(grid, 0, 1, "Первое", TimeFmt.Local(inc.first_report_at));
            Fact(grid, 1, 1, "Последнее", $"{TimeFmt.Local(inc.last_report_at)} ({TimeFmt.Ago(inc.last_report_at)})");
            Fact(grid, 0, 2, "Уверенность AI", ai.confidence.HasValue ? $"{ai.confidence.Value * 100:0}%" + (ai.duplicate_hint == true ? " · возможен дубль" : "") : "—");
            var pos = _incidentPosition?.Invoke(inc.cluster_id);
            Fact(grid, 1, 2, "Ближайший водоток", pos.HasValue && _nearestWaterway != null ? _nearestWaterway(pos.Value) : "—");

            // AI-блок
            var aiBox = UiKit.Panel(_content, "AiBox", L.X - 10, L.Y, L.Width + 20, H - L.Y - 110, Palette.PanelBg2);
            var A = new Column(aiBox.transform, 18, 14, L.Width - 16) { Gap = 6 };
            A.Text("<color=#2EE6D6>АНАЛИЗ ИИ</color>", 22, Palette.Text, FontStyles.Bold);
            A.Text(Txt.Esc(Txt.OrDash(ai.summary ?? inc.latest_report_text)), 24, Palette.Text, FontStyles.Normal, 100);
            A.Text("<color=#FFD23F>РЕКОМЕНДАЦИЯ</color>", 22, Palette.Text, FontStyles.Bold);
            A.Text(Txt.Esc(Txt.OrDash(ai.recommended_action)), 23, new Color(0.86f, 0.9f, 0.95f), FontStyles.Normal, 110);

            // ---------- правая колонка ----------
            float rx = 870, rw = W - rx - 34;
            var photoBox = UiKit.Panel(_content, "PhotoBox", rx, 110, rw, 380, new Color(0, 0, 0, 0.5f));
            var photoRt = UiKit.Rect(photoBox.transform, "Photo", 10, 10, rw - 20, 300);
            _photo = photoRt.gameObject.AddComponent<RawImage>();
            _photo.color = new Color(1, 1, 1, 0);
            _photo.raycastTarget = false;
            _photoInfo = UiKit.Label(photoBox.transform, "Info", 0, 120, rw, 60, "", 24, Palette.TextDim, TextAlignmentOptions.Center);
            UiKit.Button(photoBox.transform, "Prev", 10, 318, 80, 52, "◄", () => ShowPhoto(_photoIndex - 1), 26);
            UiKit.Button(photoBox.transform, "Next", rw - 90, 318, 80, 52, "►", () => ShowPhoto(_photoIndex + 1), 26);
            var counter = UiKit.Label(photoBox.transform, "Counter", 100, 326, rw - 200, 40, "", 22, Palette.TextDim, TextAlignmentOptions.Center);
            counter.name = "Counter";

            _photoUrls = inc.photo_urls?.Where(u => !string.IsNullOrEmpty(u)).Distinct().ToList() ?? new List<string>();
            _photoIndex = 0;
            ShowPhoto(0);

            var R = new Column(_content, rx, 505, rw) { Gap = 6 };
            R.Text("<color=#2EE6D6>СООБЩЕНИЯ</color>", 22, Palette.Text, FontStyles.Bold);
            int shown = 0;
            foreach (var rep in inc.reports.Take(3))
            {
                string who = rep.source_type == "automatic" ? $"датчик {rep.auto_sensor_id}" : (string.IsNullOrEmpty(rep.username) ? "житель" : "@" + rep.username);
                R.Text($"<color=#9FB0C4>{Txt.Esc(who)} · {TimeFmt.Local(rep.created_at)}</color>", 19, Palette.TextDim);
                R.Text(Txt.Esc(Txt.Clip(rep.text, 140)), 21, Palette.Text, FontStyles.Normal, 54);
                shown++;
            }
            if (shown == 0) R.Text("Загрузка…", 21, Palette.TextDim);

            if (inc.forecast != null && inc.forecast.Count > 0)
            {
                R.Space(4);
                var fr = R.Block(46, "Forecast");
                UiKit.Label(fr, "L", 0, 8, 120, 36, "Прогноз:", 20, Palette.TextDim);
                int i = 0;
                foreach (var f in inc.forecast.Take(4))
                {
                    var chip = UiKit.Panel(fr, "F" + i, 110 + i * 120, 0, 112, 44, Palette.PriorityColor(f.risk_level) * 0.75f, UiKit.RoundedSmall);
                    string d = TimeFmt.ShortDate(f.date);
                    UiKit.Text(UiKit.Stretch(chip.rectTransform, "T", 2), $"{d.Substring(0, Math.Min(5, d.Length))}  {f.risk_score:0}%", 18, Color.black,
                        TextAlignmentOptions.Center, FontStyles.Bold);
                    i++;
                }
            }

            Footer(pos);
        }

        void Fact(RectTransform grid, int col, int row, string label, string value)
        {
            float x = col * 400, y = row * 50;
            UiKit.Label(grid, "L", x, y, 180, 46, label, 19, Palette.TextDim);
            var v = UiKit.Label(grid, "V", x + 0, y + 20, 395, 30, Txt.Esc(value), 21, Palette.Text, TextAlignmentOptions.TopLeft, FontStyles.Bold);
            v.textWrappingMode = TextWrappingModes.NoWrap;
        }

        void Footer(Vector3? pos)
        {
            float y = H - 92, bw = 300, gap = 18, x = 34;
            var b1 = UiKit.Button(_content, "FlyTo", x, y, bw, 64, "Лететь к точке", () => { if (pos.HasValue) OnFlyTo?.Invoke(pos.Value); }, 25, Palette.ButtonActive);
            b1.Interactable = pos.HasValue;
            UiKit.Button(_content, "NextBtn", x + (bw + gap), y, bw, 64, "Следующий ►", () => OnNext?.Invoke(), 25);
            UiKit.Button(_content, "Overview", x + 2 * (bw + gap), y, bw, 64, "Обзор города", () => OnOverview?.Invoke(), 25);
            UiKit.Button(_content, "Recenter", x + 3 * (bw + gap), y, 220, 64, "К себе", () => Place(), 25);
            UiKit.Button(_content, "CloseBtn", W - 34 - 200, y, 200, 64, "Закрыть", Hide, 25);
        }

        void ShowPhoto(int index)
        {
            var counter = _content.GetComponentsInChildren<TextMeshProUGUI>(true).FirstOrDefault(t => t.name == "Counter");
            if (_photoUrls.Count == 0)
            {
                _photo.color = new Color(1, 1, 1, 0);
                _photoInfo.text = _incident != null && _incident.source_type == "automatic" ? "Автоматическая фиксация датчиком\n(без фото)" : "Фото нет";
                if (counter) counter.text = "";
                return;
            }
            _photoIndex = (index + _photoUrls.Count) % _photoUrls.Count;
            if (counter) counter.text = $"{_photoIndex + 1} / {_photoUrls.Count}";
            _photoInfo.text = "Загрузка фото…";
            string url = _photoUrls[_photoIndex];
            int expectId = CurrentIncidentId;
            if (_api == null || _api.UsingDemoData)
            {
                _photoInfo.text = "Фото доступны при подключении к серверу";
                return;
            }
            StartCoroutine(_api.LoadTexture(url, tex =>
            {
                if (CurrentIncidentId != expectId || _photo == null) return;
                _photo.texture = tex;
                _photo.color = Color.white;
                _photoInfo.text = "";
                // вписываем с сохранением пропорций
                var box = ((RectTransform)_photo.transform.parent).rect.size - new Vector2(20, 80);
                float k = Mathf.Min(box.x / tex.width, box.y / tex.height);
                var rt = _photo.rectTransform;
                rt.sizeDelta = new Vector2(tex.width * k, tex.height * k);
                rt.anchoredPosition = new Vector2(10 + (box.x - tex.width * k) / 2f, -10 - (box.y - tex.height * k) / 2f);
            }, err =>
            {
                if (CurrentIncidentId == expectId && _photoInfo) _photoInfo.text = "Не удалось загрузить фото";
            }));
        }

        // =====================================================================
        public void ShowForecast(ForecastSection s, ForecastDay day, Vector3 worldPos)
        {
            CurrentIncidentId = -1;
            UiKit.Clear(_content);
            Open(false);
            Color c = Palette.PriorityColor(s.risk_level);
            Header($"Прогноз риска · {TimeFmt.ShortDate(day.date)}", c, $"{Palette.RiskRu(s.risk_level).ToUpperInvariant()} {s.risk_score:0}%", c);

            var L = new Column(_content, 34, 110, 800) { Gap = 8 };
            L.Text(Txt.Esc(string.IsNullOrWhiteSpace(s.address_line) ? "Участок риска" : s.address_line), 34, Palette.Text, FontStyles.Bold, 84);
            L.Text($"{Txt.OrDash(s.district)}   ·   {s.lat:0.00000}, {s.lon:0.00000}", 22, Palette.TextDim);
            L.Space(8);
            L.Text("<color=#FFD23F>ВОЗМОЖНАЯ ПРОБЛЕМА</color>", 22, Palette.Text, FontStyles.Bold);
            L.Text(Txt.Esc(Txt.OrDash(s.possible_issue)), 25, Palette.Text, FontStyles.Normal, 100);
            L.Text("<color=#2EE6D6>ОЦЕНКА ИИ</color>", 22, Palette.Text, FontStyles.Bold);
            L.Text(Txt.Esc(Txt.OrDash(s.ai_summary)), 23, Palette.Text, FontStyles.Normal, 130);
            if (s.recommendations != null && s.recommendations.Count > 0)
            {
                L.Text("<color=#3DDC97>РЕКОМЕНДАЦИИ</color>", 22, Palette.Text, FontStyles.Bold);
                foreach (var r in s.recommendations.Take(4))
                    L.Text("• " + Txt.Esc(Txt.Clip(r.Type == Newtonsoft.Json.Linq.JTokenType.String ? r.ToString() : r.ToString(Newtonsoft.Json.Formatting.None), 120)), 22, Palette.Text, FontStyles.Normal, 60);
            }

            float rx = 870, rw = W - rx - 34;
            var R = new Column(_content, rx, 110, rw) { Gap = 8 };
            R.Text("<color=#2EE6D6>ПОГОДА</color>", 22, Palette.Text, FontStyles.Bold);
            R.Text(Txt.Esc($"{day.weather?.label}. {Txt.OrDash(s.weather_summary ?? day.weather?.summary)}"), 23, Palette.Text, FontStyles.Normal, 120);
            R.Text("<color=#2EE6D6>ИСТОРИЯ УЧАСТКА</color>", 22, Palette.Text, FontStyles.Bold);
            R.Text(Txt.Esc(Txt.OrDash(s.history_summary)), 23, Palette.Text, FontStyles.Normal, 120);
            R.Text("<color=#2EE6D6>СВОДКА ДНЯ</color>", 22, Palette.Text, FontStyles.Bold);
            R.Text(Txt.Esc(Txt.OrDash(day.summary)), 22, Palette.TextDim, FontStyles.Normal, 150);
            if (s.source_cluster_id.HasValue)
            {
                int id = s.source_cluster_id.Value;
                var b = R.Block(64, "OpenInc");
                UiKit.Button(b, "Open", 0, 0, rw, 64, $"Открыть инцидент #{id}", () => OnOpenIncident?.Invoke(id), 25, Palette.ButtonActive);
            }
            Footer(worldPos);
        }

        void Update()
        {
            if (!IsOpen || _rig == null) return;
            // если пользователь улетел далеко (панель привязана к ригу, но голова могла уйти) — вернуть
            if (Vector3.Distance(_canvas.transform.position, _rig.Head.position) > 4f) Place();
        }
    }
}
