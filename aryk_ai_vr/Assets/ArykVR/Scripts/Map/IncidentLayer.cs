using System;
using System.Collections.Generic;
using System.Linq;
using ArykVR.Core;
using ArykVR.Data;
using ArykVR.Geo;
using UnityEngine;

namespace ArykVR.Map
{
    /// <summary>Слой инцидентов: синхронизация маркеров с данными API, фильтры, поиск «следующего критического».</summary>
    public class IncidentLayer : MonoBehaviour
    {
        public event Action<Incident> OnIncidentClicked;

        public bool ShowResolved = false;
        public bool ShowInProgress = true;
        public bool ShowOpen = true;
        /// <summary>0 — все, 2 — средний и выше, 3 — высокий и выше, 4 — только критические.</summary>
        public int MinPriorityRank = 0;

        readonly Dictionary<int, IncidentMarker> _markers = new Dictionary<int, IncidentMarker>();
        ArykConfig _cfg;
        IGeoMapper _mapper;
        int _selectedId = -1;
        int _tourIndex = -1;

        public IReadOnlyDictionary<int, IncidentMarker> Markers => _markers;

        public void Init(ArykConfig cfg, IGeoMapper mapper)
        {
            _cfg = cfg;
            _mapper = mapper;
        }

        /// <summary>Обновляет маркеры. Возвращает инциденты, которых не было в прошлом снимке.</summary>
        public List<Incident> Sync(List<Incident> incidents, bool markNew)
        {
            var fresh = new List<Incident>();
            var seen = new HashSet<int>();
            foreach (var inc in incidents)
            {
                if (inc?.centroid == null || (Math.Abs(inc.centroid.lat) < 0.001 && Math.Abs(inc.centroid.lon) < 0.001)) continue;
                seen.Add(inc.cluster_id);
                if (_markers.TryGetValue(inc.cluster_id, out var m))
                {
                    bool moved = Math.Abs(m.Data.centroid.lat - inc.centroid.lat) > 1e-6 || Math.Abs(m.Data.centroid.lon - inc.centroid.lon) > 1e-6;
                    m.Apply(inc);
                    if (moved) m.PlaceOnGround(_mapper);
                }
                else
                {
                    m = IncidentMarker.Create(transform, inc, _cfg);
                    m.OnClicked = mk => OnIncidentClicked?.Invoke(mk.Data);
                    m.PlaceOnGround(_mapper);
                    if (markNew)
                    {
                        m.IsNew = true;
                        m.Apply(inc);
                        fresh.Add(inc);
                    }
                    _markers[inc.cluster_id] = m;
                }
            }
            foreach (int id in _markers.Keys.Where(id => !seen.Contains(id)).ToList())
            {
                Destroy(_markers[id].gameObject);
                _markers.Remove(id);
            }
            ApplyFilters();
            return fresh;
        }

        public bool PassesFilter(Incident inc)
        {
            if (inc.status == "resolved" && !ShowResolved) return false;
            if (inc.status == "in_progress" && !ShowInProgress) return false;
            if ((inc.status == "open" || string.IsNullOrEmpty(inc.status)) && !ShowOpen) return false;
            if (inc.status != "resolved" && Palette.PriorityRank(inc.latest_ai?.priority) < MinPriorityRank) return false;
            return true;
        }

        public void ApplyFilters()
        {
            foreach (var m in _markers.Values)
            {
                bool visible = PassesFilter(m.Data) || m.Data.cluster_id == _selectedId;
                if (m.gameObject.activeSelf != visible) m.gameObject.SetActive(visible);
            }
        }

        public void SetVisible(bool visible) => gameObject.SetActive(visible);

        public void Select(int clusterId)
        {
            if (_markers.TryGetValue(_selectedId, out var prev)) prev.SetSelected(false);
            _selectedId = clusterId;
            if (_markers.TryGetValue(clusterId, out var m))
            {
                m.SetSelected(true);
                if (m.IsNew)
                {
                    m.IsNew = false;
                    m.Apply(m.Data);
                }
                if (!m.gameObject.activeSelf) m.gameObject.SetActive(true);
            }
            ApplyFilters();
        }

        public void ClearSelection() => Select(-1);

        public IncidentMarker Get(int clusterId) => _markers.TryGetValue(clusterId, out var m) ? m : null;

        public void UpdateLocal(int clusterId, string status)
        {
            if (_markers.TryGetValue(clusterId, out var m))
            {
                m.Data.status = status;
                m.Apply(m.Data);
                ApplyFilters();
            }
        }

        /// <summary>Порядок облёта: сначала открытые критические, затем высокий приоритет и т.д.</summary>
        public List<IncidentMarker> Ranked()
        {
            return _markers.Values
                .Where(m => m.Data.status != "resolved" && m.gameObject.activeSelf)
                .OrderByDescending(m => Palette.PriorityRank(m.Data.latest_ai?.priority))
                .ThenBy(m => m.Data.status == "in_progress" ? 1 : 0)
                .ThenByDescending(m => m.Data.last_report_at)
                .ToList();
        }

        public IncidentMarker Next()
        {
            var list = Ranked();
            if (list.Count == 0) return null;
            _tourIndex = (_tourIndex + 1) % list.Count;
            return list[_tourIndex];
        }

        public IncidentMarker NextCritical()
        {
            var list = Ranked();
            if (list.Count == 0) return null;
            int start = list.FindIndex(m => m.Data.cluster_id == _selectedId);
            for (int i = 1; i <= list.Count; i++)
            {
                var m = list[(start + i + list.Count) % list.Count];
                if (Palette.PriorityRank(m.Data.latest_ai?.priority) >= 3) return m;
            }
            return list[0];
        }

        public List<City.ArykNetworkLayer.Hotspot> Hotspots()
        {
            var res = new List<City.ArykNetworkLayer.Hotspot>();
            foreach (var m in _markers.Values)
            {
                if (m.Data.status == "resolved") continue;
                res.Add(new City.ArykNetworkLayer.Hotspot
                {
                    xz = new Vector2(m.Anchor.x, m.Anchor.z),
                    color = Palette.PriorityColor(m.Data.latest_ai?.priority),
                    radius = 160f + 40f * Palette.PriorityRank(m.Data.latest_ai?.priority),
                });
            }
            return res;
        }
    }
}
