---
name: unity-animation
description: Unity character and prop animation with the unity_animator_* / unity_animation_* tools — AnimatorController authoring (layers, avatar masks, parameters, states, sub-state machines, blend trees, transitions and exit time), Write Defaults and root motion pitfalls, Humanoid vs Generic rigs, avatars and retargeting, model clip import settings (splitting takes, loop, root transform baking), keyframed .anim assets for props, animation events, the Houdini KineFX / FBX → Unity workflow, verifying with unity_animation_sample + unity_capture_view and unity_play, and current vs obsolete animation APIs (Unity 2022.3 and Unity 6). Load before any Animator or animation-clip work.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity animation

Cutscenes / sequenced shots are `unity-timeline`. Importing the FBX itself is `unity-import`. Core conventions (object specs, Undo, saving): `unity-editor-core`.

## Tools

| Need | Tool |
|---|---|
| What clips a model / folder / .anim has (length, frames, loop, humanoid, root motion speed, events, import ranges, takes) | `unity_animation_clips(path=, details=)` |
| Split takes into clips, loop / root-motion bake settings, rig type, avatar source, events on model clips | `unity_animation_clip_edit(action="import_settings", path=model, clips=[...])` |
| Keyframed .anim for props (doors, spinners, lights, toggles) | `unity_animation_clip_edit(action="create", path=, curves=[...])`, events: `action="set_events"` |
| Build / change an AnimatorController, assign it | `unity_animator_edit(controller=, ops=[...])` |
| Read a controller (or an object's Animator; live state in Play mode) | `unity_animator_describe(controller= / object=)` |
| See a pose without entering Play | `unity_animation_sample(object=, clip=, time= / frame= / normalized_time=)` → `unity_capture_view(frame=[obj])` → `unity_animation_sample(action="stop")` |
| See it run (transitions, parameters driven by scripts) | `unity_play(action="enter")`, `unity_animator_describe(object=)` (runtime layers / params), `unity_capture_view(source="camera")`, `unity_read_console` |

Clip specs everywhere: `"Assets/A/Walk.anim"`, `"Assets/A/Hero.fbx:Walk"` (model sub-clip), or `"Assets/A/Hero.fbx"` when the model holds exactly one clip. Errors list the valid clip names.

## unity_animator_edit
- One call = `controller` + ordered `ops`, one Undo group (Ctrl+Z reverts the whole batch), per-op `results` with `ok` / `error`; later ops still run unless `stop_on_error=true`. A failed `add_state` / `add_transition` is rolled back (no half-built state). The asset is saved at the end; `summary` lists layers / state counts / parameters.
- Start a new controller with `{"op":"create"}` (idempotent: `existed:true`).
- States are addressed by name (searched through the layer incl. sub-state machines) or path `"Air/Fall"`; `layer` = name or index (default 0); `machine` = sub-state-machine path for new states.
- Transition sources: state, `AnyState`, `Entry`; destinations: state, `Exit`, or a sub-state-machine name. Conditions `[[param, mode, threshold]]`: float → `greater` / `less`; int → also `equals` / `not_equal`; bool → `if` / `if_not` (`[param]` = true, `[param, false]`); trigger → `[param]`. Wrong mode for the type is rejected.
- `has_exit_time` defaults to true only when there are no conditions (a transition with neither is ignored by Unity — describe flags it).
- Blend tree children need `threshold` (1D), `position` [x, y] (2D) or `direct_parameter` (Direct); a child can be a nested `blend_tree`. Missing parameters used by trees / speed / time are created as float automatically (`added_parameters`).

Locomotion example:
```json
{"controller": "Assets/Characters/Hero.controller", "ops": [
 {"op": "create"},
 {"op": "add_parameter", "name": "Speed", "type": "float"},
 {"op": "add_parameter", "name": "Jump", "type": "trigger"},
 {"op": "add_state", "name": "Locomotion", "default": true, "blend_tree": {"type": "1d", "parameter": "Speed", "children": [
   {"motion": "Assets/Anim/Idle.fbx", "threshold": 0},
   {"motion": "Assets/Anim/Loco.fbx:Walk", "threshold": 1.5},
   {"motion": "Assets/Anim/Loco.fbx:Run", "threshold": 5}]}},
 {"op": "add_state", "name": "Jump", "motion": "Assets/Anim/Jump.fbx"},
 {"op": "add_transition", "from": "AnyState", "to": "Jump", "conditions": [["Jump"]], "duration": 0.1, "can_transition_to_self": false},
 {"op": "add_transition", "from": "Jump", "to": "Locomotion", "exit_time": 0.9, "duration": 0.2},
 {"op": "assign", "objects": ["Hero"], "apply_root_motion": true}]}
```
Use 1D thresholds equal to the clips' real forward speed (`average_speed[2]` from `unity_animation_clips`, m/s) so feet don't slide; 2D directional trees use the clip's velocity direction as position.

## Animator rules
- **Parameters** drive everything; scripts set them (`animator.SetFloat("Speed", v)`, `SetTrigger`). Cache ids with `Animator.StringToHash`. Triggers stay set until consumed — reset them (`ResetTrigger`) if a transition may not fire.
- **Exit time** is normalized (0.9 = 90 % of the source state; > 1 waits extra loops). With `has_exit_time` and conditions, both must be true. `duration` is seconds when `fixed_duration` (default) else normalized. `offset` = normalized start time in the destination.
- **Interruption**: `interruption=source|destination|...` lets other transitions cut in; use for responsive any-state actions. `can_transition_to_self=false` on AnyState transitions or they restart every frame while the condition holds.
- **Entry / default**: the layer's default state plays first; Entry transitions choose a state when entering a (sub) state machine; reaching `Exit` from a sub-machine returns to the parent's Entry.
- **Layers**: layer 0 weight is always 1. Higher layers override (or add, `blending=additive` — additive clips must be authored relative to a reference pose) lower ones, restricted by an AvatarMask (`create_avatar_mask`: humanoid body parts for Humanoid rigs, `transforms_from` + `active_transforms` bone paths for Generic). Upper-body layer: mask with Body / Head / arms / fingers on, legs + root off. Synced layers reuse another layer's states with different motions (`synced_layer`).
- **Write Defaults**: on (Unity default) a state writes the default value of every property animated anywhere in the controller that its own motion doesn't animate; off it keeps the last written value. Pick one convention per controller — mixing causes properties that "stick" or snap back. Empty states with Write Defaults on reset everything to defaults. If a prop toggled by one state stays visible after leaving it, this is the cause.
- **Root motion**: `apply_root_motion=true` moves the GameObject by the clip's root movement (characters walking for real); false keeps it in place (in-place locomotion driven by a CharacterController / script). With a script implementing `OnAnimatorMove`, the script owns root motion. Mismatched settings = character drifts or moonwalks.
- Animator Override Controllers swap clips of an existing controller per character (create with C#: `new AnimatorOverrideController(baseController)`, `overrides[clip] = newClip`, save with `AssetDatabase.CreateAsset(..., ".overrideController")`).
- State machine behaviours (`StateMachineBehaviour` scripts) and IK (`OnAnimatorIK`, layer `ik_pass`) are code — `unity-scripting` + `unity_execute_csharp` (`state.AddStateMachineBehaviour<T>()`).

## Humanoid vs Generic
- **Generic**: any hierarchy (props, creatures, KineFX skeletons). Clips bind to exact transform paths — a clip only plays on a rig with the same bone names / hierarchy. Root motion needs `root_motion_node` (the bone that carries the motion, e.g. `root`), set via `import_settings`.
- **Humanoid** (`animation_type="Human"`): Unity maps bones to its muscle space (Avatar). Clips retarget between any humanoid characters; supports foot IK, mirroring, Avatar masks by body part. Requires hips, spine, chest, neck?, head, upper/lower arms and legs, hands, feet; fingers/toes optional. The model should be in (or near) T-pose. Check `unity_animation_clips(path=model)` → `avatar.valid` and `unity_read_console(level="warning")` for mapping errors.
- Animation-only FBX files share the character's avatar: `import_settings(path=anim.fbx, animation_type="Human", avatar_from="Assets/Characters/Hero.fbx")`. The character's Animator needs that humanoid avatar (`assign` with `avatar=model path`).
- Root transform per clip (`root_rotation` / `root_y` / `root_xz`): `bake_into_pose=true` keeps that component in the pose (no root motion for it): bake rotation + Y for straight walks/idles, keep XZ for locomotion; bake all three for in-place clips. `based_upon`: `body_orientation` / `center_of_mass` (Humanoid default), `original` (as authored — use for Generic or when the export's root is correct), `feet` for Y. `loop_pose` blends the last frame to the first; check `loop_time` on cycles.
- Mirroring (`mirror`) works only for Humanoid clips.

## Clip import settings
- Unity creates one clip per take by default (`note` in `unity_animation_clips` when not yet customized). Split a long take: `clips=[{"name": "Walk", "take": "Take 001", "first_frame": 31, "last_frame": 67, "loop_time": true}]` — frames are in the source file's frame rate (`takes[].sample_rate`). `replace_clips=true` makes the list exhaustive; `remove_clips` deletes some.
- Renaming a model clip (`new_name`) keeps references in controllers. Removing it breaks them (states show `motion: null`).
- `events` on model clips: `time` (s), `frame`, or `normalized_time`; the receiving GameObject (the Animator's) needs a script method with that name or Unity logs "AnimationEvent has no receiver" each time it fires.
- `compression=Off` for precise mocap / KineFX checks, `Optimal` for shipping; `resample_curves=false` keeps Euler curves as authored (fixes some gimbal flips, keyframe reduction then limited).

## Keyframed .anim (props)
- `curves` path is relative to the object that will play the clip (its Animator / Animation / Timeline binding), `""` for itself. `rotation` / `localPosition` / `localScale` take `[x, y, z]` keys (Euler degrees, local space); a single component `rotation.y` animates rotation and fills the other axes with 0. `type="GameObject", property="active"` toggles visibility (step keys). Other components: serialized names (`Light` `m_Intensity`, `MeshRenderer` `material._Color.r` / `material._BaseColor.r`).
- `interpolation`: `smooth` (auto tangents, eases at the ends), `linear` (constant speed — spinners, conveyors), `constant` (steps). Per-key tangents via `{time, value, in_tangent, out_tangent}`.
- A clip that animates the root object's own position moves it to absolute local coordinates — animate a child (`path="Panel"`) or put the object under a parent so it can be placed anywhere. Doors: pivot at the hinge (parent empty at the hinge, mesh as child offset by half its width).
- To play it: `unity_animator_edit` with a one-state controller (`add_state` with `motion`, `default=true`, `assign`), or a Timeline animation track. `legacy=true` only for the old `Animation` component.

## Verify
1. `unity_animator_describe` — states have motions, no `warning`, parameters as expected.
2. `unity_animation_sample(object, clip, normalized_time=0.25)` then `unity_capture_view(frame=[object], yaw=90)`; sample several times to check the cycle. It runs in AnimationMode: the scene is not modified and `stop` restores the rest pose (also automatic on save / Play / script reload). Humanoid clips need the object's Animator to have a humanoid avatar. Root motion of the sample moves the object only visually.
3. In Play: set parameters with `unity_execute_csharp` (`GameObject.Find("Hero").GetComponent<Animator>().SetFloat("Speed", 3)`), then `unity_animator_describe(object=)` shows current state / normalized time per layer, and `unity_capture_view(source="camera")`. Leave Play before editing scene objects.
- `unity_animation_sample` and `unity_timeline_preview` share Unity's AnimationMode: stop one before starting the other, and close the Animation window's preview if it holds it.

## Houdini (KineFX / FBX) → Unity
- Export characters with **ROP FBX Character Output** (skin + skeleton, optional animation) and animation-only clips with **ROP FBX Animation Output**; meters, Y-up. Keep joint names stable between exports (Generic clips bind by path).
- Give the skeleton a `root` joint at the ground under the hips for Generic root motion; set `root_motion_node="root"` and bake rotation / Y as needed. For Humanoid the root comes from the hips' center of mass; a static `root` joint is fine.
- Rest pose: export the character in T-pose (or apply it before export) when it will be Humanoid; A-pose works but the avatar needs manual adjustment (Configure Avatar UI — ask the user).
- One clip per take: name takes in Houdini (one ROP per clip) or export a long range and split with `import_settings` clips by frame range. Houdini's $FPS (24 by default) is preserved; Unity plays at clip frame rate — don't "fix" it.
- Blend shapes export as FBX blend shapes (SkinnedMeshRenderer `blendShapeWeights`, animate via curves `type="SkinnedMeshRenderer"`, `property="blendShape.<Name>"`).
- After import: `unity_animation_clips(path=folder)` (takes, lengths, humanoid flag), instantiate with `unity_create_object(asset=model)`, check scale with `unity_get_object` bounds (character ~1.8 m tall), then sample a clip and capture.

## Current vs obsolete

| Use | Avoid | Notes |
|---|---|---|
| `Animator` + AnimatorController (Mecanim) | `Animation` component + legacy clips | Legacy only for very simple prop loops in old projects; Timeline or a one-state controller instead |
| `UnityEditor.Animations.AnimatorController` / `AnimatorStateMachine` / `BlendTree` APIs | Editing the .controller YAML | Tools wrap these |
| `AnimationUtility.SetEditorCurve` / `GetCurveBindings` | `AnimationClip.SetCurve` in editor code | SetCurve is runtime / legacy-oriented, no Euler handling |
| `ModelImporter.clipAnimations` (+ `defaultClipAnimations`) | `ModelImporter.splitAnimations`, `animations` | |
| `ModelImporter.avatarSetup` + `sourceAvatar` | Setting only `sourceAvatar` | |
| `Animator.keepAnimatorStateOnDisable` | `keepAnimatorControllerStateOnDisable` | Renamed (old name obsolete in 2022.2+) |
| `Animator.StringToHash` ids | String-based calls in hot loops | |
| Playables API (`AnimationClipPlayable`, `AnimationMixerPlayable`) for code-driven blending | Legacy `Animation.CrossFade` | |
