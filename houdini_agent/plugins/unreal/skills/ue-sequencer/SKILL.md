---
name: ue-sequencer
description: Sequencer / cinematics in UE from Python — create Level Sequences (frame rate, range), bind actors (possessables, spawnables), transform and property tracks with keys and interpolation, CineCamera with camera cuts, focal length / focus and camera moves, keys from Houdini per-frame data (Y-up m → Z-up cm, rotation order), reading sequences back, and rendering frames to disk with Movie Render Queue. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Sequencer and Movie Render Queue

Basics (actors, assets, levels, undo, units): `ue-editor-core`. Uses the SequencerScripting and MovieRenderPipeline plugins.

## Rules
- Frames: `add_key` / `make_range` / `set_playback_*` take **display-rate** frames (`FrameNumber`). The playback end is exclusive: range 0..48 plays frames 0–47. Tick resolution (24000/s) only matters with `MovieSceneTimeUnit.TICK_RESOLUTION`.
- A binding (`MovieSceneBindingProxy`) is a GUID in the sequence: a **possessable** points at an actor of the level (valid only in that level); a **spawnable** owns an actor template and spawns it while the sequence plays.
- Transform channels are `Location.X/Y/Z`, `Rotation.X/Y/Z` = **roll / pitch / yaw** (degrees), `Scale.X/Y/Z`. Look channels up by name, not index.
- `LevelSequenceEditorSubsystem` calls (spawnables, `create_camera`, `add_actors`) act on the sequence **open in Sequencer**: open it first (`open_sequence`), otherwise they return an invalid binding and do nothing. `MovieSceneSequence.add_spawnable_from_*` are deprecated in 5.7.
- Save the level and the sequence before rendering — Movie Render Queue loads both from disk.

## Create and open a sequence

```python
ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
LEVELS = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
LSE = unreal.get_editor_subsystem(unreal.LevelSequenceEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def create_sequence(path, fps=24, start=0, end=120):
    """New LevelSequence at /Game/.../Name with a display rate and playback range [start, end) in frames."""
    folder, name = path.rsplit("/", 1)
    seq = ASSET_TOOLS.create_asset(name, folder, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    seq.set_display_rate(unreal.FrameRate(fps, 1))
    seq.set_playback_start(start)
    seq.set_playback_end(end)
    seq.set_view_range_start(start / fps)
    seq.set_view_range_end(end / fps)
    return seq


def gpu_editor():
    """False in a headless -nullrhi editor: spawning CineCameraActor crashes it there and nothing can render."""
    return "-nullrhi" not in unreal.SystemLibrary.get_command_line().lower()


def open_sequence(seq):
    """Open in the Sequencer editor (needed by LevelSequenceEditorSubsystem calls). Returns the open sequence."""
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(seq)
    return unreal.LevelSequenceEditorBlueprintLibrary.get_current_level_sequence()
```
<!-- ue-check:
LEVELS.new_level("/Game/SkillTest/ue-sequencer/L_Shot")
seq = create_sequence("/Game/SkillTest/ue-sequencer/LS_Shot", fps=24, start=0, end=48)
r = seq.get_display_rate()
print(r.numerator, seq.get_playback_start(), seq.get_playback_end(), open_sequence(seq) == seq)
assert (r.numerator, seq.get_playback_end()) == (24, 48)
-->

## Bindings, transform keys, property tracks

```python
def bind_actor(seq, obj):
    """Possessable binding for a level actor or component (a component gets its actor binding as parent).
    Reuses the binding that already resolves to obj."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    for b in seq.get_possessables():
        if obj in list(seq.locate_bound_objects(b, world)):
            return b
    return seq.add_possessable(obj)


def same_binding(a, b):
    """Binding proxies / GUIDs don't compare with ==; compare the GUID text."""
    return a.get_id().export_text() == b.get_id().export_text()


def add_spawnable(seq, cls_or_actor):
    """Spawnable binding from a class (unreal.PointLight) or an actor used as template. Opens the sequence."""
    open_sequence(seq)
    if not hasattr(LSE, 'add_spawnable_from_class'):      # 5.5: only the sequence's own calls exist
        if isinstance(cls_or_actor, unreal.Actor):
            return seq.add_spawnable_from_instance(cls_or_actor)
        return seq.add_spawnable_from_class(cls_or_actor)
    if isinstance(cls_or_actor, unreal.Actor):
        return LSE.add_spawnable_from_instance(seq, cls_or_actor)
    return LSE.add_spawnable_from_class(seq, cls_or_actor)


def section_for(binding, track_cls, seq=None):
    """First section of a track type on a binding, created (over the playback range) if missing."""
    tracks = binding.find_tracks_by_exact_type(track_cls)
    track = tracks[0] if tracks else binding.add_track(track_cls)
    secs = track.get_sections()
    sec = secs[0] if secs else track.add_section()
    if seq is not None and not secs:
        sec.set_range(seq.get_playback_start(), seq.get_playback_end())
    return sec


def channel(section, name):
    """Channel by name: 'Location.X', 'Rotation.Z' (yaw), 'Scale.Y'. Float/bool property sections have one channel."""
    chs = section.get_all_channels()
    for c in chs:
        if str(c.channel_name) == name:
            return c
    if len(chs) == 1:
        return chs[0]
    raise KeyError("%s not in %s" % (name, [str(c.channel_name) for c in chs]))


def key_transform(section, frame, loc=None, rot=None, scale=None, interp=unreal.MovieSceneKeyInterpolation.AUTO):
    """Key location (cm), rotation (pitch, yaw, roll degrees) and/or scale at a display-rate frame."""
    vals = {}
    if loc is not None:
        vals.update(zip(("Location.X", "Location.Y", "Location.Z"), loc))
    if rot is not None:
        vals.update(zip(("Rotation.Y", "Rotation.Z", "Rotation.X"), rot))
    if scale is not None:
        vals.update(zip(("Scale.X", "Scale.Y", "Scale.Z"), scale))
    for name, v in vals.items():
        channel(section, name).add_key(unreal.FrameNumber(int(frame)), float(v), interpolation=interp)


def key_property(seq, binding, prop, keys, track_cls=unreal.MovieSceneFloatTrack, path=None,
                 interp=unreal.MovieSceneKeyInterpolation.LINEAR):
    """Animate a property, keys = {frame: value}. Bind the object that owns the property (light intensity lives on
    the light component). Bool: track_cls=unreal.MovieSceneBoolTrack; actor visibility: MovieSceneVisibilityTrack 'bHidden'."""
    track = binding.add_track(track_cls)
    track.set_property_name_and_path(prop, path or prop)
    sec = track.add_section()
    sec.set_range(seq.get_playback_start(), seq.get_playback_end())
    ch = sec.get_all_channels()[0]
    for f, v in sorted(keys.items()):
        if isinstance(v, bool):
            ch.add_key(unreal.FrameNumber(int(f)), v)
        else:
            ch.add_key(unreal.FrameNumber(int(f)), float(v), interpolation=interp)
    return sec


def value_at(seq, ch, frame):
    """Evaluated channel value at a display-rate frame (interpolated, respects the section range)."""
    return ch.evaluate_keys(seq.make_range(int(frame), 1), seq.get_display_rate())[0]
```
<!-- ue-check:
seq = unreal.load_asset("/Game/SkillTest/ue-sequencer/LS_Shot")
cube = ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cube.Cube"), unreal.Vector(0, 0, 50))
cube.set_actor_label("SK_Box")
b = bind_actor(seq, cube)
sec = section_for(b, unreal.MovieScene3DTransformTrack, seq)
lin = unreal.MovieSceneKeyInterpolation.LINEAR
key_transform(sec, 0, loc=(0, 0, 50), rot=(0, 0, 0), interp=lin)
key_transform(sec, 24, loc=(400, 0, 50), rot=(0, 90, 0), scale=(2, 2, 2), interp=lin)
x12, yaw12 = value_at(seq, channel(sec, "Location.X"), 12), value_at(seq, channel(sec, "Rotation.Z"), 12)
lamp = ACTORS.spawn_actor_from_class(unreal.PointLight, unreal.Vector(0, 200, 300))
lb = bind_actor(seq, lamp.point_light_component)
isec = key_property(seq, lb, "Intensity", {0: 0.0, 24: 5000.0})
vsec = key_property(seq, bind_actor(seq, lamp), "bHidden", {0: False, 30: True}, track_cls=unreal.MovieSceneVisibilityTrack)
sp = add_spawnable(seq, unreal.PointLight)
print("x@12", x12, "yaw@12", yaw12, "I@12", value_at(seq, isec.get_all_channels()[0], 12), "hidden@35", value_at(seq, vsec.get_all_channels()[0], 35))
print("spawnable", sp.is_valid(), len(seq.get_spawnables()), "possessables", len(seq.get_possessables()), "light parent", lb.get_parent().get_display_name())
assert abs(x12 - 200) < 1e-3 and abs(yaw12 - 45) < 1e-3 and sp.is_valid() and same_binding(bind_actor(seq, cube), b)
EAS.save_loaded_asset(seq)
-->

Interpolation: `MovieSceneKeyInterpolation.AUTO` (smooth, default), `LINEAR`, `CONSTANT` (step), `USER`, `BREAK`. Change a key later with `key.set_interpolation_mode(unreal.RichCurveInterpMode.RCIM_LINEAR)`. Remove: `ch.remove_key(key)`, `binding.remove_track(track)`, `binding.remove()`.

## Cameras: CineCamera, camera cut, focal length, orbit move

```python
def add_camera(seq, location=(-600, 0, 200), target=(0, 0, 50), focal=35.0, label="SK_Cam"):
    """Possessable CineCameraActor aimed at target, focused on it, with a camera cut over the whole range.
    Returns (camera actor, actor binding, camera component binding)."""
    loc, tgt = unreal.Vector(*location), unreal.Vector(*target)
    cam = ACTORS.spawn_actor_from_class(unreal.CineCameraActor, loc, unreal.MathLibrary.find_look_at_rotation(loc, tgt))
    cam.set_actor_label(label)
    cc = cam.get_cine_camera_component()
    cc.set_editor_property("current_focal_length", focal)
    fs = cc.get_editor_property("focus_settings")
    fs.focus_method = unreal.CameraFocusMethod.MANUAL
    fs.manual_focus_distance = (tgt - loc).length()
    cc.set_editor_property("focus_settings", fs)
    cb = seq.add_possessable(cam)
    ccb = seq.add_possessable(cc)
    cuts = seq.find_tracks_by_type(unreal.MovieSceneCameraCutTrack)
    cut = cuts[0] if cuts else seq.add_track(unreal.MovieSceneCameraCutTrack)
    sec = cut.add_section()
    sec.set_range(seq.get_playback_start(), seq.get_playback_end())
    sec.set_camera_binding_id(seq.get_binding_id(cb))
    return cam, cb, ccb


def orbit_keys(seq, cam_binding, target=(0, 0, 50), radius=600.0, height=200.0, degrees=90.0, step=6):
    """Orbit around target over the playback range: location + look-at rotation keys every `step` frames."""
    import math
    start, last = seq.get_playback_start(), seq.get_playback_end() - 1
    sec = section_for(cam_binding, unreal.MovieScene3DTransformTrack, seq)
    tgt = unreal.Vector(*target)
    for f in sorted(set(list(range(start, last, step)) + [last])):
        a = math.radians(180.0 + degrees * (f - start) / max(1, last - start))
        loc = unreal.Vector(tgt.x + radius * math.cos(a), tgt.y + radius * math.sin(a), tgt.z + height)
        r = unreal.MathLibrary.find_look_at_rotation(loc, tgt)
        key_transform(sec, f, loc=(loc.x, loc.y, loc.z), rot=(r.pitch, r.yaw, r.roll),
                      interp=unreal.MovieSceneKeyInterpolation.LINEAR)
    return sec
```
<!-- ue-check:
if not gpu_editor():
    print("skip: -nullrhi editor, CineCameraActor would crash it")
else:
    seq = unreal.load_asset("/Game/SkillTest/ue-sequencer/LS_Shot")
    cam, cb, ccb = add_camera(seq, focal=35.0)
    key_property(seq, ccb, "CurrentFocalLength", {0: 35.0, 47: 50.0})
    key_property(seq, ccb, "ManualFocusDistance", {0: 600.0, 47: 400.0}, path="FocusSettings.ManualFocusDistance")
    sec = orbit_keys(seq, cb, degrees=90.0)
    cut = seq.find_tracks_by_type(unreal.MovieSceneCameraCutTrack)[0].get_sections()[0]
    bound = seq.resolve_binding_id(cut.get_camera_binding_id())
    yaw0, yaw47 = value_at(seq, channel(sec, "Rotation.Z"), 0), value_at(seq, channel(sec, "Rotation.Z"), 47)
    print("cut ->", bound.get_display_name(), "keys", channel(sec, "Location.X").get_num_keys(), "yaw", round(yaw0, 2), round(yaw47, 2),
          "props", [str(t.get_property_name()) for t in ccb.get_tracks()], "focus", cam.get_cine_camera_component().focus_settings.manual_focus_distance)
    assert same_binding(bound, cb) and abs(yaw0) < 1e-3 and abs(yaw47 - 90) < 1e-3
    EAS.save_loaded_asset(seq)
-->

`LSE.create_camera(True)` (sequence open) creates a spawnable CineCamera plus a camera cut in one call and returns `(binding, actor)`. Look-at without keys: `cam.lookat_tracking_settings` (`enable_look_at_tracking`, `actor_to_track`). Several cameras: one camera-cut section per shot, each with its own `set_range`.

## Houdini per-frame data → keys

Export in Houdini (runs in `hou`, not UE):

```text
m = node.worldTransformAtTime(hou.frameToTime(f))
frames[f] = {"P": list(m.extractTranslates()), "r": list(m.extractRotates(transform_order="srt", rotate_order="xyz"))}
json.dump({"fps": hou.fps(), "frames": frames}, open(path, "w"))
```

Houdini is right-handed, Y-up, metres; Euler degrees applied X, then Y, then Z about fixed axes (`rotate_order="xyz"`, match the node's order). Positions map to UE as (x*100, z*100, y*100). Rotations can NOT be copied channel by channel (the axis swap flips handedness): rotate the object's axes, swap them, rebuild a Rotator. Houdini cameras look down −Z, UE cameras down +X.

```python
def _hou_rotate(v, rx, ry, rz):
    """Apply a Houdini Euler rotation (degrees, order xyz, fixed axes, right-handed) to a vector."""
    import math
    x, y, z = v
    for axis, deg in (("x", rx), ("y", ry), ("z", rz)):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        if axis == "x":
            y, z = y * c - z * s, y * s + z * c
        elif axis == "y":
            x, z = x * c + z * s, -x * s + z * c
        else:
            x, y = x * c - y * s, x * s + y * c
    return x, y, z


def houdini_to_ue(P, r, is_camera=False):
    """Houdini world position (m) + Euler (deg, xyz) → UE location (cm) and Rotator."""
    fwd = _hou_rotate((0, 0, -1) if is_camera else (1, 0, 0), *r)
    up = _hou_rotate((0, 1, 0), *r)
    swap = lambda v: unreal.Vector(v[0], v[2], v[1])
    return (P[0] * 100.0, P[2] * 100.0, P[1] * 100.0), unreal.MathLibrary.make_rot_from_xz(swap(fwd), swap(up))


def keys_from_houdini(seq, binding, data, is_camera=False, frame_offset=0):
    """data = {"fps": .., "frames": {frame: {"P": [x, y, z], "r": [rx, ry, rz]}}} (dict or JSON path). One linear key
    per frame; angles are unwound so yaw 179 → -179 does not spin. frame_offset=-1: Houdini frame 1 → Sequencer 0."""
    import json
    if isinstance(data, str):
        data = json.load(open(data, encoding="utf-8"))
    sec = section_for(binding, unreal.MovieScene3DTransformTrack, seq)
    prev = None
    for f in sorted(data["frames"], key=float):
        d = data["frames"][f]
        loc, r = houdini_to_ue(d["P"], d.get("r", (0, 0, 0)), is_camera)
        rot = [r.pitch, r.yaw, r.roll]
        if prev:
            rot = [a + 360.0 * round((p - a) / 360.0) for a, p in zip(rot, prev)]
        prev = rot
        key_transform(sec, int(float(f)) + frame_offset, loc=loc, rot=rot, interp=unreal.MovieSceneKeyInterpolation.LINEAR)
    return sec
```
<!-- ue-check:
import json
seq = unreal.load_asset("/Game/SkillTest/ue-sequencer/LS_Shot")
hcam = ACTORS.spawn_actor_from_class(unreal.Actor, unreal.Vector(0, 0, 0))   # camera math only; no CineCamera (nullrhi-safe)
hcam.set_actor_label("SK_HouCam")
hb = seq.add_possessable(hcam)
frames = {str(f): {"P": [0.0, 1.5, 5.0 - 0.1 * f], "r": [0.0, 120.0 + 5.0 * f, 0.0]} for f in range(1, 25)}
sec = keys_from_houdini(seq, hb, json.loads(json.dumps({"fps": 24, "frames": frames})), is_camera=True, frame_offset=-1)
loc0, rot0 = houdini_to_ue([0, 1, 5], [0, 0, 0], True)
_, rot90 = houdini_to_ue([0, 1, 5], [0, 90, 0], True)
yaws = [k.get_value() for k in channel(sec, "Rotation.Z").get_keys()]
print("loc", loc0, "yaw(r=0)", round(rot0.yaw, 2), "yaw(ry=90)", round(rot90.yaw, 2), "keys", len(yaws), "yaw first/last", round(yaws[0], 1), round(yaws[-1], 1))
print("Y@0", value_at(seq, channel(sec, "Location.Y"), 0), "Z@0", value_at(seq, channel(sec, "Location.Z"), 0))
assert loc0 == (0, 500, 100) and abs(rot0.yaw + 90) < 1e-3 and abs(abs(rot90.yaw) - 180) < 1e-3
assert len(yaws) == 24 and all(abs(b - a) < 10 for a, b in zip(yaws, yaws[1:]))
EAS.save_loaded_asset(seq)
-->

## Reading a sequence back

```python
def describe_sequence(seq, max_keys=4):
    """Bindings → tracks → sections → channels with key count and the first keys as (frame, value)."""
    out = {"fps": seq.get_display_rate().numerator, "range": (seq.get_playback_start(), seq.get_playback_end()),
           "tracks": [t.get_class().get_name() for t in seq.get_tracks()], "bindings": []}
    spawn_ids = {b.get_id().to_string() for b in seq.get_spawnables()}
    for b in seq.get_bindings():
        tracks = []
        for t in b.get_tracks():
            secs = []
            for s in t.get_sections():
                chans = {}
                for c in s.get_all_channels():
                    keys = list(c.get_keys())
                    chans[str(c.channel_name)] = (len(keys), [(k.get_time().frame_number.value, k.get_value()) for k in keys[:max_keys]])
                secs.append({"range": (s.get_start_frame() if s.has_start_frame() else None,
                                       s.get_end_frame() if s.has_end_frame() else None), "channels": chans})
            prop = str(t.get_property_name()) if isinstance(t, unreal.MovieScenePropertyTrack) else None
            tracks.append({"type": t.get_class().get_name(), "property": prop, "sections": secs})
        parent = b.get_parent()
        out["bindings"].append({"name": str(b.get_display_name()), "spawnable": b.get_id().to_string() in spawn_ids,
                                "parent": str(parent.get_display_name()) if parent.is_valid() else None, "tracks": tracks})
    return out


def bound_objects(seq, binding):
    """Objects a binding currently resolves to in the editor world (empty for spawnables that are not spawned)."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    return list(seq.locate_bound_objects(binding, world))
```
<!-- ue-check:
seq = unreal.load_asset("/Game/SkillTest/ue-sequencer/LS_Shot")
d = describe_sequence(seq)
box = [b for b in d["bindings"] if b["name"] == "SK_Box"][0]
print(d["fps"], d["range"], d["tracks"], [(b["name"], b["spawnable"], b["parent"], len(b["tracks"])) for b in d["bindings"]])
print(box["tracks"][0]["type"], box["tracks"][0]["sections"][0]["channels"]["Location.X"])
objs = bound_objects(seq, [b for b in seq.get_possessables() if str(b.get_display_name()) == "SK_Box"][0])
print("SK_Box binding ->", [o.get_actor_label() for o in objs])
assert box["tracks"][0]["sections"][0]["channels"]["Location.X"][0] == 2 and objs[0].get_actor_label() == "SK_Box"
-->

## Rendering with Movie Render Queue

```python
MRQ = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)


def mrq_job(seq_path, map_path, out_dir, res=(1920, 1080), fmt="png", frames=None, name="shot"):
    """Replace the editor render queue with one job. seq_path / map_path: object paths of SAVED assets.
    fmt 'png' | 'exr' | 'jpg'. frames=(start, end_exclusive) renders a sub-range."""
    q = MRQ.get_queue()
    q.delete_all_jobs()
    job = q.allocate_new_job(unreal.MoviePipelineExecutorJob)
    job.sequence = unreal.SoftObjectPath(seq_path)
    job.map = unreal.SoftObjectPath(map_path)
    job.job_name = name
    cfg = job.get_configuration()
    out = cfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
    out.output_resolution = unreal.IntPoint(*res)
    out.output_directory = unreal.DirectoryPath(out_dir.replace("\\", "/"))
    out.file_name_format = "{sequence_name}.{frame_number}"
    out.override_existing_output = True
    if frames:
        out.use_custom_playback_range = True
        out.custom_start_frame, out.custom_end_frame = frames
    cfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)          # lit render pass
    cfg.find_or_add_setting_by_class({"png": unreal.MoviePipelineImageSequenceOutput_PNG,
                                      "exr": unreal.MoviePipelineImageSequenceOutput_EXR,
                                      "jpg": unreal.MoviePipelineImageSequenceOutput_JPG}[fmt])
    return job


def render_async():
    """Render the queue inside this editor (PIE executor). Returns at once: frames render while the editor ticks,
    i.e. only AFTER this Python call returns. Poll render_status() from later calls."""
    ex = MRQ.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
    if ex is None:
        raise RuntimeError("MRQ did not start: a render is still active (is_rendering=%s) or the queue is empty" % MRQ.is_rendering())
    return ex


def render_status(out_dir=None, ext="png"):
    import glob, os
    return {"rendering": MRQ.is_rendering(), "files": len(glob.glob(os.path.join(out_dir, "*." + ext))) if out_dir else None}


def render_blocking(out_dir, expected, ext="png", timeout=600):
    """Render in a separate UnrealEditor-Cmd process and wait (sleeping in this call) until `expected` files exist.
    Saves all dirty packages first: the new-process executor silently refuses (returns None) while any are unsaved."""
    import glob, os, time
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    if MRQ.render_queue_with_executor(unreal.MoviePipelineNewProcessExecutor) is None:
        raise RuntimeError("MRQ did not start (is_rendering=%s)" % MRQ.is_rendering())
    t0, n = time.time(), 0
    while time.time() - t0 < timeout:
        n = len(glob.glob(os.path.join(out_dir, "*." + ext)))
        if n >= expected:
            time.sleep(1.0)              # let the last file finish writing
            break
        time.sleep(1.0)
    return n, round(time.time() - t0, 1)
```
<!-- ue-check:
if not gpu_editor():
    print("skip: -nullrhi editor cannot render")
else:
    import os, shutil
    LEVELS.save_current_level()
    EAS.save_loaded_asset(unreal.load_asset("/Game/SkillTest/ue-sequencer/LS_Shot"))
    out = os.path.join(os.path.dirname(FIXTURES), "mrq_out")
    shutil.rmtree(out, ignore_errors=True)
    mrq_job("/Game/SkillTest/ue-sequencer/LS_Shot.LS_Shot", "/Game/SkillTest/ue-sequencer/L_Shot.L_Shot", out, res=(320, 180), frames=(0, 4))
    n, secs = render_blocking(out, 4, timeout=240)
    print("new-process render:", n, "png in", secs, "s", sorted(os.listdir(out)))
    assert n == 4
-->

Use `render_async` (PIE executor) by default — the editor stays responsive. Each `ue_execute_python` call blocks the game thread, so a render started in one call only advances between calls: start it, then call `render_status(out_dir)` in later calls until `rendering` is False and the file count matches (5 frames at 320×180 took ~5 s). Never `time.sleep`-wait for a PIE render inside the same call — nothing renders until the call returns. `render_blocking` (new-process executor) renders in a separate process, so one call can wait for it (4 frames ≈ 10 s including process start). Only one render at a time: `MRQ.is_rendering()` stays True until the editor ticks after the render ends, so start the next render in a later call (otherwise `render_queue_with_executor` returns None and logs "cannot be called while already rendering"). `executor.cancel_all_jobs()` also takes effect only on a later tick.

```python
def start_shot_render(out_dir, fmt="exr"):
    """Queue the test shot (3 frames, 320x180 EXR) and start an async PIE render; returns the executor class and status."""
    mrq_job("/Game/SkillTest/ue-sequencer/LS_Shot.LS_Shot", "/Game/SkillTest/ue-sequencer/L_Shot.L_Shot", out_dir,
            res=(320, 180), fmt=fmt, frames=(0, 3), name="async")
    return render_async().get_class().get_name(), render_status(out_dir, fmt)
```
<!-- ue-check:
if not gpu_editor():
    print("skip: -nullrhi editor cannot render")
else:
    import os
    if MRQ.is_rendering():      # the new-process executor of the previous call is only released on a later editor tick
        try:
            start_shot_render(os.path.join(os.path.dirname(FIXTURES), "mrq_async"))
            raise AssertionError("expected busy error")
        except RuntimeError as e:
            print("busy as expected:", e)
    else:
        print(start_shot_render(os.path.join(os.path.dirname(FIXTURES), "mrq_async")))
        assert MRQ.is_rendering()
-->

## Pitfalls / Limits
- Binding proxies and `Guid` structs don't compare with `==` (False even for the same binding); use `same_binding` (GUID text).
- Deprecated in 5.7: `MovieSceneSequence.add_spawnable_from_class/_instance` (use `LevelSequenceEditorSubsystem.add_spawnable_from_*`, sequence open), `add_marked_frame` / `get_marked_frames` (use `add_marked_frame_to_sequence` / `get_marked_frames_from_sequence`), `SequencerTools.render_movie` (legacy capture — use Movie Render Queue), `LevelSequenceEditorBlueprintLibrary.get_current_time` / `set_current_time` (use `get_global_position` / `set_global_position`).
- A possessable binds to an actor of the level that was open when it was made; in another level it resolves to nothing (`bound_objects` is empty).
- `get_keys()` also returns keys outside the section / playback range; `evaluate_keys` respects the section.
- Property names are the C++ ones (`Intensity`, `CurrentFocalLength`, `bHidden` for the visibility track); nested properties need the path (`FocusSettings.ManualFocusDistance`).
- Rendering needs a GPU editor (not `-nullrhi`); spawning a `CineCameraActor` in a `-nullrhi` editor crashes UE 5.7 (check `gpu_editor()` first). An empty level renders flat white or black (auto exposure, no sky); add a light / sky for a usable image.
- `MoviePipelineOutputSetting.custom_end_frame` is exclusive; files are numbered by sequence frame (`{frame_number}`, 4 digits).
