#if ARYK_CESIUM
using CesiumForUnity;
using Unity.Mathematics;
using UnityEngine;

namespace ArykVR.Geo
{
    /// <summary>
    /// Картограф для Cesium for Unity. CesiumGeoreference стоит в центре Алматы с единичным transform,
    /// поэтому мир Unity — та же локальная ENU-плоскость, что и в офлайн-режиме (без origin shift:
    /// город ~30 км, точности float хватает). Высота земли — лучом вниз по физ. мешам тайлов.
    /// </summary>
    public class CesiumGeoMapper : IGeoMapper
    {
        readonly CesiumGeoreference _geo;
        readonly double _approxGroundEllipsoidHeight;
        readonly int _mask;

        public CesiumGeoMapper(CesiumGeoreference geo, double approxGroundEllipsoidHeight)
        {
            _geo = geo;
            _approxGroundEllipsoidHeight = approxGroundEllipsoidHeight;
            _mask = 1 << GeoMap.MapLayer;
        }

        public bool HeightsAreExact => false;

        Vector3 Raw(double lat, double lon, double h)
        {
            double3 ecef = CesiumWgs84Ellipsoid.LongitudeLatitudeHeightToEarthCenteredEarthFixed(new double3(lon, lat, h));
            double3 u = _geo.TransformEarthCenteredEarthFixedPositionToUnity(ecef);
            return _geo.transform.TransformPoint(new Vector3((float)u.x, (float)u.y, (float)u.z));
        }

        public Vector3 GeoToWorld(double lat, double lon, float heightAboveGround = 0f)
        {
            Vector3 p = Raw(lat, lon, _approxGroundEllipsoidHeight);
            if (TryGroundY(p, out float y)) p.y = y;
            p.y += heightAboveGround;
            return p;
        }

        public void WorldToGeo(Vector3 world, out double lat, out double lon)
        {
            Vector3 l = _geo.transform.InverseTransformPoint(world);
            double3 ecef = _geo.TransformUnityPositionToEarthCenteredEarthFixed(new double3(l.x, l.y, l.z));
            double3 llh = CesiumWgs84Ellipsoid.EarthCenteredEarthFixedToLongitudeLatitudeHeight(ecef);
            lon = llh.x;
            lat = llh.y;
        }

        public bool TryGroundY(Vector3 world, out float groundY)
        {
            if (Physics.Raycast(new Vector3(world.x, 9000f, world.z), Vector3.down, out var hit, 20000f, _mask,
                    QueryTriggerInteraction.Ignore))
            {
                groundY = hit.point.y;
                return true;
            }
            groundY = 0f;
            return false;
        }

        public float ElevationAsl(float worldY) => (float)(worldY + _geo.height);
    }
}
#endif
