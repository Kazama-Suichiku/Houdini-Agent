---
name: ue-animation
description: "UE characters and animation from Python — import rigged characters / animation FBX (new or existing Skeleton, animation-only files), inspect bones / LODs / materials / sockets / sequence length, frame rate, curves and notifies, edit sequences (notifies, float curves, root motion, compression settings), IK Rig + IK Retargeter creation with auto-generated or manual retarget chains and batch retargeting (e.g. Meshy-rigged characters onto UE Mannequin animations), SkeletalMeshActor playing an animation or an Animation Blueprint, AnimBlueprint and Control Rig asset creation and their Python limits; with the helper plugin, AnimGraph authoring: state machines, states playing sequences / blend spaces, transitions with rules (variable compares, bools, automatic), anim nodes, node settings, compile with error messages; Blend Spaces (1D speed, 2D direction / speed) and Aim Offsets with samples, Mesh Space additive poses, Anim Montages with sections, section links and slot. Verified on UE 5.7."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Characters and animation (Meshy → rig → animation → UE)

## When to use / prerequisites
- A rigged character (Meshy auto-rig, Mixamo, Houdini KineFX export...) and its animations arrive as FBX and must become a playable UE character, or existing Mannequin animations must be retargeted onto it.
- General import options (static meshes, textures, scale): **ue-import**. Placing actors, undo, saving: **ue-editor-core**. Sequencer / cinematics: **ue-sequencer**.
- Plugins: IK Rig, Control Rig and Interchange are enabled by default in 5.7 — no extra plugin needed.
- The checks use the UE4-style mannequin that ships with the engine (`/Engine/Tutorial/SubEditors/TutorialAssets/Character/TutorialTPP` + `Tutorial_Walk_Fwd`), exported to FBX and re-imported, so they run in any project.

## Entry points
| Need | API (verified on 5.7) |
|---|---|
| import skeletal mesh / animation FBX | `AssetImportTask` + `InterchangeGenericAssetsPipeline` (in `InterchangePipelineStackOverride`) as `task.options`; legacy `FbxImportUI` options are also accepted and converted |
| bone names / parents | `unreal.SkeletonModifier()` + `set_skeletal_mesh(mesh)` → `get_all_bone_names`, `get_parent_name`, `get_children_names` |
| LODs / sections / verts / sockets | `SkeletalMeshEditorSubsystem` (`get_lod_count`, `get_num_sections`, `get_num_verts`, `rename_socket`), `SkeletalMesh.materials`, `num_sockets`, `get_socket_by_index`, `add_socket` |
| sequence data, notifies, curves, root motion | `unreal.AnimationLibrary` (static functions) |
| frame rate | `anim.get_editor_property("controller").get_model_interface().get_frame_rate()` (`FrameRate` numerator / denominator) |
| IK Rig | `IKRigDefinitionFactory.create_new_ik_rig_asset(path, name)` + `IKRigController.get_controller(rig)` |
| IK Retargeter | `AssetTools.create_asset(name, path, IKRetargeter, IKRetargetFactory())` + `IKRetargeterController.get_controller(rtg)` |
| batch retarget | `IKRetargetBatchOperation.duplicate_and_retarget(asset_datas, src_mesh, tgt_mesh, rtg, ...)` |
| Animation Blueprint asset | `AnimBlueprintFactory` (`target_skeleton`, `parent_class`, `preview_skeletal_mesh`) + `create_asset` |
| play in level | `SkeletalMeshActor.skeletal_mesh_component`: `override_animation_data(anim, ...)` or `set_animation_mode(ANIMATION_BLUEPRINT)` + `set_anim_instance_class(abp.generated_class())` |
| Control Rig | `ControlRigBlueprintFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh)`, `crb.get_hierarchy_controller()` |
| Blend Space / Aim Offset / Montage | `BlendSpaceFactory1D` / `BlendSpaceFactoryNew` / `AimOffsetBlendSpaceFactory(1D / New)` / `AnimMontageFactory`; axes via `blend_parameters`; samples, sections, slot via the helper (`set_blend_space_samples`, `set_montage_sections`, `set_montage_slot`; helper 1.8) |
| AnimGraph / state machines (helper) | `HoudiniAgentAnimGraphLibrary.get_anim_graph / add_state_machine / add_state / find_state / set_entry_state / add_transition / set_transition_rule / get_sub_graph / get_result_node / add_anim_node / describe_state_machine`; `HoudiniAgentBlueprintLibrary.set_node_property / compile_blueprint` |

## Recipes

### 1. Import characters and animations (FBX)
```python
import os

ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()


def skeletal_options(skeleton=None, mesh=True, animations=True, animations_only=False, materials=True,
                     physics_asset=False):
    """Interchange options for skeletal FBX. skeleton: reuse an existing Skeleton (bone names must match);
    animations_only=True is REQUIRED for an animation-only FBX (no mesh) — otherwise nothing is imported."""
    p = unreal.InterchangeGenericAssetsPipeline()
    m = p.get_editor_property("mesh_pipeline")
    m.set_editor_property("import_static_meshes", False)
    m.set_editor_property("import_skeletal_meshes", mesh and not animations_only)
    m.set_editor_property("create_physics_asset", physics_asset)
    c = p.get_editor_property("common_skeletal_meshes_and_animations_properties")
    if skeleton is not None:
        c.set_editor_property("skeleton", skeleton)
    c.set_editor_property("import_only_animations", animations_only)
    p.get_editor_property("animation_pipeline").set_editor_property("import_animations", animations or animations_only)
    mat = p.get_editor_property("material_pipeline")
    mat.set_editor_property("import_materials", materials)
    mat.get_editor_property("texture_pipeline").set_editor_property("import_textures", materials)
    stack = unreal.InterchangePipelineStackOverride()
    stack.add_pipeline(p)
    return stack


def import_fbx(path, dest, options, name=None):
    """Import one FBX into folder `dest`; returns {'mesh', 'skeleton', 'anims', 'all'}.
    Names: mesh = file name, new skeleton = <file>_Skeleton, animation = <file>_Anim (mesh + anim file) or
    <file> (animations_only)."""
    t = unreal.AssetImportTask()
    t.set_editor_properties({"filename": os.path.abspath(path), "destination_path": dest, "automated": True,
                             "replace_existing": True, "replace_existing_settings": True, "save": False,
                             "options": options})
    if name:
        t.set_editor_property("destination_name", name)
    ASSET_TOOLS.import_asset_tasks([t])
    objs = [o for o in (unreal.load_asset(p) for p in t.get_editor_property("imported_object_paths")) if o]
    mesh = next((o for o in objs if isinstance(o, unreal.SkeletalMesh)), None)
    skel = next((o for o in objs if isinstance(o, unreal.Skeleton)), None)
    if skel is None and mesh is not None:
        skel = mesh.get_editor_property("skeleton")
    return {"mesh": mesh, "skeleton": skel, "anims": [o for o in objs if isinstance(o, unreal.AnimSequence)], "all": objs}


def rendering_available():
    """False in a headless (-nullrhi) editor, where FBX export of skeletal meshes / animations crashes UE."""
    return "-nullrhi" not in unreal.SystemLibrary.get_command_line().lower()


def export_fbx(obj, path, with_preview_mesh=False):
    """Export a SkeletalMesh or AnimSequence to FBX (with_preview_mesh: animation + its mesh in one file).
    Needs a rendering editor (crashes -nullrhi)."""
    if not rendering_available():
        raise RuntimeError("skeletal FBX export needs a rendering editor (not -nullrhi)")
    opt = unreal.FbxExportOption()
    opt.set_editor_property("export_preview_mesh", with_preview_mesh)
    t = unreal.AssetExportTask()
    t.set_editor_properties({"object": obj, "filename": path, "automated": True, "prompt": False,
                             "replace_identical": True, "options": opt})
    return unreal.Exporter.run_asset_export_task(t)
```
<!-- ue-check:
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
D = os.path.join(FIXTURES, "anim")
os.makedirs(D, exist_ok=True)
R = "/Game/SkillTest/ue-animation"
files = [os.path.join(D, f) for f in ("char.fbx", "walk.fbx", "char_idle.fbx")]
if rendering_available():
    assert export_fbx(unreal.load_asset(TUT + "TutorialTPP"), files[0])
    assert export_fbx(unreal.load_asset(TUT + "Tutorial_Walk_Fwd"), files[1])
    assert export_fbx(unreal.load_asset(TUT + "Tutorial_Idle"), files[2], with_preview_mesh=True)
if all(os.path.exists(f) for f in files):
    ch = import_fbx(files[0], R + "/Char", skeletal_options(animations=False, materials=False))
    wk = import_fbx(files[1], R + "/Anims", skeletal_options(skeleton=ch["skeleton"], animations_only=True))
    both = import_fbx(files[2], R + "/Idle", skeletal_options(skeleton=ch["skeleton"], materials=False))
    none = import_fbx(files[1], R + "/Wrong", skeletal_options(skeleton=ch["skeleton"], mesh=False))
    print(ch["mesh"].get_path_name(), ch["skeleton"].get_path_name(), [a.get_path_name() for a in wk["anims"] + both["anims"]], len(none["all"]))
    assert ch["mesh"] and ch["skeleton"].get_name() == "char_Skeleton"
    assert wk["anims"] and wk["anims"][0].get_editor_property("skeleton") == ch["skeleton"]
    assert both["mesh"].get_editor_property("skeleton") == ch["skeleton"] and both["anims"][0].get_name() == "char_idle_Anim"
    assert none["all"] == []       # animation-only FBX without animations_only=True imports nothing
else:                              # headless editor and no FBX fixtures yet: same assets by duplication
    print("no FBX fixtures (headless): duplicating the engine character instead")
    unreal.EditorAssetLibrary.duplicate_asset(TUT + "TutorialTPP", R + "/Char/char")
    unreal.EditorAssetLibrary.duplicate_asset(TUT + "Tutorial_Walk_Fwd", R + "/Anims/walk")
    assert unreal.load_asset(R + "/Char/char") and unreal.load_asset(R + "/Anims/walk")
-->

- Meshy / Mixamo exports: one FBX with mesh + skin (+ optionally one animation); further animations come as separate FBX files that contain the same skeleton. Import the character first, then every animation file with `skeletal_options(skeleton=..., animations_only=True)`.
- Reusing a Skeleton only works when the bone hierarchy matches. A different rig (Meshy vs Mannequin) needs its own Skeleton + retargeting (recipe 4).
- Legacy path: `unreal.FbxImportUI()` with `import_mesh`, `import_as_skeletal`, `import_animations`, `skeleton`, `mesh_type_to_import = FBXImportType.FBXIT_ANIMATION` as `task.options` also works on 5.7 (Interchange converts it), but the Interchange pipeline above is the native one.

### 2. Inspect skeleton, mesh and animation
```python
SKM_EDIT = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
ANIM = unreal.AnimationLibrary


def bone_hierarchy(mesh):
    """[(bone, parent)] in hierarchy order (root first, parent None) of a SkeletalMesh."""
    mod = unreal.SkeletonModifier()
    if not mod.set_skeletal_mesh(mesh):
        raise RuntimeError("cannot read bones of %s" % mesh.get_path_name())
    out = []
    for b in mod.get_all_bone_names():
        p = mod.get_parent_name(b)
        out.append((str(b), None if str(p) == "None" else str(p)))
    return out


def mesh_info(mesh):
    lods = SKM_EDIT.get_lod_count(mesh)
    mats = []
    for m in mesh.get_editor_property("materials"):
        mi = m.get_editor_property("material_interface")
        mats.append((str(m.get_editor_property("material_slot_name")), mi.get_path_name() if mi else None))
    return {"lods": lods,
            "verts": [SKM_EDIT.get_num_verts(mesh, i) for i in range(lods)],
            "sections": [SKM_EDIT.get_num_sections(mesh, i) for i in range(lods)],
            "materials": mats,
            "sockets": [(str(s.get_editor_property("socket_name")), str(s.get_editor_property("bone_name")))
                        for s in (mesh.get_socket_by_index(i) for i in range(mesh.num_sockets()))],
            "skeleton": mesh.get_editor_property("skeleton").get_path_name(),
            "bounds": mesh.get_bounds().box_extent}


def add_socket(mesh, name, bone, location=(0, 0, 0), rotation=(0, 0, 0)):
    """Mesh socket on `bone` (location cm / rotation deg, bone space). socket_name is read-only from Python:
    the socket is added under a default name and renamed."""
    s = unreal.SkeletalMeshSocket(mesh)
    if hasattr(s, "set_socket_parent"):                     # 5.6+
        s.set_socket_parent(mesh, bone)
        s.set_socket_local_transform(unreal.Transform(location=list(location), rotation=list(rotation)))
    else:                                                   # 5.5: bone_name is read-only from Python
        raise RuntimeError("UE 5.5: socket parent bones cannot be set from Python; add the socket in the "
                           "Skeletal Mesh editor (5.6+ has SkeletalMeshSocket.set_socket_parent)")
    mesh.add_socket(s, False)
    SKM_EDIT.rename_socket(mesh, s.get_editor_property("socket_name"), name)
    return s


def anim_info(anim):
    fr = anim.get_editor_property("controller").get_model_interface().get_frame_rate()
    return {"length": ANIM.get_sequence_length(anim),
            "frames": ANIM.get_num_frames(anim),
            "fps": fr.numerator / float(fr.denominator),
            "skeleton": anim.get_editor_property("skeleton").get_path_name(),
            "bone_tracks": len(ANIM.get_animation_track_names(anim)),
            "curves": [str(c) for c in ANIM.get_animation_curve_names(anim, unreal.RawCurveTrackTypes.RCT_FLOAT)],
            "notifies": [(str(n.notify_name), round(ANIM.get_anim_notify_event_trigger_time(n), 4))
                         for n in ANIM.get_animation_notify_events(anim)],
            "root_motion": ANIM.is_root_motion_enabled(anim),
            "rate_scale": ANIM.get_rate_scale(anim)}
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation"
mesh = unreal.load_asset(R + "/Char/char")
h = bone_hierarchy(mesh)
print(len(h), h[:4])
HAS_SOCKET_API = hasattr(unreal.SkeletalMeshSocket, "set_socket_parent")      # 5.6+
if HAS_SOCKET_API:
    add_socket(mesh, "weapon_r", "hand_r", (10, 0, 0), (0, 90, 0))
mi = mesh_info(mesh)
print(mi)
ai = anim_info(unreal.load_asset(R + "/Anims/walk"))
print(ai)
assert h[0][1] is None and dict(h)["spine_01"] == "pelvis" and len(h) > 50
assert mi["lods"] >= 1 and (not HAS_SOCKET_API or ("weapon_r", "hand_r") in mi["sockets"])
assert abs(ai["fps"] - 30) < 1e-3 and ai["frames"] > 1 and ai["length"] > 1.0
-->

Per-frame data: `ANIM.get_bone_pose_for_time(anim, bone, t, extract_root_motion)` → Transform (bone space), `ANIM.get_bone_poses_for_frame(...)`. After an FBX round trip the track names can differ in case from the mesh bones (`root` vs `Root`).

### 3. Edit sequences: notifies, curves, root motion, compression
```python
def add_notify(anim, time, notify_class=unreal.AnimNotify_PlaySound, track="Notifies", duration=None):
    """Notify (or notify state when duration is given, notify_class = an AnimNotifyState subclass) at `time`
    seconds on a named notify track (created if missing). Returns the notify object to configure."""
    if track not in [str(n) for n in ANIM.get_animation_notify_track_names(anim)]:
        ANIM.add_animation_notify_track(anim, track)
    if duration is None:
        return ANIM.add_animation_notify_event(anim, track, time, notify_class)
    return ANIM.add_animation_notify_state_event(anim, track, time, duration, notify_class)


def set_float_curve(anim, name, times, values):
    """Float curve (e.g. a foot-lock or material parameter driver) with linear keys; replaces an existing one."""
    if ANIM.does_curve_exist(anim, name, unreal.RawCurveTrackTypes.RCT_FLOAT):
        ANIM.remove_curve(anim, name, False)
    ANIM.add_curve(anim, name, unreal.RawCurveTrackTypes.RCT_FLOAT, False)
    ANIM.add_float_curve_keys(anim, name, list(times), list(values))


def set_root_motion(anim, enabled=True, lock=unreal.RootMotionRootLock.REF_POSE):
    ANIM.set_root_motion_enabled(anim, enabled)
    ANIM.set_root_motion_lock_type(anim, lock)


def set_compression(anim, bone_settings="/Engine/Animation/DefaultAnimBoneCompressionSettings"):
    """Assign a bone compression settings asset (the sequence recompresses). Default in 5.7 = ACL plugin settings."""
    ANIM.set_bone_compression_settings(anim, unreal.load_asset(bone_settings))
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation"
walk = unreal.load_asset(R + "/Anims/walk")
snd = add_notify(walk, 0.4, track="Steps")
snd.set_editor_property("volume_multiplier", 0.5)
add_notify(walk, 0.9, track="Steps")
add_notify(walk, 0.2, unreal.AnimNotifyState_Trail, track="FX", duration=0.5)
set_float_curve(walk, "FootLock_L", [0.0, 0.5, 1.0], [0.0, 1.0, 0.0])
set_root_motion(walk, True)
set_compression(walk)
ai = anim_info(walk)
print(ai["notifies"], ai["curves"], ai["root_motion"], walk.get_editor_property("bone_compression_settings").get_path_name())
print(ANIM.get_float_value_at_time(walk, "FootLock_L", 0.5))
assert len(ai["notifies"]) == 3 and ai["curves"] == ["FootLock_L"] and ai["root_motion"]
assert abs(ANIM.get_float_value_at_time(walk, "FootLock_L", 0.5) - 1.0) < 1e-4
assert unreal.EditorAssetLibrary.save_loaded_asset(walk, False)
-->

Also available: `ANIM.add_animation_sync_marker(anim, name, time, track)` (sync groups), `remove_animation_notify_events_by_name / _by_track`, `set_rate_scale`, `set_additive_animation_type`, `add_virtual_bone(anim, src, tgt)`, `set_curve_compression_settings`. Length / frame rate / bone keys go through the data controller (`anim.get_editor_property("controller")`: `set_frame_rate`, `set_number_of_frames`, `set_bone_track_keys`).

### 4. IK Rig + IK Retargeter + batch retarget
```python
SRC = unreal.RetargetSourceOrTarget.SOURCE
TGT = unreal.RetargetSourceOrTarget.TARGET


def make_ik_rig(mesh, path, name, chains=None, root=None, full_body_ik=False):
    """IK Rig asset for a skeletal mesh. chains=None: auto-generate (skeletons matching a known template such as
    the UE4/UE5 Mannequin; raises if not recognised). Otherwise chains = {chain: (start_bone, end_bone)} plus
    root = retarget root bone (pelvis / hips). Use the SAME chain names on source and target rigs so auto-mapping
    pairs them (auto chains include Root, Spine, Neck, Head, LeftArm, RightArm, LeftLeg, RightLeg, LeftClavicle...)."""
    full = "%s/%s" % (path, name)
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    if hasattr(unreal.IKRigDefinitionFactory, "create_new_ik_rig_asset"):     # 5.6+
        rig = unreal.IKRigDefinitionFactory.create_new_ik_rig_asset(path, name)
    else:                                                                    # 5.5
        rig = ASSET_TOOLS.create_asset(name, path, unreal.IKRigDefinition, unreal.IKRigDefinitionFactory())
    c = unreal.IKRigController.get_controller(rig)
    if not c.set_skeletal_mesh(mesh):
        raise RuntimeError("mesh not usable for an IK Rig")
    if chains is None:
        if not c.apply_auto_generated_retarget_definition():
            raise RuntimeError("skeleton not recognised: pass chains= and root=")
        if full_body_ik:
            c.apply_auto_fbik()
    else:
        c.set_retarget_root(root)
        for ch, (start, end) in chains.items():
            c.add_retarget_chain(ch, start, end, "")
    return rig


def make_retargeter(source_rig, target_rig, path, name, align_target=False):
    """IK Retargeter source → target. The factory already adds the default op stack (Pelvis Motion, FK Chains,
    Retarget IK Goals, Run IK Rig, Root Motion, Remap Curves) — do not call add_default_ops() again (duplicates).
    align_target: auto-align target bones to the source pose (T-pose vs A-pose characters)."""
    full = "%s/%s" % (path, name)
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    rtg = ASSET_TOOLS.create_asset(name, path, unreal.IKRetargeter, unreal.IKRetargetFactory())
    rc = unreal.IKRetargeterController.get_controller(rtg)
    rc.set_ik_rig(SRC, source_rig)
    rc.set_ik_rig(TGT, target_rig)
    if hasattr(rc, "assign_ik_rig_to_all_ops"):         # 5.6+ op stack: without this the ops keep no rig, nothing maps
        rc.assign_ik_rig_to_all_ops(SRC, source_rig)
        rc.assign_ik_rig_to_all_ops(TGT, target_rig)
    rc.auto_map_chains(unreal.AutoMapChainType.FUZZY, True)
    if align_target:
        rc.auto_align_all_bones(TGT)
    return rtg


def retarget_anims(anims, source_mesh, target_mesh, retargeter, dest, prefix="", suffix="_RTG"):
    """Duplicate + retarget animation assets (sequences, blend spaces, montages) onto target_mesh's skeleton.
    The copies are written next to the source assets; they are then moved to `dest`. Returns the new assets."""
    datas = [unreal.EditorAssetLibrary.find_asset_data(a.get_path_name()) for a in anims]
    run = unreal.IKRetargetBatchOperation.duplicate_and_retarget
    try:                                                    # 5.6+: ..., include_referenced_assets, overwrite
        res = run(datas, source_mesh, target_mesh, retargeter, "", "", prefix, suffix, False, True)
    except TypeError:                                       # 5.5 has no overwrite flag
        res = run(datas, source_mesh, target_mesh, retargeter, "", "", prefix, suffix, False)
    out = []
    for d in res:
        src_path = str(d.package_name)
        dst_path = "%s/%s" % (dest, src_path.rsplit("/", 1)[1])
        if src_path != dst_path:
            unreal.EditorAssetLibrary.rename_asset(src_path, dst_path)
        out.append(unreal.load_asset(dst_path))
    return out
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
src_mesh = unreal.load_asset(TUT + "TutorialTPP")                          # stands in for the UE Mannequin
src_anim = unreal.EditorAssetLibrary.duplicate_asset(TUT + "Tutorial_Walk_Fwd", R + "/Mannequin/MM_Walk")
tgt_mesh = unreal.load_asset(R + "/Char/char")                            # stands in for the Meshy character
ik_src = make_ik_rig(src_mesh, R + "/Rig", "IK_Mannequin")
ik_tgt = make_ik_rig(tgt_mesh, R + "/Rig", "IK_Character", root="pelvis", chains={
    "Spine": ("spine_01", "spine_03"), "Head": ("neck_01", "head"),
    "LeftArm": ("upperarm_l", "hand_l"), "RightArm": ("upperarm_r", "hand_r"),
    "LeftLeg": ("thigh_l", "ball_l"), "RightLeg": ("thigh_r", "ball_r")})
tc = unreal.IKRigController.get_controller(ik_tgt)
print(len(unreal.IKRigController.get_controller(ik_src).get_retarget_chains()), tc.get_retarget_root(), len(tc.get_retarget_chains()))
rtg = make_retargeter(ik_src, ik_tgt, R + "/Rig", "RTG_Mannequin_to_Character", align_target=True)
rc = unreal.IKRetargeterController.get_controller(rtg)
print(rc.get_num_retarget_ops(), [str(rc.get_source_chain(c)) for c in ("LeftLeg", "Spine", "Head")])
new = retarget_anims([src_anim], src_mesh, tgt_mesh, rtg, R + "/Retargeted")
print([a.get_path_name() for a in new], anim_info(new[0])["length"], anim_info(src_anim)["length"])
op_stack = hasattr(rc, "assign_ik_rig_to_all_ops")       # 5.6+: the factory adds 6 default ops; 5.5 has none
assert (not op_stack or rc.get_num_retarget_ops() == 6) and str(rc.get_source_chain("LeftLeg")) == "LeftLeg"
assert new[0].get_path_name().startswith(R + "/Retargeted/MM_Walk_RTG")
assert new[0].get_editor_property("skeleton") == tgt_mesh.get_editor_property("skeleton")
assert abs(anim_info(new[0])["length"] - anim_info(src_anim)["length"]) < 1e-3
-->

- Meshy / Mixamo-style rigs: try `make_ik_rig(mesh, ...)` (auto) first; when it raises, read the bones with `bone_hierarchy(mesh)` and pass `chains` / `root` using the Mannequin chain names. Chains are mapped by name (`AutoMapChainType.FUZZY`); fix single pairs with `rc.set_source_chain(source_chain, target_chain)`.
- Source anims in `/Engine` or a plugin are duplicated into `/Game` root first — copy them into a `/Game` folder before retargeting (as the check does).
- A pose mismatch (A-pose vs T-pose) shows as bent arms: `align_target=True`, or edit the retarget pose (`rc.create_retarget_pose`, `set_rotation_offset_for_retarget_pose_bone`).

### 5. Play animations in the level, Animation Blueprint asset
```python
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def spawn_character(mesh, location=(0, 0, 0), anim=None, anim_class=None, label=None):
    """SkeletalMeshActor with either a looping single animation (anim) or an Anim Blueprint (anim_class =
    AnimBlueprint asset or its generated class). Saved with the level; plays in PIE / a realtime viewport.
    Crashes a headless (-nullrhi) editor."""
    a = ACTORS.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(*location))
    comp = a.skeletal_mesh_component
    comp.set_skinned_asset_and_update(mesh)
    if anim is not None:
        comp.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
        comp.override_animation_data(anim, True, True, 0.0, 1.0)     # persistent (set_animation is transient)
    elif anim_class is not None:
        if isinstance(anim_class, unreal.AnimBlueprint):
            anim_class = anim_class.generated_class()
        comp.set_animation_mode(unreal.AnimationMode.ANIMATION_BLUEPRINT)
        comp.set_anim_instance_class(anim_class)
    if label:
        a.set_actor_label(label)
    return a


def create_anim_blueprint(skeleton, path, name, preview_mesh=None, parent_class=unreal.AnimInstance):
    """Empty Animation Blueprint for a skeleton (AnimGraph nodes: recipe 5b, helper plugin)."""
    f = unreal.AnimBlueprintFactory()
    f.set_editor_property("target_skeleton", skeleton)
    f.set_editor_property("parent_class", parent_class)
    if preview_mesh is not None:
        f.set_editor_property("preview_skeletal_mesh", preview_mesh)
    abp = ASSET_TOOLS.create_asset(name, path, unreal.AnimBlueprint, f)
    unreal.BlueprintEditorLibrary.compile_blueprint(abp)
    return abp
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation"
mesh = unreal.load_asset(R + "/Char/char")
walk = unreal.load_asset(R + "/Retargeted/MM_Walk_RTG")
abp = create_anim_blueprint(mesh.get_editor_property("skeleton"), R + "/ABP", "ABP_Character", preview_mesh=mesh)
print(abp.get_editor_property("target_skeleton").get_path_name(), abp.generated_class())
assert abp.get_editor_property("target_skeleton") == mesh.get_editor_property("skeleton")
if rendering_available():          # a headless (-nullrhi) editor crashes on skeletal mesh actors (see Pitfalls)
    a1 = spawn_character(mesh, (0, 0, 0), anim=walk, label="Walker")
    a2 = spawn_character(mesh, (200, 0, 0), anim_class=abp, label="AnimBP_Char")
    c1, c2 = a1.skeletal_mesh_component, a2.skeletal_mesh_component
    print(c1.get_animation_mode(), c1.get_editor_property("animation_data").anim_to_play, c2.get_animation_mode(), c2.get_editor_property("anim_class"))
    assert c1.get_editor_property("animation_data").anim_to_play == walk and c1.get_skinned_asset() == mesh
    assert c2.get_editor_property("anim_class") == abp.generated_class()
-->

Inspect an existing Anim Blueprint with `ANIM.get_animation_graphs(abp)` / `ANIM.get_nodes_of_class(abp, node_class, include_child_classes)`.

### 5b. AnimGraph: state machines, states, transitions (helper)
Plain Python cannot add AnimGraph nodes. The Houdini Agent helper plugin can
(`unreal.HoudiniAgentAnimGraphLibrary`, wiring with `unreal.HoudiniAgentBlueprintLibrary`):
- `add_state_machine(anim_graph, name, pos, connect_to_result)` → wired to Output Pose.
- `add_state(machine, name, animation, pos)` → a state playing a sequence / blend space (its player node is wired to the
  state's output); the first state becomes the entry (`set_entry_state` changes it).
- `add_transition(from, to, rule, crossfade)` — rule `"auto"` (when the state's animation is about to end), `"true"`,
  `"bIsFalling"`, `"!bIsFalling"`, `"Speed > 10"` (`<`, `>=`, `<=`, `==`, `!=`; int or float variables). Variables must
  exist on the Blueprint and be compiled first. `""` leaves the rule to build yourself in `get_sub_graph(transition)`
  with the Blueprint helper (`add_variable_node`, `add_function_call_node`, `connect_pins`; the result node is
  `get_result_node(graph)`, pin `bCanEnterTransition`).
- `get_sub_graph(node)` opens a machine / state / transition; `add_anim_node(graph, cls, animation, pos)` adds other
  anim nodes (`AnimGraphNode_BlendListByBool`, `AnimGraphNode_LayeredBoneBlend`, `AnimGraphNode_Slot` ...).
- Node settings: `HoudiniAgentBlueprintLibrary.set_node_property(node, path, text)` — e.g. a transition's
  `CrossfadeDuration`, `BlendMode`, `PriorityOrder`; a player's `Node.PlayRate`.
- `compile_blueprint(abp)` (Blueprint helper) returns False with the compiler errors in `get_last_error()`.

```python
BEL = unreal.BlueprintEditorLibrary


def anim_graph_helper():
    lib = getattr(unreal, 'HoudiniAgentAnimGraphLibrary', None)
    if lib is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch")')
    return lib


def _ag(result, what):
    if not result:
        raise RuntimeError('%s: %s' % (what, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))
    return result


def abp_add_variables(abp, **types):
    """Member variables for transition rules, e.g. Speed='real', bIsFalling='bool' ('int', 'name' ...); compiles."""
    for name, t in types.items():
        BEL.add_member_variable(abp, name, BEL.get_basic_type_by_name(t))
    abp_compile(abp)


def abp_compile(abp):
    """Compile; raises with the compiler errors. Returns the warnings text ('' when none)."""
    _ag(unreal.HoudiniAgentBlueprintLibrary.compile_blueprint(abp), 'compile ' + abp.get_name())
    return unreal.HoudiniAgentLandscapeLibrary.get_last_error()


def abp_state_machine(abp, name, states, transitions=(), entry=None):
    """State machine wired to Output Pose.
    states: [(state_name, animation asset or None)], transitions: [(from, to, rule[, crossfade_seconds])].
    Returns (machine_node, {state_name: state_node}, [transition_nodes])."""
    G = anim_graph_helper()
    graph = _ag(G.get_anim_graph(abp), 'anim graph')
    sm = _ag(G.add_state_machine(graph, name, unreal.Vector2D(-400, 0), True), 'state machine ' + name)
    nodes = {}
    for i, (state, anim) in enumerate(states):
        nodes[state] = _ag(G.add_state(sm, state, anim, unreal.Vector2D(350 * i, 250 * (i % 2))), 'state ' + state)
    links = []
    for t in transitions:
        a, b, rule = t[:3]
        links.append(_ag(G.add_transition(nodes[a], nodes[b], rule, t[3] if len(t) > 3 else 0.2), '%s -> %s' % (a, b)))
    if entry:
        _ag(G.set_entry_state(sm, nodes[entry]), 'entry ' + entry)
    return sm, nodes, links
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentAnimGraphLibrary', None):
    R = "/Game/SkillTest/ue-animation"
    mesh = unreal.load_asset(R + "/Char/char")
    walk = unreal.load_asset(R + "/Retargeted/MM_Walk_RTG")
    idle = unreal.load_asset(R + "/Idle/char_idle_Anim") or walk
    abp = create_anim_blueprint(mesh.get_editor_property("skeleton"), R + "/ABP", "ABP_Locomotion", preview_mesh=mesh)
    abp_add_variables(abp, Speed='real', bIsFalling='bool', Mode='int')
    sm, st, tr = abp_state_machine(abp, 'Locomotion', [('Idle', idle), ('Walk', walk), ('Fall', idle)],
                                   [('Idle', 'Walk', 'Speed > 10'), ('Walk', 'Idle', 'Speed <= 10', 0.3),
                                    ('Walk', 'Fall', 'bIsFalling'), ('Fall', 'Idle', '!bIsFalling'), ('Fall', 'Walk', 'Mode == 2'),
                                    ('Idle', 'Fall', 'auto')])
    G, B = unreal.HoudiniAgentAnimGraphLibrary, unreal.HoudiniAgentBlueprintLibrary
    assert not G.add_transition(st['Idle'], st['Walk'], 'NoSuchVar > 1', 0.2)
    print('bad rule ->', unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    assert B.set_node_property(tr[0], 'CrossfadeDuration', '0.45') and B.get_node_property(tr[0], 'CrossfadeDuration').startswith('0.45')
    player = next(n for n in B.get_graph_nodes(G.get_sub_graph(st['Walk'])) if 'Player' in n.get_class().get_name())
    print('player', player.get_class().get_name(), B.get_node_property(player, 'Node.PlayRate'))
    assert B.set_node_property(player, 'Node.PlayRate', '1.5') and float(B.get_node_property(player, 'Node.PlayRate')) == 1.5
    assert G.set_entry_state(sm, st['Walk']) and G.set_entry_state(sm, st['Idle'])
    warn = abp_compile(abp)
    desc = list(G.describe_state_machine(sm))
    print('\n'.join(desc), '\nwarnings:', warn[:300])
    assert desc[0] == 'entry -> Idle' and any(l.startswith('state Walk:') for l in desc)
    assert any(l.startswith('Idle -> Walk') and '10' in l and '0.45' in l for l in desc)
    assert any(l.startswith('Idle -> Fall [auto]') for l in desc) and sum(' -> ' in l for l in desc) == 7
    root = G.get_result_node(G.get_anim_graph(abp))
    assert any('Locomotion' in p for p in B.get_node_pins(root)), list(B.get_node_pins(root))
    unreal.EditorAssetLibrary.save_loaded_asset(abp)
    if rendering_available():
        a = spawn_character(mesh, (400, 0, 0), anim_class=abp, label="SM_Char")
        assert a.skeletal_mesh_component.get_editor_property("anim_class") == abp.generated_class()
-->

### 5c. Blend Spaces, Aim Offsets and Montages (helper for samples / sections)
Python creates the assets and sets the axes (`blend_parameters`), but writing `sample_data` from Python leaves the
runtime blend data unbuilt: the Blend Space plays nothing until someone opens it in the editor. Montage sections and
the slot are not reachable from Python at all. The helper does both:
`set_blend_space_samples(bs, [anims], [Vector(x, y, 0)])` (replaces all samples, grows the axis ranges, rebuilds the
data), `describe_blend_space`, `evaluate_blend_space(bs, input)` ("Walk 0.50" — what plays at an input),
`set_montage_sections(montage, names, start_times, link_in_order)`, `set_montage_slot(montage, slot)`,
`describe_montage`.

```python
EAL = unreal.EditorAssetLibrary
_BS_KINDS = {  # (axes, aim offset) -> (asset class, factory)
    (1, False): (unreal.BlendSpace1D, unreal.BlendSpaceFactory1D),
    (2, False): (unreal.BlendSpace, unreal.BlendSpaceFactoryNew),
    (1, True): (unreal.AimOffsetBlendSpace1D, unreal.AimOffsetBlendSpaceFactory1D),
    (2, True): (unreal.AimOffsetBlendSpace, unreal.AimOffsetBlendSpaceFactoryNew),
}


def create_blend_space(folder, name, skeleton, axes, samples, aim_offset=False):
    """axes: [(display_name, min, max[, grid_divisions])] — one axis = Blend Space 1D, two = 2D (X axis first, e.g.
    ('Direction', -180, 180), ('Speed', 0, 600)). samples: [(animation, x[, y])]. aim_offset=True makes an Aim Offset
    (its samples must be Mesh Space additive poses: make_mesh_space_additive)."""
    cls, factory = _BS_KINDS[(len(axes), aim_offset)]
    f = factory()
    f.set_editor_property("target_skeleton", skeleton)
    bs = ASSET_TOOLS.create_asset(name, folder, cls, f)
    params = bs.get_editor_property("blend_parameters")
    for i, ax in enumerate(axes):
        p = params[i]
        p.set_editor_property("display_name", ax[0])
        p.set_editor_property("min", float(ax[1]))
        p.set_editor_property("max", float(ax[2]))
        if len(ax) > 3:
            p.set_editor_property("grid_num", int(ax[3]))
        params[i] = p
    bs.set_editor_property("blend_parameters", params)          # axes first: grid changes snap existing samples
    set_blend_samples(bs, samples)
    return bs


def set_blend_samples(bs, samples):
    """Replace the samples: [(animation, x[, y])]. Raises with the reason (wrong skeleton, same position twice ...)."""
    G = anim_graph_helper()
    _ag(G.set_blend_space_samples(bs, [s[0] for s in samples],
                                  [unreal.Vector(float(s[1]), float(s[2]) if len(s) > 2 else 0.0, 0.0) for s in samples]),
        "samples of " + bs.get_name())
    EAL.save_loaded_asset(bs)


def make_mesh_space_additive(anim, base=None):
    """Turn a pose sequence into a Mesh Space additive (what Aim Offset samples need), relative to the reference pose
    or to the first frame of `base`."""
    anim.set_editor_property("additive_anim_type", unreal.AdditiveAnimationType.AAT_ROTATION_OFFSET_MESH_SPACE)
    if base is None:
        anim.set_editor_property("ref_pose_type", unreal.AdditiveBasePoseType.ABPT_REF_POSE)
    else:
        anim.set_editor_property("ref_pose_type", unreal.AdditiveBasePoseType.ABPT_ANIM_FRAME)
        anim.set_editor_property("ref_pose_seq", base)
    EAL.save_loaded_asset(anim)
    return anim


def create_montage(folder, name, sequence, sections=(), slot="DefaultSlot", link_in_order=True):
    """Anim Montage playing `sequence` in `slot` (the AnimGraph needs a Slot node of that name, see ue-3c).
    sections: [(name, start_seconds)], the first at 0 — e.g. [('Windup', 0), ('Hit', 0.4), ('Recover', 0.9)];
    link_in_order=False makes every section stop at its end (combo windows that jump with Montage Jump To Section)."""
    f = unreal.AnimMontageFactory()
    f.set_editor_property("source_animation", sequence)
    mo = ASSET_TOOLS.create_asset(name, folder, unreal.AnimMontage, f)
    G = anim_graph_helper()
    if sections:
        _ag(G.set_montage_sections(mo, [unreal.Name(n) for n, _ in sections], [float(t) for _, t in sections],
                                   link_in_order), "sections of " + name)
    if slot != "DefaultSlot":
        _ag(G.set_montage_slot(mo, slot), "slot " + slot)                 # also registers the slot on the skeleton
        if mo.get_skeleton().get_path_name().startswith("/Game/"):
            EAL.save_loaded_asset(mo.get_skeleton())
    EAL.save_loaded_asset(mo)
    return mo
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation/Blend"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
sk = unreal.load_asset(TUT + "TutorialTPP").get_editor_property("skeleton")
idle, walk = unreal.load_asset(TUT + "Tutorial_Idle"), unreal.load_asset(TUT + "Tutorial_Walk_Fwd")
G = unreal.HoudiniAgentAnimGraphLibrary
bs1 = create_blend_space(R, "BS_Speed", sk, [("Speed", 0, 300, 4)], [(idle, 0), (walk, 300)])
half, full = list(G.evaluate_blend_space(bs1, unreal.Vector(150, 0, 0))), list(G.evaluate_blend_space(bs1, unreal.Vector(300, 0, 0)))
print(list(G.describe_blend_space(bs1)), half, full)
assert half == ["Tutorial_Idle 0.50", "Tutorial_Walk_Fwd 0.50"] or half == ["Tutorial_Walk_Fwd 0.50", "Tutorial_Idle 0.50"]
assert full == ["Tutorial_Walk_Fwd 1.00"]
bs2 = create_blend_space(R, "BS_DirSpeed", sk, [("Direction", -180, 180), ("Speed", 0, 300)],
                         [(idle, 0, 0), (walk, -90, 300), (walk, 0, 300), (walk, 90, 300)])
d2 = list(G.describe_blend_space(bs2))
print(d2, list(G.evaluate_blend_space(bs2, unreal.Vector(0, 150, 0))))
assert d2[:2] == ["axis 0 Direction [-180, 180] grid 4", "axis 1 Speed [0, 300] grid 4"] and sum(l.endswith(" ok") for l in d2) == 4
assert len(G.evaluate_blend_space(bs2, unreal.Vector(0, 150, 0))) >= 2
try:
    set_blend_samples(bs2, [(idle, 0, 0), (walk, 0, 0)])
    raise AssertionError("accepted two samples at one position")
except RuntimeError as e:
    print("error ->", e)
# writing sample_data from Python is not enough: the runtime data stays empty
f = unreal.BlendSpaceFactory1D(); f.set_editor_property("target_skeleton", sk)
raw = ASSET_TOOLS.create_asset("BS_PythonOnly", R, unreal.BlendSpace1D, f)
s0, s1 = unreal.BlendSample(), unreal.BlendSample()
s0.set_editor_property("animation", idle); s1.set_editor_property("animation", walk)
s1.set_editor_property("sample_value", unreal.Vector(100, 0, 0))
raw.set_editor_property("sample_data", [s0, s1])
print("python-only:", list(G.evaluate_blend_space(raw, unreal.Vector(50, 0, 0))))
assert not G.evaluate_blend_space(raw, unreal.Vector(50, 0, 0))
for n in ("AO_Center", "AO_Up", "AO_Down"):
    EAL.duplicate_asset(TUT + "Tutorial_Idle", R + "/" + n)
    make_mesh_space_additive(unreal.load_asset(R + "/" + n))
ao = create_blend_space(R, "AO_Aim", sk, [("Yaw", -90, 90), ("Pitch", -90, 90)],
                        [(unreal.load_asset(R + "/AO_Center"), 0, 0), (unreal.load_asset(R + "/AO_Up"), 0, 90),
                         (unreal.load_asset(R + "/AO_Down"), 0, -90)], aim_offset=True)
print(list(G.describe_blend_space(ao)))
assert isinstance(ao, unreal.AimOffsetBlendSpace) and sum(l.endswith(" ok") for l in G.describe_blend_space(ao)) == 3
try:
    set_blend_samples(ao, [(idle, 0, 0)])
    raise AssertionError("aim offset accepted a non-additive sequence")
except RuntimeError as e:
    print("error ->", e)
L = idle.get_play_length()
mo = create_montage(R, "AM_Attack", idle, [("Windup", 0), ("Hit", L * 0.4), ("Recover", L * 0.7)], slot="UpperBody")
dm = list(G.describe_montage(mo))
print(dm)
assert dm[0] == "slot UpperBody" and dm[1].startswith("section Windup at 0.00s -> Hit") and dm[3].endswith("-> (end)")
assert mo.get_num_sections() == 3 and str(mo.get_section_name(1)) == "Hit"
mo2 = create_montage(R, "AM_Combo", walk, [("A", 0), ("B", walk.get_play_length() / 2)], link_in_order=False)
assert list(G.describe_montage(mo2))[1:] == ["section A at 0.00s -> (end)", "section B at %.2fs -> (end)" % (walk.get_play_length() / 2)]
try:
    create_montage(R, "AM_Bad", idle, [("X", 0.1)])
    raise AssertionError("accepted a first section after 0")
except RuntimeError as e:
    print("error ->", e)
-->

### 6. Control Rig (limited)
```python
def create_control_rig(mesh):
    """Control Rig Blueprint with the mesh's bones imported; created next to the mesh as <mesh>_CtrlRig."""
    return unreal.ControlRigBlueprintFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh, False)


def add_bone_control(crb, bone, name=None, shape="Circle_Thick"):
    """Null (space) parented to `bone` + Euler-transform control under it. Returns the control key."""
    h = crb.get_hierarchy_controller()
    bone_key = unreal.RigElementKey(unreal.RigElementType.BONE, bone)
    space = h.add_null((name or bone) + "_space", bone_key, unreal.Transform(), False)
    s = unreal.RigControlSettings()
    s.set_editor_property("control_type", unreal.RigControlType.EULER_TRANSFORM)
    s.set_editor_property("shape_name", shape)
    value = unreal.RigHierarchy.make_control_value_from_euler_transform(unreal.EulerTransform())
    return h.add_control((name or bone) + "_ctrl", space, s, value)
```
<!-- ue-check:
R = "/Game/SkillTest/ue-animation"
crb = create_control_rig(unreal.load_asset(R + "/Char/char"))
k = add_bone_control(crb, "pelvis", "body")
hier = crb.get_hierarchy_controller().get_hierarchy()
node = crb.get_controller().add_unit_node_from_struct_path("/Script/ControlRig.RigUnit_SetTransform", "Execute", unreal.Vector2D(300, 0), "SetBody")
print(crb.get_path_name(), len(hier.get_bones()), [str(c.name) for c in hier.get_controls()], node.get_name())
assert len(hier.get_bones()) > 50 and str(k.name) == "body_ctrl" and node is not None
-->

Python can create the asset, import bones, and add / remove / reparent bones, nulls, controls and curves (`RigHierarchyController`), and add RigVM nodes (`crb.get_controller()`: `add_unit_node_from_struct_path`, plus link / pin functions). Wiring a full solve graph node by node is long and fragile; build rig logic in the editor (or a Modular Rig in the UI). Baking Control Rig animation to sequences is done in Sequencer (**ue-sequencer**).

## Pitfalls & limits
- An animation-only FBX imports **nothing** unless `import_only_animations` (`animations_only=True`) is set together with `skeleton`; `import_asset_tasks` reports no error.
- Importing an animation without `skeleton` creates a new Skeleton per file; always pass the character's Skeleton.
- UE 5.5 has no retarget op stack (`assign_ik_rig_to_all_ops`, default ops): chains map directly through `set_ik_rig` + `auto_map_chains`; sockets can't be parented from Python (`bone_name` read-only; 5.6+ `set_socket_parent`); `duplicate_and_retarget` has no overwrite flag.
- 5.6+: `IKRetargetFactory` assets already contain the 6 default ops; `add_default_ops()` adds a second set (`FK Chains_0`...) despite its docstring.
- `set_ik_rig` alone leaves the op stack without rigs: call `assign_ik_rig_to_all_ops` for source and target before `auto_map_chains`, or `get_source_chain` stays `None`.
- `duplicate_and_retarget` writes next to the source asset (`/Engine` sources land in `/Game` root); `retarget_anims` moves the results. The source is not changed.
- `SkeletalMeshSocket.socket_name` is read-only: add the socket, then `SkeletalMeshEditorSubsystem.rename_socket`.
- `SkeletalMeshComponent.set_animation` only lasts for the session; `override_animation_data` is saved with the level. `set_anim_class` / `set_skeletal_mesh` are deprecated: use `set_anim_instance_class` / `set_skinned_asset_and_update`.
- Plain Python cannot edit AnimGraphs / state machines (use the helper, recipe 5b). `sample_data` written from Python is stored but the Blend Space's runtime data is not rebuilt (it plays nothing until opened in the editor); montage sections and slot tracks are not exposed at all: recipe 5c (helper). Control Rig solve graphs are possible only node by node.
- Transition rules read Blueprint variables: add them (`abp_add_variables`) and compile before `add_transition`, or the rule fails ("has no variable"). The variables still need to be driven (Event Blueprint Update Animation, or a parent AnimInstance class) — the helper builds the graph, not the gameplay logic.
- Headless (`-nullrhi`) editors (5.7): FBX **export** of skeletal meshes / animations and spawning a `SkeletalMeshActor` (with mesh / animation) crash the editor — run those in a normal editor (`rendering_available()` tells them apart). FBX import, inspection, sequence editing, IK Rig / Retargeter / batch retarget, Anim Blueprint and Control Rig asset creation work headless.
