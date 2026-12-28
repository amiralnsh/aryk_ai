using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using ArykVR.Data;
using Newtonsoft.Json;
using UnityEngine;
using UnityEngine.Networking;

namespace ArykVR.Core
{
    /// <summary>HTTP-клиент к ARYK.AI FastAPI. Все вызовы — корутины с колбэками на главном потоке.</summary>
    public class ArykApiClient : MonoBehaviour
    {
        public string BaseUrl { get; set; } = "http://127.0.0.1:8000";
        public bool LastCallOk { get; private set; }
        public string LastError { get; private set; }
        public DateTime LastSuccessUtc { get; private set; }
        public bool UsingDemoData { get; private set; }

        static readonly JsonSerializerSettings JsonSettings = new JsonSerializerSettings
        {
            NullValueHandling = NullValueHandling.Ignore,
            MissingMemberHandling = MissingMemberHandling.Ignore,
            Error = (s, e) => { e.ErrorContext.Handled = true; },
        };

        readonly Dictionary<string, Texture2D> _textureCache = new Dictionary<string, Texture2D>();

        public static T Parse<T>(string json) => JsonConvert.DeserializeObject<T>(json, JsonSettings);

        public IEnumerator FetchScene(Action<SceneData> onOk, Action<string> onError)
        {
            yield return GetJson<SceneData>("/api/vr/scene", scene =>
            {
                UsingDemoData = false;
                onOk?.Invoke(scene);
            }, onError);
        }

        /// <summary>Демо-данные (снимок ответа /api/vr/scene) — если сервер недоступен.</summary>
        public SceneData LoadDemoScene()
        {
            try
            {
                string path = Path.Combine(Application.streamingAssetsPath, "demo_scene.json");
                if (!File.Exists(path)) return null;
                UsingDemoData = true;
                return Parse<SceneData>(File.ReadAllText(path));
            }
            catch (Exception e)
            {
                Debug.LogWarning($"[ARYK] demo_scene.json: {e.Message}");
                return null;
            }
        }

        public IEnumerator FetchIncident(int clusterId, Action<Incident> onOk, Action<string> onError)
        {
            yield return GetJson($"/api/vr/incident/{clusterId}", onOk, onError);
        }

        public IEnumerator SetStatus(int clusterId, string status, Action onOk, Action<string> onError)
        {
            string url = $"{BaseUrl}/api/cluster/{clusterId}/status?status={UnityWebRequest.EscapeURL(status)}";
            using (var req = UnityWebRequest.PostWwwForm(url, ""))
            {
                req.timeout = 10;
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success) onOk?.Invoke();
                else onError?.Invoke(Describe(req));
            }
        }

        public IEnumerator LoadTexture(string relativeOrAbsoluteUrl, Action<Texture2D> onOk, Action<string> onError)
        {
            string url = relativeOrAbsoluteUrl.StartsWith("http") ? relativeOrAbsoluteUrl : BaseUrl + relativeOrAbsoluteUrl;
            if (_textureCache.TryGetValue(url, out var cached) && cached != null)
            {
                onOk?.Invoke(cached);
                yield break;
            }

            using (var req = UnityWebRequestTexture.GetTexture(url, true))
            {
                req.timeout = 20;
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success)
                {
                    onError?.Invoke(Describe(req));
                    yield break;
                }

                var tex = DownloadHandlerTexture.GetContent(req);
                tex.wrapMode = TextureWrapMode.Clamp;
                tex.anisoLevel = 4;
                _textureCache[url] = tex;
                onOk?.Invoke(tex);
            }
        }

        IEnumerator GetJson<T>(string path, Action<T> onOk, Action<string> onError)
        {
            using (var req = UnityWebRequest.Get(BaseUrl + path))
            {
                req.timeout = 15;
                req.SetRequestHeader("Accept", "application/json");
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success)
                {
                    LastCallOk = false;
                    LastError = Describe(req);
                    onError?.Invoke(LastError);
                    yield break;
                }

                T data;
                try
                {
                    data = Parse<T>(req.downloadHandler.text);
                }
                catch (Exception e)
                {
                    LastCallOk = false;
                    LastError = "Ошибка разбора ответа: " + e.Message;
                    onError?.Invoke(LastError);
                    yield break;
                }

                LastCallOk = true;
                LastError = null;
                LastSuccessUtc = DateTime.UtcNow;
                onOk?.Invoke(data);
            }
        }

        static string Describe(UnityWebRequest req)
        {
            if (req.result == UnityWebRequest.Result.ConnectionError) return $"Нет связи с сервером ({req.error})";
            return $"HTTP {req.responseCode}: {req.error}";
        }

        void OnDestroy()
        {
            foreach (var t in _textureCache.Values)
                if (t != null) Destroy(t);
            _textureCache.Clear();
        }
    }
}
