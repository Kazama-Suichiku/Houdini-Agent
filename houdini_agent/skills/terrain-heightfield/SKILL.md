---
name: terrain-heightfield
description: HeightField SOP node reference for Houdini terrains — every HF node's parameters, layer semantics, mask-input convention, and cook behavior, per official SideFX docs. Use for any terrain/landscape/heightfield task, or when a network contains heightfield_* nodes.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.1"
  version_houdini: "20+"
compatibility: Requires Houdini SOP context (heightfield nodes)
---

# HeightField Node Reference (SideFX official)

Heightfields are 2D grids in XZ whose points store elevation — regular Houdini
volumes, editable by any volume-capable SOP. Not polygon geometry; no lateral
(vertical-face) detail. Base layer is always named `height`; the default mask
layer is `mask`. Layers are referenced by primitive (volume) name.

## Layer semantics

| Layer | Written by | Meaning |
|---|---|---|
| `height` | heightfield, noise, distort, … | Elevation (the terrain surface) |
| `mask` | mask nodes, paint | Default restriction layer; second-input convention |
| `water` | heightfield_erode | Water elevation during erosion sim |
| `sediment` | heightfield_erode | Suspended sediment |
| `debris` | heightfield_erode | Deposited debris elevation |
| `flow` / `flowdirection` | erode, flowfield | Flow amount / direction |
| `bedrock` | erode (auto) | Reference layer = original height; erosion stops at it |
| `mesa` / `cliffs` | heightfield_terrace | Where terrain was leveled / clipped borders |
| custom | any (Layer Bindings) | Auxiliary named layers are new primitives |

## Mask input convention (applies to most HF nodes)

Second input = optional mask geometry containing a mask layer. The node only
modifies masked areas. Per-parameter bindings: set the parameter's control to
`Mask On`, then bind the mask layer by primitive name. Multiple differently
named mask layers can coexist in one stream.

## Nodes

### Base / shaping

- **heightfield** — Generates the initial flat HF volume in ZX. Params: `size`
  (meters, default 1000×1000), `grid_spacing` (voxel size, default 2 → 500×500
  voxels), Division Mode (`By Size` / `By Axis` for exact voxel counts).
- **heightfield_noise** — Adds vertical noise. `amplitude` is a displacement
  scale factor, NOT meters (default 500 is arbitrary). `element_size` = inverse
  noise frequency (small → spiky detail; large → smooth). `roughness` is
  sensitive — adjust in ±0.05. `lacunarity` ups fine detail. `combine_mode`:
  `add` (default) / `maximum` (clips <0 → sea level + islands) / `minimum`
  (canyon cuts) / `multiply` / `exclude` / `overlay`. `scale` stretches the
  pattern per-axis (height axis excluded — that's amplitude).
- **heightfield_distortbymask** — Displaces height by the value of another
  layer/mask (domain warping; breaks up noise patterns).
- **heightfield_warp** — Warps the HF by geometry.
- **heightfield_terrace** — Steps the terrain; outputs `mesa` (leveled areas)
  and `cliffs` (clip borders) mask layers for downstream effects.
- **heightfield_project** — Projects 3D geometry onto the grid (vertical faces
  stretch along Y — inherent 2.5D limitation).
- **heightfield_reproject** — Re-lays the HF after transforms so vertical
  structure re-settles onto the grid.
- **heightfield_resample** — Changes grid resolution (voxel size). Step up
  gradually rather than jumping to max.
- **heightfield_masknoise** — Noise **into the mask layer** (same noise param
  family as heightfield_noise; amplitude multiplies mask values).

### Mask construction

- **heightfield_maskbyfeature** — Mask from height-layer features: criteria
  (height / slope / curvature / convexity…) intersect when several are on.
  Typical: snow zones, vegetation zones, peak isolation.
- **heightfield_maskbyocclusion** — Mask where terrain is hollow/depressed
  (riverbeds, valleys) via occlusion pass.
- **heightfield_maskbygeometry** — Mask from other geometry (object footprint,
  custom curves) projected onto the grid.
- **heightfield_maskbyheight** / **heightfield_maskbyslope** — Threshold
  masks from layer values / slope.
- **heightfield_maskbylight** — Mask from sunlit areas (sun direction).
- **heightfield_drawmask** — Drawable mask (curve/lasso based).
- **heightfield_paint** — Paint directly into a mask layer in the viewport.
- **heightfield_isolatelayer** — Copies any layer over `mask`; optionally
  flattens `height` to inspect the layer alone.
- **heightfield_restrict** — Combines masks (intersect / subtract).

### Erosion / natural effects

- **heightfield_erode** — Hydro + thermal erosion, frame-simulated. Inputs:
  1 = HF to erode, 2 = optional masks (bind per-parameter, e.g. rainfall mask
  scales `amount`; erodibility mask: 0 = granite, 1 = loose dirt). Params:
  `amount` (rain per frame — huge values flood, less visible erosion),
  `density` (drop spacing; small → many fine channels, large → wider cracks).
  Layer Bindings tab binds named layers; auxiliary outputs are new named
  primitives; `Reset Simulation` between parameter iterations. Writes
  `water`, `sediment`, `debris`, `flow`, `flowdirection`; keeps a `bedrock`
  reference (= original height if absent). Has an **OpenCL** option — enable
  at large resolutions.
- **heightfield_sliponflowfield** — Slumps material along the computed flow
  (rockslides at erosion start; angle-of-repose style motion).
- **heightfield_flowfield** — Computes `flow` / `flowdirection` from height.
- Shallow Water Solver (separate SOP family) — flooding / water-over-rocks;
  beyond plain erode.

### Layers / compositing

- **heightfield_layer** — Composites layers of two HF inputs. `layers` param =
  space-separated layer names (empty = all). Third input = optional mask;
  unmasked areas keep input-1 values. Handles non-axis-aligned volumes (uses
  base input's grid).
- **heightfield_layerclear** — Sets a layer to a constant value.
- **heightfield_layerproperties** — Border voxel policy / compression per layer.
- **heightfield_copylayer** / **heightfield_copylayerproperties** — Duplicate a
  layer / its metadata under a new name.
- **heightfield_cutout** / **heightfield_patch** — Extract / re-insert regions
  (assemble terrains from patches).
- **heightfield_clone** / **heightfield_clonelayer** — Snapshot layers for
  later merge.

### Output / conversion

- **heightfield_convert** — HF → polygon mesh. Do this last; before converting
  you can bake layers into attributes for texturing. Houdini auto-converts on
  Solaris import, but manual conversion keeps control (LOD, baked colors).
- **heightfield_output** — Exports height/mask layers as image files.
- **heightfield_tile** — Splits into row/column tiles (game engines).
- **heightfield_visualize** — Viewport-only: elevation color ramp + up to 9
  mask layers as tints (Layer 9 over 8 over 7…). Doesn't affect data.
- **heightfield_trimsurf** — Trims surface to mask region.
- **heightfield_transform** — HF-specific scale/offset (respects voxel grid).
- **heightfield_offsets** — Per-layer vertical offset/scale.

## VEX on heightfields

Volume wrangles work directly: bind `@height` (and other layers by name) in
the wrangle's Bindings tab; `@mask`, `@flow` etc. are then accessible as
float volumes. This is the official escape hatch for custom shaping that no
dedicated node covers. OpenCL-capable wrangles accelerate large grids.

## Cross-references

- Diagnose an existing network (HF vs mesh usage, layers, OpenCL state):
  `get_network_structure` on the terrain network, then `get_geometry_info` on the
  output (volume primitives = heightfield layers; polygons = mesh terrain).
- Full parameter tables: Houdini docs → nodes/sop/heightfield_*.html and
  heightfields/ section (creation, masking, erosion, scattering, VEX snippets).
