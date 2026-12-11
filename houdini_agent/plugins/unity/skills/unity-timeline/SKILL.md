---
name: unity-timeline
description: Unity Timeline (com.unity.timeline) with unity_timeline_edit / unity_timeline_describe / unity_timeline_preview — TimelineAsset and PlayableDirector setup, track types (animation, activation, audio, control, group, signal), bindings, clips (start, duration, speed, clip-in, ease, blends, loop, offsets), director wrap modes and play-on-awake, edit-mode preview vs Play mode, cinematics with cameras (Cinemachine is a separate package), signals and markers, and pitfalls. Load before building cutscenes, scripted sequences or any timed choreography in Unity.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity Timeline

Clips, controllers and rigs: `unity-animation`. Core conventions: `unity-editor-core`.

## Package
Timeline is a package. If the tools answer that `com.unity.timeline` is missing, ask the user before adding it: add `"com.unity.timeline": "1.7.7"` (Unity 2022.3; Unity 6 ships 1.8.x — use the version Package Manager offers) to `Packages/manifest.json` `dependencies`, then `unity_compile` (Unity resolves the package and reloads). New 3D projects from the standard templates usually include it.

## Model
- **TimelineAsset** (`.playable`): tracks → clips / markers. Asset only; it plays nothing by itself.
- **PlayableDirector** (component on a scene object): plays one TimelineAsset and holds the **bindings** (track → scene object) and exposed references (control clip sources). The same asset can be used by several directors with different bindings.
- Track kinds: **Animation** (binds an Animator; plays clips, overrides the Animator's controller while active), **Activation** (binds a GameObject; active during clips, inactive outside), **Audio** (binds an AudioSource), **Control** (no binding; clips activate a scene object / instantiate a prefab and drive its nested directors, particle systems, ITimeControl), **Group** (folder; can hold tracks), **Signal** (binds a SignalReceiver; markers fire signals), **Playable** (custom PlayableAsset scripts). Cinemachine, Recorder and other packages add their own track types — `add_track` accepts their full type name.

## unity_timeline_edit
One call = `timeline` (`Assets/…/X.playable`) and/or `director` (object), ordered `ops`, one Undo group, per-op results (`ok` / `error`, later ops continue unless `stop_on_error`), final `tracks` summary. A failed `add_clip` is rolled back.
- `create`: makes the asset if missing; with `director`, creates the object if missing, adds a PlayableDirector, points it at the asset (`play_on_awake` default true). Accepts the `settings` fields.
- `settings`: `duration` (sets fixed length), `duration_mode` (`based_on_clips` = ends with the last clip), `frame_rate`, `wrap_mode`, `play_on_awake`, `initial_time`, `update_mode`.
- Tracks are addressed by name, `"Group/Name"`, or `"#index"` (describe order). `bind` adds the component the track needs (Animator / AudioSource / SignalReceiver).
- Clips: `start`, `duration` (default = source length / speed), `speed`, `clip_in` (skip into the source), `ease_in` / `ease_out` (fade from / to the pose underneath; animation and audio only), `name`; animation: `loop` (true/false; otherwise the clip's own loop setting), `position` / `rotation` clip offsets. Modify / remove with `index` (sorted by start) or `clip_name`.
- Overlapping two clips on one animation / audio track creates an automatic cross-blend (`blend_in` / `blend_out` in describe). Put clips that should mix rather than replace on separate tracks (later tracks override earlier ones; use an AvatarMask-ed override track via C# for partial bodies).

Cutscene example:
```json
{"timeline": "Assets/Cutscenes/Intro.playable", "director": "IntroDirector", "ops": [
 {"op": "create", "frame_rate": 30, "wrap_mode": "Hold"},
 {"op": "add_track", "type": "animation", "name": "Hero", "bind": "Hero"},
 {"op": "add_clip", "track": "Hero", "clip": "Assets/Anim/Loco.fbx:Walk", "start": 0, "duration": 3, "loop": true},
 {"op": "add_clip", "track": "Hero", "clip": "Assets/Anim/Wave.fbx", "start": 2.7, "ease_out": 0.3},
 {"op": "add_track", "type": "animation", "name": "Door", "bind": "Door"},
 {"op": "add_clip", "track": "Door", "clip": "Assets/Anim/DoorOpen.anim", "start": 1},
 {"op": "add_track", "type": "activation", "name": "Sparks", "bind": "FX/Sparks", "post_playback": "Inactive"},
 {"op": "add_clip", "track": "Sparks", "start": 1.2, "duration": 0.8},
 {"op": "add_track", "type": "signal", "name": "Events", "bind": "GameFlow"},
 {"op": "add_marker", "track": "Events", "time": 4, "signal": "Assets/Cutscenes/Signals/IntroDone.signal"}]}
```

## Director, wrap modes, playback
- `wrap_mode` (DirectorWrapMode) at the end: `Hold` keeps the last frame (cutscene end poses), `Loop` restarts (ambient loops), `None` stops and releases the bound objects (they return to their own Animator / state).
- `play_on_awake` starts with the scene; otherwise a script calls `director.Play()`. `initial_time` is where it starts. `update_mode`: `GameTime` (scaled), `UnscaledGameTime` (plays during pause), `DSPClock` (audio-synced), `Manual` (script sets `time` + `Evaluate()`).
- Activation track `post_playback` decides the object's state after the director stops: `Active`, `Inactive`, `Revert` (what it was before), `LeaveAsIs`.
- Animation track `track_offset`: `ApplyTransformOffsets` (clips play relative to the track `position` / `rotation`, default for tracks created by script), `ApplySceneOffsets` (relative to where the object stands in the scene), `Auto`. Root motion of humanoid clips moves the bound character through the shot; set clip `position` / `rotation` to place each clip.
- While an animation track drives an Animator, the Animator's own controller is overridden; after the timeline (wrap `None` / director stopped) the controller resumes.

## Preview vs Play
- `unity_timeline_preview(director, time | frame)` evaluates the director at that time in edit mode, like scrubbing the Timeline window: bound objects pose / activate, then `unity_capture_view` (scene `frame=[...]`, or `source="camera"` for the shot). It records what the tracks drive in AnimationMode, so the scene is not modified; `action="stop"` restores everything (also automatic on save, entering Play, script reload, and before any `unity_timeline_edit`). Scripts, physics, particles' simulation and signal reactions do not run in preview.
- `unity_play(action="enter")` for the real thing (play_on_awake directors start), check `unity_timeline_describe(director=)` → `director.time` / `playing`, capture with `source="camera"`, `unity_read_console` for errors. Exit Play before editing.
- Preview and `unity_animation_sample` share AnimationMode: stop one before the other; an open Timeline / Animation window in preview mode also blocks it (ask the user to close the preview).

## Cameras and cinematics
- Without Cinemachine: animate the camera object with an animation track (keyframed .anim via `unity_animation_clip_edit(action="create")` on a camera rig: position / rotation curves on `""`, field of view via `type="Camera", property="field of view"`), or switch between several cameras with activation tracks (one active camera at a time; the active camera with the highest depth renders).
- **Cinemachine** (`com.unity.cinemachine`, separate package — ask before adding): virtual cameras + a CinemachineBrain on the main camera; its Cinemachine Track (namespace differs between Cinemachine 2.x and 3.x / Unity 6) binds the Brain, clips reference virtual cameras and overlapping clips blend shots. Use `unity_api_search("CinemachineTrack")` to get the exact type, then `add_track` with it; clip setup needs `unity_execute_csharp`.
- Houdini cameras exported in FBX import as animated Camera objects; play the camera's clip on an animation track bound to an Animator on the camera's root.

## Signals and markers
- Signal = `.signal` asset (an event name). `add_marker` creates the asset if missing. A **SignalEmitter** on a signal track fires to the track's bound **SignalReceiver**; markers on the timeline's own marker row (`track` omitted / `"markers"`) fire to receivers on the director's GameObject.
- The receiver's reactions (UnityEvents calling script methods) are set in the Inspector or in C#: `receiver.AddReaction(signalAsset, unityEvent)` with `UnityEventTools.AddPersistentListener(unityEvent, target.Method)`; then `EditorUtility.SetDirty(receiver)`. `emit_once` fires only the first time in looping timelines; `retroactive` fires when playback starts after the marker.
- Animation events inside clips still fire under Timeline (the Animator's GameObject needs a receiver method or Unity logs an error per event).

## Pitfalls
- Unbound tracks do nothing — `unity_timeline_describe` shows `(unbound, needs X)`; `unity_timeline_preview` lists `unbound_tracks`. Bindings live in the director in the scene: save the scene (`unity_save`), duplicating the asset does not copy bindings.
- A timeline asset is shared: editing it changes every director using it.
- Clips must start ≥ 0; the timeline's length is the last clip end unless `duration` (fixed) is set — clips beyond a fixed duration never play.
- Humanoid clips on an animation track need the bound Animator's avatar to be humanoid; Generic clips need matching bone paths.
- Activation track outside its clips forces the object inactive while the director plays — don't use it for objects other systems also toggle.
- Control clips activate their source object only during the clip; the source should not also be bound to another track.
- Changing a TimelineAsset while it plays in Play mode rebuilds the graph; edit in edit mode.

## Current vs obsolete

| Use | Avoid | Notes |
|---|---|---|
| `timeline.editorSettings.frameRate` | `editorSettings.fps` | Obsolete since Timeline 1.6 |
| `TimelineAsset.CreateTrack(type, parent, name)`, `track.CreateClip(asset)` / `CreateDefaultClip()`, `DeleteTrack`, `track.DeleteClip` | Editing the .playable YAML | |
| `UnityEditor.Timeline.UndoExtensions.Register*` before script edits | No Undo | |
| `director.SetGenericBinding(track, obj)` / `SetReferenceValue` | Serialized-property hacks on the director | |
| `TimelineEditor.Refresh(RefreshReason.ContentsModified)` after script edits | Reopening the window | |
| Signals (`SignalEmitter` / `SignalReceiver`) | Custom marker scripts for simple events | |
