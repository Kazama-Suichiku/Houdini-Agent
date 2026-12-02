---
name: sop-volumes-vdb
description: Houdini volume/VDB SOP reference — vdb-from-polygons (voxel size semantics), SDF vs fog vs VDB storage, volume wrangles/bindings, volume mix/reshape/visualize, conversion paths, per official SideFX docs. Use when creating volumes, SDFs, fog, converting geometry to volumes (or back), or volume math.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Volumes / VDB Reference (SideFX official)

## Volume representation in Houdini

| Form | Class | Contents |
|---|---|---|
| Volume (Houdini native) | prim | Dense grid of floats (`heightfield` layers, `fog`, temperature fields…) — named per layer |
| VDB | prim (OpenVDB) | SPARSE grid — memory scales with surface coverage, not bounding box |
| Packed/Volume primitives | prim | Specialized (sphere/torus volume prims) |

VDB = the efficient representation for SDFs, smoke, advection, big worlds;
native dense volumes are the terrain-HF convention (run_skill("terrain-heightfield"))
and are what most volume SOPs manipulate.

## vdbfrompolygons (`vdbfrompolygons`)

Converts polygon soup/meshes to VDB fields:

- `voxelsize` — THE critical param: uniform voxel edge length. Memory and
  cook cost scale ~(1/voxelsize)³ — halving voxel size = ~8× cost. Start
  coarse, iterate, refine at the end (or use `heightfield`-style adaptive
  workflows / LOD strategies).
- `name` of the SDF (typically `surface`) + optional `surfacesecondary`
  attrs.
- `force_compile`-style recompilation toggles; conversion produces
  **signed distance fields** (distance to surface, negative inside) —
  ready for boolean/offset/smooth operations.
- Input SHOULD be a closed, reasonably clean mesh (polywinding correct).
  Soup → `clean`/`fuse` first (see run_skill("sop-modeling")).

## SDF vs fog semantics

- **SDF (`surface`)** — signed distance; iso-zero = the surface; operations
  like boolean (VDB combine), `vdbreshape`-style offsets, `sdffromparam`-style
  functions make sense.
- **Fog** — density field (0..1+), for rendering smoke/clouds. Created via
  `fogvdbfrompolygon`-style nodes (fills interior with density), `cloud`
  SOP family (sphere-based clouds — cloudbillowynoise etc.), or pyro
  imports.
- Converting fog↔SDF requires iso-surface steps (`convertvdb`-style) —
  don't treat them as interchangeable.

## Key VDB SOPs

| SOP | Purpose |
|---|---|
| `vdbfrompolygons` | mesh → SDF VDB (voxelsize!) |
| `vdbcombine` | VDB boolean/unions/CSG — union / intersect / subtract / smooth union… per op multi-parm |
| `vdbsmooth`-family (`smooth` SDF, dilate/erode) | Level-set smoothing / grow / shrink |
| `vdbactivate` / `vdbactivategeo`-family | Activate/deactivate sparse regions (box / around geometry) — memory control |
| `vdbreshape`-family | Expand/contract the active voxel box |
| `convertvdb` | VDB↔native volume / points↔VDB conversions |
| `vdbanalysis`-family (gradient/curvature/laplacian) | Field math outputs |
| `vdbvectorfromsdf`-family / `vdbadvect`-style | Vector fields from SDFs; advection (sim-adjacent) |
| `vdbvisualizetree`-style / `vdbprobe`-family | Inspection/activation debug |
| `volume` SOP family: `volumemix`, `volumevop`, `volumewrangle`, `volumeindex...`, `volumemerge` | Native dense volume math (also works on HF layers) |
| `isovolume`-style / `convertvolume`-style | SDF iso → polygon mesh; fog → mesh shells |
| `volumevisualization` / `volumetrail`-family | Viewport display tuning |

## Volume wrangle / VOP

- `volumewrangle` binds layers by NAME: `@height`, `@mask`, `@fog`,
  `@surface` (SDF)… plus `@center`, `@dPdx/dy/dz`, `@ix/@iy/@iz`,
  `@resx/@resy/@resz` per-voxel context (see run_skill("vex-language")).
- Bindings tab selects which layers the snippet reads/writes; unbound
  layers pass through untouched.
- `volumevop` — same via VOP network.
- `volumemix`/`volumeanalysis`-style SOPs — no-code layer math.

## Native vs VDB choice (project guidance)

- Terrain height/mask layers → NATIVE (HF system requirement).
- Huge single-island SDFs / smoke → VDB (sparse).
- Small-scale ops where simplicity matters → either; convert freely via
  `convertvdb` (cost paid once).
- Memory blowups → check `voxelsize` FIRST, then activation regions
  (`vdbactivate` to boxes-of-interest), then Delete unused layers
  (attribdelete/volume-delete equivalents work per-layer).

## Common chains (project-verified)

- Mesh → SDF → carve caves: `vdbfrompolygons` → `vdbcombine` (subtract
  tunnel SDF from a curve-driven tube) → `convertvdb`→`convertvolume` →
  polys.
- Fog clouds: sphere cloud family → `cloudbillowynoise` → export.
- Boolean on solids: EITHER `boolean` SOP (mesh, see run_skill("sop-modeling")) OR
  vdbcombine (robust on messy inputs, cost = voxel resolution).
- Heightfield interop: HF layers are native volumes — volume wrangles bind
  `@height` directly (run_skill("terrain-heightfield")).

## Cross-references

- VEX volume bindings → run_skill("vex-language")
- Terrain HF → run_skill("terrain-heightfield") · Pyro/smoke sims →
  run_skill("dop-simulation")
- Node pages: sidefx.com/docs/houdini/nodes/sop/vdb*.html / volume*.html
