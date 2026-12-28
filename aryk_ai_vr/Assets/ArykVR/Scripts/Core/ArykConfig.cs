using System;
using System.IO;
using TMPro;
using UnityEngine;

namespace ArykVR.Core
{
    public enum MapMode
    {
        /// <summary>Офлайн-карта из OpenStreetMap + рельеф (не требует интернета и аккаунтов).</summary>
        OfflineOsm = 0,
        /// <summary>Cesium for Unity: спутниковые снимки, рельеф и 3D-здания (нужен токен Cesium ion).</summary>
        Cesium = 1,
    }

    /// <summary>
    /// Все настройки VR-клиента. Ассет создаётся меню «ARYK.AI → Собрать VR-сцену».
    /// В собранном приложении часть настроек переопределяется файлом aryk_vr_config.json рядом с .exe
    /// или аргументами командной строки (-aryk-api http://host:8000, -aryk-desktop, -aryk-cesium).
    /// </summary>
    [CreateAssetMenu(menuName = "ARYK.AI/VR Config", fileName = "ArykVRConfig")]
    public class ArykConfig : ScriptableObject
    {
        [Header("Сервер ARYK.AI")]
        [Tooltip("Адрес FastAPI (run_api.bat). Для очков на этом же ПК — http://127.0.0.1:8000")]
        public string apiBaseUrl = "http://127.0.0.1:8000";
        [Range(5, 300)] public float pollSeconds = 15f;
        [Tooltip("Если API недоступно — показывать демо-данные из StreamingAssets/demo_scene.json")]
        public bool useDemoDataWhenOffline = true;

        [Header("Карта")]
        public MapMode mapMode = MapMode.OfflineOsm;
        public double originLatitude = 43.2380;
        public double originLongitude = 76.9450;
        [Tooltip("Высота начала координат для Cesium (эллипсоид WGS84), м")]
        public double cesiumOriginHeight = 760;

        [Header("Офлайн-карта (OSM)")]
        public TextAsset cityMeta;
        public TextAsset buildings;
        public TextAsset terrain;
        public TextAsset terrainOuter;
        public TextAsset aryks;
        public Texture2D groundTexture;

        [Header("Материалы (создаются автоматически)")]
        public Material cityMaterial;
        public Material groundMaterial;
        public Material outerTerrainMaterial;
        public Material glowMaterial;
        public Material glowAdditiveMaterial;
        public Material flowMaterial;
        public Material overlayMaterial;

        [Header("Интерфейс")]
        [Tooltip("TMP-шрифт с кириллицей (динамический атлас)")]
        public TMP_FontAsset font;

        [Header("Полёт")]
        public float startAltitude = 900f;
        public double startLatitude = 43.318;
        public double startLongitude = 76.930;
        [Tooltip("Курс на старте, градусы (180 — на юг, к горам)")]
        public float startYaw = 165f;
        public float minAltitude = 8f;
        public float maxAltitude = 15000f;
        [Tooltip("Скорость = высота над землёй × коэффициент (м/с)")]
        public float speedPerAltitude = 0.8f;
        public float minSpeed = 12f;
        public float maxSpeed = 2500f;
        public float snapTurnDegrees = 30f;
        public bool comfortVignette = true;
        public bool blinkTeleport = true;

        [Header("Режим без очков")]
        [Tooltip("Запускать без VR (мышь + клавиатура) — для отладки")]
        public bool forceDesktop = false;

        // ---------- runtime overrides ----------
        [NonSerialized] public bool overridesApplied;

        [Serializable]
        class FileOverrides
        {
            public string apiBaseUrl;
            public float pollSeconds;
            public string mapMode;
            public bool forceDesktop;
        }

        public void ApplyRuntimeOverrides()
        {
            if (overridesApplied) return;
            overridesApplied = true;
            try
            {
                string path = Path.Combine(Path.GetDirectoryName(Application.dataPath) ?? ".", "aryk_vr_config.json");
                if (File.Exists(path))
                {
                    var o = JsonUtility.FromJson<FileOverrides>(File.ReadAllText(path));
                    if (!string.IsNullOrWhiteSpace(o.apiBaseUrl)) apiBaseUrl = o.apiBaseUrl.Trim();
                    if (o.pollSeconds >= 5) pollSeconds = o.pollSeconds;
                    if (string.Equals(o.mapMode, "cesium", StringComparison.OrdinalIgnoreCase)) mapMode = MapMode.Cesium;
                    if (string.Equals(o.mapMode, "offline", StringComparison.OrdinalIgnoreCase)) mapMode = MapMode.OfflineOsm;
                    if (o.forceDesktop) forceDesktop = true;
                    Debug.Log($"[ARYK] Настройки из {path}");
                }
            }
            catch (Exception e)
            {
                Debug.LogWarning($"[ARYK] aryk_vr_config.json: {e.Message}");
            }

            string api = CommandLine.Get("-aryk-api");
            if (!string.IsNullOrEmpty(api)) apiBaseUrl = api;
            if (CommandLine.Has("-aryk-desktop")) forceDesktop = true;
            if (CommandLine.Has("-aryk-cesium")) mapMode = MapMode.Cesium;
            if (CommandLine.Has("-aryk-offline")) mapMode = MapMode.OfflineOsm;
            apiBaseUrl = apiBaseUrl.TrimEnd('/');
        }
    }

    public static class CommandLine
    {
        public static bool Has(string key)
        {
            foreach (var a in Environment.GetCommandLineArgs())
                if (string.Equals(a, key, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        public static string Get(string key)
        {
            var args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
                if (string.Equals(args[i], key, StringComparison.OrdinalIgnoreCase)) return args[i + 1];
            return null;
        }
    }
}
