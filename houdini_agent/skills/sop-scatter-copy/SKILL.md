---
name: sop-scatter-copy
description: "Houdini copy/instance/scatter SOP reference — copytopoints (full instance-attribute conventions: pscale/orient/scale/quaternion/N+up/pivot), instance SOP, packing, packonpoint, for-each loops, connectivity/copy-extract chains, per official SideFX docs. Use when copying geometry onto points, instancing, scattering, or assembling packed hierarchies."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: SOP context
---

# SOP Copy / Instance / Scatter Reference (SideFX official)

## Copy to Points (`copytopoints`) — THE instance attribute contract

Copies source geometry (input 1) onto target points (input 2), ONE COPY PER
POINT, transformed by point attributes. The full binding table (official
instancing attribute semantics):

| Attribute (point) | Type | Effect |
|---|---|---|
| `P` | vector | Position (mandatory) |
| `pscale` | float | Uniform scale (default 0.1 if absent! — Houdini's default pscale) |
| `scale` | vector | Non-uniform scale (applied after pscale) |
| `orient` | quaternion (vector4) | FULL orientation — overrides N/up entirely |
| `N` + `up` | vectors | Orientation from normal + up (if no orient) |
| `N` alone | vector | Orient to normal with automatic up |
| `v` | vector | If no N, velocity used as normal |
| `rot` | quaternion | Additional rotation AFTER the above |
| `pivot` | vector | Local pivot (translate before rotation) |
| `trans` | vector | Extra translation |
| `id`, `variant`, `lod`-family attrs | int | With packed/variant sources selects per-point source piece |
| `piece` / `sourceprimnum`-family | — | From scatter workflows (attribute from pieces) |

**Order of operations (official)**: translate to P → apply pivot → scale
(pscale then scale) → rotate (orient, or N/up, or N) → apply rot → trans.

Common failures:
- Copies all at origin scale-1 → target points missing (check input 2).
- Everything tiny → `pscale` absent (default 0.1) — write
  `f@pscale = 1.0;` explicitly.
- Copies all pointing +Z → no orient/N attrs — add `v@N` from surface
  (`normal` SOP) or compute quaternions.
- Random orientations: `orient` via quaternions
  (`quaternion(radians, axis)` in VEX — see run_skill("vex-language")).

Key node params: `use_rotation_attribs`-style toggles (legacy N+up vs
modern orient handling), `piece_attrib`-based **variant selection** (point
attr naming which source piece), target-group/source-group filters,
`accum`-style transforms. Stamping per-point values: point attrs on the
TARGET automatically vary each copy (no explicit "stamp" needed — every
source prim sees target point attrs through the bindings above when
"Transform Using Attribute Values"-style toggles are on; else use For-Each
loops).

## Scatter (`scatter`)

Scatters points on surfaces: `force_total_count` (exact count) vs
`density`-style, `area`/`volume`-based modes, `use_edge_density`-style,
density ATTRIBUTES (`density` attr scales local density; paintable),
`seed` (deterministic), `prim_attrib`-dependent outputs:
`sourceprim`/`sourceprimuv` attrs on scattered points (used to copy UVs /
sample textures back).

## Pack / unpack / packed instancing

- `pack` — turns geo into ONE packed prim (retain proxy/render reprs,
  `pivot` placement, name). Packed = cheap transforms, memory-shared.
- `unpack` — reverse (into real geometry).
- `packonpoint`-family — pack directly ONTO points of another geo
  (instancing-like, but real packed prims).
- `packededit`-style edits, `unpackwithrefs`-style
- Packed prims keep `name`/`instancefile` intrinsics; `instancefile`
  points to external geometry files (delayed-load instancing — see
  run_skill("game-engine-export") for engine parity).

## For-each loops (Block Begin / End)

- `block_begin` (with metadata modes: `fetch` input geo per iteration,
  `feedback` accumulate across iterations, `extract`-style piece loops)
  + `block_end` — wraps the looped sub-network.
- Auto-detects piece attributes (`iterate` over pieces via `piece`/`name`
  attrs) or explicit `Num Iterations`/attribute-per-iteration modes.
- Compile blocks (`compile_begin`/`compile_end`) — a parallel-execution
  flavor with restrictions (no DOPs/sims inside; VEX-heavy chains run
  multithreaded — big speedups for repeated ops).
- In-VEX alternative: many per-piece loops are faster as single wrangles
  with `@connectivity`/`@class`-style group logic — prefer loops only when
  node-level state (cooks, sims, pack/unpack) is needed.

## Connectivity / piece workflows

- `connectivity` — assigns `class` attr per connected island (by point or
  prim adjacency); `connectivity_type` (point/prim), optional
  `connectivity_uv`/`adjacency` modes.
- `assemble` — after boolean-fracture/blast: cleans pieces, creates `name`
  attr per piece, builds groups (connectivity-based) — the standard
  "make pieces addressable" step.
- `attribfrompieces` — assigns per-point piece-picking attrs (random /
  by rules) for copy workflows.
- `sort` (by attr/adjacency), `enumeration`-family — renames piece ids.

## Placement / instance helpers

- `instance` SOP — node-level instancing via points (older path; copytopoints
  + packed preferred today).
- `objectmergesop`-style `objectmerge` — pull other objects' SOP geometry
  into this network (stamped per object).
- `matchsize`/`xform`-placement for static layout (see run_skill("sop-modeling")).
- `labs::copy_points`-family and scatter helpers — run_skill("labs-nodes").

## Common chains (project-verified)

- Scatter-with-orientation: `scatter` → `normal` (ensure N) →
  `attribrandomize` (pscale/orient jitter) → `copytopoints`.
- Per-piece ops: `assemble` (name attr) → for-each(piece, metadata
  piece mode) → ops → `block_end` → merge implicit.
- Variant instancing: multiple source prims + `variant` int attr on points →
  copytopoints selects source per point.
- Dense instancing for render: pack sources → `instancefile`-style disk
  instancing (see run_skill("game-engine-export")).

## Cross-references

- Attribute creation/manipulation → run_skill("sop-attributes")
- VEX bindings (pscale/orient math) → run_skill("vex-language")
- Labs scatter/instance accelerators → run_skill("labs-nodes")
- Exact param pages: sidefx.com/docs/houdini/nodes/sop/copytopoints.html etc.
