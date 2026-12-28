#ifndef ARYK_COMMON_INCLUDED
#define ARYK_COMMON_INCLUDED

// Глобальные параметры задаёт ArykEnvironment.Apply() (C#)
float4 _ArykSunDir;        // направление НА солнце
float4 _ArykSunColor;
float4 _ArykAmbientSky;
float4 _ArykAmbientGround;
float4 _ArykFogColor;
float4 _ArykFogParams;     // x — плотность, y — расстояние начала
float _ArykNight;
float _ArykBaseElevation;  // м н.у.м. для мировой Y = 0

float3 ArykLight(float3 n)
{
    float d = saturate(dot(n, normalize(_ArykSunDir.xyz)));
    float hemi = n.y * 0.5 + 0.5;
    return _ArykSunColor.rgb * d + lerp(_ArykAmbientGround.rgb, _ArykAmbientSky.rgb, hemi);
}

// фактор тумана считается в вершинном шейдере (там корректен глаз в single-pass instanced)
float ArykFogFactor(float3 worldPos)
{
    float dist = distance(worldPos, _WorldSpaceCameraPos);
    return saturate(1.0 - exp(-max(0.0, dist - _ArykFogParams.y) * _ArykFogParams.x));
}

float3 ArykApplyFog(float3 col, float fog)
{
    return lerp(col, _ArykFogColor.rgb, fog);
}

float ArykHash(float2 p)
{
    return frac(sin(dot(p, float2(127.1, 311.7))) * 43758.5453);
}

#endif
