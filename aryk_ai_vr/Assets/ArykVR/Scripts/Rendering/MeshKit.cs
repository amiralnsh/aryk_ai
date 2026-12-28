using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace ArykVR.Rendering
{
    /// <summary>Процедурные меши для маркеров (все с белыми вершинными цветами — шейдеры умножают на них).</summary>
    public static class MeshKit
    {
        static Mesh _tube, _ring, _disc, _quad, _sphere;

        /// <summary>Открытая труба радиуса 1, высотой 1 (от y=0 до y=1).</summary>
        public static Mesh Tube => _tube ? _tube : (_tube = BuildTube(24));
        /// <summary>Плоское кольцо (внутр. радиус 0.82, внешний 1) в плоскости XZ.</summary>
        public static Mesh Ring => _ring ? _ring : (_ring = BuildRing(48, 0.82f, 1f));
        /// <summary>Плоский диск радиуса 1 с затуханием к краю (альфа в цвете вершин).</summary>
        public static Mesh Disc => _disc ? _disc : (_disc = BuildDisc(48));
        public static Mesh Quad => _quad ? _quad : (_quad = BuildQuad());
        public static Mesh Sphere => _sphere ? _sphere : (_sphere = BuildSphere(16, 12));

        static Mesh BuildTube(int seg)
        {
            var v = new List<Vector3>();
            var uv = new List<Vector2>();
            var c = new List<Color32>();
            var t = new List<int>();
            for (int i = 0; i <= seg; i++)
            {
                float a = i / (float)seg * Mathf.PI * 2f;
                var p = new Vector3(Mathf.Cos(a), 0, Mathf.Sin(a));
                v.Add(p);
                v.Add(p + Vector3.up);
                uv.Add(new Vector2(i / (float)seg, 0));
                uv.Add(new Vector2(i / (float)seg, 1));
                c.Add(new Color32(255, 255, 255, 255));
                c.Add(new Color32(255, 255, 255, 90)); // к верху луч прозрачнее
            }
            for (int i = 0; i < seg; i++)
            {
                int b = i * 2;
                t.AddRange(new[] { b, b + 1, b + 2, b + 2, b + 1, b + 3 });
            }
            return Make("ArykTube", v, uv, c, t);
        }

        static Mesh BuildRing(int seg, float r0, float r1)
        {
            var v = new List<Vector3>();
            var uv = new List<Vector2>();
            var c = new List<Color32>();
            var t = new List<int>();
            for (int i = 0; i <= seg; i++)
            {
                float a = i / (float)seg * Mathf.PI * 2f;
                var d = new Vector3(Mathf.Cos(a), 0, Mathf.Sin(a));
                v.Add(d * r0);
                v.Add(d * r1);
                uv.Add(new Vector2(i / (float)seg, 0));
                uv.Add(new Vector2(i / (float)seg, 1));
                c.Add(Color.white);
                c.Add(Color.white);
            }
            for (int i = 0; i < seg; i++)
            {
                int b = i * 2;
                t.AddRange(new[] { b, b + 1, b + 2, b + 2, b + 1, b + 3 });
            }
            return Make("ArykRing", v, uv, c, t);
        }

        static Mesh BuildDisc(int seg)
        {
            var v = new List<Vector3> { Vector3.zero };
            var uv = new List<Vector2> { new Vector2(0.5f, 0.5f) };
            var c = new List<Color32> { new Color32(255, 255, 255, 200) };
            var t = new List<int>();
            for (int i = 0; i <= seg; i++)
            {
                float a = i / (float)seg * Mathf.PI * 2f;
                v.Add(new Vector3(Mathf.Cos(a), 0, Mathf.Sin(a)));
                uv.Add(new Vector2(Mathf.Cos(a) * 0.5f + 0.5f, Mathf.Sin(a) * 0.5f + 0.5f));
                c.Add(new Color32(255, 255, 255, 40));
            }
            for (int i = 1; i <= seg; i++) t.AddRange(new[] { 0, i + 1, i });
            return Make("ArykDisc", v, uv, c, t);
        }

        static Mesh BuildQuad()
        {
            var v = new List<Vector3> { new Vector3(-0.5f, -0.5f, 0), new Vector3(-0.5f, 0.5f, 0), new Vector3(0.5f, 0.5f, 0), new Vector3(0.5f, -0.5f, 0) };
            var uv = new List<Vector2> { new Vector2(0, 0), new Vector2(0, 1), new Vector2(1, 1), new Vector2(1, 0) };
            var c = new List<Color32> { Color.white, Color.white, Color.white, Color.white };
            var t = new List<int> { 0, 1, 2, 0, 2, 3 };
            return Make("ArykQuad", v, uv, c, t);
        }

        static Mesh BuildSphere(int lon, int lat)
        {
            var v = new List<Vector3>();
            var uv = new List<Vector2>();
            var c = new List<Color32>();
            var t = new List<int>();
            for (int y = 0; y <= lat; y++)
            for (int x = 0; x <= lon; x++)
            {
                float u = x / (float)lon, w = y / (float)lat;
                float th = u * Mathf.PI * 2f, ph = w * Mathf.PI;
                v.Add(new Vector3(Mathf.Sin(ph) * Mathf.Cos(th), Mathf.Cos(ph), Mathf.Sin(ph) * Mathf.Sin(th)) * 0.5f);
                uv.Add(new Vector2(u, w));
                c.Add(Color.white);
            }
            for (int y = 0; y < lat; y++)
            for (int x = 0; x < lon; x++)
            {
                int a = y * (lon + 1) + x, b = a + lon + 1;
                t.AddRange(new[] { a, a + 1, b, b, a + 1, b + 1 });
            }
            return Make("ArykSphere", v, uv, c, t);
        }

        static Mesh Make(string name, List<Vector3> v, List<Vector2> uv, List<Color32> c, List<int> t)
        {
            var m = new Mesh { name = name };
            m.SetVertices(v);
            m.SetUVs(0, uv);
            m.SetColors(c);
            m.SetTriangles(t, 0);
            m.RecalculateNormals();
            m.RecalculateBounds();
            return m;
        }

        public static Mesh FromLists(string name, List<Vector3> v, List<Color32> c, List<int> t, List<Vector2> uv = null,
            bool normals = false)
        {
            var m = new Mesh { name = name, indexFormat = v.Count > 65000 ? IndexFormat.UInt32 : IndexFormat.UInt16 };
            m.SetVertices(v);
            if (c != null) m.SetColors(c);
            if (uv != null) m.SetUVs(0, uv);
            m.SetTriangles(t, 0, true);
            if (normals) m.RecalculateNormals();
            m.RecalculateBounds();
            return m;
        }
    }

    /// <summary>Глобальные параметры освещения/тумана для шейдеров ArykVR/*.</summary>
    public static class ArykEnvironment
    {
        public static readonly int SunDir = Shader.PropertyToID("_ArykSunDir");
        public static readonly int SunColor = Shader.PropertyToID("_ArykSunColor");
        public static readonly int AmbSky = Shader.PropertyToID("_ArykAmbientSky");
        public static readonly int AmbGround = Shader.PropertyToID("_ArykAmbientGround");
        public static readonly int FogColor = Shader.PropertyToID("_ArykFogColor");
        public static readonly int FogParams = Shader.PropertyToID("_ArykFogParams");
        public static readonly int Night = Shader.PropertyToID("_ArykNight");
        public static readonly int BaseElevation = Shader.PropertyToID("_ArykBaseElevation");

        public static bool IsNight { get; private set; }

        public static void Apply(bool night, float baseElevation)
        {
            IsNight = night;
            var sun = Quaternion.Euler(night ? 35f : 48f, night ? 120f : 200f, 0) * Vector3.back;
            Shader.SetGlobalVector(SunDir, new Vector4(sun.x, sun.y, sun.z, 0));
            Shader.SetGlobalColor(SunColor, night ? new Color(0.22f, 0.26f, 0.38f) : new Color(1.0f, 0.93f, 0.82f));
            Shader.SetGlobalColor(AmbSky, night ? new Color(0.10f, 0.13f, 0.22f) : new Color(0.46f, 0.55f, 0.70f));
            Shader.SetGlobalColor(AmbGround, night ? new Color(0.05f, 0.05f, 0.08f) : new Color(0.24f, 0.22f, 0.20f));
            var fog = night ? new Color(0.05f, 0.07f, 0.12f) : new Color(0.62f, 0.72f, 0.84f);
            Shader.SetGlobalColor(FogColor, fog);
            Shader.SetGlobalVector(FogParams, new Vector4(night ? 0.000045f : 0.000032f, 1500f, 0, 0));
            Shader.SetGlobalFloat(Night, night ? 1f : 0f);
            Shader.SetGlobalFloat(BaseElevation, baseElevation);

            var cam = Camera.main;
            if (cam != null)
            {
                cam.clearFlags = CameraClearFlags.SolidColor;
                cam.backgroundColor = fog;
            }
            RenderSettings.ambientLight = night ? new Color(0.12f, 0.14f, 0.2f) : new Color(0.55f, 0.6f, 0.7f);
            var sunLight = Object.FindAnyObjectByType<Light>();
            if (sunLight != null && sunLight.type == LightType.Directional)
            {
                sunLight.transform.rotation = Quaternion.LookRotation(-sun);
                sunLight.intensity = night ? 0.15f : 1.2f;
            }
        }
    }
}
