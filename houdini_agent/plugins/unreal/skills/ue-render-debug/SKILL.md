---
name: ue-render-debug
description: Find why something in UE renders wrong — wrong colour, too dark / bright, looks plastic or wet, black or flickering patches, missing objects, fog or post effects washing things out. Split the frame into GBuffer layers, switch rendering features off one at a time, read pixel values and trace a pixel back to its actor, material instance, parameters and textures. Use whenever the user says the look / lighting / material in UE is not right.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE render debugging

Three tools. All of them render off-screen through a temporary SceneCapture2D, so they never change the user's viewport or show flags:

| tool | use |
|---|---|
| `ue_capture_viewport(view=…, hide=[…], only=[…], hidden_actors=[…])` | look at one layer / with features switched off / with only some actors |
| `ue_probe_pixel(x, y)` or `(u, v)` | numbers at one pixel for every layer + what is under it (actor, component, mesh, material slot, instance chain with parameter values, base material blend mode / shading model / textures) |
| `ue_get_asset` / `ue_execute_python` | inspect the texture / material settings the probe pointed to |

All three take the same camera arguments (`camera=`, `frame=`, or the current viewport camera by default). Keep the same camera for a whole investigation so pixels line up; `x / y` are pixels of a `width × height` capture (default 1280×720).

## Views

| view | shows | read as |
|---|---|---|
| `lit` | the normal frame | display colour after exposure + tonemapping |
| `unlit` | lighting switched off | material colour as rendered (emissive and translucency still show) |
| `basecolor` | GBuffer base colour | linear 0–1 |
| `normal` | world-space normal | image: n·0.5+0.5 (flat ground ≈ lavender 0.5,0.5,1); probe: decoded −1…1, +Z up |
| `roughness`, `metallic`, `specular`, `ao` | GBuffer scalars (ao = material AO input) | grey 0–1, exact in the probe |
| `depth` | scene depth | image: log2(cm)/20, brighter = farther; probe: cm along the view axis (the trace distance is along the ray, slightly longer off-centre) |
| `shadingmodel` | shading model id colour | Unlit dark blue (0.1,0.1,0.2) · DefaultLit green (0.1,1,0.1) · Subsurface red · PreintegratedSkin brown · ClearCoat (0.1,0.4,0.4) · SubsurfaceProfile (0.2,0.6,0.5) · TwoSidedFoliage (0.2,0.2,0.8) · Hair (0.6,0.1,0.5) · Cloth (0.7,1,1) · Eye (0.3,1,1) · SingleLayerWater (0.5,0.5,1) · ThinTranslucent (1,0.8,0.3) · Substrate yellow |

Buffer views only cover opaque / masked surfaces (translucent ones are not in the GBuffer); the sky reads as 0 and depth "无穷远". The first use of each buffer view compiles a small post-process shader (a few seconds, the tool waits by itself). The top-left few pixels of a buffer view are a marker colour — ignore them.

`hide` aliases: `fog` `atmosphere` `clouds` `sky` `post` `bloom` `exposure` `tonemap` `translucency` `foliage` `landscape` `shadows` `particles` `decals` `skylight` `gi` `reflections` `ao` `lights` `directional` `nanite` `skeletal` `staticmesh`; any engine show-flag name also works (`VolumetricFog`, `ScreenSpaceReflections`, `Bloom` …).

## Workflow

1. **Reproduce.** Capture `lit` from the view the user is looking at (viewport by default; ask which camera if they mean a shot). Find the pixel(s) of the wrong area on that image.
2. **Material or lighting?** `ue_probe_pixel` there. Compare the GBuffer values with what the material *should* produce (the probe lists the instance parameters next to them):
   - GBuffer values wrong → the problem is in the material / textures / mesh (step 3).
   - GBuffer values right but `lit` wrong → lighting, shadows, GI, reflections, fog, exposure or post (step 4).
3. **Material side.** Look at the layer that is off (`basecolor` / `normal` / `roughness` …) over the whole frame, then follow the probe's `material.instance_chain` and `textures`:
   - parameter value vs. GBuffer value: does the parameter actually drive the output? (a different value in the GBuffer means a texture, a switch, or a parent graph overrides it)
   - texture settings with `ue_get_asset`: data textures (roughness / metallic / AO / masks / normal) must show `srgb: false`; normal maps `compression: TC_NORMALMAP`; a packed ORM read with sRGB on gives too-high roughness.
   - `shadingmodel` / `blend_mode` / `two_sided` on the base material (black backfaces = not two-sided; foliage lit like plastic = DefaultLit instead of TwoSidedFoliage / Subsurface).
   - mesh normals: if `normal` looks faceted, inverted or noisy on one mesh while its normal map is fine, the mesh tangents / normals are the issue (recompute normals / tangents on import).
4. **Lighting / post side — eliminate.** Capture `lit` with one feature off at a time (`hide=["exposure"]`, `["fog"]`, `["post"]`, `["gi"]`, `["reflections"]`, `["shadows"]`, `["skylight"]` …). The one whose removal fixes the frame is the culprit; then read the settings of the matching actor (PostProcessVolume, ExponentialHeightFog, SkyLight, DirectionalLight, SkyAtmosphere) with `ue_get_actor`. `unlit` vs `lit` separates "the colour is wrong" from "the light is wrong".
5. **Isolate objects.** `only=[actor]` renders just that actor (overlapping or z-fighting objects, something hiding behind something else); `hidden_actors=[…]` removes a suspect. If the probe's trace hits a different actor than the one you see, the visible thing has no collision (common for foliage, particles, translucency) — find it with `only` instead.
6. **Conclude with evidence:** which layer / value / setting is wrong, the asset or actor path, and the fix. Make the fix only if the user asked for it, then capture again from the same camera to confirm. If the cause turns out to be engine behaviour, continue with `ue-debug` (engine source).

## Common symptoms → first check

| symptom | check |
|---|---|
| whole frame too dark / bright, changes as the camera moves | `hide=["exposure"]`; PostProcessVolume auto-exposure min / max / bias |
| object black or almost black | `basecolor` ≈ 0? `metallic` ≈ 1 on a non-metal? normal pointing away (`normal` view)? backfaces of a one-sided material? |
| looks plastic / wet / too shiny | `roughness` too low, `specular` too high; roughness texture with sRGB on; reflections (`hide=["reflections"]`) |
| looks flat / no detail | `normal` view flat where a normal map should show: normal map not connected, wrong texture, `srgb=True` / wrong compression |
| bumps lit from the wrong side | normal map green channel convention (DirectX vs OpenGL): `flip_green_channel` in `ue_get_asset` of the normal texture |
| washed out / hazy | `hide=["fog"]`, `["atmosphere"]`, `["bloom"]` |
| dark patches, light leaking | `hide=["gi"]`, `["ao"]`, `["shadows"]` to see which pass makes them |
| object missing | `only=[actor]` (renders?) → distance culling / hidden in game / visibility; `hide=["nanite"]` for Nanite-specific issues |
| flickering / stripes | `depth` view and `only` for overlapping surfaces (z-fighting) |
| colour different from the texture | probe `basecolor` vs the texture: tint parameters in the instance chain, sRGB flag on a colour texture off |

## Notes

- The capture matches the viewport's look (same exposure and post), but not editor-only visuals (selection outline, gizmos, editor billboards) and not viewport view modes the user switched on. Ask if what they describe sounds like editor visuals.
- `lit` probe values are display values (0–1 after tonemapping), not physical radiance; compare them only relative to each other.
- Substrate projects (`shadingmodel` yellow): roughness / metallic / specular views are the engine's approximations of the Substrate slab, good for spotting outliers but not exact.
