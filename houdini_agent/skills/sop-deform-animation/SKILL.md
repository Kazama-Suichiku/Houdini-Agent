---
name: sop-deform-animation
description: Houdini deform & animation SOP reference — bend/twist/lattice/soft edits, mountain/noise deformers, retime/timeblend/trail, cache nodes, blendshapes, per official SideFX docs. Use for deforming geometry, time manipulation, caching animated geo, or shape blending.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Deform & Animation Reference (SideFX official)

## Parametric deformers

| SOP | Purpose / key params |
|---|---|
| `bend` | Deform along an axis: `capture` (define capture region) then deform modes — bend/twist/taper/squash-stretch. `capture_length`, `deform_a_axis`/`deform_d_axis` (deform/data axes) |
| `twist` | Twist around an axis (`angle`, segment `division_count`-style, capture region) |
| `lattice` | Deform inside a 3×3×3 (or denser) lattice cage: `division_levels`, capture once then move lattice points — cage may live upstream (`lattice` in capture mode) |
| `edit` | Legacy interactive deform (capture crumbs, soft radius); prefer `softtransform`/`brush` for static edits |
| `softtransform` / `softpeak` / `brush` | Falloff edits: radius, `falloff` kernel (smooth/linear/quadratic…), `point_group`-restricted |
| `bulge` | Magnet-style deformation from second input's points |
| `ripple` / `waves`-style | Procedural wave deformation (time-dependent — flags time dependency!) |
| `curveadvance`-family / `curve deformation` via `pathdeform` (Labs) | Deform along curves (see run_skill("labs-nodes")) |
| `mountain` | Noise displacement on surfaces AND volumes: `height`, `noise_type`, `element_size` (pattern scale), `layers`-style octaves, `path`-mode for curve fattening |
| `orthogonaljitter`-style / `pointjitter` / `jitter` | Random point displacement (deterministic via seed) |
| `smooth` / `smoothpaint` | Connectivity-based value/position smoothing (`strength`, maskable) |
| `polybevel`, `polyextrude` (shaping tabs) | See run_skill("sop-modeling") |

## Noise/displacement conventions

- `mountain`/`attribnoise` share the noise library: noise types (Perlin/
  Simplex/Alligator/Chebyshev cellular F1/F2-F1…), amplitude/element-size
  pairing (small element size → sharper detail → lower amplitude).
- Displacement should usually run on a REMESHED/subdivided input — noise on
  a low-poly grid looks faceted (subdivide first, linear algorithm for
  topology-only).

## Time manipulation / animation nodes

| SOP | Purpose / key params |
|---|---|
| `retime` | Change playback speed: `retime_type` (speed multiplier / new range / by attribute/curve), interpolation quality for frame blending |
| `simple_retime` (Labs) | Ramp-driven retime (see run_skill("labs-nodes")) |
| `timeoffset` / `timeshift`-style | Fixed frame offset |
| `timeblend`-family / `framemix` | Blend frames for slow-motion (motion-blur-like mixing) |
| `trail` | Compute `v` velocity + per-frame trail copies (`trail_length`, result: points trail vs velocity attr) |
| `timeslice`-style streaming | Frame-windowed cooking for big sequences |
| `stitch`-family | Join time-branched caches |

## Caching animated geometry

- `filecache` (2.0) — disk cache; **Sequence ▸ Simulation ON for sims**
  (frame-dependent), OFF for independent frames (parallel save). See
  run_skill("dop-simulation") for full semantics.
- `cache` SOP — MEMORY cache (faster playback, no disk). `cache_if` —
  conditional re-cook (upstream changed? node edited?) — use around slow
  CPU chains during iteration.
- ROP Geometry Output node (in-SOP ROP) — direct output node variant.

## Shape blending

- `blendshapes` — 3D metamorphosis between same-topology shapes: targets as
  inputs/multi-parm, per-target weights (attribute-driven via
  `blendshape_weight`-family), `blend_order` matters (compositional).
- KineFX blend-shapes family (skeleton-weight-driven) — run_skill("kinefx").
- `attribreorient` / `capturecrumbs`-style data under some deforms.

## Time dependency flags (agent-relevant)

- Nodes reading `$F`/`@Frame`/`Time` (ripple, waves, animated lattices,
  retime) become TIME DEPENDENT — they re-cook every frame. See node flag
  `isTimeDependent()` (run_skill("houdini-python-common")). Cache downstream to
  avoid re-cooking storms.

## Cross-references

- Modeling ops (extrude/bevel/boolean) → run_skill("sop-modeling")
- Cache-to-disk semantics → run_skill("dop-simulation")
- Noise parameter families → run_skill("terrain-heightfield") (HF noise) shares
  the same noise library concepts
- Exact param pages: sidefx.com/docs/houdini/nodes/sop/<name>.html
