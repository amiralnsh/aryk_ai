// Здания: цвет из вершин, плоское затенение по производным (нормали не хранятся), AO у земли,
// ночью — процедурные светящиеся окна.
Shader "ArykVR/City"
{
    Properties
    {
        _Tint ("Tint", Color) = (1,1,1,1)
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" }
        Cull Off
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_instancing
            #include "UnityCG.cginc"
            #include "ArykCommon.cginc"

            fixed4 _Tint;

            struct appdata
            {
                float4 vertex : POSITION;
                fixed4 color : COLOR;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                fixed4 color : COLOR;
                float3 wpos : TEXCOORD0;
                float3 viewDir : TEXCOORD1;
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
                o.wpos = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.viewDir = _WorldSpaceCameraPos - o.wpos;
                o.fog = ArykFogFactor(o.wpos);
                o.color = v.color * _Tint;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float3 n = normalize(cross(ddy(i.wpos), ddx(i.wpos)));
                if (dot(n, i.viewDir) < 0) n = -n;
                float roof = step(0.7, n.y);
                float3 base = i.color.rgb * lerp(1.0, 1.22, roof);
                float ao = lerp(0.55, 1.0, saturate(i.color.a * 1.4));
                float3 col = base * ArykLight(n) * ao;

                // окна ночью
                if (_ArykNight > 0.5 && roof < 0.5)
                {
                    float along = abs(n.x) > abs(n.z) ? i.wpos.z : i.wpos.x;
                    float fy = frac(i.wpos.y / 3.2);
                    float fx = frac(along / 3.6);
                    float win = step(0.32, fy) * step(fy, 0.78) * step(0.22, fx) * step(fx, 0.78);
                    float2 cell = float2(floor(along / 3.6), floor(i.wpos.y / 3.2));
                    float lit = step(0.55, ArykHash(cell));
                    col += win * lit * float3(1.0, 0.78, 0.45) * 0.9 * saturate(i.color.a * 3 - 0.1);
                }
                return fixed4(ArykApplyFog(col, i.fog), 1);
            }
            ENDCG
        }
    }
}
