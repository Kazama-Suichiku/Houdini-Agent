---
name: unity-import
description: Importing files into a Unity project with unity_import_files and C# — FBX / OBJ models (glTF needs the glTFast package, USD the USD package), model_settings (scale, axis, materials, colliders, animation type), extracting materials, LODs via _LOD0 naming, texture import settings (sRGB vs linear, normal maps, max size, compression), batch reimport, and the Houdini → Unity workflow. Load when bringing files from disk (e.g. Houdini exports) into Unity.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity import

## Workflow (Houdini → Unity)
1. Houdini side: load the Houdini skill **game-engine-export** and export FBX, metres, Y up (one file per asset; LODs and collision named as below).
2. `unity_import_files(files=[abs paths], destination="Assets/Art/Rocks", model_settings={...})`.
3. Check the result: `unity_get_asset(path=...)` → `model_import`, `meshes` (vertices, triangles, submeshes, bounds), `materials`, `clips`; `unity_read_console(level="warning")` for importer warnings.
4. Place and look: `unity_create_object(asset="Assets/Art/Rocks/Rock.fbx", position=[0,0,0])`, `unity_get_object` → `bounds` (world size in metres), `unity_capture_view(frame=["Rock"])`.
5. Materials for the project's render pipeline: `unity-materials`.

## unity_import_files
- `files`: absolute paths on this machine — files or whole folders (copied recursively). `destination`: folder under `Assets` (default `Assets/Imported`, created if missing). Existing targets are skipped unless `overwrite=true` (the result lists `skipped`).
- The tool copies into the project, then refreshes the AssetDatabase synchronously; textures, audio etc. get default import settings.
- `model_settings` is applied, followed by a reimport, **only to model files passed directly in `files`** — not to models inside a copied folder. For folders, import first, then set importers in C# (batch recipe below).

| model_settings key | Effect (ModelImporter) |
|---|---|
| `global_scale` | `globalScale` multiplier (default 1) |
| `use_file_scale` | `useFileScale` = Inspector "Convert Units": converts the file's unit to metres (default true) |
| `bake_axis_conversion` | `bakeAxisConversion`: bake axis conversion into vertices instead of a root rotation |
| `import_materials` | true → `materialImportMode = ImportViaMaterialDescription`; false → `None` (renderers get the default material) |
| `extract_materials_to` | after reimport, extract embedded materials as editable `.mat` into this folder (empty string = `<model folder>/Materials`) |
| `generate_colliders` | `addCollider`: MeshCollider on every mesh |
| `read_write` | `isReadable`: keep a CPU copy of meshes (needed for runtime mesh access; doubles memory) |
| `import_animation` | `importAnimation` |
| `animation_type` | `None` / `Legacy` / `Generic` / `Human` |

Errors per file and key come back in `errors` (unknown keys too).

## Formats
| Format | Support |
|---|---|
| FBX | Built in. Preferred for Houdini exports (meshes, hierarchy, materials slots, skinning, blend shapes, animation, cameras, lights). |
| OBJ | Built in. Static meshes only; no hierarchy beyond groups, no animation. |
| glTF / GLB | **Not built in.** Needs the glTFast package (`com.unity.cloud.gltfast`). |
| USD (.usd/.usda/.usdc) | **Not built in.** Needs the USD package (`com.unity.formats.usd`, preview/experimental — check availability for this editor version). |
| Alembic (.abc) | Needs `com.unity.formats.alembic`. |
| Textures | PNG, TGA, JPG, PSD, TIF, EXR, HDR built in. |

Installing a package changes the user's project (`Packages/manifest.json`): ask first. Then in `unity_execute_csharp`: `UnityEditor.PackageManager.Client.Add("com.unity.cloud.gltfast"); return "requested";` — the request finishes after the call; follow with `unity_compile` (waits for the resulting compile / reload) and confirm with `unity_api_search("GltfImporter")` or `unity_read_console(level="error")`.

## Scale and axis
- Houdini works in metres; Unity is metres. Target result: an object that is 2 m tall in Houdini has `bounds.size.y ≈ 2` in `unity_get_object` after placing it.
- Start with defaults (`use_file_scale=true`, `global_scale=1`). If the placed object is 100× or 0.01× off, the file's unit metadata disagrees with the geometry: either fix the export (game-engine-export, units = metres) or compensate with `global_scale` (0.01 / 100) — do not scale the GameObject.
- `unity_get_asset` → `meshes[].bounds` are mesh-local (before any node transform inside the FBX); judge final size from the placed instance.
- Axis: a Y-up FBX needs nothing. Z-up sources show a -90° X rotation on the model root; set `bake_axis_conversion=true` to bake it into the vertices.
- Handedness is converted by the importer (X mirrored). Do not add extra flips.

## Materials from models
- Default: materials embedded in the model (read-only sub-assets). To edit them: `model_settings={"extract_materials_to": "Assets/Art/Rocks/Materials"}` → editable `.mat` files that the model now references.
- Embedded materials use the current pipeline's default lit shader, with base colour / textures taken from the FBX material description where possible. Expect to fix them up (`unity-materials`).
- Using your own materials: `import_materials=false`, then assign `.mat` files on the placed objects or prefab, or remap on the importer: `mi.AddRemap(new AssetImporter.SourceAssetIdentifier(typeof(Material), "rock_mat"), mat); mi.SaveAndReimport();`. `mi.SearchAndRemapMaterials(ModelImporterMaterialName.BasedOnMaterialName, ModelImporterMaterialSearch.Everywhere)` remaps by name to existing `.mat` files.
- Material slot names come from the FBX material names (Houdini: `shop_materialpath` / material assignment at export).

## LODs, colliders, hierarchy
- LODs: export meshes named `Rock_LOD0`, `Rock_LOD1`, `Rock_LOD2` under one parent node. The model importer then adds a `LODGroup` to that parent automatically. Adjust transitions on a prefab with `lodGroup.SetLODs(new[] { new LOD(0.5f, r0), new LOD(0.15f, r1), new LOD(0.02f, r2) })` (screen-relative heights, descending; `r0` = `Renderer[]`).
- Colliders: `generate_colliders=true` puts a MeshCollider on every mesh (render meshes — heavy). For gameplay prefer a separate simple collision mesh: export it as its own node, then on a prefab give it `MeshCollider` (`m_Convex: true` for rigidbodies) and remove its `MeshRenderer`, or add `BoxCollider` / `CapsuleCollider`. Unity has no `UCX_` convention.
- Each Houdini `name` / path piece becomes a child GameObject. Lightmap UVs: export a second UV set (`uv2`) or set `mi.generateSecondaryUV = true`.
- Large meshes: `mi.indexFormat = ModelImporterIndexFormat.Auto` (default) switches to 32-bit indices above 65,535 vertices.

## Animation
- `animation_type`: `None` (static props), `Generic` (any rig / transform animation; Houdini KineFX exports), `Human` (humanoid retargeting; needs a valid humanoid bone mapping — check `unity_read_console(level="warning")` for avatar errors), `Legacy` (old Animation component only).
- `unity_get_asset` → `clips` (name, length). Split one take into clips in C# via `mi.clipAnimations` (start from `mi.defaultClipAnimations`, set `firstFrame` / `lastFrame` / `loopTime`), then `mi.SaveAndReimport()`.
- Skinned meshes need bone weights in the FBX; Unity keeps 4 bones per vertex by default (`QualitySettings.skinWeights`).

## Textures
Import settings are not part of `unity_import_files`; set them in C# after import.

| Map | textureType | sRGBTexture | Notes |
|---|---|---|---|
| Base colour / albedo | `Default` | true | `alphaIsTransparency` only for cut-out / transparent alpha |
| Normal | `NormalMap` | (forced linear) | Unity expects OpenGL-style (+Y green) normals — same as Houdini. DirectX-style maps need the green channel flipped |
| Roughness, metallic, AO, height, masks (packed) | `Default` | **false** | Linear data. Unity uses smoothness = 1 − roughness (see `unity-materials`) |
| Emission | `Default` | true | |
| HDRI / environment | `Default` + `textureShape = TextureImporterShape.TextureCube` | — | EXR / HDR |

- `maxTextureSize` (default 2048; 4096 / 8192 for hero assets). `textureCompression`: `Compressed` (default), `CompressedHQ` (BC7 on desktop, better for normals / masks), `Uncompressed`.
- Per-platform overrides: `ti.SetPlatformTextureSettings(new TextureImporterPlatformSettings { name = "Standalone", overridden = true, maxTextureSize = 4096, format = TextureImporterFormat.BC7 });`
- Non-power-of-two textures still import; compression and mips work best with power-of-two sizes.
- Check with `unity_get_asset(path)` → `texture` (width, height, texture_type, srgb, max_size, compression).

## Recipe: batch-set importers (textures by suffix, models in a folder)
```csharp
string folder = "Assets/Art/Rocks";
int changed = 0;
AssetDatabase.StartAssetEditing();
try
{
    foreach (string guid in AssetDatabase.FindAssets("t:Texture2D t:Model", new[] { folder }))
    {
        string path = AssetDatabase.GUIDToAssetPath(guid);
        var importer = AssetImporter.GetAtPath(path);
        if (importer is TextureImporter ti)
        {
            string n = Path.GetFileNameWithoutExtension(path).ToLowerInvariant();
            if (n.EndsWith("_normal") || n.EndsWith("_n") || n.EndsWith("_nrm"))
                ti.textureType = TextureImporterType.NormalMap;
            else if (n.EndsWith("_roughness") || n.EndsWith("_metallic") || n.EndsWith("_ao") || n.EndsWith("_mask") || n.EndsWith("_height"))
                ti.sRGBTexture = false;
            ti.maxTextureSize = 4096;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
            ti.SaveAndReimport();
            changed++;
        }
        else if (importer is ModelImporter mi)
        {
            mi.globalScale = 1f;
            mi.useFileScale = true;
            mi.importAnimation = false;
            mi.animationType = ModelImporterAnimationType.None;
            mi.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
            mi.SaveAndReimport();
            changed++;
        }
    }
}
finally
{
    AssetDatabase.StopAssetEditing();     // the queued reimports run here, in one batch
}
return changed;
```
Keep batches to a few hundred assets per call; large texture sets can take minutes to compress.

## Reimport after a re-export
- Same file name and destination: `unity_import_files(files=[...], destination=<same>, overwrite=true)` — the file is replaced in place, GUID and `.meta` (import settings, material remaps) are kept, so scene references survive.
- Renamed nodes / material slots break overrides on placed instances and remaps; keep names stable between exports.
- Force a reimport without new files: `AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate)`.

## Pitfalls
- Do not copy files into `Assets` with file tools and skip the refresh; use `unity_import_files` or `AssetDatabase.Refresh()`.
- Do not import the same file into two folders to "try settings": duplicates are confusing; change importer settings and reimport instead.
- Pink objects after import = material shader not supported by the active pipeline (`unity-materials`).
- Missing faces / inside-out meshes usually come from mirrored transforms or negative scale in the export; fix in Houdini, not with negative scale in Unity.
