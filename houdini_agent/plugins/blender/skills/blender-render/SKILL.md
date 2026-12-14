---
name: blender-render
description: Rendering in Blender — choosing Cycles / EEVEE / Workbench and their engine identifiers per version, samples and denoising, GPU vs CPU, cameras (lens, clip, DOF, framing / look-at), lights (types, watts, sun strength, size), world HDRI, colour management (AgX / Filmic / Standard, looks), output settings (resolution, format, depth, transparent film), quick previews with blender_render and blender_capture_view, turntables, view layers / passes and the compositor. Load before setting up shots, lighting or final renders.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender rendering

## Look at results cheaply
| Need | Call |
|---|---|
| Framing / composition | `blender_capture_view(source="camera", camera="Cam", shading="solid")` — instant |
| Material + lighting approximation | `blender_capture_view(source="camera", shading="material")` (EEVEE look-dev, HDRI studio light) |
| Scene lights, real engine, viewport quality | `blender_capture_view(source="camera", shading="rendered")` |
| Actual frame with render settings | `blender_render(engine="CYCLES", samples=32, resolution_percentage=50)` — blocks Blender until done |
| Final, sequence, several cameras | `blender_render(background=true, engine=..., samples=..., resolution=[1920,1080], frames=[1,120], cameras=[...], output_dir="D:/out")` — renders a copy of the scene in a background Blender; the user keeps working and you get a completion message (no polling; `get_background_job` / `stop_background_job`) |

`blender_render` keeps unspecified settings from the scene; `engine` takes `CYCLES` / `EEVEE` / `WORKBENCH` (the tool maps `EEVEE` to the right identifier). Current engine, resolution, camera: `blender_get_state`. Preview rule: Cycles 32–128 samples at 50 %; raise only for the final.

## Engines
| Engine | `scene.render.engine` | Use |
|---|---|---|
| Cycles | `'CYCLES'` | Path tracer: final quality, baking (`blender-uv-bake`), accurate GI / glass / SSS. |
| EEVEE (Next) | 4.2–4.5: `'BLENDER_EEVEE_NEXT'` (verified 4.5); 5.x: `'BLENDER_EEVEE'` — verify with `blender_api_describe("RenderSettings", member_filter="engine")` | Real-time raster with ray-traced options; fast look-dev, turntables, stylised. |
| Workbench | `'BLENDER_WORKBENCH'` | Solid / matcap clay renders, quick checks. |

## Cycles settings (`scn.cycles`)
| Setting | Default (4.5) | Notes |
|---|---|---|
| `samples` / `preview_samples` | 4096 / 1024 | Max samples; adaptive sampling stops earlier. Final 128–512 with denoise is typical. |
| `use_adaptive_sampling`, `adaptive_threshold` | True, 0.01 | Raise threshold (0.05) for faster previews. |
| `time_limit` | 0 | Seconds per frame cap. |
| `use_denoising`, `denoiser` | True, `OPENIMAGEDENOISE` | `OPTIX` only on NVIDIA. `denoising_input_passes` `RGB_ALBEDO_NORMAL`, `denoising_quality` `HIGH`/`BALANCED`/`FAST`, `denoising_use_gpu`. |
| `use_preview_denoising`, `preview_denoiser` | False, `AUTO` | Viewport (rendered shading). |
| `device` | `'CPU'` | `'GPU'` only renders on GPU when a compute backend is enabled in preferences. |
| `max_bounces`, `transparent_max_bounces` | 12, 8 | Lower for speed; raise transparent bounces for foliage cards. |
| `use_fast_gi` | False | Approximate GI. |

**GPU backend is a user preference**: `C.preferences.addons["cycles"].preferences` → `compute_device_type` ∈ `NONE, CUDA, OPTIX, HIP, ONEAPI` (+ `METAL` on macOS), `get_devices()`, `devices[i].use`. Reading is fine; **ask the user before changing it** (it persists in their userprefs). If it is `NONE`, render on CPU.
Persistent data for animations: `scn.render.use_persistent_data = True`.

## EEVEE settings (`scn.eevee`, 4.2+)
`taa_render_samples` (64), `taa_samples` (viewport, 16), `use_raytracing` (screen-space / probe ray tracing for reflections & GI, `ray_tracing_method` `SCREEN`/`PROBE`), `use_shadows`, `use_gtao`, `use_fast_gi`. Shadows are always on per light (`light.use_shadow`). Light probes (`D.lightprobes`) improve indirect light; bake with `bpy.ops.object.lightprobe_cache_bake` (probe selected/active; may need a VIEW_3D `temp_override`).

## Camera
```python
import math
cam_data = D.cameras.new("Cam"); cam = D.objects.new("Cam", cam_data); C.scene.collection.objects.link(cam)
cam_data.lens = 50                     # mm; or lens_unit='FOV' + cam_data.angle (radians)
cam_data.sensor_width = 36; cam_data.sensor_fit = 'AUTO'
cam_data.clip_start, cam_data.clip_end = 0.05, 500
cam_data.type = 'PERSP'                # ORTHO → ortho_scale; PANO; shift_x / shift_y for architectural framing
cam_data.dof.use_dof = True; cam_data.dof.focus_object = D.objects["Hero"]; cam_data.dof.aperture_fstop = 2.8
C.scene.camera = cam
```
`blender_create_object(kind="camera", ...)` also works; set `C.scene.camera` (or pass `camera=` to the render / capture tools).
**Look-at**: constraint (stays aimed when things move)
```python
tt = cam.constraints.new('TRACK_TO'); tt.target = D.objects["Hero"]; tt.track_axis = 'TRACK_NEGATIVE_Z'; tt.up_axis = 'UP_Y'
```
or matrix math (static): `cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()`.
**Frame an object**: distance so the bounding sphere fits: `r = max(ob.dimensions)/2 * 1.2; d = r / math.tan(cam_data.angle/2)`; place `cam.location = center + dir.normalized()*d` with `center` from the world bbox (`ob.matrix_world @ Vector(c) for c in ob.bound_box`), then look-at. Check with `blender_capture_view(source="camera")`.

## Lights
| Type | Unit of `energy` | Size |
|---|---|---|
| `POINT` | W (1000 default) | `shadow_soft_size` = radius (m) |
| `SPOT` | W | `shadow_soft_size`; `spot_size` (cone, rad), `spot_blend` |
| `AREA` | W | `shape` `SQUARE`/`RECTANGLE`/`DISK`/`ELLIPSE`, `size`, `size_y`, `spread` |
| `SUN` | W/m² irradiance (sun "Strength"): 1–5 typical, ~3–5 clear daylight with AgX | `angle` (rad; 0.5° ≈ real sun) |

Common: `color`, `use_temperature` + `temperature` (K), `exposure`, `normalize`, `use_shadow`, per-ray factors `diffuse_factor`, `specular_factor`, `volume_factor`. Rotation aims −Z of the light object (sun/spot/area). Typical interior point/area: 50–1000 W; three-point product shot: key area 300–800 W at 2–3 m, fill ~1/3, rim.
`blender_create_object(kind="light", light_type="AREA", location=..., rotation=..., properties={"data.energy": 500, "data.size": 2})` (`properties` paths are relative to the object).

## World / HDRI
```python
w = C.scene.world or D.worlds.new("World"); C.scene.world = w; w.use_nodes = True
nt = w.node_tree; bg = nt.nodes["Background"]
env = nt.nodes.get("HDRI") or nt.nodes.new("ShaderNodeTexEnvironment"); env.name = "HDRI"
env.image = D.images.load(r"D:/hdri/studio_small_09_2k.exr", check_existing=True)
nt.links.new(env.outputs["Color"], bg.inputs["Color"]); bg.inputs["Strength"].default_value = 1.0
```
Rotate: add `ShaderNodeTexCoord` (Generated) → `ShaderNodeMapping` (rotation Z) → env `Vector`. Hide the HDRI but keep its light: `scn.render.film_transparent = True` (and composite over a background), or use a Light Path `Is Camera Ray` mix. Solid colour: `bg.inputs["Color"].default_value = (r, g, b, 1)`.

## Colour management (`scn.view_settings`)
| `view_transform` (4.5) | Use |
|---|---|
| `AgX` (default 4.x) | Photoreal, graceful highlights. Looks: `AgX - Punchy`, `AgX - Base Contrast`, `AgX - High Contrast` … |
| `Filmic`, `Filmic Log` | Legacy scenes. Looks: `Very High Contrast` … `Very Low Contrast` |
| `Standard` | Exact colours: UI captures, textures, bakes viewed 1:1, product colour matching |
| `Khronos PBR Neutral` | E-commerce / matching glTF viewers |
| `Raw`, `False Color` | Data inspection / exposure check |

`look = 'None'` resets; `exposure` (stops), `gamma`. `scn.display_settings.display_device = 'sRGB'`. Look names differ per view transform — set `view_transform` first.

## Output
```python
r = C.scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
r.film_transparent = True
s = r.image_settings
s.file_format = 'PNG'; s.color_mode = 'RGBA'; s.color_depth = '16'   # PNG 8/16; OPEN_EXR 16/32 (exr_codec 'ZIP','PIZ','DWAA'…)
r.filepath = r"D:/out/shot_"     # animation: frame number appended; '#' placeholders allowed
```
Formats: `PNG, JPEG (quality), OPEN_EXR, OPEN_EXR_MULTILAYER (all passes), TIFF, WEBP, TARGA, FFMPEG` (video: `r.ffmpeg.format`, `codec`). Animation: `bpy.ops.render.render(animation=True)` — long; prefer image sequences, and warn the user about duration. Still: `bpy.ops.render.render(write_still=True)` or `blender_render(output=...)`. Viewport (OpenGL) render: `bpy.ops.render.opengl(write_still=True, view_context=False)`.

## Turntable
```python
import math
pivot = D.objects.new("TT_Pivot", None); C.scene.collection.objects.link(pivot)
pivot.location = center; cam.parent = pivot          # camera already aimed at center
scn = C.scene; scn.frame_start, scn.frame_end = 1, 120
pivot.rotation_euler = (0, 0, 0); pivot.keyframe_insert("rotation_euler", index=2, frame=1)
pivot.rotation_euler.z = math.radians(360); pivot.keyframe_insert("rotation_euler", index=2, frame=121)
from bpy_extras import anim_utils
ad = pivot.animation_data
for fc in anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot).fcurves:
    for k in fc.keyframe_points: k.interpolation = 'LINEAR'
```
(4.2–4.3: `ad.action.fcurves`.) Frame 121 = 360° so 1–120 loops seamlessly. Preview individual frames with `blender_render(frame=30, ...)`; for the full sequence EEVEE or Workbench is usually enough.

## View layers, passes, compositor
- `vl = C.view_layer` (or `scn.view_layers["ViewLayer"]`); exclude collections per layer: `vl.layer_collection.children["FX"].exclude = True`; `vl.material_override`, `vl.samples` (0 = scene).
- Passes: `vl.use_pass_z`, `use_pass_normal`, `use_pass_mist`, `use_pass_position`, `use_pass_ambient_occlusion`, `use_pass_emit`, `use_pass_shadow`, `use_pass_diffuse_color`, `use_pass_glossy_direct` …, `use_pass_object_index` (+ `ob.pass_index`), `use_pass_cryptomatte_object/material/asset`; Cycles-only: `vl.cycles.denoising_store_passes`, `use_pass_shadow_catcher`; AOVs `vl.aovs.add()`. Save all with `OPEN_EXR_MULTILAYER`.
- Shadow catcher / holdout (Cycles): `ob.is_shadow_catcher = True`, `ob.is_holdout = True` with `film_transparent`.
- Compositor 4.x: `scn.use_nodes = True`, nodes in `scn.node_tree` (`CompositorNodeRLayers` → `CompositorNodeComposite`). 5.x uses `scn.compositing_node_group` instead (not in 4.5 — verify with `blender_api_describe("Scene", member_filter="compositing")`).
- Speed: `r.use_simplify` + `simplify_subdivision`; motion blur `r.use_motion_blur`.
