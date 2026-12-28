using System;
using System.Globalization;
using UnityEngine;

namespace ArykVR.Core
{
    /// <summary>Цвета и русские подписи — те же, что в веб-платформе ARYK.AI (script.js).</summary>
    public static class Palette
    {
        public static readonly Color Critical = Hex("#FF3B4E");
        public static readonly Color High = Hex("#FF8A2B");
        public static readonly Color Medium = Hex("#FFD23F");
        public static readonly Color Low = Hex("#3DDC97");
        public static readonly Color Pending = Hex("#8FA3B8");
        public static readonly Color Resolved = Hex("#5E8C74");
        public static readonly Color InProgress = Hex("#3FA7FF");
        public static readonly Color Accent = Hex("#2EE6D6");
        public static readonly Color Water = Hex("#35C8F0");

        public static readonly Color PanelBg = new Color(0.055f, 0.075f, 0.11f, 0.94f);
        public static readonly Color PanelBg2 = new Color(0.09f, 0.12f, 0.17f, 0.96f);
        public static readonly Color Text = new Color(0.92f, 0.95f, 1f, 1f);
        public static readonly Color TextDim = new Color(0.62f, 0.69f, 0.78f, 1f);
        public static readonly Color Button = new Color(0.14f, 0.19f, 0.27f, 1f);
        public static readonly Color ButtonHover = new Color(0.2f, 0.29f, 0.41f, 1f);
        public static readonly Color ButtonActive = new Color(0.1f, 0.55f, 0.6f, 1f);

        public static readonly Color[] CrewColors =
        {
            Hex("#3FA7FF"), Hex("#B57BFF"), Hex("#2EE6D6"), Hex("#FF7BC5"), Hex("#9BE15D"), Hex("#FFB86B"),
        };

        public static Color Hex(string hex)
        {
            ColorUtility.TryParseHtmlString(hex, out var c);
            return c;
        }

        public static Color PriorityColor(string priority)
        {
            switch ((priority ?? "").ToLowerInvariant())
            {
                case "critical": return Critical;
                case "high": return High;
                case "medium": return Medium;
                case "low": return Low;
                default: return Pending;
            }
        }

        public static Color StatusColor(string status)
        {
            switch (status)
            {
                case "in_progress": return InProgress;
                case "resolved": return Resolved;
                default: return Critical;
            }
        }

        /// <summary>Цвет маркера: решённые — приглушённые, остальные — по приоритету AI.</summary>
        public static Color MarkerColor(string priority, string status)
        {
            if (status == "resolved") return Resolved;
            return PriorityColor(priority);
        }

        public static int PriorityRank(string priority)
        {
            switch ((priority ?? "").ToLowerInvariant())
            {
                case "critical": return 4;
                case "high": return 3;
                case "medium": return 2;
                case "low": return 1;
                default: return 0;
            }
        }

        public static string PriorityRu(string p)
        {
            switch ((p ?? "").ToLowerInvariant())
            {
                case "critical": return "Критический";
                case "high": return "Высокий";
                case "medium": return "Средний";
                case "low": return "Низкий";
                default: return "Ожидает AI";
            }
        }

        public static string StatusRu(string s)
        {
            switch (s)
            {
                case "in_progress": return "В работе";
                case "resolved": return "Решён";
                default: return "Новый";
            }
        }

        public static string CategoryRu(string c)
        {
            switch ((c ?? "").ToLowerInvariant())
            {
                case "blockage": return "Засор арыка";
                case "overflow": return "Перелив / подтопление";
                case "infrastructure": return "Повреждение инфраструктуры";
                case "garbage": return "Мусор в арыке";
                case "other": return "Другое";
                default: return "Проблема арыка";
            }
        }

        public static string SourceRu(string s) =>
            s == "automatic" ? "Датчик уровня воды" : "Сообщение жителя (Telegram)";

        public static string RiskRu(string level) => PriorityRu(level);

        public static string WaterwayRu(string kind)
        {
            switch (kind)
            {
                case "ditch": return "Арык";
                case "drain": return "Водоотводный арык";
                case "canal": return "Канал";
                case "stream": return "Ручей";
                case "brook": return "Ручей";
                case "river": return "Река";
                default: return "Водоток";
            }
        }

        public static string ToHex(Color c) => "#" + ColorUtility.ToHtmlStringRGB(c);
    }

    public static class TimeFmt
    {
        /// <summary>Сервер пишет datetime.utcnow().isoformat() — без часового пояса, это UTC.</summary>
        public static bool TryParseUtc(string iso, out DateTime utc)
        {
            utc = default;
            if (string.IsNullOrWhiteSpace(iso)) return false;
            if (!DateTime.TryParse(iso, CultureInfo.InvariantCulture,
                    DateTimeStyles.AdjustToUniversal | DateTimeStyles.AssumeUniversal, out utc)) return false;
            return true;
        }

        public static string Ago(string iso)
        {
            if (!TryParseUtc(iso, out var t)) return "—";
            var d = DateTime.UtcNow - t;
            if (d.TotalSeconds < 0) return "только что";
            if (d.TotalMinutes < 1) return "только что";
            if (d.TotalMinutes < 60) return $"{(int)d.TotalMinutes} мин назад";
            if (d.TotalHours < 24) return $"{(int)d.TotalHours} ч назад";
            if (d.TotalDays < 30) return $"{(int)d.TotalDays} дн назад";
            return Local(iso);
        }

        /// <summary>Время Алматы (UTC+5).</summary>
        public static string Local(string iso, bool withTime = true)
        {
            if (!TryParseUtc(iso, out var t)) return "—";
            var local = t.AddHours(5);
            return withTime ? local.ToString("dd.MM.yyyy HH:mm") : local.ToString("dd.MM.yyyy");
        }

        public static string ShortDate(string isoDate)
        {
            if (DateTime.TryParse(isoDate, CultureInfo.InvariantCulture, DateTimeStyles.None, out var d))
            {
                string[] dows = { "вс", "пн", "вт", "ср", "чт", "пт", "сб" };
                return $"{d:dd.MM} {dows[(int)d.DayOfWeek]}";
            }
            return isoDate ?? "—";
        }
    }

    public static class Txt
    {
        public static string Clip(string s, int max)
        {
            if (string.IsNullOrEmpty(s)) return "";
            s = s.Replace("\r", " ").Replace("\n", " ").Trim();
            return s.Length <= max ? s : s.Substring(0, max - 1).TrimEnd() + "…";
        }

        /// <summary>Экранирование для TMP rich text.</summary>
        public static string Esc(string s) => string.IsNullOrEmpty(s) ? "" : s.Replace("<", "‹").Replace(">", "›");

        public static string OrDash(string s) => string.IsNullOrWhiteSpace(s) ? "—" : s;
    }
}
