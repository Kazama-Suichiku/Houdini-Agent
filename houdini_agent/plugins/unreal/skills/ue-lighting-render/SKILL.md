---
name: ue-lighting-render
description: UE lighting and look from Python — outdoor sky rig (sun DirectionalLight, SkyAtmosphere, real-time SkyLight, height fog, volumetric clouds) built idempotently, sun angle / time of day, point / spot / rect lights with physical units, a global unbound PostProcessVolume (exposure, Lumen GI and reflections, bloom, grading), CineCamera placement with look-at and focus, framing actors in the viewport, screenshots from the viewport or a camera, render console variables, and frame / GPU / draw-call stats (helper plugin). Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Lighting, cameras and screenshots

Basics (actors, undo, units): `ue-editor-core`. Rendering sequences to image files with Movie Render Queue: `ue-sequencer`. For a quick look at the current viewport the `ue_capture_viewport` tool is simpler than any code here. When the look is wrong (colour, brightness, material response, missing objects) use `ue-render-debug` first.

## Rules
- Light settings live on the light **component** (`actor.get_component_by_class(unreal.DirectionalLightComponent)` etc.); call `comp.modify()` first for undo, then `set_editor_property` or the setter (`set_intensity`, `set_light_color`, `set_temperature`).
- Units: directional light `intensity` is lux (clear-sky sun ≈ 10 lux in UE's default exposure setup; physically ~100 000 needs matching exposure); point / spot / rect default to candelas (`intensity_units`: `CANDELAS`, `LUMENS`, `EV`, `UNITLESS`, `NITS`). `light_color` is a `Color` (0–255); `temperature` (K) only applies with `use_temperature = True`.
- Only one sun: the light with `atmosphere_sun_light = True` drives SkyAtmosphere. A SkyLight with `real_time_capture = True` (movable) follows sky changes; a captured (stationary) one needs `recapture_sky()`.
- Post-process values only apply where the matching `override_*` flag is True. `settings` is a struct copy: get it, change it, set it back.
- Screenshots are asynchronous: the file appears after the Python call returns. Request **one** screenshot per call (a second request in the same call replaces the first) and check for the file in a later call. Nothing is rendered in a `-nullrhi` (headless) editor.

## Outdoor sky rig

```python
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def rendering_available():
    """False in a headless (-nullrhi) editor: no screenshots there, and spawning cameras crashes it."""
    return "-nullrhi" not in unreal.SystemLibrary.get_command_line().lower()


SUN_CLASSES = (unreal.DirectionalLight, unreal.SkyAtmosphere, unreal.SkyLight, unreal.ExponentialHeightFog)


def wp_load(label=None, cls_name=None):
    """World Partition: load the unloaded actors with this label / class name first — get_all_level_actors() only
    sees actors in loaded cells, so a lookup would miss them (and a get-or-spawn would duplicate them)."""
    try:
        descs = unreal.WorldPartitionBlueprintLibrary.get_actor_descs() or []
    except Exception:
        return
    guids = []
    for d in descs:
        cls = d.get_editor_property("native_class")
        if (label is None or str(d.get_editor_property("label")) == label) and \
                (cls_name is None or (cls is not None and cls.get_name() == cls_name)):
            guids.append(d.get_editor_property("guid"))
    if guids:
        unreal.WorldPartitionBlueprintLibrary.load_actors(guids)


def _get_or_spawn(cls, label, folder="Lighting"):
    """The level's actor of this class (first found) or a new one; keeps the rig idempotent."""
    wp_load(cls_name=cls.__name__)
    for a in ACTORS.get_all_level_actors():
        if type(a) is cls:
            return a
    a = ACTORS.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0))
    a.set_actor_label(label)
    a.set_folder_path(folder)
    return a


def sky_rig(sun_pitch=-35.0, sun_yaw=40.0, sun_lux=10.0, sun_kelvin=5800.0, fog_density=0.02,
            volumetric_fog=False, clouds=False):
    """Sun + atmosphere + real-time sky light + height fog (+ clouds). Re-running updates instead of duplicating."""
    sun = _get_or_spawn(unreal.DirectionalLight, "Sun")
    sun.modify()
    sun.set_actor_rotation(unreal.Rotator(pitch=sun_pitch, yaw=sun_yaw, roll=0), False)
    lc = sun.get_component_by_class(unreal.DirectionalLightComponent)
    lc.modify()
    lc.set_editor_properties({"mobility": unreal.ComponentMobility.MOVABLE, "atmosphere_sun_light": True,
                              "use_temperature": True, "temperature": sun_kelvin})
    lc.set_intensity(sun_lux)
    _get_or_spawn(unreal.SkyAtmosphere, "SkyAtmosphere")
    sky = _get_or_spawn(unreal.SkyLight, "SkyLight").get_component_by_class(unreal.SkyLightComponent)
    sky.modify()
    sky.set_editor_properties({"mobility": unreal.ComponentMobility.MOVABLE, "real_time_capture": True})
    fog = _get_or_spawn(unreal.ExponentialHeightFog, "HeightFog").get_component_by_class(unreal.ExponentialHeightFogComponent)
    fog.modify()
    fog.set_editor_properties({"fog_density": fog_density, "enable_volumetric_fog": volumetric_fog})
    if clouds:
        _get_or_spawn(unreal.VolumetricCloud, "Clouds")
    return sun


def sun_for_hour(hour, sun_yaw=40.0):
    """Rough time of day → sun pitch (6h sunrise, 12h highest at -70°, 18h sunset; night keeps it below the horizon)."""
    h = max(0.0, min(24.0, float(hour)))
    elev = 70.0 * max(-0.3, 1.0 - abs(h - 12.0) / 6.0)
    return sky_rig(sun_pitch=-elev, sun_yaw=sun_yaw)
```
<!-- ue-check:
unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
sky_rig(sun_pitch=-20, sun_lux=8, volumetric_fog=True)
sun = sun_for_hour(9)
count = lambda cls: len([a for a in ACTORS.get_all_level_actors() if type(a) is cls])
print([count(c) for c in SUN_CLASSES], round(sun.get_actor_rotation().pitch, 1))
lc = sun.get_component_by_class(unreal.DirectionalLightComponent)
print(lc.get_editor_property("intensity"), lc.get_editor_property("temperature"), lc.get_editor_property("atmosphere_sun_light"))
assert [count(c) for c in SUN_CLASSES] == [1, 1, 1, 1] and abs(sun.get_actor_rotation().pitch + 35) < 0.1
-->

## Local lights

```python
def add_light(kind, location, intensity, color=(255, 255, 255), radius=1000.0, units=None, label=None,
              rect_size=None, cone=None):
    """kind: 'point' | 'spot' | 'rect'. intensity in `units` (default candelas). rect_size=(w, h) cm; cone=(inner, outer) deg."""
    cls = {"point": unreal.PointLight, "spot": unreal.SpotLight, "rect": unreal.RectLight}[kind]
    a = ACTORS.spawn_actor_from_class(cls, unreal.Vector(*location))
    c = a.get_component_by_class(unreal.LocalLightComponent)
    c.modify()
    if units is not None:
        c.set_editor_property("intensity_units", units)
    c.set_intensity(intensity)
    c.set_light_color(unreal.LinearColor(color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0))
    c.set_editor_property("attenuation_radius", radius)
    if rect_size and kind == "rect":
        c.set_editor_properties({"source_width": rect_size[0], "source_height": rect_size[1]})
    if cone and kind == "spot":
        c.set_editor_properties({"inner_cone_angle": cone[0], "outer_cone_angle": cone[1]})
    if label:
        a.set_actor_label(label)
    return a
```
<!-- ue-check:
p = add_light("point", (0, 0, 300), 2000, (255, 200, 150), radius=800, units=unreal.LightUnits.LUMENS, label="Lamp")
r = add_light("rect", (200, 0, 300), 30, rect_size=(120, 60))
s = add_light("spot", (-200, 0, 300), 50, cone=(10, 30))
pc = p.get_component_by_class(unreal.PointLightComponent)
print(pc.get_editor_property("intensity"), pc.get_editor_property("intensity_units"), pc.get_editor_property("attenuation_radius"))
print(r.get_component_by_class(unreal.RectLightComponent).get_editor_property("source_width"),
      s.get_component_by_class(unreal.SpotLightComponent).get_editor_property("outer_cone_angle"))
-->

## Global post process

```python
def global_post_process(exposure_ev=None, gi=None, reflections=None, bloom=None, saturation=None, vignette=None):
    """One unbound PostProcessVolume (created once). exposure_ev: manual exposure bias (fixes the auto-exposure
    flicker between screenshots); gi / reflections: 'LUMEN' | 'SCREEN_SPACE' | 'NONE'; saturation: 1.0 = neutral."""
    wp_load(cls_name="PostProcessVolume")
    vol = next((a for a in ACTORS.get_all_level_actors() if isinstance(a, unreal.PostProcessVolume)
                and a.get_editor_property("unbound")), None)
    if vol is None:
        vol = ACTORS.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0))
        vol.set_actor_label("GlobalPostProcess")
        vol.set_editor_property("unbound", True)
    vol.modify()
    s = vol.get_editor_property("settings")
    def put(name, value):
        s.set_editor_property("override_" + name, True)
        s.set_editor_property(name, value)
    if exposure_ev is not None:
        put("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL)
        put("auto_exposure_bias", float(exposure_ev))
    if gi:
        put("dynamic_global_illumination_method", getattr(unreal.DynamicGlobalIlluminationMethod, gi))
    if reflections:
        put("reflection_method", getattr(unreal.ReflectionMethod, reflections))
    if bloom is not None:
        put("bloom_intensity", float(bloom))
    if saturation is not None:
        put("color_saturation", unreal.Vector4(saturation, saturation, saturation, 1.0))
    if vignette is not None:
        put("vignette_intensity", float(vignette))
    vol.set_editor_property("settings", s)
    return vol
```
<!-- ue-check:
v = global_post_process(exposure_ev=10.0, gi="LUMEN", reflections="LUMEN", bloom=0.4, saturation=1.1)
v2 = global_post_process(vignette=0.2)
s = v2.get_editor_property("settings")
print(v == v2, s.get_editor_property("auto_exposure_method"), s.get_editor_property("auto_exposure_bias"),
      s.get_editor_property("override_bloom_intensity"), s.get_editor_property("bloom_intensity"), s.get_editor_property("vignette_intensity"))
assert v == v2 and s.get_editor_property("override_auto_exposure_bias")
-->

Other settings follow the same pattern (`override_<name>` + `<name>`; 460+ fields): `white_temp`, `film_slope`, `motion_blur_amount`, `depth_of_field_fstop`, `lumen_final_gather_quality`, `ambient_occlusion_intensity`. Look up exact names with `ue_api_describe` on `PostProcessSettings`.

## Cameras and framing

```python
EDITOR = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)


def look_at(src, dst):
    return unreal.MathLibrary.find_look_at_rotation(unreal.Vector(*src), unreal.Vector(*dst))


def place_cine_camera(location, target, focal_length=35.0, focus_on_target=True, label=None):
    """CineCameraActor at location aiming at target (x, y, z cm); focus distance = distance to target."""
    cam = ACTORS.spawn_actor_from_class(unreal.CineCameraActor, unreal.Vector(*location), look_at(location, target))
    cc = cam.get_cine_camera_component()
    cc.modify()
    cc.set_editor_property("current_focal_length", focal_length)
    if focus_on_target:
        fs = cc.get_editor_property("focus_settings")
        fs.set_editor_property("focus_method", unreal.CameraFocusMethod.MANUAL)
        fs.set_editor_property("manual_focus_distance", (unreal.Vector(*location) - unreal.Vector(*target)).length())
        cc.set_editor_property("focus_settings", fs)
    if label:
        cam.set_actor_label(label)
    return cam


def frame_actors(actors, pitch=-25.0, yaw=45.0, margin=1.4, fov=90.0):
    """Move the level viewport camera so all actors fit; returns (location, rotation)."""
    center, ext = unreal.GameplayStatics.get_actor_array_bounds(actors, False)
    radius = max(ext.length(), 1.0) * margin
    import math
    dist = radius / math.tan(math.radians(fov / 2.0))
    rot = unreal.Rotator(pitch=pitch, yaw=yaw, roll=0)
    loc = center - rot.get_forward_vector() * dist
    EDITOR.set_level_viewport_camera_info(loc, rot)
    return loc, rot
```
<!-- ue-check:
cube = ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cube.Cube"), unreal.Vector(0, 0, 50))
if rendering_available():          # headless test editor: CineCameraActor would crash it (see Pitfalls)
    cam = place_cine_camera((-600, -300, 250), (0, 0, 50), focal_length=50, label="ShotCam")
    cc = cam.get_cine_camera_component()
    print(cc.get_editor_property("current_focal_length"), round(cc.get_editor_property("focus_settings").manual_focus_distance))
    loc, rot = frame_actors([cube])
    print(EDITOR.get_level_viewport_camera_info()[0], rot)
    assert abs(cc.get_editor_property("current_focal_length") - 50) < 1e-3
-->

To look through a camera in the editor: `unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).pilot_level_actor(cam)`; `eject_pilot_level_actor()` to return.

## Screenshots

```python
def screenshot(path, width=1280, height=720):
    """Request a PNG of the level viewport. The file is written after this Python call returns — check for it
    in the next call. One request per call. Shots through a camera or framing actors: use the
    ue_capture_viewport tool (camera= / frame=), which renders off-screen and leaves the viewport alone."""
    return unreal.AutomationLibrary.take_high_res_screenshot(width, height, path)
```
<!-- ue-check:
import os, tempfile
shot = os.path.join(tempfile.gettempdir(), "hagent_skill_shot.png")
if os.path.exists(shot):
    os.remove(shot)
if rendering_available():
    screenshot(shot, 640, 360)
print("requested", rendering_available())
-->
<!-- ue-wait: 3 -->
## Render quality console variables

```python
def set_cvar(name, value):
    """Set a console variable for this editor session (not saved with the level; project defaults are in DefaultEngine.ini)."""
    unreal.SystemLibrary.execute_console_command(EDITOR.get_editor_world(), "%s %s" % (name, value))
    return unreal.SystemLibrary.get_console_variable_float_value(name)
```
<!-- ue-check:
import os, tempfile
shot = os.path.join(tempfile.gettempdir(), "hagent_skill_shot.png")      # requested by the previous block
print("screenshot written:", os.path.exists(shot), os.path.getsize(shot) if os.path.exists(shot) else 0)
assert os.path.exists(shot) or not rendering_available()
if os.path.exists(shot):
    os.remove(shot)
print(set_cvar("r.ScreenPercentage", 75), set_cvar("r.ScreenPercentage", 100))
-->

Useful: `r.ScreenPercentage`, `r.Lumen.HardwareRayTracing 1`, `r.Shadow.Virtual.Enable 1`, `r.MotionBlurQuality 0`, `ShowFlag.Fog 0` (viewport show flags; read ints with `get_console_variable_int_value`).

## Performance stats (helper)
Python cannot read `stat unit` / `stat rhi`. The Houdini Agent helper plugin can:
`unreal.HoudiniAgentEditorLibrary.get_frame_stats()` returns frame / game / render / RHI-thread / GPU times (ms),
average FPS, draw calls and primitives drawn of the frames the editor has already rendered. The editor's own work
counts too, so compare before / after a change in the same editor (e.g. a Nanite switch, a light count, a
`r.ScreenPercentage` change): change it in one call, read the stats in a later call.
- Thread times, GPU time and draw counts are updated when the level viewport draws. A non-realtime viewport only
  redraws when something changes, so switch it to realtime first (`frame_stats(realtime=True)` →
  `HoudiniAgentEditorLibrary.set_viewport_realtime(True)`, the viewport menu toggle; the user can switch it back).
  `LevelEditorSubsystem.editor_set_viewport_realtime(True)` does NOT do this — it only removes a temporary override
  (and trips an engine ensure when there is none). An editor without a visible viewport (`-RenderOffscreen` /
  `-nullrhi`) keeps the values of its last drawn frame; GPU time is 0 headless.
- "Foreground" for UE means keyboard focus, not visibility. While the user types in the Agent's chat window (or any
  other app), UE counts as background even when its window is on screen: with "Use Less CPU when in Background" on
  (the default) it drops to ~3 fps (~333 ms frames) and stops drawing viewports. `frame_stats(realtime=True)` turns
  that throttle off for the session (`HoudiniAgentEditorLibrary.set_throttle_in_background(False)`, not saved to the
  user's preferences; Python cannot reach EditorPerformanceSettings) — read the stats in a later call, after a few
  frames. Do not ask the user to bring UE to the front or change preferences for this.

```python
def frame_stats(realtime=False):
    """{'frame_ms', 'fps', 'game_ms', 'render_ms', 'rhi_ms', 'gpu_ms', 'draw_calls', 'primitives'} (helper plugin).
    realtime=True turns the level viewport to realtime and stops the background throttle, so later calls see fresh
    numbers even while another window has focus."""
    E = getattr(unreal, 'HoudiniAgentEditorLibrary', None)
    if E is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch")')
    if realtime:
        E.set_viewport_realtime(True)
        E.set_throttle_in_background(False)
    s = E.get_frame_stats()
    return {'frame_ms': round(s.frame_ms, 2), 'fps': round(s.average_fps, 1), 'game_ms': round(s.game_thread_ms, 2),
            'render_ms': round(s.render_thread_ms, 2), 'rhi_ms': round(s.rhi_thread_ms, 2), 'gpu_ms': round(s.gpu_ms, 2),
            'draw_calls': s.draw_calls, 'primitives': s.primitives_drawn}
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentEditorLibrary', None):
    st = frame_stats(realtime=True)
    print(st)
    assert st['frame_ms'] > 0 and st['fps'] > 0 and set(st) == {'frame_ms', 'fps', 'game_ms', 'render_ms', 'rhi_ms', 'gpu_ms', 'draw_calls', 'primitives'}
-->

## Pitfalls
- Auto exposure adapts over several frames: screenshots right after a lighting change can be too bright or dark. Set a manual exposure (`global_post_process(exposure_ev=...)`) for consistent previews.
- `take_high_res_screenshot` ignores a second request made in the same Python call; two shots = two calls.
- Do not pass `camera=` to `take_high_res_screenshot`, and do not pilot a CineCamera just to take a picture: the level viewport keeps that camera's field of view afterwards (5.7; ejecting does not reset it and Python cannot set the viewport FOV). `ue_capture_viewport(camera=…)` renders through a temporary SceneCapture2D instead.
- A freshly spawned CineCamera reports `field_of_view` = 90 until it has rendered; compute its horizontal FOV from the lens: `2 * atan(filmback.sensor_width / (2 * current_focal_length))`.
- Spawning a second DirectionalLight with `atmosphere_sun_light` gives two suns in the sky; reuse the existing one (`sky_rig` does).
- A headless editor (`-nullrhi`, used for batch / CI runs) renders nothing and crashes when a `CineCameraActor` is spawned (5.7); camera and screenshot code needs a normal editor. `rendering_available()` tells them apart.
- Static / stationary lights need a lighting build for baked results; with Lumen (default in 5.x) keep lights movable.
