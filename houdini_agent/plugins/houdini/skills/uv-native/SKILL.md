---
name: uv-native
description: 'Native Houdini 21 UV workflow — seams (UV Auto Seam, edge groups), UV Flatten 3.0 (SCP/ABF, seams, pins, rectify, alignment), UV Layout 3.0 packing (padding, search resolution, fixed scale, UDIM tiles, stacking), projections (UV Project, UV Unwrap, UV Texture, UV Pelt), UV Transform / UV Edit / UV Fuse, checking UVs (grid texture, distortion, texel density in VEX or Labs Texel Density), and seam strategy for game assets. Every node type and parameter name is verified against Houdini 21.0. Use for UV, unwrap, seams, flatten, pack, layout, UDIM, texel density, lightmap UV, checker texture, or UV-stretch tasks; for one-click Labs tools (labs::autouv) see labs-uv-texturing.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 SOP context. Use the versioned types uvflatten::3.0, uvlayout::3.0 and uvtransform::2.0 (older versions still exist with different parameters).'
---

# Native UVs (Houdini 21)

UVs are a **vertex** attribute `uv` (vector, z = 0) in almost every case; a point `uv` only appears after some projections and blocks seams. Islands are formed wherever two vertices sharing a point have different `uv` values. The native workflow is:

**clean mesh → seams (edge group) → `uvflatten::3.0` → `uvlayout::3.0` → check (grid, distortion, texel density)**

For a one-node result try Labs first (`labs::autouv`, `labs::uv_unitize`, `labs::remove_uv_distortion::1.0`) — run_skill("labs-uv-texturing"). Use the native chain when you need control over seams, packing or UDIMs.

## Seams

| Node | Use | Key parms |
|---|---|---|
| `uvautoseam` | Automatic seam edges from curvature; output edge group | `seamsgroupname` (default "seams"), `preseams` (edges that must be seams), `nonseams` (edges never cut), `avoidattr` + `avoidanceweight` (keep seams out of visible areas), `graintol`, `mergethreshold`, `basesplit` |
| `groupcreate` / `groupfromattribboundary` | Manual seams: edge group from selection, from hard edges (angle), or from boundaries of a `name`/material attribute | |
| `labs::edgegroup_to_curve` | Inspect a seam group as curves | |

Seam strategy for game assets:
- Cut along **hard edges** (normals split there anyway, so the seam costs nothing extra in vertices) and along material boundaries.
- Hide seams in occluded/back/bottom areas; use `avoidattr` with a point float painted or computed (e.g. 1 on the front side).
- Cylinders: one straight seam on the back plus caps; boxes: cut so islands stay rectangular (straighten later with `rectifygroup`).
- Organic meshes: fewer, longer seams; accept mild distortion rather than many islands.
- Mirrored/repeated parts: identical islands can be stacked (`stackislands`) to save texture space — but not for lightmap UVs.

## UV Flatten 3.0 (`uvflatten::3.0`)

Input: a polygon mesh (triangles/quads). Output: vertex `uv` flattened per island and fitted into the `bboxcenter`/`bboxsize` box.

| Parm | Meaning |
|---|---|
| `uvattrib` | Attribute to write (`uv`; use "uv2" for a second set, e.g. lightmaps) |
| `method` | "scp" (spectral conformal, default, fast, angle-preserving) or "abf" (angle-based, lower distortion on organic shapes) |
| `seamgroup` | Edge group of cuts, e.g. "seams" from `uvautoseam` |
| `keepexistingseams` | Also treat existing UV boundaries as seams |
| `keepexistinglayout` | Keep current islands where they are; flatten only the new ones |
| `pinboundaries` | Keep island outline shapes, re-flatten interiors (SCP) |
| `rectifygroup` | Primitive group of quad regions to force into a perfectly rectangular grid (trims, planks, straight strips) |
| `pins` multiparm | `usepin#`, `primvert#` (primitive, vertex), `pinuv#` (target UV) — pin points to fixed UVs |
| `alignments` / `straightenings` | `align_group#` + `align_axis#`: make an edge loop horizontal/vertical; straightened groups make loops straight lines |
| `useoutputseams` → `outputseams` | Write the final seam edges as a group (useful after manual tweaks) |

The interactive state (pins, seams drawn in the viewport) writes into the `manuallayout` parameters; scripted work should use `seamgroup`, `rectifygroup` and the multiparms.

`uvflattenfrompoints` is a different tool: flatten patches grown from seed points (decals, terrain patches) — `method`, `srcpoints`, `packingmethod`.

## UV Layout 3.0 (`uvlayout::3.0`)

Input 1 = geometry with UVs; optional input 2 = target shapes when `targettype` = "geo".

| Parm | Meaning |
|---|---|
| `group`, `separatoredges` | Pack only these prims; extra edges that split islands |
| `correctareas` | Rescale islands so relative sizes match their 3D surface areas (on for uniform texel density) |
| `axisalignislands` | none / intrinsic / extrinsic: rotate islands to their own or world axes |
| `rotstep` | Rotations tried while packing: none, "PI" (180°), "PI2" (90°) … "custom" (`circledivs`) |
| `scaling` / `scale` | "auto" = largest packable; "custom" = multiply current UV size by `scale` (islands that do not fit are placed outside the box; turn on `generatenonpackedpoly` to group them, name in `nonpackedpolys`) |
| `padding` | Gap between islands **in pixels of the search resolution**; `paddingboundary` also pads tile edges |
| `resolution` | Search resolution, tokens "res1"…"res5" = 256/512/1024/2048/4096 (default "res3" = 1024). Set it to the texture size (never larger) so `padding` means texture pixels |
| `packincavities`, `iterations`, `randseed` | Tighter packing at more cost |
| `targettype` | "boxes" (`rects` multiparm: `rect_center#`, `rect_size#`), "udim" (`udimtilestart`, `udimtilecount`, `numcolumns`, or per-island tile via `usetargetattr` + `targetattr` e.g. an int attribute named udim), "geo" |
| `stackislands`, `invertedoverlays`, `overlaytolerance` | Stack identical (and mirrored) islands |
| `generateislandattr` → `outputislandattr` | Island number per primitive (handy for checks and per-island colour) |

Typical padding: 4–8 px at 1024, 8–16 px at 2048 (mip-mapping bleeds). Lightmap UVs need more padding and no stacking.

## Projections and quick UVs

| Node | Use | Key parms |
|---|---|---|
| `uvproject` | Planar / polar / cylindrical / toroidal / wrap projection with a transform handle | `projtype` (texture = orthographic, polar, cylin, torus, wrap), `inittype` (xy / yz / zx / best) — the projection frame is set when you press `initbbox`, so set `t`/`r`/`s` explicitly in scripts |
| `uvunwrap` | Box-like projection onto 4–8 planes, islands laid out side by side | `nplanes`, `layout`, `scale`, `spacing` |
| `texture` (UV Texture) | Legacy projections and row/column / arc-length UVs on grids and curves | `type` (texture, polar, cylin, rowcol, face, sarclen …), `axis`, `coord` (point/vertex) |
| `uvpelt::2.0` | Stretch an island open along a cut boundary like a pelt | `group` (cut edges), `method`, `iters` |

Projections are fine for rocks/terrain/triplanar-like assets and as a start for `uvlayout::3.0`; they leave overlapping or stretched areas on complex shapes.

## Editing UVs

| Node | Use |
|---|---|
| `uvtransform::2.0` | Move/rotate/scale UVs of a group: `group`, `grouptype`, `t`, `r`, `s`, `p` (pivot), soft falloff `rad` |
| `uvedit` | Interactive UV tweaks (same transform parms, plus `uvsew`) — for the user, not scripts |
| `uvfuse` | Weld UV vertices: `dist` (with `usedist`), or snap to a grid (`gridtype`, `gridspacing`) |
| `attribcopy` / `attribtransferbyuv` | Copy a UV set between matching meshes / transfer attributes through UV space |

## Checking UVs

- **Visual**: `uvquickshade` applies a grid texture (`texture` default uvgrid_grey.pic) → `capture_viewport`. Uniform square cells = no stretch; different cell sizes = uneven texel density. `capture_viewport` shows the 3D view; to see the flat layout, append `labs::visualize_uvs::1.1` with `worldspace` on (lays the UVs out as geometry around the origin; `vis_seams` draws seams) and capture that.
- **Facts**: `get_geometry_info` → `uv` must be a vertex attribute; count islands with `uvlayout::3.0` `generateislandattr`.
- **Distortion**: `labs::calculate_uv_distortion::1.0` adds a per-primitive distortion value.
- **Texel density**: Labs `labs::texel_density` (`pixels` = texture resolution, target = `refpixels` per `refsize` in `refunit`; `scaleuvs` rescales UVs to hit the target; writes prim attr texeldensity). Native VEX (primitive wrangle):

```vex
// px per metre for a 2048 texture
float a3 = primintrinsic(0, "measuredarea", @primnum);
int vtx[] = primvertices(0, @primnum);
vector p0 = vertex(0, "uv", vtx[0]);
float auv = 0;
for (int i = 1; i < len(vtx) - 1; i++) {
    vector p1 = vertex(0, "uv", vtx[i]);
    vector p2 = vertex(0, "uv", vtx[i + 1]);
    auv += 0.5 * abs(cross(p1 - p0, p2 - p0).z);
}
f@texel = 2048 * sqrt(auv / max(a3, 1e-12));
```

To hit a target density with native nodes: measure the area-weighted mean density D0, then `uvlayout::3.0` with `correctareas` on, `scaling` "custom" and `scale` = target / D0 (fixed scale multiplies the current UV size, it is not metres).

## Recipes

- **Hard-surface prop**: `normal` (cusp angle 30–40) → `groupcreate` edge group from hard edges (or `uvautoseam` with `preseams` = that group) → `uvflatten::3.0` (`seamgroup`, `rectifygroup` on flat quad panels) → `uvlayout::3.0` (`correctareas`, `rotstep` "PI2", `padding` 8, `resolution` "res4") → `uvquickshade` check.
- **Organic / scanned mesh**: `uvautoseam` (`avoidattr` on visible side) → `uvflatten::3.0` `method` "abf" → `uvlayout::3.0`.
- **Lightmap set**: copy existing `uv` → flatten into "uv2" with its own seams (no overlaps) → `uvlayout::3.0` on `uvattrib` "uv2", `stackislands` off, generous `padding`.
- **UDIM hero asset**: give each part an int attribute named udim (1001, 1002, …) → `uvlayout::3.0` `targettype` "udim", `usetargetattr` on → each part packs into its own tile.
- **Tiling trims / planks**: sweep or extrude with `rectifygroup`, then `uvtransform::2.0` to align strips to the trim sheet rows.

## Failure diagnosis

| Symptom | Cause / fix |
|---|---|
| Closed mesh flattens to garbage / zero-area faces | No seams: a closed surface cannot flatten. Add `uvautoseam` and set `seamgroup` |
| Layout ignores seams | `uv` is a point attribute: promote to vertex (`attribpromote`) or re-flatten |
| Islands overlap after layout | Overlap inside one island (flatten failed) or `stackislands` on; check with grid texture |
| Bleeding between islands in engine | `padding` too small for the texture size, or `resolution` larger than the texture |
| Different checker sizes across parts | `correctareas` off in `uvlayout::3.0` |
| "nonpacked" group appears | `scaling` "custom" too large — lower `scale` or add tiles |

## Agent cautions

- Run UVs on final topology: polyreduce, boolean, remesh after UVs damage or delete them. Polyreduce keeps UV seams (`vattribseamweight`) but still distorts.
- Always verify with `get_geometry_info` (vertex `uv`, prim count unchanged) and one `capture_viewport` with `uvquickshade`; don't leave `uvquickshade` in the export chain.
- For baking and export after UVs see run_skill("game-asset-pipeline") and run_skill("game-engine-export").
