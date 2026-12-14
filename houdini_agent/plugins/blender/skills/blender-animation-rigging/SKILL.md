---
name: blender-animation-rigging
description: Animation and rigging in Blender from Python — keyframes (keyframe_insert, fcurves, interpolation), layered actions and slots (4.4+), NLA, frame range / fps, armatures (edit_bones, automatic weights, vertex groups), pose bones and constraints (IK, Copy Rotation, Damped Track), shape keys, drivers, importing Meshy rigged GLB and exporting animation to game engines (FBX / glTF options, root motion). Load before animating, rigging or exporting animated assets.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender animation & rigging

Keyframes, frame range and fps: `blender_animate` (`set=[{path:"location", keys:[[1,[0,0,0]],[24,[0,0,2]]], interpolation:"LINEAR"}]`, rotation in degrees, `null` skips a component, `index` keys one; `delete`, `cycle`, `action` rename, `scene={frame_start, frame_end, fps}`; `on="data"` for light / camera values, `on="shape_keys"`, `on="material"` + `material=` for node inputs; bone paths `pose.bones["Hand"].rotation_quaternion`). It handles 4.4+ layered actions / slots and canonical paths. Read curves with `blender_get_animation(object=…, path=…, keys=…)`. Rigging, constraints, drivers, NLA and baking: `blender_execute_python` (`import math` yourself — only bpy, bmesh, mathutils, np, C, D are preloaded). Inspect with `blender_get_object` (it reports action, frame range, vertex groups, shape keys, constraints). Look at a pose with `blender_capture_view(frame=["Rig"])` after `C.scene.frame_set(f)`. Export details: `blender-pipeline`.

## Scene timing
`scn.frame_start / frame_end`, `scn.render.fps` (+ `fps_base`, real fps = fps / fps_base), `scn.frame_set(f)` (evaluates everything; `scn.frame_current = f` does not), preview range `scn.use_preview_range`, `scn.frame_preview_start/end`. Game engines: match the engine's sample rate (30 or 60) before keying.

## Keyframes
```python
ob = D.objects["Cube"]
ob.location = (0, 0, 0);  ob.keyframe_insert(data_path="location", frame=1)
ob.location.z = 2;        ob.keyframe_insert("location", index=2, frame=24)       # only Z
ob.rotation_euler.z = math.radians(90); ob.keyframe_insert("rotation_euler", frame=24)
pb = D.objects["Rig"].pose.bones["head"]
pb.rotation_mode = 'XYZ'  # pose bones default to QUATERNION — key the channel that matches
pb.rotation_euler = (math.radians(20), 0, 0); pb.keyframe_insert("rotation_euler", frame=1, group="head")
```
Signature: `keyframe_insert(data_path, index=-1, frame=current, group="", options=set(), keytype='KEYFRAME')`; works on any ID / struct (object, pose bone, shape key `key_block.keyframe_insert("value")`, material node input `inp.keyframe_insert("default_value")`). `keyframe_delete` mirrors it. Data paths from the owner ID: `pb.path_from_id("rotation_euler")` → `'pose.bones["head"].rotation_euler'`.

### FCurves (4.5)
```python
ad = ob.animation_data; act = ad.action
from bpy_extras import anim_utils
cb = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)   # 4.4+
for fc in cb.fcurves:
    for kp in fc.keyframe_points:
        kp.interpolation = 'LINEAR'          # CONSTANT LINEAR BEZIER SINE QUAD CUBIC QUART QUINT EXPO CIRC BACK BOUNCE ELASTIC
    fc.extrapolation = 'CONSTANT'            # or 'LINEAR'
fc = cb.fcurves.find("location", index=2)
fc.evaluate(12.0)                            # value at frame
fc.keyframe_points.insert(48, 0.0, options={'FAST'}); fc.update()
fc.modifiers.new('CYCLES')                   # loop; types GENERATOR FNGENERATOR ENVELOPE CYCLES NOISE LIMITS STEPPED
```
`kp.easing` ∈ `AUTO, EASE_IN, EASE_OUT, EASE_IN_OUT`; handles `kp.handle_left_type` ∈ `FREE, ALIGNED, VECTOR, AUTO, AUTO_CLAMPED`. `act.frame_range` gives the keyed range. In 4.4/4.5 the legacy `act.fcurves` still works (proxies the first slot); in 5.x it is removed — use the channelbag (verify with `blender_api_describe("Action")`).

## Layered actions & slots (4.4+)
Actions are layered (`act.is_action_layered`); one action can animate several IDs, each through a **slot**. Verified in 4.5: `Action.slots`, `Action.layers`, `AnimData.action_slot`, `AnimData.action_suitable_slots`, `AnimData.last_slot_identifier`, `NlaStrip.action_slot`.
- `keyframe_insert` creates the action, a slot (`identifier` like `"OBCube"`: 2-letter ID type + name), one layer and one keyframe strip automatically.
- Assigning `ad.action = act` auto-picks a matching slot; otherwise set `ad.action_slot = act.slots["OBCube"]`. No slot → the action is assigned but nothing animates.
- Build an action by hand:
```python
act = D.actions.new("Walk")
slot = act.slots.new(id_type='OBJECT', name="Rig")
strip = act.layers.new("Layer").strips.new(type='KEYFRAME')
fc = strip.channelbag(slot, ensure=True).fcurves.new('pose.bones["root"].location', index=1)
fc.keyframe_points.insert(1, 0.0); fc.keyframe_points.insert(25, 1.4)
rig.animation_data_create(); rig.animation_data.action = act; rig.animation_data.action_slot = slot
```
4.2–4.3: no slots — `act.fcurves.new(data_path, index=, action_group=)` directly.
- Keep clips alive with a fake user: `act.use_fake_user = True` (unassigned actions with 0 users are purged on save).

## NLA
```python
tr = ad.nla_tracks.new(); tr.name = "Base"
st = tr.strips.new("Walk", 1, act)          # name, start frame, action
st.repeat = 2; st.blend_type = 'REPLACE'    # REPLACE COMBINE ADD SUBTRACT MULTIPLY
ad.action = None                            # free the active slot so the NLA plays
```
`st.action_slot` selects the slot for that strip (4.4+). `ad.use_nla`, `tr.mute`, `tr.is_solo`. Bake NLA/constraints to keys: `bpy.ops.nla.bake(frame_start=1, frame_end=120, only_selected=True, visual_keying=True, clear_constraints=False, bake_types={'POSE'})` (pose mode, bones selected), or `anim_utils.bake_action_objects(...)`.

## Armatures
```python
arm = D.objects.new("Rig", D.armatures.new("RigData")); C.scene.collection.objects.link(arm)
for o in C.view_layer.objects: o.select_set(False)
arm.select_set(True); C.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
eb = arm.data.edit_bones
root = eb.new("root");  root.head = (0, 0, 0); root.tail = (0, 0.3, 0)
sp = eb.new("spine");   sp.head = (0, 0, 1);   sp.tail = (0, 0, 1.5); sp.parent = root
hd = eb.new("head");    hd.head = sp.tail;     hd.tail = (0, 0, 1.8); hd.parent = sp; hd.use_connect = True
ik = eb.new("ik_hand"); ik.head = (0.5, 0.3, 1); ik.tail = (0.5, 0.3, 1.2); ik.use_deform = False
bpy.ops.object.mode_set(mode='OBJECT')
```
- `edit_bones` exist **only in Edit Mode** — references become invalid after leaving it; afterwards use `arm.data.bones` (rest data, read-only transforms) and `arm.pose.bones` (animatable).
- Bone axis: Y points head→tail; `roll` rotates around it. Bones from `edit_bones.new` deform by default (`use_deform`) — turn off for controls / IK targets.
- Bone collections (4.0+): `arm.data.collections.new("Controls")`, `coll.assign(bone)`.

## Skinning
```python
for o in C.view_layer.objects: o.select_set(False)
body.select_set(True); arm.select_set(True); C.view_layer.objects.active = arm   # armature active, last
bpy.ops.object.parent_set(type='ARMATURE_AUTO')      # also ARMATURE_NAME (empty groups), ARMATURE_ENVELOPE, ARMATURE
```
Adds an Armature modifier and one vertex group per deform bone. Fails or gives zero weights on non-manifold / disconnected / tiny meshes (merge by distance, scale up temporarily, or weight manually). Cap influences for engines: with the mesh active, `bpy.ops.object.vertex_group_limit_total(limit=4)` then `bpy.ops.object.vertex_group_normalize_all(lock_active=False)`.
Manual: `vg = body.vertex_groups.new(name="spine"); vg.add([0,1,2], 1.0, 'REPLACE'); vg.weight(0)`; modifier: `m = body.modifiers.new("Armature", 'ARMATURE'); m.object = arm; body.parent = arm`.

## Pose bones & constraints
Pose transforms are relative to rest (`pb.location`, `pb.rotation_quaternion` / `rotation_euler` per `pb.rotation_mode`, `pb.scale`, `pb.matrix_basis`). World head: `arm.matrix_world @ pb.head`. Reset: set `matrix_basis = Matrix()`. Rest vs pose: `arm.data.pose_position = 'REST'|'POSE'`.
```python
ik = pb.constraints.new('IK'); ik.target = arm; ik.subtarget = "ik_hand"; ik.chain_count = 2
ik.pole_target = arm; ik.pole_subtarget = "elbow_pole"; ik.pole_angle = math.radians(-90)
dt = arm.pose.bones["eye"].constraints.new('DAMPED_TRACK'); dt.target = D.objects["LookAt"]; dt.track_axis = 'TRACK_Y'
cr = pb.constraints.new('COPY_ROTATION'); cr.target = arm; cr.subtarget = "ctrl"
cr.mix_mode = 'ADD'; cr.target_space = cr.owner_space = 'LOCAL'; cr.influence = 0.5
```
Other types: `COPY_LOCATION, COPY_TRANSFORMS, LIMIT_ROTATION, STRETCH_TO, TRACK_TO, CHILD_OF, ARMATURE, SPLINE_IK`. Constraints do not export to engines — bake them (`nla.bake` with `visual_keying=True`) before export.

## Shape keys
```python
basis = body.shape_key_add(name="Basis", from_mix=False)
sk = body.shape_key_add(name="Smile", from_mix=False)
co = np.empty(len(sk.data)*3, np.float32); sk.data.foreach_get("co", co)
co = co.reshape(-1, 3); co[:, 2] += 0.01; sk.data.foreach_set("co", co.ravel())
sk.value = 1.0; sk.keyframe_insert("value", frame=10)
```
`body.data.shape_keys.key_blocks`, `reference_key`, `sk.slider_min/max`, `sk.vertex_group`, `body.shape_key_remove(sk)`. Shape-key animation lives on the Key datablock (`body.data.shape_keys.animation_data`), not the object. Applying a modifier on a mesh with shape keys fails — apply modifiers before adding shape keys.

## Drivers
```python
fcd = sk.driver_add("value")                 # (path, index=-1); returns FCurve
d = fcd.driver; d.type = 'SCRIPTED'          # AVERAGE SUM SCRIPTED MIN MAX
v = d.variables.new(); v.name = "z"; v.type = 'TRANSFORMS'   # SINGLE_PROP TRANSFORMS ROTATION_DIFF LOC_DIFF CONTEXT_PROP
v.targets[0].id = D.objects["Ctrl"]; v.targets[0].transform_type = 'LOC_Z'; v.targets[0].transform_space = 'LOCAL_SPACE'
d.expression = "min(max(z, 0), 1)"
```
`SINGLE_PROP`: `targets[0].id_type = 'OBJECT'`, `.id`, `.data_path = "location.z"`. Simple expressions run without Python; others need "Auto Run Python Scripts" in preferences (do not change prefs without asking). Drivers are not exported to FBX / glTF — bake them.

## Importing a Meshy rigged GLB
`blender_import_files(files=[path], collection="Meshy", options={"bone_heuristic": "TEMPERANCE", "guess_original_bind_pose": True})`.
- `bone_heuristic`: `BLENDER` (default; best for glTF import → export round trips), `TEMPERANCE` (average; nicer bone tips for posing), `FORTUNE` (may look better, less accurate). Bone tips are guessed either way — glTF stores joints, not bone lengths.
- Result: an armature object, skinned mesh(es) with an Armature modifier, clips as actions (`blender_get_object` on the armature). glTF axis conversion is baked into the data — no −90° root rotation. Textures are packed into the .blend.
- Check: `blender_get_object` → dimensions (glTF is metres), vertex group count vs bone count, play frames with `frame_set`.

## Export animation
FBX (`blender_export(path=".fbx", objects=["Rig"], options={...})`):
| Option | Recommended |
|---|---|
| `object_types` | `["ARMATURE", "MESH"]` |
| `add_leaf_bones` | `False` (otherwise `_end` bones are added) |
| `use_armature_deform_only` | `True` (drops control / IK bones) |
| `bake_anim` | `True`; `bake_anim_use_all_bones=True`, `bake_anim_force_startend_keying=True` |
| `bake_anim_use_all_actions` | `True` exports every action that fits the armature as its own take; `False` = only the active action |
| `bake_anim_use_nla_strips` | `True` exports each NLA strip as a take (mute/unwanted strips first) |
| `bake_anim_step` / `bake_anim_simplify_factor` | `1.0` / `1.0` (0.0 = no curve simplification, larger files) |
| `primary_bone_axis` / `secondary_bone_axis` | default `Y` / `X`; UE / Mixamo-style rigs often want `X` / `-Y` only when matching an existing skeleton |

glTF (`.glb`): `export_animations=True`, `export_animation_mode` ∈ `ACTIONS` (default: each action a clip), `ACTIVE_ACTIONS`, `BROADCAST`, `NLA_TRACKS`, `SCENE`; `export_force_sampling=True`, `export_frame_step=1`, `export_def_bones=True` (deform bones only), `export_optimize_animation_size=True`, `export_anim_slide_to_zero`, `export_skins=True`, `export_influence_nb=4`, `export_morph=True`, `export_morph_animation=True`, `export_bake_animation` (bake constraints/drivers), `export_leaf_bone=False`.

Root motion: give the rig a `root` bone at the origin (parent of the hips) and put horizontal travel on it; keep the armature object itself unanimated at the origin with identity transforms. UE: enable Root Motion on the anim sequence (an extra root from the armature object is avoided by naming it `Armature` — the commonly used convention; check the imported skeleton). Unity Humanoid/Generic: set Root node / Root Transform in the import settings.
Before export: apply object scale on the armature and meshes (`bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)` with them selected) — unapplied scale on armatures breaks animation in engines.
