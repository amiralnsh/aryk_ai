using System.Collections;
using System.Collections.Generic;
using ArykVR.City;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Geo;
using ArykVR.Map;
using ArykVR.Player;
using ArykVR.Rendering;
using ArykVR.UI;
using TMPro;
using UnityEngine;
using UnityEngine.XR.Management;
#if ARYK_CESIUM
using CesiumForUnity;
#endif

namespace ArykVR.App
{
    /// <summary>
    /// Точка входа VR-клиента ARYK.AI: инициализация XR (или режим без очков), построение карты Алматы,
    /// слои (инциденты, прогноз, бригады, арыки), интерфейс, полёт и периодический опрос API платформы.
    /// </summary>
    public class ArykVRApp : MonoBehaviour
    {
        public ArykConfig Config;
        [Tooltip("Корень Cesium (CesiumGeoreference + тайлсеты). Включается только в режиме MapMode.Cesium")]
        public GameObject cesiumRoot;

        ArykRig _rig;
        ArykInput _input;
        ArykApiClient _api;
        FlightLocomotion _flight;
        ComfortVignette _vignette;
        LaserPointer _pointer;
        IGeoMapper _mapper;
        CityMeta _meta;
        OfflineCityBuilder _city;
        ArykNetworkLayer _network;
        IncidentLayer _incidents;
        ForecastLayer _forecast;
        CrewRouteLayer _crews;
        IncidentPanel _panel;
        MainMenu _menu;
        ToastView _toast;
        LoadingView _loading;

        bool _xrActive, _hadData, _ready, _refreshing;
        Coroutine _tour;
        SceneData _scene;
        Vector3 _cityCenter;

        public bool IsReady => _ready;
        public SceneData Scene => _scene;

        IEnumerator Start()
        {
            Application.targetFrameRate = -1;
            QualitySettings.vSyncCount = 0;
            Config = Instantiate(Config); // runtime-копия: изменения в меню не портят ассет в редакторе
            Config.ApplyRuntimeOverrides();
            UiKit.Font = Config.font;

            _rig = FindAnyObjectByType<ArykRig>();
            if (_rig == null) _rig = new GameObject("XR Rig").AddComponent<ArykRig>();

            yield return InitXR();
            _rig.SetDesktopMode(!_xrActive);
            _input = new ArykInput();

            _api = gameObject.AddComponent<ArykApiClient>();
            _api.BaseUrl = Config.apiBaseUrl;

            _vignette = new GameObject("ComfortVignette").AddComponent<ComfortVignette>();
            _vignette.Init(_rig.Camera, Config.overlayMaterial);

            ArykEnvironment.Apply(false, 0f);
            _loading = new GameObject("Loading").AddComponent<LoadingView>();
            _loading.transform.SetParent(_rig.transform, false);
            _loading.Init(_rig);

            // ---------------- карта ----------------
            _meta = CityMeta.FromJson(Config.cityMeta ? Config.cityMeta.text : null, Config.originLatitude, Config.originLongitude);
            bool cesium = false;
#if ARYK_CESIUM
            if (Config.mapMode == MapMode.Cesium && cesiumRoot != null)
            {
                cesiumRoot.SetActive(true);
                var geo = cesiumRoot.GetComponentInChildren<CesiumGeoreference>(true);
                if (geo != null)
                {
                    geo.SetOriginLongitudeLatitudeHeight(Config.originLongitude, Config.originLatitude, Config.cesiumOriginHeight);
                    _mapper = new CesiumGeoMapper(geo, Config.cesiumOriginHeight);
                    cesium = true;
                    _loading.Set("Загрузка спутниковых тайлов Cesium…", 0.5f);
                }
            }
#endif
            if (!cesium)
            {
                if (cesiumRoot != null) cesiumRoot.SetActive(false);
                _city = new GameObject("Almaty (OSM)").AddComponent<OfflineCityBuilder>();
                StartCoroutine(_city.Build(Config));
                while (!_city.IsReady)
                {
                    _loading.Set($"Строим Алматы: {_city.Status}", _city.Progress);
                    yield return null;
                }
                _mapper = _city.Mapper;
                ArykEnvironment.Apply(false, _city.Mapper.BaseElevation);
            }
            GeoMap.Current = _mapper;
            _cityCenter = _mapper.GeoToWorld(Config.originLatitude, Config.originLongitude);

            PlaceAtStart();
            if (cesium) yield return new WaitForSecondsRealtime(4f); // первые тайлы рельефа

            // ---------------- слои ----------------
            var layers = new GameObject("Layers").transform;
            _network = new GameObject("Aryk network").AddComponent<ArykNetworkLayer>();
            _network.transform.SetParent(layers, false);
            _incidents = new GameObject("Incidents").AddComponent<IncidentLayer>();
            _incidents.transform.SetParent(layers, false);
            _incidents.Init(Config, _mapper);
            _incidents.OnIncidentClicked += inc => SelectIncident(inc.cluster_id, false);
            _forecast = new GameObject("Forecast").AddComponent<ForecastLayer>();
            _forecast.transform.SetParent(layers, false);
            _forecast.Init(Config, _mapper);
            _forecast.OnZoneClicked += (s, d) => _panel.ShowForecast(s, d, _mapper.GeoToWorld(s.lat, s.lon));
            _forecast.gameObject.SetActive(false);
            _crews = new GameObject("Crews").AddComponent<CrewRouteLayer>();
            _crews.transform.SetParent(layers, false);
            _crews.Init(Config, _mapper);

            // ---------------- игрок и интерфейс ----------------
            _flight = _rig.gameObject.AddComponent<FlightLocomotion>();
            _flight.Init(_rig, _input, Config, _vignette);
            _pointer = new GameObject("LaserPointer").AddComponent<LaserPointer>();
            _pointer.Init(_rig, _input, Config);
            _pointer.GroundHint = GroundHint;
            _pointer.OnGroundClick += p => _flight.FlyTo(p, Mathf.Clamp(_flight.Altitude * 0.6f, 180f, 4000f));

            _panel = new GameObject("IncidentPanel").AddComponent<IncidentPanel>();
            _panel.transform.SetParent(_rig.transform, false);
            _panel.Init(_rig, _api, NearestWaterway, id => _incidents.Get(id)?.Anchor);
            _panel.OnStatusRequested += RequestStatus;
            _panel.OnFlyTo += p => _flight.FlyTo(p, 420f);
            _panel.OnNext += () => FlyToIncident(_incidents.Next());
            _panel.OnOverview += Overview;
            _panel.OnOpenIncident += id => SelectIncident(id, true);
            _panel.OnClosed += () => _incidents.ClearSelection();

            _menu = new GameObject("MainMenu").AddComponent<MainMenu>();
            _menu.transform.SetParent(_rig.transform, false);
            _menu.Init(_rig, Config, new Dictionary<MainMenu.Layer, bool>
            {
                { MainMenu.Layer.Incidents, true }, { MainMenu.Layer.Resolved, false }, { MainMenu.Layer.Forecast, false },
                { MainMenu.Layer.Crews, true }, { MainMenu.Layer.Aryks, true }, { MainMenu.Layer.Night, false },
            });
            WireMenu();
            _toast = new GameObject("Toast").AddComponent<ToastView>();
            _toast.transform.SetParent(_rig.transform, false);
            _toast.Init(_rig);

            _loading.Set("Сеть арыков…", 0.95f);
            yield return _network.Build(Config.aryks, Config.flowMaterial, _mapper, _meta);

            _loading.Hide();
            _ready = true;
            _menu.Show();
            _toast.Show(_xrActive
                ? "Добро пожаловать в ARYK.AI VR. Левый стик — полёт, правый курок — выбрать точку."
                : "Режим без очков: WASD — полёт, Q/E — высота, ПКМ — обзор, ЛКМ — выбрать, Tab — меню.", Palette.Accent, 6f);

            StartCoroutine(PollLoop());
            StartCoroutine(Automation());
        }

        // =====================================================================
        IEnumerator InitXR()
        {
            _xrActive = false;
            var gs = XRGeneralSettings.Instance;
            if (Config.forceDesktop || gs == null || gs.Manager == null) yield break;
            if (gs.Manager.activeLoader == null) yield return gs.Manager.InitializeLoader();
            if (gs.Manager.activeLoader == null)
            {
                Debug.LogWarning("[ARYK] OpenXR не запустился (SteamVR/очки не подключены?) — режим без очков");
                yield break;
            }
            gs.Manager.StartSubsystems();
            _xrActive = true;
            Debug.Log("[ARYK] XR: " + gs.Manager.activeLoader.name);
        }

        void OnApplicationQuit()
        {
            _input?.Dispose();
            var gs = XRGeneralSettings.Instance;
            if (_xrActive && gs != null && gs.Manager != null && gs.Manager.activeLoader != null)
            {
                gs.Manager.StopSubsystems();
                gs.Manager.DeinitializeLoader();
            }
        }

        void PlaceAtStart()
        {
            _rig.transform.rotation = Quaternion.Euler(0, Config.startYaw, 0);
            var p = _mapper.GeoToWorld(Config.startLatitude, Config.startLongitude, Config.startAltitude);
            _rig.MoveHeadTo(p);
            if (_rig.DesktopMode) _rig.DesktopSetPitch(22f);
        }

        void WireMenu()
        {
            _menu.OnLayerToggled += (layer, on) =>
            {
                switch (layer)
                {
                    case MainMenu.Layer.Incidents: _incidents.SetVisible(on); break;
                    case MainMenu.Layer.Resolved:
                        _incidents.ShowResolved = on;
                        _incidents.ApplyFilters();
                        break;
                    case MainMenu.Layer.Forecast: _forecast.gameObject.SetActive(on); break;
                    case MainMenu.Layer.Crews: _crews.gameObject.SetActive(on); break;
                    case MainMenu.Layer.Aryks: _network.gameObject.SetActive(on); break;
                    case MainMenu.Layer.Night: ArykEnvironment.Apply(on, (_mapper as FlatGeoMapper)?.BaseElevation ?? 0f); break;
                }
            };
            _menu.OnPriorityFilter += rank =>
            {
                _incidents.MinPriorityRank = rank;
                _incidents.ApplyFilters();
            };
            _menu.OnForecastShift += d =>
            {
                _forecast.Shift(d);
                _menu.SetForecastDay(_forecast.CurrentDay, _forecast.DayIndex, _forecast.Days.Count);
                if (!_forecast.gameObject.activeSelf) _toast.Show("Включите слой «Прогноз рисков», чтобы увидеть участки на карте", Palette.Medium, 3f);
            };
            _menu.OnNextCritical += () => FlyToIncident(_incidents.NextCritical());
            _menu.OnOverview += Overview;
            _menu.OnRefresh += () => StartCoroutine(Refresh());
            _menu.OnTourToggle += ToggleTour;
            _menu.OnSpeedChanged += s => _flight.SpeedMultiplier = s;
            _menu.OnComfortChanged += on => Config.comfortVignette = on;
            _menu.OnBlinkChanged += on => Config.blinkTeleport = on;
        }

        void Update()
        {
            if (!_ready) return;
            if (_input.Menu.WasPressedThisFrame()) _menu.Toggle();
            if (_input.NextCritical.WasPressedThisFrame()) FlyToIncident(_incidents.NextCritical());
            if (_input.Overview.WasPressedThisFrame()) Overview();
            if (_input.ClosePanel.WasPressedThisFrame()) _panel.Hide();
            if (_input.ToggleNight.WasPressedThisFrame())
                ArykEnvironment.Apply(!ArykEnvironment.IsNight, (_mapper as FlatGeoMapper)?.BaseElevation ?? 0f);
            if (_input.Tour.WasPressedThisFrame()) ToggleTour();
            // любое ручное движение прерывает автотур
            if (_tour != null && _input.Move.ReadValue<Vector2>().magnitude > 0.5f) ToggleTour();
        }

        // =====================================================================
        IEnumerator PollLoop()
        {
            while (true)
            {
                yield return Refresh();
                yield return new WaitForSecondsRealtime(Config.pollSeconds);
            }
        }

        IEnumerator Refresh()
        {
            if (_refreshing) yield break;
            _refreshing = true;
            SceneData data = null;
            string error = null;
            yield return _api.FetchScene(d => data = d, e => error = e);
            if (data == null)
            {
                if (!_hadData && Config.useDemoDataWhenOffline)
                {
                    data = _api.LoadDemoScene();
                    if (data != null)
                    {
                        _toast.Show($"Сервер {Config.apiBaseUrl} недоступен — показаны демо-данные. Запустите run_api.bat.", Palette.High, 7f);
                        ApplyScene(data, false);
                        _menu.SetStatus("Демо-данные (нет связи с сервером)", Palette.High);
                    }
                }
                else
                {
                    _menu.SetStatus("Нет связи: " + Txt.Clip(error, 46), Palette.Critical);
                }
                _refreshing = false;
                yield break;
            }

            ApplyScene(data, _hadData && !_api.UsingDemoData);
            _hadData = true;
            _menu.SetStatus($"Онлайн · {System.DateTime.Now:HH:mm:ss} · {Config.apiBaseUrl.Replace("http://", "")}", Palette.Low);
            _refreshing = false;
        }

        void ApplyScene(SceneData data, bool notifyNew)
        {
            _scene = data;
            _menu.SetOverview(data.overview);
            var fresh = _incidents.Sync(data.incidents, notifyNew);
            foreach (var inc in fresh)
            {
                string addr = string.IsNullOrWhiteSpace(inc.address_line) ? "" : " · " + Txt.Clip(inc.address_line, 40);
                _toast.Show($"<b>Новый инцидент #{inc.cluster_id}</b>: {Palette.CategoryRu(inc.latest_ai?.category)}{Txt.Esc(addr)}",
                    Palette.PriorityColor(inc.latest_ai?.priority), 6f);
                UiSound.Alert();
                ArykRig.Haptic(true, 0.6f, 0.2f);
                ArykRig.Haptic(false, 0.6f, 0.2f);
            }
            _network.SetHotspots(_incidents.Hotspots());
            _forecast.SetData(data.predictions);
            _menu.SetForecastDay(_forecast.CurrentDay, _forecast.DayIndex, _forecast.Days.Count);
            _crews.SetData(data.crews);

            // обновить открытую карточку
            if (_panel.IsOpen && _panel.CurrentIncidentId >= 0)
            {
                var m = _incidents.Get(_panel.CurrentIncidentId);
                if (m != null && !_api.UsingDemoData) StartCoroutine(_api.FetchIncident(m.Data.cluster_id, full =>
                {
                    if (_panel.CurrentIncidentId == full.cluster_id) _panel.ShowIncident(full);
                }, null));
            }
        }

        // =====================================================================
        public void SelectIncident(int clusterId, bool fly)
        {
            var m = _incidents.Get(clusterId);
            if (m == null) return;
            _incidents.Select(clusterId);
            _panel.ShowIncident(m.Data);
            if (fly) _flight.FlyTo(m.Anchor, 420f);
            if (!_api.UsingDemoData)
                StartCoroutine(_api.FetchIncident(clusterId, full =>
                {
                    if (_panel.CurrentIncidentId == clusterId) _panel.ShowIncident(full);
                }, null));
        }

        void FlyToIncident(IncidentMarker m)
        {
            if (m == null)
            {
                _toast.Show("Активных инцидентов по текущему фильтру нет", Palette.Low, 3f);
                return;
            }
            SelectIncident(m.Data.cluster_id, true);
        }

        void Overview()
        {
            _flight.FlyTo(_cityCenter, 12000f);
        }

        void ToggleTour()
        {
            if (_tour != null)
            {
                StopCoroutine(_tour);
                _tour = null;
                _menu.SetTourActive(false);
                return;
            }
            _tour = StartCoroutine(TourRoutine());
            _menu.SetTourActive(true);
        }

        IEnumerator TourRoutine()
        {
            while (true)
            {
                var m = _incidents.Next();
                if (m == null) break;
                SelectIncident(m.Data.cluster_id, true);
                yield return new WaitForSecondsRealtime(10f);
            }
            _tour = null;
            _menu.SetTourActive(false);
        }

        void RequestStatus(int id, string status)
        {
            if (_api.UsingDemoData)
            {
                _incidents.UpdateLocal(id, status);
                var m = _incidents.Get(id);
                if (m != null) _panel.ShowIncident(m.Data);
                _toast.Show($"Демо-режим: статус #{id} → «{Palette.StatusRu(status)}» (только локально)", Palette.Medium, 3.5f);
                return;
            }
            StartCoroutine(_api.SetStatus(id, status, () =>
            {
                _incidents.UpdateLocal(id, status);
                _network.SetHotspots(_incidents.Hotspots());
                _toast.Show($"Статус инцидента #{id}: «{Palette.StatusRu(status)}»", Palette.StatusColor(status), 3.5f);
                StartCoroutine(_api.FetchIncident(id, full =>
                {
                    if (_panel.CurrentIncidentId == id) _panel.ShowIncident(full);
                }, null));
                StartCoroutine(Refresh());
            }, err => _toast.Show("Не удалось изменить статус: " + err, Palette.Critical, 5f)));
        }

        // =====================================================================
        string NearestWaterway(Vector3 world)
        {
            if (_network != null && _network.FindNearest(new Vector2(world.x, world.z), 400f, out var ww, out float d))
                return ArykNetworkLayer.Describe(ww, d);
            return "нет в радиусе 400 м";
        }

        string GroundHint(Vector3 p)
        {
            _mapper.WorldToGeo(p, out double lat, out double lon);
            string s = $"{lat:0.00000}, {lon:0.00000} · {_mapper.ElevationAsl(p.y):0} м н.у.м.";
            if (_network != null && _network.FindNearest(new Vector2(p.x, p.z), 60f, out var ww, out float d))
                s += " · " + ArykNetworkLayer.Describe(ww, d);
            return s;
        }

        /// <summary>
        /// Автоматизация для проверки/презентации без очков:
        ///   -aryk-view lat,lon,alt,yaw,pitch   -aryk-select ID   -aryk-shot file.png [-aryk-shot-delay 6]
        /// </summary>
        IEnumerator Automation()
        {
            string view = CommandLine.Get("-aryk-view");
            string select = CommandLine.Get("-aryk-select");
            string shot = CommandLine.Get("-aryk-shot");
            if (view == null && select == null && shot == null) yield break;

            float waitData = 0;
            while (!_hadData && _scene == null && waitData < 20f)
            {
                waitData += Time.unscaledDeltaTime;
                yield return null;
            }
            if (view != null)
            {
                var v = view.Split(',');
                if (v.Length >= 3 && double.TryParse(v[0], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out double lat)
                                  && double.TryParse(v[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out double lon)
                                  && float.TryParse(v[2], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float alt))
                {
                    float yaw = v.Length > 3 ? float.Parse(v[3], System.Globalization.CultureInfo.InvariantCulture) : Config.startYaw;
                    float pitch = v.Length > 4 ? float.Parse(v[4], System.Globalization.CultureInfo.InvariantCulture) : 25f;
                    _rig.transform.rotation = Quaternion.Euler(0, yaw, 0);
                    _rig.MoveHeadTo(_mapper.GeoToWorld(lat, lon, alt));
                    if (_rig.DesktopMode) _rig.DesktopSetPitch(pitch);
                }
            }
            if (select != null && int.TryParse(select, out int id))
            {
                _menu.Toggle();
                SelectIncident(id, false);
            }
            if (shot != null)
            {
                float delay = 6f;
                float.TryParse(CommandLine.Get("-aryk-shot-delay") ?? "6", System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out delay);
                yield return new WaitForSecondsRealtime(delay);
                ScreenCapture.CaptureScreenshot(shot);
                yield return new WaitForSecondsRealtime(1.5f);
                Debug.Log("[ARYK] Скриншот: " + shot);
                Application.Quit();
            }
        }
    }

    /// <summary>Экран загрузки перед пользователем, пока строится город.</summary>
    public class LoadingView : MonoBehaviour
    {
        Canvas _canvas;
        TextMeshProUGUI _text;
        RectTransform _bar;
        ArykRig _rig;

        public void Init(ArykRig rig)
        {
            _rig = rig;
            _canvas = UiKit.CreateCanvas("Loading", transform, new Vector2(1000, 260), 0.001f);
            UiKit.Image(UiKit.Stretch(_canvas.transform, "Bg"), Palette.PanelBg, UiKit.Rounded);
            UiKit.Label(_canvas.transform, "Logo", 40, 30, 920, 70, "<color=#2EE6D6>ARYK</color>.AI · VR", 52, Palette.Text, TextAlignmentOptions.Left, FontStyles.Bold);
            _text = UiKit.Label(_canvas.transform, "T", 40, 110, 920, 50, "Запуск…", 28, Palette.TextDim);
            UiKit.Panel(_canvas.transform, "Track", 40, 190, 920, 26, Palette.Button, UiKit.RoundedSmall);
            _bar = UiKit.Panel(_canvas.transform, "Bar", 40, 190, 20, 26, Palette.Accent, UiKit.RoundedSmall).rectTransform;
        }

        public void Set(string text, float progress)
        {
            _text.text = text;
            _bar.sizeDelta = new Vector2(Mathf.Lerp(20, 920, Mathf.Clamp01(progress)), 26);
        }

        public void Hide() => gameObject.SetActive(false);

        void LateUpdate()
        {
            var h = _rig.Head;
            Vector3 f = h.forward;
            f.y = 0;
            if (f.sqrMagnitude < 1e-4f) f = Vector3.forward;
            var t = _canvas.transform;
            t.position = h.position + f.normalized * 1.6f;
            t.rotation = Quaternion.LookRotation(t.position - h.position, Vector3.up);
        }
    }
}
