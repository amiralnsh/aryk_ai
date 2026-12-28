// Фоновый рельеф (предгорья и хребет Заилийского Алатау): цвет по высоте и крутизне, снежные шапки.
Shader "ArykVR/OuterTerrain"
{
    Properties
    {
        _Low ("Равнина", Color) = (0.22, 0.25, 0.2, 1)
        _Forest ("Лес", Color) = (0.13, 0.24, 0.16, 1)
        _Rock ("Скалы", Color) = (0.38, 0.36, 0.35, 1)
        _Snow ("Снег", Color) = (0.95, 0.97, 1.0, 1)
        _SnowLine ("Снеговая линия, м н.у.м.", Float) = 3300
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry-20" }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_instancing
            #include "UnityCG.cginc"
            #include "ArykCommon.cginc"

            fixed4 _Low, _Forest, _Rock, _Snow;
            float _SnowLine;

            struct appdata
            {
                float4 vertex : POSITION;
                float3 normal : NORMAL;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                float3 n : TEXCOORD0;
                float elev : TEXCOORD1;
                float fog : TEXCOORD2;
                float2 xz : TEXCOORD3;
                UNITY_VERTEX_OUTPUT_STEREO
            };

            v2f vert(appdata v)
            {
                v2f o;
                UNITY_SETUP_INSTANCE_ID(v);
                UNITY_INITIALIZE_OUTPUT(v2f, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.pos = UnityObjectToClipPos(v.vertex);
                float3 w = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.n = UnityObjectToWorldNormal(v.normal);
                o.elev = w.y + _ArykBaseElevation;
                o.fog = ArykFogFactor(w) * 0.85;
                o.xz = w.xz;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float3 n = normalize(i.n);
                float slope = 1 - n.y;
                float noise = ArykHash(floor(i.xz / 180.0)) * 160.0;
                float e = i.elev + noise;
                float3 c = lerp(_Low.rgb, _Forest.rgb, smoothstep(1200, 1700, e));
                c = lerp(c, _Rock.rgb, saturate(smoothstep(2400, 3000, e) + smoothstep(0.35, 0.6, slope) * step(1500, e)));
                c = lerp(c, _Snow.rgb, smoothstep(_SnowLine - 150, _SnowLine + 150, e) * (1 - smoothstep(0.55, 0.8, slope)));
                float3 col = c * ArykLight(n);
                return fixed4(ArykApplyFog(col, i.fog), 1);
            }
            ENDCG
        }
    }
}
