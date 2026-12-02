---
name: render-preview
description: 'Fast, good-looking preview renders in Houdini 21 for checking work and delivering images — auto-framing a camera on an object from its bounding box, three-point area lighting with an environment fill, turntables (orbiting camera rig or Labs Turntable), Karma CPU/XPU quick settings through the /out Karma ROP or a Solaris chain (Scene Import, Karma Render Settings, USD Render ROP), OpenGL ROP and capture_viewport as instant alternatives, output paths and run_rop usage, and default preview materials. Every node type and parameter name is verified against Houdini 21.0 (all three render routes were test-rendered). Use for render, preview, beauty shot, thumbnail, turntable, product shot, camera framing, lighting setup, Karma, XPU, flipbook, or "show me how it looks" tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0. Karma XPU needs a supported GPU (falls back to CPU otherwise). For full Solaris/USD lookdev see solaris-usd and shading-materials.'
---

# Preview Renders (Houdini 21)

Pick the cheapest tool that answers the question:

| Need | Tool | Time |
|---|---|---|
| "Does the geometry look right?" | `capture_viewport` (optionally `camera` = a camera path) | instant |
| Image sequence of the viewport look (playblast) | `opengl` ROP in /out via `run_rop` | seconds |
| Lit, shaded still / thumbnail / turntable | `karma` ROP in /out (OBJ scene, no USD knowledge needed) via `run_rop` | 3–30 s per frame at preview quality |
| Scene already lives in /stage, or USD materials/lights | Solaris chain → `usdrender_rop` (or the `karma` LOP) via `run_rop` | same |

`run_rop` renders in a background hython from a scene snapshot (Houdini stays responsive) and reports the written files; look at them with `read_image`. Always save images under `$HIP/render/` with `$F4` in the name for sequences.

## Camera and auto-framing

OBJ camera `cam`: `t`/`r`, `resx`/`resy`, `focal` (mm, default 50), `aperture` (default 41.4214), `projection` (perspective / ortho with `orthowidth`), `near`/`far`, `lookatpath` (aim at an object), `focus`/`fstop` (DOF only if the renderer enables it). Houdini cameras look down their local −Z.

Framing rule: put a null at the bounding-box centre, parent camera and lights to it, aim the camera with `lookatpath`, and set the distance so the bounding sphere fits the narrower field of view: `dist = radius × margin / sin(fov_min / 2)` (`margin` 1.0 = sphere touches the frame edge; 0.8 fills more, sphere fit is conservative for flat/long objects). No native "frame object" camera node exists; `labs::impostor_camera_rig` is only for impostor atlases.

## Preview rig script (execute_python)

Builds pivot + camera + key/fill/rim area lights + environment fill + /out Karma ROP for the object `/obj/asset`. Tested in 21.0.440 (renders a well-exposed 3/4 view on a grey background).

```python
import hou, math

geo = hou.node("/obj/asset")                    # object to frame
bb = geo.displayNode().geometry().boundingBox()
center, radius = bb.center(), bb.sizevec().length() * 0.5

obj = hou.node("/obj")
pivot = obj.createNode("null", "PREVIEW_pivot")
pivot.parmTuple("t").set(tuple(center))

res_x, res_y, margin = 1280, 720, 1.0
cam = obj.createNode("cam", "PREVIEW_cam")
cam.setFirstInput(pivot)                         # parented: rotating pivot = turntable
cam.parm("resx").set(res_x)
cam.parm("resy").set(res_y)
hfov = 2 * math.atan(cam.evalParm("aperture") / (2 * cam.evalParm("focal")))
vfov = 2 * math.atan(math.tan(hfov / 2) * res_y / res_x)
dist = radius * margin / math.sin(min(hfov, vfov) / 2)
yaw, pitch = math.radians(35), math.radians(20)  # 3/4 view from above
cam.parmTuple("t").set((dist * math.cos(pitch) * math.sin(yaw),
                        dist * math.sin(pitch),
                        dist * math.cos(pitch) * math.cos(yaw)))
cam.parm("lookatpath").set(pivot.path())
cam.parm("near").set(max(dist - radius * 2, 0.001))

def area_light(name, yaw_deg, pitch_deg, exposure, size):
    l = obj.createNode("hlight::2.0", name)
    l.setFirstInput(pivot)
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    d = dist * 1.2
    l.parmTuple("t").set((d * math.cos(p) * math.sin(y), d * math.sin(p), d * math.cos(p) * math.cos(y)))
    l.parm("lookatpath").set(pivot.path())
    l.parm("light_type").set("grid")
    l.parm("areasize1").set(size)
    l.parm("areasize2").set(size)
    l.parm("light_exposure").set(exposure + 2 * math.log(d, 2))   # compensate 1/d^2 falloff
    return l

area_light("PREVIEW_key", 45, 35, 0.0, radius)
area_light("PREVIEW_fill", -60, 10, -1.5, radius * 2)
area_light("PREVIEW_rim", 180, 40, -0.5, radius)
env = obj.createNode("envlight", "PREVIEW_env")
env.parm("light_intensity").set(0.25)
env.parmTuple("light_color").set((0.6, 0.6, 0.6))
env.parm("light_contribprimary").set(1)          # grey background instead of alpha

rop = hou.node("/out").createNode("karma", "PREVIEW_karma")
rop.parm("camera").set(cam.path())
rop.parm("engine").set("xpu")                   # "cpu" if XPU is unavailable
rop.parm("resolutionx").set(res_x)
rop.parm("resolutiony").set(res_y)
rop.parm("picture").set("$HIP/render/preview.$F4.png")
```

Then `run_rop(node_path="/out/PREVIEW_karma", frame_range=[1, 1])` → `read_image` on the PNG. Adjust brightness with the key light's `light_exposure` (±1 = double/half), not intensity.

Lighting notes: `hlight::2.0` `light_type` (point, line, grid, disk, sphere, tube, geo, distant, sun), `light_intensity`, `light_exposure`, `light_color`, `areasize`, `atten_type` (physical default — hence the distance compensation). For outdoor looks replace the three lights with one "distant"/"sun" light plus `envlight` (`env_map` = an HDRI, or `skymap_enable` for a procedural sky).

## Turntable

- **Orbit camera (lights follow)**: with the rig above, `set_parm_expression` on `/obj/PREVIEW_pivot` parm `ry` = `360 * ($F - 1) / 48` → render frames 1–48 (run_rop frame_range [1, 48]). Frame 49 would equal frame 1, so the loop is seamless.
- **Rotate the object (lights fixed)**: append `labs::turntable` to the asset's SOP chain (`axis` 1 = Y, `num_turns`). It spins over the playbar range `$RFSTART`–`$RFEND` and its last frame equals its first — set the playbar with `hou.playbar.setFrameRange(1, 49)` and render 1–48. Or key `xform` `ry` yourself.
- 48–120 frames at 24 fps; render at 640×360 or 960×540 first.

## Karma quick settings (/out `karma` ROP)

| Parm | Preview value |
|---|---|
| `engine` | "xpu" (GPU, fastest for most scenes) or "cpu" |
| `camera` | OBJ camera path |
| `resolution` (X and Y fields) | Set explicitly — the ROP does **not** take the camera's `resx`/`resy` (default 1280×720) |
| `picture` | `$HIP/render/name.$F4.png` (PNG/JPG for viewing, EXR for comp) |
| `samplesperpixel` | CPU primary samples: 4–6 for previews (default 9) |
| `pathtracedsamples` | XPU's main sample control (XPU always path-traces): 32–64 for previews (default 128) |
| `denoiser` | "oidn" (CPU, any machine) or "optix" (NVIDIA) — removes most noise at low samples |
| `trange` + `f` | Frame range when not passing a frame_range argument to `run_rop` |

The /out `karma` ROP wraps a Scene Import internally, so OBJ cameras, `hlight::2.0`/`envlight` lights and object `shop_materialpath` materials (incl. `principledshader::2.0`, verified on XPU) render without touching /stage.

## Solaris route

`sceneimport::2.0` (set `objects` to "*" — with the default empty value nothing is imported; OBJ nodes land at `/<objname>` under `objdestpath` "/") → `karmarendersettings` (`camera` "/PREVIEW_cam", `engine`, `samplesperpixel`, `denoiser`, `picture`; only the X resolution is editable — height follows the camera aspect in the default `res_mode` "autoheight") → `usdrender_rop` (`run_rop` calls its render()). The `karma` LOP bundles settings + render in one node (same parms; `run_rop` presses its `execute`). Native USD scenes: `sopimport` (`soppath`) + `camera` LOP + `domelight::3.0` / `light::2.0` + `materiallibrary`/`assignmaterial` — details in run_skill("solaris-usd"); materials in run_skill("shading-materials").

## OpenGL ROP (viewport look as files)

`opengl` in /out: `camera`, `picture`, `tres` + `res` to override the camera resolution, `shadingmode`, `usetextures`, `hqlighting`, `aamode`. Renders headless through `run_rop` (verified in hython) — use it for quick sequences, wireframe/flat checks and animated previews where Karma is too slow. Hide helper objects (the pivot null) with `set_node_flags` display off.

## Material preview defaults

- No material → Karma renders a default light grey; fine for form checks.
- Neutral clay: `principledshader::2.0` in /mat with `basecolor` 0.5, `rough` 0.5, `metallic` 0, assigned on the geo object's `shop_materialpath`.
- Meshy / `import_3d_asset` assets already get a Principled material with their textures; keep it.
- Ground: a `grid` under the object at bounding-box min y with a darker clay material gives contact shadows; skip it for thumbnails on a plain background.

## Failure diagnosis

| Symptom | Cause / fix |
|---|---|
| Black image | No lights and `envlight` off; or exposure far too low; or camera inside the object (check `near`, `dist`) |
| Transparent/empty background in PNG | Expected — Karma writes alpha; turn on `light_contribprimary` on the env light or composite over a colour |
| Object off-centre or cut | `lookatpath` not set; geometry bbox taken from a non-display node; margin < 0.8 |
| Render 1280×720 though camera says otherwise | Set the ROP resolution parms (Karma ROP) / `tres` (OpenGL ROP) |
| Solaris render empty | `sceneimport::2.0` `objects` empty, or `camera` prim path wrong (inspect with `hou.LopNode.stage()`) |
| XPU error / very slow first frame | No supported GPU or kernels compiling; switch `engine` to "cpu" |
| Noisy | Raise `samplesperpixel` or turn on `denoiser` rather than raising every limit |

## Agent cautions

- Prefix helper nodes with `PREVIEW_` so they are easy to find and delete; don't change the user's existing cameras/lights.
- Render small first (640×360, low samples), check with `read_image`, then the final size.
- A turntable is many frames: always `run_rop` in the background and report the output folder; don't block on it.
- `capture_viewport` is the right tool for intermediate checks during modelling; reserve Karma for deliverables and material/lighting questions.
