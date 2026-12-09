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
- `builddistance` + `distancename` (SDF grid name, typically `surface`),
  `buildfog` + `fogname` (fog grid), `exteriorbandvoxels`/`interiorbandvoxels`,
  `fillinterior`, `numattrib` (surface attributes → extra VDBs).
- Conversion produces
  **signed distance fields** (distance to surface, negative inside) —
  ready for boolean/offset/smooth operations.
- Input SHOULD be a closed, reasonably clean mesh (polywinding correct).
  Soup → `clean`/`fuse` first (see run_skill("sop-modeling")).

## SDF vs fog semantics

- **SDF (`surface`)** — signed distance; iso-zero = the surface; operations
  like boolean (VDB combine), `vdbreshapesdf` dilate/erode offsets
  make sense.
- **Fog** — density field (0..1+), for rendering smoke/clouds. Created via
  `vdbfrompolygons` with `buildfog` (fills interior with density), `isooffset`, `cloud`
  SOP family (sphere-based clouds — cloudbillowynoise etc.), or pyro
  imports.
- Converting fog↔SDF requires iso-surface steps (`convertvdb`-style) —
  don't treat them as interchangeable.

## Key VDB SOPs

| SOP | Purpose |
|---|---|
| `vdbfrompolygons` | mesh → SDF VDB (voxelsize!) |
| `vdbcombine` | VDB boolean/CSG — `operation` (`sdfunion` / SDF intersection / SDF difference, plus add/subtract/maximum/minimum…), `agroup`/`bgroup` |
| `vdbsmoothsdf` (SDF) / `vdbsmooth` (fog) | Level-set smoothing (`operation`, `iterations`) |
| `vdbreshapesdf` | Grow / shrink SDF (`operation` dilate/erode/open/close) |
| `vdbactivate` / `vdbactivatesdf` | Activate/deactivate sparse regions (`operation` union/intersect/subtract; box / around geometry) — memory control |
| `convertvdb` | VDB↔native volume / VDB→polygons (`conversion` volume/vdb/poly/polysoup) |
| `vdbanalysis` (`operator` gradient/curvature/laplacian/closestpoint/divergence/curl…) | Field math outputs (gradient = vector field from SDF) |
| `vdbadvectsdf` / `vdbadvectpoints` | Advection through velocity VDBs (sim-adjacent) |
| `vdbvisualizetree` / `vdbdiagnostics` | Inspection/activation debug |
| `volume` SOP family: `volumemix`, `volumevop`, `volumewrangle`, `volumemerge` | Native dense volume math (also works on HF layers) |
| `convertvolume` / `convertvdb` (poly) / `isooffset` | SDF/fog iso → polygon mesh (`iso` / `isovalue`); `isooffset` = mesh → volume |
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
