---
name: kinefx
description: KineFX + APEX character reference for Houdini 21 — joint/skin/animation data model, FBX/glTF/USD character import and export, skinning (Joint Capture Biharmonic / Joint Deform), posing, retargeting (Rig Match Pose → Map Points → Full Body IK / FK Transfer), MotionClips, and APEX Autorig. Every node type and parameter name here is verified against Houdini 21.0. Use for rigging, skeleton, skinning, retarget, mocap, character-FBX or animation tasks.
license: Proprietary
metadata:
  author: houdini-agent
  version: "2.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 (KineFX SOPs + APEX). Node type names carry the kinefx / apex namespace; always pass the full name to create_node.'
---

# KineFX & APEX (Houdini 21)

Two layers work together:

- **KineFX SOPs** (`kinefx::*`) — skeletons, skin weights and animation are ordinary geometry you build and edit with SOPs. Import, skinning, retargeting, clip editing and export all live here. Use them for any data-processing task.
- **APEX** (`apex::*`) — rig graphs evaluated on packed character folders; the Autorig Builder creates animator-facing control rigs, and APEX Scene Animate keys them in the viewport. Use APEX only when the user wants a controllable rig.

Always create nodes with the full namespaced type (`kinefx::jointdeform`, `apex::packcharacter`). Versioned types (`kinefx::ikchains::2.0`) are the current versions; `search_node_types` / `search_local_doc` confirm names.

## Data model (what to inspect)

- **Skeleton** = points + 2-point polylines. Point `name` = joint name (must be unique), `P` = world position, 3×3 `transform` = world orientation/scale; parent→child comes from the polyline vertex order. Optional `localtransform`, rest pose in a rest attribute (`rest_transform` by default on several nodes).
- **Skin weights** = point attribute `boneCapture` on the skin; capture region names are the joint names.
- **The three streams** every character node passes around: **Rest Geometry** (skin with `boneCapture`), **Capture Pose** (skeleton in bind pose), **Animated Pose** (animated skeleton). Import nodes output them on outputs 1–3; deform/export nodes take them on inputs 1–3. Keep them wired in that order.
- **MotionClip** = an animation baked into packed primitives (one per sample), produced by `kinefx::motionclip`.
- Check with `get_geometry_info`: joint count = point count of the skeleton, `name` must exist and be unique, skin must carry `boneCapture`.

## Import

| Node | Use | Key parms |
|---|---|---|
| `kinefx::fbxcharacterimport` | Skinned character + animation from FBX → 3 streams | `fbxfile`, `animfbxfile`, `convertunits`, `removenamespaces`, `normalizejointscales` |
| `kinefx::fbxanimimport` | Animation only (skeleton) from FBX | `fbxfile`, `clipname`, `removenamespaces` |
| `kinefx::fbxskinimport` | Skin geometry only from FBX | |
| `kinefx::gltfcharacterimport` / `gltfanimimport` / `gltfskinimport` | Same for glTF/GLB | |
| `kinefx::usdcharacterimport` / `usdanimimport` / `usdskinimport` | Same for UsdSkel (file or LOP path) | `usdsource`, `usdfile`, `loppath`, `skelrootpath` |
| `kinefx::mocapimport` | BVH / mocap files | |
| `kinefx::characterio::2.0` | Cache the 3 streams to disk and load them back | `loadfromdisk`, `file`, `restframe` |

Meshy `import_rigged_character` already builds an FBX character import; continue from its three outputs. FBX from other DCCs is often in centimetres — turn on `convertunits` instead of scaling afterwards.

## Skeleton editing

| Node | Use |
|---|---|
| `kinefx::skeleton` | Draw/edit joints interactively; parameter-based creation is not its strength — for scripted skeletons create points + polylines and set `name` / `transform` in a wrangle |
| `kinefx::orientjoints` | Recompute joint orientations (aim at child, up vector) |
| `kinefx::parentjoints` / `kinefx::deletejoints` / `kinefx::groupjoints` | Re-parent, remove joints, make joint groups |
| `kinefx::skeletonmirror` | Mirror joints; renames L/R tokens (`findtokens`, `replacetokens`) |
| `kinefx::rigdoctor` | Validate and repair: missing names (`initmissingnames`), bad names (`sanitizenames`), missing transforms (`inittransforms`) — run it first when anything downstream misbehaves |
| `kinefx::configurejoints` / `kinefx::configurejointlimits` | Rotation order, joint limits, centre-of-mass point for IK/ragdoll |
| `kinefx::attachjointgeo` / `kinefx::configurerigvis` | Display shapes on joints / rig visualisers |

## Skinning

| Node | Inputs → outputs | Key parms |
|---|---|---|
| `kinefx::jointcapturebiharmonic` | 1 Rest Geometry (closed mesh), 2 Capture Pose, 3 Animated Pose → same 3, skin gains `boneCapture` | `skingroup`, `skelgroup`, `maxiter`, `blendfactor` |
| `kinefx::jointcaptureproximity` | Distance-based weights; faster, works on open meshes | `weightmethod`, `dropoff`, `maxinfluences`, `normweights` |
| `kinefx::jointcapturepaint` | Paint/fix weights interactively | |
| `kinefx::jointdeform` | 1 Rest Geometry, 2 Capture Pose, 3 Animated Pose → deformed skin | `method` (linear / dual quaternion / blend), `donormal` |
| `kinefx::dembones_skinningconverter` | Turn mesh animation (e.g. a sim) into a skeleton + weights | |

Biharmonic needs a closed, manifold mesh; on open or non-manifold meshes use proximity capture. If Joint Deform does nothing: the skin has no `boneCapture`, the capture region names don't match joint `name`s, or input 3 isn't animated.

## Posing

| Node | Use |
|---|---|
| `kinefx::rigpose` | Pose/animate joints with parameters (multiparm `transformations`); bake an input sequence to channels |
| `kinefx::rigattribwrangle` | VEX over joints with `@localtransform`, `@transform`, rig helper functions |
| `kinefx::computetransform` / `kinefx::computerigpose` | Recompute world ↔ local transforms after editing attributes |
| `kinefx::ikchains::2.0` | Two-bone / chain IK with goal + twist |
| `kinefx::fullbodyik` | Full-body IK (also the retarget solver, below) |
| `kinefx::reversefoot` | Foot roll set-up |
| `kinefx::rigmirrorpose` / `kinefx::rigstashpose` | Mirror a pose; stash a pose as the rest pose |

## Retargeting (animation from skeleton B onto character A)

1. `kinefx::rigmatchpose` — input 1 target skeleton, input 2 source skeleton. Brings both rest poses into the same orientation/scale (T-pose vs A-pose, facing axis).
2. `kinefx::mappoints` — input 1 target, input 2 source. Stores which source joint drives each target joint (`mappings` multiparm, or name-based auto mapping). Check every major joint is mapped.
3. Solve, input 1 target (mapped), input 2 animated source, input 3 source rest (optional):
   - `kinefx::fullbodyik` — best quality for different proportions (feet stay planted);
   - `kinefx::fktransfer` — copies rotations; fast, fine when proportions match.
4. `kinefx::jointdeform` with the target character's Rest Geometry and Capture Pose, the retargeted skeleton as Animated Pose.

Verify by capturing the viewport over a few frames (feet sliding, arms crossing the body are the usual failures).

## Animation clips

| Node | Use |
|---|---|
| `kinefx::motionclip` | Bake an animated skeleton into a MotionClip (`framerange`, `samplerate`) |
| `kinefx::motionclipevaluate` | Pose at a frame from a clip |
| `kinefx::motionclipcycle::2.0` | Make a clip loop (`cyclesbefore`, `cyclesafter`, locomotion handling) |
| `kinefx::motionclipblend::2.0` / `kinefx::motionclipsequence::2.0` | Blend or chain clips |
| `kinefx::motionclipretime` / `kinefx::motionclipextract` | Retime; extract a frame range |
| `kinefx::extractlocomotion` / `kinefx::motionclipextractlocomotion` | Separate root motion (`inplace` for in-place cycles) |
| `kinefx::motionmixer` (+ `motionmixersetup` etc.) | Non-linear clip mixing |

## Procedural motion & physics

`kinefx::secondarymotion` (overlap/jiggle), `kinefx::smoothmotion` (filter noisy mocap), `kinefx::stabilizejoint`, `kinefx::adapttoterrain::2.0` (feet on terrain), `kinefx::ragdollcollisionshapes::2.0` + `kinefx::ragdollsolver::2.0`.

## Export

| Node | Use | Key parms |
|---|---|---|
| `kinefx::rop_fbxcharacteroutput` | Skinned character (+ animation) to FBX, as a SOP-level ROP | `skingeosop`, `captureposesop`, `animatedposesop`, `outputfilepath`, `execute` |
| `kinefx::rop_fbxanimoutput` | Animation only to FBX | `soppath`, `outputfilepath`, `execute` |
| `kinefx::rop_gltfcharacteroutput` | Character to glTF/GLB | |
| `kinefx::scenecharacterexport` | Build an OBJ-level bone hierarchy for legacy pipelines | |

Exported skeletons must have unique joint names, a single root, and no shear in `transform`; run `kinefx::rigdoctor` before export. Render the ROP with `run_rop` (it runs in a background hython).

## APEX: animator rigs

Packed character folder: `Base.shp` (skin), `Base.skel` (skeleton), `Base.rig` (APEX graph), plus optional guides and animation clips.

| Node | Use |
|---|---|
| `apex::packcharacter` | Inputs: 1 existing character/scene (optional), 2 Rest Geometry, 3 Capture Pose, 4 Animated Pose → character folder. `addbaserig` adds an FK + bone-deform rig, `addanim` stores the animation as a clip |
| `apex::autorigbuilder` | Place rig components on the character in the viewport (guides drive everything); outputs the character with `Base.rig` and a reusable rig template |
| `apex::autorigcomponent::3.0` | Run one rig component (FK transform, bone deform, root, limb/arm/leg IK-FK, spine, neck, hand, foot, look-at, full-body IK …); chain several for a scripted rig |
| `apex::configurecontrols` | Control shapes and colours |
| `apex::sceneaddcharacter` → `apex::sceneanimate` | Put the character in an APEX scene and key it in the viewport (Animate state) |
| `apex::sceneaddanimation::2.0` / `apex::scenecopyanimation` | Add or copy animation clips in a scene |
| `apex::sceneinvoke::2.0` / `apex::unpackcharacter` | Evaluate the rig/scene back to geometry (deformed skin, posed skeleton) for rendering or export |
| `apex::mapcharacter` | Map a rig to another skeleton |
| `apex::graph` / `apex::script` | Edit a rig graph by hand / with APEX Script — avoid for agent work, prefer components |

Autorig requirements (from SideFX docs): character faces +Z, Y up, real-world scale (metres), consistent left/right joint naming (`_l`/`_r` or `L_`/`R_`), unique joint names. Fix these with KineFX nodes before packing. An APEX graph lives inside the character geometry: `get_network_structure` shows the SOP, not the graph; inspect results by unpacking (`apex::unpackcharacter`) and reading geometry.

## Typical recipes

- **Imported FBX character, new animation from another FBX**: `kinefx::fbxcharacterimport` (character) + `kinefx::fbxanimimport` (motion) → retargeting chain → `kinefx::jointdeform` → `kinefx::rop_fbxcharacteroutput`.
- **Skin a static mesh to a new skeleton**: build/clean skeleton (`kinefx::skeleton` or points+wrangle, `kinefx::orientjoints`, `kinefx::rigdoctor`) → `kinefx::jointcapturebiharmonic` → test pose with `kinefx::rigpose` → `kinefx::jointdeform`.
- **Looping walk cycle in place**: `kinefx::motionclip` → `kinefx::extractlocomotion` (`inplace`) → `kinefx::motionclipcycle::2.0` → `kinefx::motionclipevaluate` per frame.
- **Animator rig**: clean skeleton + skin → `apex::packcharacter` → `apex::autorigbuilder` (or a chain of `apex::autorigcomponent::3.0`) → `apex::configurecontrols` → `apex::sceneaddcharacter` → `apex::sceneanimate`.

## Agent cautions

- Character networks get long: keep import / skin / retarget / export in separate subnets (`collapse_into_subnet`).
- Biharmonic capture on dense meshes is slow (tetrahedralisation); try it on a reduced mesh or use proximity first, and run heavy steps knowing Houdini's main thread is busy meanwhile.
- After any change, verify with geometry facts (`get_geometry_info` on skeleton and skin) and a viewport capture at 2–3 frames, not by assumption.
