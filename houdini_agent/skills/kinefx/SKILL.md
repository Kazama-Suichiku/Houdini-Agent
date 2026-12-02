---
name: kinefx
description: KineFX rigging/animation reference — skeleton SOPs, APEX graphs, capture/deform workflow, retargeting, motion clips, FBX/FBX-archive round-trips, per official SideFX docs. Use for rigging, skeleton, retarget, animation-rig, or character-FBX tasks.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: KineFX SOPs + APEX (H19+); APEX graphs are the modern rig system
---

# KineFX Reference (SideFX official)

KineFX = Houdini's procedural rigging/animation system, SOP-based skeletons +
APEX graph rigs. Two generations coexist:

- **Classic KineFX SOPs** — `*joint`, `*capture`, `*deform`, `*retarget`,
  `motionclip` family. Full-featured, widely documented.
- **APEX** (H20+) — graph-based rigs: `apexgraph` SOP hosts an APEX graph
  (autorig components, controls, shapes); edited via `apex-*` SOPs.
  Newer autorigs are APEX-based.

## Skeleton building (classic)

| SOP | Purpose |
|---|---|
| `fkchainfromcurves` / `bonechain`-family | Curve → joint chain |
| `joint` | Create joints interactively/parametrically |
| `vectorfromaxis`-style orientation helpers | Joint orient |
| `kinefx::jointfromplain` variants | Convert plain nulls/skeletons |
| `skeleton` / `skeletonmirror` / `skeletonblend` | Skeleton primitives, mirroring, blending |
| `jointconcatenate` / `jointpath`-family | Hierarchy surgery |

- Joints are points with `pointattribs`: `transform` (matrix), `name`
  (rig path), `parent` relationships via topology; visualization via
  `kinefx::joingfx`-style display.
- Joint orient matters for clean rotations — compute from bone direction
  (X-axis down-bone convention by default tooling).

## Capture & deform (classic)

| SOP | Purpose |
|---|---|
| `proximalcapture` / `bonecapture`-family | Bind skin to skeleton (proximity or bone) |
| `captureflatten`-family, `capturealign` | Normalize/fix weights |
| `lambertcapture`-family | Alternative binding |
| `bonedehuman`/`genericdeform`-family via `deform`-family | Skin the mesh (deform by capture) |
| `haircapture` / `feathercapture`-family | Groom capture |
- Capture attrs: bone capture = `boneCapture` detail/capture data;
  proximity = point `capture` + `captureindex`/`capturecrumbs`.
- Common failure: deform does nothing → capture weights empty (bind failed)
  or joint transforms static (no animation on skeleton).

## Retargeting / animation

- `retarget`-family: transfer animation between skeletons of different
  proportions (source/target rest + animation inputs; adjust hips/limbs).
- `biped_retarget`-family — biped-specific full-body IK retarget.
- MotionClips: `motionclip`-family SOPs pack animation into clips;
  `motionclipevaluate` blends; compatible with FBX animation import and
  crowd playback.
- `fullbodyik`-family — FBIK solve on skeletons (goals per effector).
- `apex-*` equivalents: `apex--animationfromskeleton`, `apex--channelconvert`,
  `apex--controlextract`/`controlupdateparms`, `apex--rigpose`.

## APEX graphs (modern)

- `apexgraph` SOP — hosts the graph (viewable as DAG of actions).
- Autorig: `apex--autorigbuilder` / `autorigcomponent` (component-based rig
  assembly), `apex--configurecontrols`, `apex--configurecharacter`.
- Invoke/merge: `apex--invokegraph`, `apex--sceneinvoke`,
  `apex--scenemerge`, `apex--scenecopyanimation`.
- Pack/unpack character: `apex--packcharacter` / `agentunpack`-equivalents;
  `apex--sceneaddcharacter/prop/animation`.
- Graph scripting: `apex--script` SOP (APEX Script snippets).
- Edit without opening graph UI: dedicated SOPs (e.g. `apex--layoutgraph`,
  `apex--mapcharacter`, `apex--addjoint`, `apex--addsteerforce`-style
  additions) wrap common graph edits.

## Crowds bridge (see also agent primitives)

- `agent`-family SOPs create agent primitives (shared rig+skin+animations);
  APEX characters pack INTO agents for crowd simulation (run_skill("crowds")).
- `apex--packcharacter` outputs agent-compatible folders.

## FBX round-trip (pairs with run_skill("game-engine-export"))

- Import: `fbx_archive_import` (Labs) or FBX import SOPs → skeleton + skin +
  anim; `convertline`-level fixes for units (cm→m).
- Export: KineFX → FBX via character/fbx ROP paths; skeletons must have
  clean single-parent hierarchies and no scale-shears in joint matrices.

## Agent-relevant cautions (project)

- Rig edits are scene mutations on many nodes — group them, then
  `layout_nodes`, and `collapse_into_subnet` per phase (rig/anim/export) when the network gets large.
- Skeletons cook cheaply; capture/deform on hi-res skins can be heavy —
  check `cookCount()` before analysis skills (see run_skill("houdini-python-common")).
- APEX graph internals are data (not child nodes) — `get_network_structure`
  shows the `apexgraph` node, not graph internals; inspect via APEX SOPs or
  `apex--script`.

## Cross-references

- KineFX book: sidefx.com/docs/houdini/character/ (kinefx intro, rigging,
  motion clips) + nodes/sop/kinefx--* pages
- APEX: nodes/apex/index.html + kinefx/apex docs
- Crowds: crowds/index.html (agents, sim) — python skill `run_skill("crowds")` may
  be added later; agent SOP list via search_node_types "agent"
