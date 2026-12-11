---
name: unity-shaders
description: Writing and debugging Unity shaders — ShaderLab structure, HLSL for URP (working unlit and simple lit templates with Core.hlsl / Lighting.hlsl, SRP Batcher via CBUFFER UnityPerMaterial, shadows, fog) and Built-in (vert/frag and surface shaders), HDRP note, Shader Graph (not creatable by tools; Custom Function nodes with .hlsl files, exposed properties, using graphs through materials), property attributes, keywords (shader_feature vs multi_compile), and checking with unity_shader_info (errors, pipeline compatibility, pink materials). Load before writing or fixing a shader; materials and lighting are in unity-materials.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity shaders

## Rules
- Pipeline first: `unity_get_editor_state` → `render_pipeline`. URP / HDRP ignore Built-in passes (`ForwardBase`, surface shaders) and show them **pink**; Built-in ignores SubShaders tagged `"RenderPipeline"="UniversalPipeline"`. Write for the active pipeline only.
- Inspect before writing: `unity_shader_info(shader="Universal Render Pipeline/Lit")` → property names, keywords, passes and LightModes to imitate.
- After every edit of a `.shader` / `.hlsl`: `unity_shader_info(action="errors", shader="Assets/.../X.shader", reimport=true)` → file, line, message per error (merged across graphics APIs). Fix until `errors` is 0, then look at it with a material on an object (`unity_capture_view`).
- `.hlsl` / `.cginc` includes are not shaders: errors in them surface on the shaders that include them.
- Materials, property tables for Standard / URP Lit / HDRP Lit, assigning materials: `unity-materials`.

## unity_shader_info
- `action="list"` (`scope` project / packages / project+packages / all, `filter`): per shader `errors`, `warnings`, `shader_graph`, and `pipeline` = `ok` or the reason it will render pink (compile error, Shader Graph import error, no SubShader for this pipeline, only Built-in lighting passes).
- `action="describe"`: properties (type, default, range, flags such as `MainTexture` / `HDR` / `HideInInspector`, attributes such as `Toggle(_USE_TINT)`), keywords (`global` = overridable by `Shader.EnableKeyword`), SubShaders (RenderPipeline / RenderType / Queue tags) and passes (name, LightMode), render queue.
- `action="errors"`: one shader, or every shader under Assets with messages. Shader Graph validation errors (missing Sub Graph, broken Custom Function) come from the importer log (`source: "import"`); the graph then imports as an error shader.

## ShaderLab skeleton
```
Shader "Custom/Name"                        // menu path in the material shader dropdown; Shader.Find uses it
{
    Properties { ... }                      // inspector-exposed values (material properties)
    SubShader                               // first one the pipeline + GPU supports is used
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" "RenderPipeline"="UniversalPipeline" }
        LOD 100
        Pass
        {
            Name "Forward"
            Tags { "LightMode"="UniversalForward" }
            Cull Back  ZWrite On  ZTest LEqual  Blend Off     // render state
            HLSLPROGRAM ... ENDHLSL
        }
    }
    FallBack Off                            // or a shader name for missing passes (Built-in: "Diffuse" gives shadows)
}
```
Transparent: `"Queue"="Transparent" "RenderType"="Transparent"`, `Blend SrcAlpha OneMinusSrcAlpha`, `ZWrite Off`.

## URP: unlit template (SRP Batcher compatible)
```hlsl
Shader "Custom/URP Unlit"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (1, 1, 1, 1)
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" "RenderPipeline"="UniversalPipeline" }
        Pass
        {
            Name "Unlit"
            Tags { "LightMode"="UniversalForward" }
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_fog
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            TEXTURE2D(_BaseMap);
            SAMPLER(sampler_BaseMap);

            // every material property except textures, in this exact block, in every pass → SRP Batcher compatible
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                half4 _BaseColor;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; UNITY_VERTEX_INPUT_INSTANCE_ID };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; float fogFactor : TEXCOORD1; };

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                UNITY_SETUP_INSTANCE_ID(IN);
                VertexPositionInputs pos = GetVertexPositionInputs(IN.positionOS.xyz);
                OUT.positionCS = pos.positionCS;
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fogFactor = ComputeFogFactor(pos.positionCS.z);
                return OUT;
            }

            half4 frag(Varyings IN) : SV_Target
            {
                half4 c = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv) * _BaseColor;
                c.rgb = MixFog(c.rgb, IN.fogFactor);
                return c;
            }
            ENDHLSL
        }
    }
}
```

## URP: simple lit template (main light + shadows, additional lights, ambient)
```hlsl
Shader "Custom/URP Simple Lit"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (1, 1, 1, 1)
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" "RenderPipeline"="UniversalPipeline" }
        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode"="UniversalForward" }
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma multi_compile_fog
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            TEXTURE2D(_BaseMap);
            SAMPLER(sampler_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                half4 _BaseColor;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float2 uv : TEXCOORD0; };
            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS : TEXCOORD1;
                float2 uv : TEXCOORD2;
                float fogFactor : TEXCOORD3;
            };

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                VertexPositionInputs pos = GetVertexPositionInputs(IN.positionOS.xyz);
                OUT.positionCS = pos.positionCS;
                OUT.positionWS = pos.positionWS;
                OUT.normalWS = GetVertexNormalInputs(IN.normalOS).normalWS;
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fogFactor = ComputeFogFactor(pos.positionCS.z);
                return OUT;
            }

            half4 frag(Varyings IN) : SV_Target
            {
                half3 albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv).rgb * _BaseColor.rgb;
                float3 n = normalize(IN.normalWS);
                Light main = GetMainLight(TransformWorldToShadowCoord(IN.positionWS));
                half3 color = albedo * SampleSH(n);                                     // ambient / light probes
                color += albedo * main.color * saturate(dot(n, main.direction)) * main.distanceAttenuation * main.shadowAttenuation;
            #ifdef _ADDITIONAL_LIGHTS
                uint count = GetAdditionalLightsCount();
                for (uint i = 0; i < count; i++)
                {
                    Light l = GetAdditionalLight(i, IN.positionWS);
                    color += albedo * l.color * saturate(dot(n, l.direction)) * l.distanceAttenuation * l.shadowAttenuation;
                }
            #endif
                color = MixFog(color, IN.fogFactor);
                return half4(color, 1);
            }
            ENDHLSL
        }
        // shadows cast by this object; UsePass is simplest but makes the shader SRP-Batcher incompatible
        // (copy URP's ShadowCasterPass.hlsl pass with your own CBUFFER instead when batching matters)
        UsePass "Universal Render Pipeline/Lit/ShadowCaster"
    }
}
```
- Forward+ renderer (URP 14 option, common in Unity 6 templates): the plain `for` over additional lights misses lights; use URP's `LIGHT_LOOP_BEGIN(count) … LIGHT_LOOP_END` with an `InputData` (see `Lighting.hlsl`), plus `#pragma multi_compile _ _FORWARD_PLUS` (URP 14–17.0) or `_CLUSTER_LIGHT_LOOP` (URP 17.1+). Check the renderer asset's rendering path first.
- Depth prepass / SSAO / decals need `DepthOnly` and `DepthNormals` passes (copy from URP Lit's `describe` output: LightModes `DepthOnly`, `DepthNormals`).
- Space helpers: `TransformObjectToWorld`, `TransformWorldToHClip`, `GetWorldSpaceViewDir`, `_Time.y`, `_ScreenParams`, `GetNormalizedScreenSpaceUV`. Normal maps: `UnpackNormalScale(SAMPLE_TEXTURE2D(...), scale)` with a tangent-to-world matrix from `GetVertexNormalInputs(normalOS, tangentOS)`.
- Unity 6 URP: same ShaderLibrary includes; the templates compile unchanged.

## Built-in pipeline
```hlsl
Shader "Custom/Builtin Unlit"
{
    Properties { [MainTexture] _MainTex ("Texture", 2D) = "white" {}  [HDR] _Tint ("Tint", Color) = (1,1,1,1) }
    SubShader
    {
        Tags { "RenderType"="Opaque" }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_fog
            #include "UnityCG.cginc"
            sampler2D _MainTex; float4 _MainTex_ST; float4 _Tint;
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; UNITY_FOG_COORDS(1) };
            v2f vert(appdata_base v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = TRANSFORM_TEX(v.texcoord, _MainTex); UNITY_TRANSFER_FOG(o, o.pos); return o; }
            fixed4 frag(v2f i) : SV_Target { fixed4 c = tex2D(_MainTex, i.uv) * _Tint; UNITY_APPLY_FOG(i.fogCoord, c); return c; }
            ENDCG
        }
    }
    FallBack "Diffuse"
}
```
Lit in Built-in: surface shaders (`#pragma surface surf Standard fullforwardshadows`, `struct Input { float2 uv_MainTex; }`, `void surf(Input IN, inout SurfaceOutputStandard o)`) generate all lighting passes. Surface shaders do not work in URP / HDRP.

## HDRP
Hand-written HDRP shaders need many passes and HDRP's include structure; author HDRP materials with **Shader Graph** (HDRP targets) or the stock `HDRP/Lit` + its options. If code is needed, put it in a Custom Function node.

## Shader Graph
- Creating or editing graph *nodes* is not automatable with these tools (the `.shadergraph` JSON format is internal). Ask the user to create the graph (Project window → Create → Shader Graph → URP / HDRP / Built-In → Lit / Unlit Shader Graph) or to edit it; then you can inspect it (`unity_shader_info(shader="Assets/.../X.shadergraph")`), create materials from it, and write the code it calls.
- **Custom Function node** (Type = File): the agent writes the `.hlsl`; the node's Name must match the function name without the precision suffix.
```hlsl
// Assets/Shaders/Include/Stripes.hlsl
#ifndef STRIPES_INCLUDED
#define STRIPES_INCLUDED
void Stripes_float(float2 UV, float Frequency, float Sharpness, out float Out)
{
    float s = sin(UV.x * Frequency * 6.2831853);
    Out = saturate(s * Sharpness * 0.5 + 0.5);
}
void Stripes_half(half2 UV, half Frequency, half Sharpness, out half Out)
{
    half s = sin(UV.x * Frequency * 6.2831853);
    Out = saturate(s * Sharpness * 0.5 + 0.5);
}
#endif
```
  Inputs / outputs on the node must match the parameter list (types and order); `out` parameters become outputs. Errors show as `unity_shader_info(action="errors")` on the graph (`reimport=true` after editing the .hlsl).
- **Exposed properties**: Blackboard properties with "Exposed" on become material properties; their **Reference** (e.g. `_BaseColor`) is the name for `material.SetColor`. Read them with `describe`.
- Using a graph: the shader name is `Shader Graphs/<GraphName>` unless the graph sets a path → `new Material(Shader.Find("Shader Graphs/Stripes"))` or `AssetDatabase.LoadAssetAtPath<Shader>("Assets/.../Stripes.shadergraph")`; save the material with `AssetDatabase.CreateAsset` and assign it (`unity-materials`).
- Sub Graphs (`.shadersubgraph`) must exist in the project; a missing one turns the graph into an error shader (import error).
- A graph renders only in pipelines it has a Target for (Graph Settings → Targets: Universal, HDRP, Built-In).

## Property attributes
`[MainTexture]` / `[MainColor]` (what `material.mainTexture` / `.color` use), `[HDR]` (colour > 1 for emission), `[NoScaleOffset]`, `[Normal]` (expects a normal map), `[Gamma]`, `[PerRendererData]`, `[HideInInspector]`, `[Toggle(KEYWORD)]` / `[ToggleOff(KEYWORD)]` (float that switches a keyword), `[KeywordEnum(Low, Mid, High)]` (keywords `_PROPNAME_LOW` …), `[Enum(UnityEngine.Rendering.CullMode)] _Cull` + `Cull [_Cull]` in the pass, `[IntRange]`, `[PowerSlider(3.0)]`, `[Header(Title)]`, `[Space(10)]`. Property types: `Float`, `Int` / `Integer`, `Range(min, max)`, `Color`, `Vector`, `2D`, `3D`, `Cube`, `2DArray`.

## Keywords and variants
- `#pragma shader_feature_local _USE_TINT` — material toggles; variants that no material in the build uses are **stripped**. Use for per-material options.
- `#pragma multi_compile_local _ _QUALITY_HIGH` / `multi_compile` — every variant is always built. Use for options switched at runtime by script (`Shader.EnableKeyword` globally, `material.EnableKeyword` per material) — otherwise the build lacks the variant and renders pink or falls back.
- `_local` keywords don't count toward the global keyword limit; prefer them. `_fragment` / `_vertex` suffixes compile the keyword into one stage only.
- Every `multi_compile` line multiplies variant count: 3 × 2 × 2 lines = 12 variants per pass. Keep them few; long build steps "Compiling shader variants" in the build report mean too many.
- In C#: `material.EnableKeyword("_USE_TINT")` (or `material.SetKeyword(new LocalKeyword(shader, "_USE_TINT"), true)`), and set the matching float so the inspector agrees.

## Debugging
- **Pink**: compile error (`errors`), wrong pipeline (`pipeline` in `list` / `describe`), Shader Graph import error, or a variant missing from the build (multi_compile vs shader_feature). Magenta only in the build → variant stripping or graphics API.
- **Black**: lighting passes missing / wrong LightMode for the pipeline, normals not normalized, light loop wrong for Forward+.
- **Not batching**: SRP Batcher needs all non-texture material properties in one `CBUFFER_START(UnityPerMaterial)` that is identical in every pass; built-in engine properties come from `UnityPerDraw` (included by Core.hlsl).
- Runtime-only errors (variants compiled when first used): `unity_read_console(level="error")` after looking at the object in the scene / Play mode.
- Precision: use `half` for colours, `float` for positions / UVs on large worlds; mobile GPUs honour `half`.
