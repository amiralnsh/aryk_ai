// Арыки и каналы: лента с «бегущими» бликами вдоль течения (uv.x — пройденное расстояние, м).
Shader "ArykVR/Flow"
{
    Properties
    {
        _Color ("Color", Color) = (1,1,1,1)
        _Speed ("Скорость течения", Float) = 6
        _Spacing ("Шаг бликов, м", Float) = 40
    }
    SubShader
    {
        Tags { "RenderType"="Transparent" "Queue"="Transparent-10" "IgnoreProjector"="True" }
        Blend SrcAlpha One
        ZWrite Off
        Cull Off
        Offset -2, -2
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_instancing
            #include "UnityCG.cginc"
            #include "ArykCommon.cginc"

            fixed4 _Color;
            float _Speed, _Spacing;

            struct appdata
            {
                float4 vertex : POSITION;
                fixed4 color : COLOR;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                fixed4 color : COLOR;
                float2 uv : TEXCOORD0;
                float fog : TEXCOORD1;
                UNITY_VERTEX_OUTPUT_STEREO
            };

            v2f vert(appdata v)
            {
                v2f o;
                UNITY_SETUP_INSTANCE_ID(v);
                UNITY_INITIALIZE_OUTPUT(v2f, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.pos = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = v.uv;
                o.fog = ArykFogFactor(mul(unity_ObjectToWorld, v.vertex).xyz);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float wave = frac(i.uv.x / _Spacing - _Time.y * _Speed / _Spacing);
                float pulse = 0.55 + 0.45 * smoothstep(0.0, 0.15, wave) * (1 - smoothstep(0.15, 0.6, wave));
                float edge = 1 - abs(i.uv.y * 2 - 1);          // ярче по центру ленты
                fixed4 c = i.color;
                c.a *= pulse * (0.45 + 0.55 * edge) * (1 - i.fog);
                return c;
            }
            ENDCG
        }
    }
}
