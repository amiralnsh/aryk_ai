// Земля города: растровая подложка из OSM (кварталы, парки, вода, дороги, арыки) + освещение по нормалям рельефа.
Shader "ArykVR/Ground"
{
    Properties
    {
        _MainTex ("Подложка", 2D) = "gray" {}
        _Brightness ("Яркость", Float) = 1.35
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry-10" }
        Cull Off
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_instancing
            #include "UnityCG.cginc"
            #include "ArykCommon.cginc"

            sampler2D _MainTex;
            float _Brightness;

            struct appdata
            {
                float4 vertex : POSITION;
                float3 normal : NORMAL;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 n : TEXCOORD1;
                float fog : TEXCOORD2;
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
                o.uv = v.uv;
                o.n = UnityObjectToWorldNormal(v.normal);
                o.fog = ArykFogFactor(w);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float3 n = normalize(i.n);
                float3 tex = tex2D(_MainTex, i.uv).rgb * _Brightness;
                float3 col = tex * ArykLight(n);
                // ночью дороги (светлые пиксели подложки) подсвечиваются как фонари
                float lum = dot(tex, float3(0.3, 0.5, 0.2));
                col += _ArykNight * smoothstep(0.45, 0.75, lum) * float3(1.0, 0.75, 0.4) * 0.6;
                return fixed4(ArykApplyFog(col, i.fog), 1);
            }
            ENDCG
        }
    }
}
