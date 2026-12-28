using System;
using System.IO;
using System.Linq;
using ArykVR.App;
using ArykVR.Core;
using ArykVR.Geo;
using ArykVR.Player;
using TMPro;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.SceneManagement;
using UnityEditor.XR.Management;
using UnityEditor.XR.Management.Metadata;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;
using UnityEngine.TextCore.LowLevel;
using UnityEngine.XR.Management;
using UnityEngine.XR.OpenXR;
using UnityEngine.XR.OpenXR.Features;
#if ARYK_CESIUM
using CesiumForUnity;
#endif

namespace ArykVR.EditorTools
{
    /// <summary>
    /// Меню «ARYK.AI»: настройка проекта под VR (OpenXR → SteamVR/Oasis для Acer AH101), создание ассетов и сцены, сборка.
    /// Batch: Unity.exe -batchmode -projectPath ... -executeMethod ArykVR.EditorTools.ArykSetup.BatchSetupAll -quit
    /// </summary>
    public static class ArykSetup
    {
        const string Root = "Assets/ArykVR";
        const string Gen = Root + "/Generated";
        const string CityData = Root + "/CityData";
        const string ConfigPath = Root + "/ArykVRConfig.asset";
        const string ScenePath = Root + "/Scenes/ArykVR.unity";
        const string FontPath = Gen + "/ArykFont SDF.asset";

        // ====================================================================
        [MenuItem("ARYK.AI/1. Настроить проект (OpenXR, URP, слои)", priority = 1)]
        public static void ConfigureProject()
        {
            PlayerSettings.companyName = "ARYK.AI";
            PlayerSettings.productName = "ARYK.AI VR";
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.runInBackground = true;
            PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
            PlayerSettings.defaultScreenWidth = 1600;
            PlayerSettings.defaultScreenHeight = 900;
            PlayerSettings.resizableWindow = true;
            PlayerSettings.visibleInBackground = true;
            PlayerSettings.SetApplicationIdentifier(NamedBuildTarget.Standalone, "kz.aryk.vr");

            SetLayerName(GeoMap.MapLayer, "ArykMap");
            ConfigureXR();
            ConfigureUrp();
            AssetDatabase.SaveAssets();
            Debug.Log("[ARYK] Проект настроен: OpenXR (SteamVR), профили контроллеров WMR/Vive/Index/Touch, URP, слой ArykMap.");
        }

        static void SetLayerName(int index, string name)
        {
            var tagManager = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/TagManager.asset")[0]);
            var layers = tagManager.FindProperty("layers");
            if (layers != null && layers.arraySize > index)
            {
                layers.GetArrayElementAtIndex(index).stringValue = name;
                tagManager.ApplyModifiedProperties();
            }
        }

        static void ConfigureXR()
        {
            const BuildTargetGroup group = BuildTargetGroup.Standalone;
            if (!EditorBuildSettings.TryGetConfigObject(XRGeneralSettings.settingsKey, out XRGeneralSettingsPerBuildTarget perBuild) || perBuild == null)
            {
                EnsureFolder("Assets/XR");
                perBuild = ScriptableObject.CreateInstance<XRGeneralSettingsPerBuildTarget>();
                AssetDatabase.CreateAsset(perBuild, "Assets/XR/XRGeneralSettingsPerBuildTarget.asset");
                EditorBuildSettings.AddConfigObject(XRGeneralSettings.settingsKey, perBuild, true);
            }
            if (!perBuild.HasSettingsForBuildTarget(group)) perBuild.CreateDefaultSettingsForBuildTarget(group);
            if (!perBuild.HasManagerSettingsForBuildTarget(group)) perBuild.CreateDefaultManagerSettingsForBuildTarget(group);
            var general = perBuild.SettingsForBuildTarget(group);
            // XR запускает само приложение (ArykVRApp.InitXR), чтобы без очков открывался режим «мышь+клавиатура»
            general.InitManagerOnStart = false;
            XRPackageMetadataStore.AssignLoader(general.Manager, typeof(OpenXRLoader).FullName, group);
            EditorUtility.SetDirty(general);
            EditorUtility.SetDirty(perBuild);

            UnityEditor.XR.OpenXR.Features.FeatureHelpers.RefreshFeatures(group);
            var openxr = OpenXRSettings.GetSettingsForBuildTargetGroup(group);
            if (openxr == null)
            {
                Debug.LogWarning("[ARYK] OpenXRSettings не найдены — откройте Project Settings → XR Plug-in Management → OpenXR и повторите.");
                return;
            }
            openxr.renderMode = OpenXRSettings.RenderMode.SinglePassInstanced;
            string[] profiles =
            {
                "MicrosoftMotionControllerProfile", "HPReverbG2ControllerProfile", "ValveIndexControllerProfile",
                "HTCViveControllerProfile", "OculusTouchControllerProfile", "KHRSimpleControllerProfile",
            };
            foreach (var f in openxr.GetFeatures<OpenXRInteractionFeature>())
            {
                if (profiles.Contains(f.GetType().Name))
                {
                    f.enabled = true;
                    EditorUtility.SetDirty(f);
                }
            }
            EditorUtility.SetDirty(openxr);
        }

        static void ConfigureUrp()
        {
            void Tune(RenderPipelineAsset a)
            {
                if (a is UniversalRenderPipelineAsset urp)
                {
                    urp.msaaSampleCount = 4;
                    urp.renderScale = 1f;
                    urp.supportsHDR = false;
                    urp.shadowDistance = 0f;
                    EditorUtility.SetDirty(urp);
                }
            }
            Tune(GraphicsSettings.defaultRenderPipeline);
            for (int i = 0; i < QualitySettings.names.Length; i++) Tune(QualitySettings.GetRenderPipelineAssetAt(i));
        }

        // ====================================================================
        [MenuItem("ARYK.AI/2. Собрать VR-сцену", priority = 2)]
        public static void BuildScene()
        {
            EnsureFolder(Gen);
            EnsureFolder(Root + "/Scenes");
            EnsureFolder("Assets/StreamingAssets");
            ImportTmpEssentials();
            ConfigureGroundTexture();

            var cfg = AssetDatabase.LoadAssetAtPath<ArykConfig>(ConfigPath);
            if (cfg == null)
            {
                cfg = ScriptableObject.CreateInstance<ArykConfig>();
                AssetDatabase.CreateAsset(cfg, ConfigPath);
            }
            cfg.cityMeta = AssetDatabase.LoadAssetAtPath<TextAsset>(CityData + "/city_meta.json");
            cfg.buildings = AssetDatabase.LoadAssetAtPath<TextAsset>(CityData + "/buildings.bytes");
            cfg.terrain = AssetDatabase.LoadAssetAtPath<TextAsset>(CityData + "/terrain.bytes");
            cfg.terrainOuter = AssetDatabase.LoadAssetAtPath<TextAsset>(CityData + "/terrain_outer.bytes");
            cfg.aryks = AssetDatabase.LoadAssetAtPath<TextAsset>(CityData + "/aryks.json");
            cfg.groundTexture = AssetDatabase.LoadAssetAtPath<Texture2D>(CityData + "/ground.png");

            cfg.cityMaterial = Mat("City", "ArykVR/City");
            cfg.groundMaterial = Mat("Ground", "ArykVR/Ground");
            if (cfg.groundTexture) cfg.groundMaterial.mainTexture = cfg.groundTexture;
            cfg.outerTerrainMaterial = Mat("OuterTerrain", "ArykVR/OuterTerrain");
            cfg.glowMaterial = Mat("Glow", "ArykVR/Glow");
            cfg.glowMaterial.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
            cfg.glowMaterial.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
            cfg.glowAdditiveMaterial = Mat("GlowAdditive", "ArykVR/Glow");
            cfg.glowAdditiveMaterial.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
            cfg.glowAdditiveMaterial.SetFloat("_DstBlend", (float)BlendMode.One);
            cfg.flowMaterial = Mat("Flow", "ArykVR/Flow");
            cfg.overlayMaterial = Mat("Overlay", "ArykVR/Overlay");
            Debug.Log("[ARYK] Материалы и конфиг готовы");
            try
            {
                cfg.font = CreateFont();
                Debug.Log(cfg.font ? $"[ARYK] Шрифт: {AssetDatabase.GetAssetPath(cfg.font)}" : "[ARYK] Шрифт не создан — будет шрифт TMP по умолчанию");
            }
            catch (Exception e)
            {
                Debug.LogWarning("[ARYK] Не удалось создать шрифт (сцена всё равно будет собрана): " + e.Message);
            }
            EditorUtility.SetDirty(cfg);
            AssetDatabase.SaveAssets();

            // ---------- сцена ----------
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var lightGo = new GameObject("Sun");
            var light = lightGo.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.2f;
            light.shadows = LightShadows.None;
            lightGo.transform.rotation = Quaternion.Euler(48, 200, 0);

            var rigGo = new GameObject("XR Rig");
            rigGo.AddComponent<ArykRig>();
            var camGo = new GameObject("Main Camera") { tag = "MainCamera" };
            camGo.transform.SetParent(rigGo.transform, false);
            camGo.transform.localPosition = new Vector3(0, 1.6f, 0);
            var cam = camGo.AddComponent<Camera>();
            cam.nearClipPlane = 0.05f;
            cam.farClipPlane = 140000f;
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.62f, 0.72f, 0.84f);
            camGo.AddComponent<AudioListener>();

            var appGo = new GameObject("ARYK.AI App");
            var app = appGo.AddComponent<ArykVRApp>();
            app.Config = cfg;
            app.cesiumRoot = CreateCesiumRoot(cfg);

            RenderSettings.fog = false;
            RenderSettings.skybox = null;
            RenderSettings.ambientMode = AmbientMode.Flat;

            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
            Debug.Log($"[ARYK] Сцена собрана: {ScenePath}. Нажмите Play (без очков — режим мыши), или запустите SteamVR и Play.");
        }

        static GameObject CreateCesiumRoot(ArykConfig cfg)
        {
#if ARYK_CESIUM
            var root = new GameObject("Cesium (спутник + 3D-здания)") { layer = GeoMap.MapLayer };
            var geo = root.AddComponent<CesiumGeoreference>();
            geo.SetOriginLongitudeLatitudeHeight(cfg.originLongitude, cfg.originLatitude, cfg.cesiumOriginHeight);

            var terrainGo = new GameObject("Cesium World Terrain + Bing Aerial") { layer = GeoMap.MapLayer };
            terrainGo.transform.SetParent(root.transform, false);
            var terrain = terrainGo.AddComponent<Cesium3DTileset>();
            terrain.ionAssetID = 1;
            terrain.createPhysicsMeshes = true;
            var overlay = terrainGo.AddComponent<CesiumIonRasterOverlay>();
            overlay.ionAssetID = 2;

            var bldGo = new GameObject("Cesium OSM Buildings") { layer = GeoMap.MapLayer };
            bldGo.transform.SetParent(root.transform, false);
            var bld = bldGo.AddComponent<Cesium3DTileset>();
            bld.ionAssetID = 96188;
            bld.createPhysicsMeshes = false;

            root.SetActive(false); // включается в режиме MapMode.Cesium
            return root;
#else
            return null;
#endif
        }

        static Material Mat(string name, string shaderName)
        {
            string path = $"{Gen}/{name}.mat";
            var shader = Shader.Find(shaderName);
            if (shader == null) throw new Exception($"Шейдер {shaderName} не найден");
            var m = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (m == null)
            {
                m = new Material(shader);
                AssetDatabase.CreateAsset(m, path);
            }
            else m.shader = shader;
            m.enableInstancing = true;
            EditorUtility.SetDirty(m);
            return m;
        }

        static void ConfigureGroundTexture()
        {
            string path = CityData + "/ground.png";
            if (AssetImporter.GetAtPath(path) is TextureImporter ti)
            {
                ti.textureType = TextureImporterType.Default;
                ti.maxTextureSize = 8192;
                ti.textureCompression = TextureImporterCompression.CompressedHQ;
                ti.mipmapEnabled = true;
                ti.anisoLevel = 8;
                ti.wrapMode = TextureWrapMode.Clamp;
                ti.sRGBTexture = true;
                ti.SaveAndReimport();
            }
        }

        static void ImportTmpEssentials()
        {
            if (AssetDatabase.FindAssets("t:TMP_Settings").Length > 0) return;
            var info = UnityEditor.PackageManager.PackageInfo.FindForAssetPath("Packages/com.unity.ugui");
            string dir = info != null ? info.resolvedPath : null;
            string pkg = dir != null ? Directory.GetFiles(dir, "TMP Essential Resources.unitypackage", SearchOption.AllDirectories).FirstOrDefault() : null;
            if (pkg == null)
            {
                Debug.LogWarning("[ARYK] TMP Essential Resources не найдены — Window → TextMeshPro → Import TMP Essential Resources");
                return;
            }
            UnityEditor.AssetPackage.Package.Import(pkg, false);
            AssetDatabase.Refresh();
        }

        const string Glyphs =
            "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя" +
            "ӘәҒғҚқҢңӨөҰұҮүҺһІі" +
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789" +
            " .,:;!?-–—_()[]{}«»\"'/\\|@#№%&*+=<>~^°·•…×±‹›●■►◄↑↓←→";

        static TMP_FontAsset CreateFont()
        {
            var existing = AssetDatabase.LoadAssetAtPath<TMP_FontAsset>(FontPath);
            if (existing != null) return existing;

            // Liberation Sans (OFL) содержит кириллицу и казахские буквы. Берём свою копию в ArykVR/Fonts:
            // у копии из TMP Essentials устаревший .meta (TrueTypeFontImporter v2), и она может не загрузиться.
            const string ownFont = Root + "/Fonts/ArykSans.ttf";
            const string tmpFont = "Assets/TextMesh Pro/Fonts/LiberationSans.ttf";
            if (!File.Exists(ownFont) && File.Exists(tmpFont))
            {
                EnsureFolder(Root + "/Fonts");
                File.Copy(tmpFont, ownFont);
            }
            AssetDatabase.ImportAsset(ownFont, ImportAssetOptions.ForceSynchronousImport);
            var font = AssetDatabase.LoadAssetAtPath<Font>(ownFont);
            if (font == null)
            {
                Debug.LogWarning($"[ARYK] Шрифт {ownFont} не загрузился — будет шрифт TMP по умолчанию (кириллица может не отображаться).");
                return null;
            }
            var fa = TMP_FontAsset.CreateFontAsset(font, 72, 8, GlyphRenderMode.SDFAA, 2048, 2048, AtlasPopulationMode.Dynamic, true);
            fa.name = "ArykFont SDF";
            AssetDatabase.CreateAsset(fa, FontPath);
            fa.TryAddCharacters(Glyphs, out _);
            foreach (var tex in fa.atlasTextures)
            {
                if (tex == null) continue;
                tex.name = "ArykFont Atlas";
                AssetDatabase.AddObjectToAsset(tex, fa);
            }
            fa.material.name = "ArykFont Material";
            AssetDatabase.AddObjectToAsset(fa.material, fa);
            EditorUtility.SetDirty(fa);
            AssetDatabase.SaveAssets();
            return fa;
        }

        static void EnsureFolder(string path)
        {
            if (AssetDatabase.IsValidFolder(path)) return;
            string parent = Path.GetDirectoryName(path)?.Replace('\\', '/');
            if (!string.IsNullOrEmpty(parent)) EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(path));
        }

        // ====================================================================
        [MenuItem("ARYK.AI/3. Собрать Windows-приложение (.exe)", priority = 3)]
        public static void BuildPlayer()
        {
            string outDir = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "Build"));
            Directory.CreateDirectory(outDir);
            var opts = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = Path.Combine(outDir, "ARYK_VR.exe"),
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.None,
            };
            var report = BuildPipeline.BuildPlayer(opts);
            if (report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded)
                throw new Exception($"[ARYK] Сборка не удалась: {report.summary.result}, ошибок: {report.summary.totalErrors}");

            string cfgPath = Path.Combine(outDir, "aryk_vr_config.json");
            if (!File.Exists(cfgPath))
                File.WriteAllText(cfgPath, "{\n  \"apiBaseUrl\": \"http://127.0.0.1:8000\",\n  \"pollSeconds\": 15,\n  \"mapMode\": \"offline\",\n  \"forceDesktop\": false\n}\n");
            Debug.Log($"[ARYK] Готово: {opts.locationPathName} ({report.summary.totalSize / (1024 * 1024)} МБ)");
        }

        [MenuItem("ARYK.AI/Открыть VR-сцену", priority = 20)]
        public static void OpenScene() => EditorSceneManager.OpenScene(ScenePath);

        // ---------- batch ----------
        public static void BatchSetupAll()
        {
            ConfigureProject();
            BuildScene();
        }

        public static void BatchBuild()
        {
            ConfigureProject();
            BuildScene();
            BuildPlayer();
        }
    }
}
