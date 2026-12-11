---
name: unity-materials
description: Unity materials and lighting by render pipeline — detecting Built-in / URP / HDRP, shader and property names for Standard, URP Lit and HDRP Lit (textures, keywords, surface type, mask-map packing), creating and editing materials in C#, assigning them with unity_modify_objects, fixing pink materials, Houdini roughness → Unity smoothness, and basic lighting (directional light, environment, reflection probes, baking, volumes / post-processing). Load before creating or changing materials, shaders or lights.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity materials and lighting

## Rules
- First `unity_get_editor_state` → `render_pipeline` (`Built-in`, `URP`, `HDRP`). Shaders, property names, keywords and lighting setup all differ per pipeline; never mix them.
- Read before writing: `unity_get_asset(path="Assets/.../X.mat")` → `material.shader`, `keywords`, `properties` (every visible property with its current value — the exact names to use).
- Check every visual change with `unity_capture_view` (scene view framing the object, or `source="camera"` for the game view with post-processing).
- Pipeline package versions: 2022.3 ships URP / HDRP 14; Unity 6 ships URP / HDRP 17. Property names below are stable across both; when a name or class is not found, check with `unity_api_search` / the material's `properties` instead of guessing.

## Shaders and properties

| | Built-in `Standard` | URP `Universal Render Pipeline/Lit` | HDRP `HDRP/Lit` |
|---|---|---|---|
| Base colour | `_Color` | `_BaseColor` | `_BaseColor` |
| Albedo map | `_MainTex` | `_BaseMap` | `_BaseColorMap` |
| Metallic | `_Metallic` | `_Metallic` | `_Metallic` (with mask map: `_MetallicRemapMin/Max`) |
| Smoothness | `_Glossiness` | `_Smoothness` | `_Smoothness` (with mask map: `_SmoothnessRemapMin/Max`) |
| Metal / smooth map | `_MetallicGlossMap` (R metal, A smooth) | `_MetallicGlossMap` (R metal, A smooth) | `_MaskMap` (R metal, G AO, B detail mask, A smooth) |
| Normal map / strength | `_BumpMap` / `_BumpScale` | `_BumpMap` / `_BumpScale` | `_NormalMap` / `_NormalScale` |
| Occlusion | `_OcclusionMap` (G) / `_OcclusionStrength` | `_OcclusionMap` (G) / `_OcclusionStrength` | in `_MaskMap` G |
| Emission | `_EmissionColor` (HDR), `_EmissionMap` | `_EmissionColor` (HDR), `_EmissionMap` | `_EmissiveColor` (HDR), `_EmissiveColorMap` |
| Height | `_ParallaxMap` / `_Parallax` | `_ParallaxMap` / `_Parallax` | `_HeightMap` |
| Alpha cut-off | `_Cutoff` | `_Cutoff` + `_AlphaClip` 1 | `_AlphaCutoff` + `_AlphaCutoffEnable` 1 |
| Keywords | `_NORMALMAP`, `_METALLICGLOSSMAP`, `_EMISSION`, `_PARALLAXMAP`, `_ALPHATEST_ON` / `_ALPHABLEND_ON` / `_ALPHAPREMULTIPLY_ON` | `_NORMALMAP`, `_METALLICSPECGLOSSMAP`, `_OCCLUSIONMAP`, `_EMISSION`, `_PARALLAXMAP`, `_ALPHATEST_ON`, `_SURFACE_TYPE_TRANSPARENT` | `_NORMALMAP`, `_MASKMAP`, `_EMISSIVE_COLOR_MAP`, `_HEIGHTMAP` |
| Surface | `_Mode` 0 Opaque, 1 Cutout, 2 Fade, 3 Transparent | `_Surface` 0 Opaque / 1 Transparent; `_Blend` 0 Alpha, 1 Premultiply, 2 Additive, 3 Multiply | `_SurfaceType` 0 Opaque / 1 Transparent; `_BlendMode` |

Other shaders: URP `Universal Render Pipeline/Unlit`, `.../Simple Lit`, `.../Complex Lit`, `.../Particles/Lit`; HDRP `HDRP/Unlit`, `HDRP/LayeredLit`; Built-in `Unlit/Texture`, `Standard (Specular setup)`. The pipeline's default material: `GraphicsSettings.currentRenderPipeline.defaultMaterial` (null in Built-in → `AssetDatabase.GetBuiltinExtraResource<Material>("Default-Material.mat")`).

## Keywords are not automatic
Setting a texture or a surface-type float from code does **not** run the material inspector, so keywords and render state stay stale (normal map ignored, transparency not applied). After changing textures or surface options in C#:
- enable / disable the matching keywords yourself (table above), and for transparency set render state too (recipe below);
- or let the pipeline's editor code rebuild them — URP: `UnityEditor.BaseShaderGUI.SetMaterialKeywords(mat)`; HDRP: `UnityEngine.Rendering.HighDefinition.HDMaterial.ValidateMaterial(mat)` or `UnityEditor.Rendering.HighDefinition.HDShaderUtils.ResetMaterialKeywords(mat)`. Accessibility of these differs by package version: confirm with `unity_api_search("SetMaterialKeywords")` / `unity_api_search("ResetMaterialKeywords")` before relying on them.
- Then `EditorUtility.SetDirty(mat)`; save with `AssetDatabase.SaveAssets()` or `unity_save`.
- Built-in emission also needs `mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.RealtimeEmissive` (or `BakedEmissive`) to light the scene; `EmissiveIsBlack` disables it.

## Recipe: create a PBR material for the active pipeline
```csharp
using UnityEngine.Rendering;
string folder = "Assets/Art/Rocks/Materials";
string rp = GraphicsSettings.currentRenderPipeline == null ? "Built-in"
    : GraphicsSettings.currentRenderPipeline.GetType().Name.Contains("Universal") ? "URP" : "HDRP";
Texture2D Tex(string p) => AssetDatabase.LoadAssetAtPath<Texture2D>(p);
var albedo = Tex("Assets/Art/Rocks/Rock_basecolor.png");
var normal = Tex("Assets/Art/Rocks/Rock_normal.png");      // imported as TextureImporterType.NormalMap
var packed = Tex("Assets/Art/Rocks/Rock_mask.png");        // linear; layout must match the pipeline (table)

if (!AssetDatabase.IsValidFolder(folder)) Directory.CreateDirectory(folder);
AssetDatabase.Refresh();
Material mat;
if (rp == "URP")
{
    mat = new Material(Shader.Find("Universal Render Pipeline/Lit"));
    mat.SetTexture("_BaseMap", albedo); mat.SetColor("_BaseColor", Color.white);
    mat.SetTexture("_BumpMap", normal); mat.EnableKeyword("_NORMALMAP");
    mat.SetTexture("_MetallicGlossMap", packed); mat.EnableKeyword("_METALLICSPECGLOSSMAP");
    mat.SetFloat("_Smoothness", 1f);        // multiplier on the map's alpha when a map is set
}
else if (rp == "HDRP")
{
    mat = new Material(Shader.Find("HDRP/Lit"));
    mat.SetTexture("_BaseColorMap", albedo); mat.SetColor("_BaseColor", Color.white);
    mat.SetTexture("_NormalMap", normal); mat.EnableKeyword("_NORMALMAP"); mat.EnableKeyword("_NORMALMAP_TANGENT_SPACE");
    mat.SetTexture("_MaskMap", packed); mat.EnableKeyword("_MASKMAP");
}
else
{
    mat = new Material(Shader.Find("Standard"));
    mat.SetTexture("_MainTex", albedo); mat.SetColor("_Color", Color.white);
    mat.SetTexture("_BumpMap", normal); mat.EnableKeyword("_NORMALMAP");
    mat.SetTexture("_MetallicGlossMap", packed); mat.EnableKeyword("_METALLICGLOSSMAP");
}
string path = AssetDatabase.GenerateUniqueAssetPath(folder + "/M_Rock.mat");
AssetDatabase.CreateAsset(mat, path);
AssetDatabase.SaveAssets();
return path;
```
`Shader.Find` returns null when the shader is not in the project (wrong pipeline) — check before `new Material`.

## Recipe: URP transparent (alpha blend)
```csharp
using UnityEngine.Rendering;
var mat = AssetDatabase.LoadAssetAtPath<Material>("Assets/Art/M_Glass.mat");
Undo.RecordObject(mat, "Make transparent");
mat.SetFloat("_Surface", 1f);
mat.SetFloat("_Blend", 0f);
mat.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
mat.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
mat.SetFloat("_ZWrite", 0f);
mat.SetOverrideTag("RenderType", "Transparent");
mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
mat.renderQueue = (int)RenderQueue.Transparent;
var c = mat.GetColor("_BaseColor"); c.a = 0.35f; mat.SetColor("_BaseColor", c);
EditorUtility.SetDirty(mat);
AssetDatabase.SaveAssets();
return mat.renderQueue;
```
Newer URP versions also have `_SrcBlendAlpha` / `_DstBlendAlpha`; compare with a transparent material made in the inspector (`unity_get_asset`) when results look wrong.

## Assigning materials
- To objects: `unity_modify_objects(objects=["Rock_01"], properties={"MeshRenderer": {"m_Materials": ["Assets/Art/Rocks/Materials/M_Rock.mat"]}})`. One entry per submesh, in submesh order; a single slot: `"m_Materials.Array.data[1]": "Assets/.../M_Moss.mat"`. Skinned meshes: `SkinnedMeshRenderer`.
- In C#: `renderer.sharedMaterials = mats;` (with `Undo.RecordObject(renderer, ...)`) — never `renderer.material` / `materials` in editor code (creates leaked instances).
- On a model asset: remap on the importer (`unity-import`) so every instance gets it.
- Per-instance colour tweaks without new materials: `MaterialPropertyBlock` (runtime code) — not saved in the scene from editor code; prefer material variants (`new Material(baseMat)` saved as an asset, or Material Variants in 2022.1+ via `mat.parent`).

## Pink / magenta materials
Pink = the shader failed or is not supported by the active pipeline (e.g. `Standard` in URP / HDRP, URP shaders in Built-in), or a Shader Graph failed to compile.
- Check: `unity_get_asset(material)` → `shader` (`Hidden/InternalErrorShader` = broken) and `unity_read_console(level="error")` for shader errors.
- Built-in → URP: Window > Rendering > Render Pipeline Converter (Material Upgrade) — a UI tool; ask the user to run it, or recreate the materials in C# by copying `_MainTex` → `_BaseMap`, `_Color` → `_BaseColor`, `_Glossiness` → `_Smoothness`, `_MetallicGlossMap`, `_BumpMap`, `_EmissionColor`, `_OcclusionMap` into a new `Universal Render Pipeline/Lit` material (`mat.shader = urpLit` then set the renamed properties; old property values do not carry over automatically).
- Built-in → HDRP: Edit > Rendering > Materials > Convert All Built-in Materials to HDRP (user action), or recreate with `HDRP/Lit` and rebuild the mask map.

## Channel packing from Houdini
- Unity uses **smoothness = 1 − roughness**. Houdini / Substance roughness maps must be inverted. Do it in Houdini COPs at export (preferred) or in C# below.
- Built-in / URP metallic map: R = metallic, A = smoothness (G, B unused). URP can instead read smoothness from albedo alpha (`_SmoothnessTextureChannel` 1).
- HDRP mask map: R metallic, G AO, B detail mask (white if unused), A smoothness.
- Packed maps must be imported with `sRGBTexture = false`.

```csharp
// Pack metallic (R) + inverted roughness into a URP / Built-in metallic-smoothness map. Sources need read/write or are read via Graphics.Blit.
Texture2D Readable(string p)
{
    var src = AssetDatabase.LoadAssetAtPath<Texture2D>(p);
    var rt = RenderTexture.GetTemporary(src.width, src.height, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.Linear);
    Graphics.Blit(src, rt);
    var prev = RenderTexture.active; RenderTexture.active = rt;
    var t = new Texture2D(src.width, src.height, TextureFormat.RGBA32, false, true);
    t.ReadPixels(new Rect(0, 0, src.width, src.height), 0, 0); t.Apply();
    RenderTexture.active = prev; RenderTexture.ReleaseTemporary(rt);
    return t;
}
var metal = Readable("Assets/Art/Rocks/Rock_metallic.png");
var rough = Readable("Assets/Art/Rocks/Rock_roughness.png");   // same size as metal
var m = metal.GetPixels(); var r = rough.GetPixels();
var o = new Color[m.Length];
for (int i = 0; i < m.Length; i++) o[i] = new Color(m[i].r, 0f, 0f, 1f - r[i].r);
var outTex = new Texture2D(metal.width, metal.height, TextureFormat.RGBA32, false, true);
outTex.SetPixels(o); outTex.Apply();
string outPath = "Assets/Art/Rocks/Rock_metalsmooth.png";
File.WriteAllBytes(outPath, outTex.EncodeToPNG());
AssetDatabase.ImportAsset(outPath);
var ti = (TextureImporter)AssetImporter.GetAtPath(outPath);
ti.sRGBTexture = false; ti.SaveAndReimport();
return outPath;
```
Source maps imported as sRGB are decoded by the blit; roughness / metallic sources should already be imported linear.

## Lighting basics
- Directional light (sun): `unity_create_object(name="Sun", components=["Light"], rotation=[50,-30,0], properties={"Light": {"m_Type": "Directional", "m_Intensity": 1}})`. HDRP intensities are physical (lux; direct sun ≈ 100000) — in 2022.3 HDRP they live on `HDAdditionalLightData`, in Unity 6 they moved to the `Light` component; read `unity_get_object(components=["*"])` before setting. URP / Built-in use ~1.
- Environment: `RenderSettings` in C# — `RenderSettings.skybox`, `ambientMode` (`AmbientMode.Skybox` / `Trilight` / `Flat`), `ambientLight`, `fog`, `sun`. HDRP ignores most of these: sky and fog come from Volume overrides (HDRI Sky, Physically Based Sky, Fog). After changing the skybox, `DynamicGI.UpdateEnvironment()`.
- Reflections: `ReflectionProbe` component (`m_Mode`: Baked / Realtime / Custom); baked probes update on lighting bake. HDRP uses its own reflection probe / planar probe.
- Realtime vs baked: lights `m_Lightmapping` (Realtime / Mixed / Baked); objects must be static (`unity_modify_objects(static=true)`) with lightmap UVs to receive baked light. Bake: `Lightmapping.BakeAsync()` (returns immediately; watch progress with `Lightmapping.isRunning` in later calls). Never call blocking `Lightmapping.Bake()` on big scenes. Ask before long bakes.
- URP / HDRP post-processing: a GameObject with `Volume` (`isGlobal = true`, `sharedProfile` = a `VolumeProfile` asset); add overrides in C#: `profile.Add<UnityEngine.Rendering.Universal.Bloom>(true)` (URP) / `UnityEngine.Rendering.HighDefinition.Exposure` etc. (HDRP), then `EditorUtility.SetDirty(profile)`. URP cameras also need `UniversalAdditionalCameraData.renderPostProcessing = true`. Built-in uses the Post Processing Stack v2 package (`PostProcessVolume` / `PostProcessLayer`).
- Unity 6 URP renders with Render Graph by default; custom `ScriptableRenderPass` code must implement `RecordRenderGraph` (old `Execute` path only runs in Compatibility Mode). Verify with `unity_api_describe("ScriptableRenderPass")` before writing render features.
- Capture with `unity_capture_view(source="camera")` to judge lighting and post-processing; the scene view may hide effects.
