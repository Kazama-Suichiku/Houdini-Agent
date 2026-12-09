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
| `bend` | Deform along a capture region (`origin`/`dir`/`length` = Capture Origin/Direction/Length): sections `enablebend` (`bend` angle), `enabletwist` (`twist`), `enablelengthscale` (`lengthscale`), `enabletaper` (`taper`/`squish`); `up` vector, `limit_deformation` |
| `twist` | Legacy axis deformer: `op` (twist/bend/shear/taper/ltaper/squash), `paxis`/`saxis`, `p` pivot, `strength`, `roll` |
| `lattice` | Deform inside a 3×3×3 (or denser) lattice cage: `divs`, `interptype`, `kernel`/`radius`; rest cage → input 2, deformed cage → input 3 |
| `edit` | Legacy interactive deform (capture crumbs, soft radius); prefer `softxform`/`sculpt` for static edits |
| `softxform` / `softpeak` / `sculpt` | Falloff edits: `rad` Soft Radius, `type` kernel (linear/quadratic/cubic/meta), `group`-restricted |
| `bulge` | Magnet-style deformation from second input's points (`mag`) |
| `ripple` (`ripple::2.0`) | Procedural wave deformation (`wavelength`/`height`/`speed`; time-dependent — flags time dependency!) |
| `pathdeform` | Deform along curves (native SOP; curve tools see run_skill("labs-nodes")) |
| `mountain` (`mountain::2.0`) | Noise displacement along normals: `height`, `basis` (noise type), `elementsize` (pattern scale), `fractal`/`oct` octaves |
| `pointjitter` | Random point displacement (`scale`/`axisscale`, deterministic via `seed`) |
| `smooth` (`smooth::2.0`) / `attribblur` | Connectivity-based position/value smoothing (`strength`, `weightattribute` mask) |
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
| `retime` | Change playback speed: `evalmode` (frame/time/speed/shift/fit) + `speed`, `interpolate` + `interp` (linear/cubic/subd) for frame blending |
| `labs::simple_retime` | Ramp-driven retime (see run_skill("labs-nodes")) |
| `timeshift` | Fixed frame / hold frame (`frame`, `rangeclamp`) |
| `timeblend` (`timeblend::2.0`) | Blend between integer frames for slow-motion (sub-frame interpolation) |
| `trail` | Compute `v` velocity + per-frame trail copies (`result` preserve/mesh/poly/velocity, `length` = Trail Length, `inc`) |

## Caching animated geometry

- `filecache` (2.0) — disk cache; **Sequence ▸ Simulation ON for sims**
  (frame-dependent), OFF for independent frames (parallel save). See
  run_skill("dop-simulation") for full semantics.
- `cache` SOP — MEMORY cache (faster playback, no disk). `cacheif` —
  conditional re-cook (upstream changed? node edited?) — use around slow
  CPU chains during iteration.
- `rop_geometry` (ROP Geometry Output, in-SOP ROP) — direct output node variant.

## Shape blending

- `blendshapes` (`blendshapes::2.0`) — 3D metamorphosis between same-topology shapes: targets as
  inputs 2+, per-target weight parms `blend#` (multiparm `nblends`; `updatechannels`),
  `diff` (Differencing), masking via `maskmode` + `maskattrib`.
- KineFX blend-shapes family (skeleton-weight-driven) — run_skill("kinefx").
- `attribreorient` / `capturecrumbs`-style data under some deforms.

## Time dependency flags (agent-relevant)

- Nodes reading `$F`/`@Frame`/`Time` (ripple, animated lattices,
  retime) become TIME DEPENDENT — they re-cook every frame. See node flag
  `isTimeDependent()` (run_skill("houdini-python-common")). Cache downstream to
  avoid re-cooking storms.

## Cross-references

- Modeling ops (extrude/bevel/boolean) → run_skill("sop-modeling")
- Cache-to-disk semantics → run_skill("dop-simulation")
- Noise parameter families → run_skill("terrain-heightfield") (HF noise) shares
  the same noise library concepts
- Exact param pages: sidefx.com/docs/houdini/nodes/sop/<name>.html
