---
name: unity-lighting
description: Unity lighting and baking with unity_lighting and unity_post_processing — realtime vs mixed vs baked lights, GI static flags and lightmap UVs, LightingSettings assets, Progressive GPU / CPU bakes (async, progress, cancel), light probes and reflection probes, environment (skybox, ambient, fog, reflections), per-pipeline differences (Built-in / URP / HDRP physical units, Volume post-processing vs Post Processing Stack v2), and verification with captures. Load before setting up lights, baking or post-processing.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity lighting, baking and post-processing

Start with `unity_lighting(action="describe")`: render pipeline, environment, lights by mode, LightingSettings, bake state, probes, and how many renderers are ContributeGI-static (plus how many of those lack lightmap UVs). Its `notes` list the usual problems. Judge results with `unity_capture_view(source="camera")` — the game view includes post-processing; the scene view capture may not.

## Light modes
| Mode (`Light.lightmapBakeType`) | Direct light | Indirect (bounce) | Shadows | Use |
|---|---|---|---|---|
| Realtime | per frame | only with Realtime GI (Enlighten) or none | realtime | moving / animated lights, fully dynamic scenes |
| Mixed | per frame for dynamic objects; baked for static depending on mixed mode | baked | Shadowmask: baked static shadows + realtime dynamic; Subtractive: cheapest; Baked Indirect: realtime shadows | sun in most games |
| Baked | baked into lightmaps / probes only | baked | baked only (dynamic objects get no direct light from it except via probes) | fill, practical and area lights |

Set with `unity_modify_objects(properties={"Light": {"m_Lightmapping": "Mixed"}})` (or `"Baked"`, `"Realtime"`). Mixed lighting mode lives in LightingSettings (`mixedBakeMode`: `IndirectOnly`, `Shadowmask`, `Subtractive`). Area lights are bake-only in Built-in / URP.

## What gets lightmaps
- Only renderers with **ContributeGI** static flag (`set_static`, default flags ContributeGI + ReflectionProbeStatic, children included). Non-static / moving objects are lit by **light probes**.
- `receive_gi`: `Lightmaps` (default) or `LightProbes` (small / thin static props: contribute bounce but sample probes — saves lightmap space). `scale_in_lightmap` scales a renderer's texel density.
- **Lightmap UVs** (UV2): models need non-overlapping UV2. Houdini: create a UV set and export it as the second UV channel, or let Unity generate it: `set_static(objects=[...], generate_lightmap_uvs=true)` turns on the model importer's Generate Lightmap UVs and reimports. `describe → gi_static.lightmapped_without_uv2` counts offenders (they bake with overlapping / garbage results).
- Terrains contribute too when static; their lightmap resolution follows the terrain size.

## LightingSettings and bakes
- A scene's bake parameters are a LightingSettings asset (`.lighting`). `settings(create=true)` makes `<scene>_Lighting.lighting` and assigns it; `asset=` assigns an existing one (several scenes can share one).
- `preset="preview"` (GPU, 10 texels/m, few samples, fast) and `preset="production"` (40 texels/m, 1024 indirect samples, AO); `values={...}` overrides any LightingSettings property: `bakedGI`, `realtimeGI`, `lightmapper` (`ProgressiveGPU` / `ProgressiveCPU`), `lightmapResolution` (texels per metre), `lightmapMaxSize`, `lightmapPadding`, `maxBounces`, `directSampleCount`, `indirectSampleCount`, `environmentSampleCount`, `directionalityMode` (`NonDirectional` / `CombinedDirectional`), `mixedBakeMode`, `ao`, `aoMaxDistance`, `filteringMode`, `lightmapCompression`, `indirectScale`, `albedoBoost`.
- Progressive **GPU** is 5–20× faster; it falls back to CPU when the GPU lacks memory (a console warning). Lightmap memory ≈ area × resolution²: start with 5–15 texels/m for big outdoor scenes, 20–40 for interiors.
- `bake` requires the scene to be **saved** (results go to a folder named after the scene: `LightingData.asset`, lightmap EXRs, reflection probe cubemaps). It starts `Lightmapping.BakeAsync` and by default waits with progress until done; `wait=false` returns at once (then `bake_status`, `cancel`). Stopping the agent cancels the bake. `clear` removes baked data from the scenes (files stay on disk). Ask the user before long production bakes.
- After a bake check `bake_status`: `completed`, `lightmaps` count / size, `baked_light_probes`. Then capture the camera view.
- `autoGenerate` (Auto Generate lighting) re-bakes on every change — keep it off for agent-driven edits.

## Probes
- **Light probes**: `add_light_probes(bounds_of=["Level"], spacing=2, height=3, layers=2)` builds a grid over the objects' bounds (or `center` + `size`, or exact `counts`). Denser where light changes (doorways, shadow edges) and where dynamic objects move; no need inside walls. Max `max_probes` (default 2000) guards against huge grids. Probes are evaluated during the bake.
- **Reflection probes**: `add_reflection_probe(bounds_of=["Room"], mode="Baked", resolution=128)` sizes the box to the bounds (+ `padding`) with box projection on (correct parallax for rooms). Baked probes capture static objects (`ReflectionProbeStatic`) at bake time or with `bake_reflection_probes`; `Realtime` probes re-render at runtime (`refresh_mode`, costly). Overlapping probes blend by `importance` and `blend_distance`. Outdoors one large probe (or the skybox) is often enough.
- Unity 6 adds Adaptive Probe Volumes (URP / HDRP); this tool places classic Light Probe Groups, which work in every pipeline.

## Environment
- `set_environment(skybox="procedural", skybox_properties={"_SunSize": 0.04, "_AtmosphereThickness": 1.1, "_Exposure": 1.2}, ambient_mode="Skybox", sun="Sun")`. `skybox` also accepts a material path, `default`, `none`, `panoramic` / `cubemap` / `6sided` (new material at `skybox_path` — then set its texture via `skybox_properties`, e.g. `{"_MainTex": "Assets/HDRI/sky.exr"}` for panoramic, `{"_Tex": ...}` for cubemap).
- Ambient: `Skybox` (from the sky, best with GI), `Trilight` (`ambient_sky` / `ambient_equator` / `ambient_ground`), `Flat` (`ambient_color`); `ambient_intensity`.
- Fog: `fog=true`, `fog_mode` (`Linear` with `fog_start` / `fog_end`, `Exponential` / `ExponentialSquared` with `fog_density`), `fog_color`. URP supports these; HDRP uses its Fog Volume override.
- Reflections: `reflection_mode` (`Skybox` / `Custom` + `custom_reflection` cubemap), `reflection_intensity`, `reflection_bounces`, `reflection_resolution`.
- The ambient probe / skybox reflection update after changes; baked GI only updates on the next bake.

## Per pipeline
| | Built-in | URP | HDRP |
|---|---|---|---|
| Light intensity | arbitrary (sun ≈ 1–1.5) | arbitrary (sun ≈ 1–3) | **physical**: lux for directional (sun 100000, overcast 10000), lumen / candela / EV for punctual; exposure via Volume |
| Sky / fog / ambient | RenderSettings (this tool) | RenderSettings (this tool) | Volume overrides: Visual Environment, HDRI Sky / Physically Based Sky, Fog, Exposure (unity_post_processing) |
| Post-processing | Post Processing Stack v2 package (`PostProcessLayer` on the camera + `PostProcessVolume`) — not covered by unity_post_processing; use C# | Volume + overrides; camera needs Post Processing on (the tool turns it on for Camera.main) | Volume + overrides (on by default) |
| Realtime GI (Enlighten) | yes | yes (URP 12+) | yes |
| Shadow distance | Quality settings | URP asset (`shadowDistance`) | Volume (Shadows override) |
In HDRP 2022.3 light intensity / units live on `HDAdditionalLightData`; in Unity 6 on the `Light` component (`lightUnit`, `intensity`). Read `unity_get_object(components=["*"])` before writing.

## Volume post-processing (URP / HDRP)
`unity_post_processing` exists only when `com.unity.render-pipelines.core` is installed (any SRP project).
```json
{"action": "create_volume", "name": "Global Volume", "profile_path": "Assets/Settings/Global_Profile.asset",
 "overrides": {"Bloom": {"intensity": 1.2, "threshold": 0.9, "tint": [1, 0.95, 0.9, 1]},
               "Tonemapping": {"mode": "ACES"},
               "ColorAdjustments": {"postExposure": 0.2, "contrast": 10, "saturation": 5},
               "Vignette": {"intensity": 0.25}}}
```
- `list_types` lists override types for the active pipeline with their parameters (`name:type`). URP: `Bloom`, `Tonemapping` (`mode` None / Neutral / ACES), `ColorAdjustments`, `WhiteBalance`, `Vignette`, `DepthOfField` (`mode` Gaussian / Bokeh, `focusDistance`…), `MotionBlur`, `ChromaticAberration`, `FilmGrain`, `LiftGammaGain`, `ShadowsMidtonesHighlights`, `ChannelMixer`, `LensDistortion`, `PaniniProjection`, `SplitToning`. HDRP adds `Exposure`, `Fog`, `HDRISky`, `PhysicallyBasedSky`, `VisualEnvironment`, `IndirectLightingController`, `ScreenSpaceReflection`, `ScreenSpaceAmbientOcclusion`…
- `set_overrides(volume=… or profile=…)`: setting a parameter ticks its override box; `null` unticks it; `"active": false` disables the whole override; `remove=["Vignette"]` deletes it from the profile. Profiles are assets shared by every volume using them.
- Local volumes: `global=false` + `bounds_of` (or `size`) creates a trigger box; `blend_distance` fades in; higher `priority` wins.
- Colour parameters are linear `[r, g, b, a]`; HDR intensities above 1 are allowed for `tint` / `colorFilter`.

## Verification checklist
1. `describe` → no notes about missing UV2 / no static objects; lights have the intended modes.
2. `bake` → `completed: true`, `lightmaps ≥ 1`, `baked_light_probes` > 0 when probes exist.
3. Camera capture: shadows from Mixed / Baked lights present, colour bleeding visible on bright surfaces, dynamic objects lit consistently (probes).
4. Post-processing: compare captures before / after; if nothing changes in URP check `describe → main_camera_post_processing` and that the Volume's layer is in the camera's volume mask.
