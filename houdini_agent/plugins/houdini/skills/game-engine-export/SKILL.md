---
name: game-engine-export
description: Houdini export reference — FBX / glTF / GLB / USD / Alembic / bgeo output nodes and parameters, axis & unit conventions (GLB is Y-up meters = Houdini native 1:1), heightfield/tile output, per official SideFX docs. Use when exporting geometry for game engines (Unreal/Unity/Blender), writing caches, or diagnosing import scale/orientation issues.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP/ROP export nodes; glTF SOP since H18
---

# Export Reference (SideFX official)

## glTF / GLB — `rop_gltf` SOP / `gltf` ROP (export); `gltf` SOP (import)

- Reads/writes `.gltf` (JSON + external buffers) and `.glb` (binary).
- **Axis/units: glTF spec is right-handed Y-up METERS — identical to
  Houdini's native convention. Assets export/import 1:1 with no axis hack or
  scale normalization.** (Verified in-project: Meshy GLB imports at exact
  scale/orientation.)
- Supports PBR metal-rough materials (principled maps map 1:1 to glTF's
  baseColor/metallicRoughness), skinning, morph targets, animations,
  KHR_draco compression options, extras/attributes passthrough.
- Alpha modes follow glTF (`blend` / `mask` + cutoff / `opaque`) — matches
  principledshader Alpha Mode (see run_skill("shading-materials")).

## FBX — `filmboxfbx` ROP (File ▸ Export ▸ Filmbox FBX) / `rop_fbx` SOP

- Z-up ↔ Y-up conversion via `axissystem` / `convertaxis`; unit conversion
  via `convertunits` (default converts Houdini meters → FBX cm).
- Exports deformers (skin/blendshapes), cameras, lights, constraint rigs
  (KineFX ready); Game Saving options strip non-essential DAG nodes for
  engines.
- Common failure: engine shows wrong size = cm/m mismatch — check the unit
  conversion parm, not the geometry.

## Alembic — `alembic` ROP / `rop_alembic` SOP / `alembic` SOP (import)

- `.abc` scene archive; preserves hierarchy via `.abc` object paths;
  packed-prims round-trip; facesets; arbitrary attrs (via
  `abc`-supported types); Ogawa backend.
- Xforms as baked or preserved; ambient scale in meters.

## USD — Solaris (`sopimport` LOP, `usd` / `usd_rop` ROP family)

- `.usda` (text) / `.usdc` (crate binary) / `.usd` (either).
- Houdini → USD: SOP Geometry import LOP per-object with purpose/proxy
  knobs, materials via MaterialX/principledshader mapping, volatiles as
  Gprims; heights/VDB as USD Volume.
- USD is meters-per-unit ~1.0 and Y-UP by stage `upAxis` (default Y) —
  matches Houdini (set `upAxis` Z only when target demands it).
- Karma renders HF directly but convert first for baked-layer control
  (see run_skill("terrain-heightfield")).

## Houdini-native caches

- `.bgeo` / `.bgeo.sc` (compressed, recommended — any geometry incl.
  volumes/agents/packed), `.vdb` (VDB-only), `.pic` volumes. Written by
  File Cache SOP / Geometry ROP (see run_skill("dop-simulation") for cache
  semantics).
- Packed primitives survive round-trips; agents store definitions alongside
  (Agent Definition Cache).

## Heightfield output (game terrain)

- `heightfield_output` — exports `height`/`mask` layers as images
  (RAW/EXR/etc.), one image per layer.
- `heightfield_tilesplit` — splits HF into rows×columns tiles for streaming;
  `convertheightfield` then per-tile meshes if mesh tiles are needed.
- Unreal/Unity landscape import typically wants 16-bit grayscale RAW with
  power-of-two resolutions (see run_skill("terrain-heightfield")).

## Node choice by target

| Target | First choice | Notes |
|---|---|---|
| Unreal / Unity static mesh | `rop_gltf` GLB or FBX | GLB preferred: Y-up m, PBR metal-rough, no unit surprise |
| Blender | GLB / Alembic | GLB native round-trip |
| Sketchfab / web viewers | GLB | binary single file |
| Render farm / archival | Alembic / USD | hierarchy + animation robust |
| Engine terrain | heightfield_output / tilesplit | images → engine landscape |
| Volumes (VDB consumers) | `.vdb` | only when all prims are VDB |
| In-project re-import | `.bgeo.sc` | full fidelity, compressed |

## Common export pitfalls (official + project)

- glTF: normals present but engine looks faceted → export needs
  smooth-normal/tangent settings or engine recompute; check `N` attribute
  exists post-export.
- FBX: skinned meshes must have capture weights (Bone Deform / Digital Asset
  deform) — plain point animation exports as baked vertex cache.
- Alembic: packed prims export as instanceable archives (fast) — unpack
  first only if the target can't instance.
- USD: forgetting stage `upAxis`/`metersPerUnit` overrides shows up as
  rotated/oversized imports in the DCC, not in usdview.
- Texture paths in exported materials must be `$HIP`-relative or absolute —
  `$JOB`-relative paths break on other machines.
