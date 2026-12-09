---
name: vellum
description: 'Vellum (XPBD) simulation in SOPs for Houdini 21 — cloth, strut / tetrahedral softbodies, balloons, hair and wires, grains and Vellum fluids. Covers the three-stream data model, Vellum Constraints types and stiffness/damping, pin to animation, attach, glue, weld, tearing/breaking, the Vellum Solver SOP (substeps, constraint iterations, collision passes, ground, wind), Vellum Drape and Rest Blend, Vellum I/O caching and post-process. Every node type and parameter name is verified against Houdini 21.0.440. Use for cloth, fabric, flag, curtain, clothing drape, tearing cloth, softbody, jelly, squash, balloon, inflate, hair, fur dynamics, rope, cable, wire, grains, sand, Vellum fluid or any vellumsolver task.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 (SOP-level Vellum). All nodes live in a geo SOP network; no DOP network needed.'
---

# Vellum (Houdini 21)

Vellum is an extended Position Based Dynamics (XPBD) solver. Everything (cloth, softbody, hair, grains, fluid) is points plus **constraint primitives**, solved together in one `vellumsolver` SOP. Build it all inside one geo network.

## Data model (three streams)

Every Vellum SOP has 3 inputs and 3 outputs in the same order — wire output N to input N:

1. **Geometry** — the simulated points/prims. Key point attributes: `pscale` (collision thickness, set from Thickness), `mass`, `v`, "stopped", `layer`. Animated input geometry is the pin/animation target.
2. **Constraints** — polylines/prims with `type`, `stiffness`, `restlength`, `dampingratio`, `breakthreshold` and the group named by the constraint node (`dostretchgrp` / `dobendgrp` output groups "stretch", "bend").
3. **Collisions** — static or animated collider geometry (closed meshes work best).

Check with `get_geometry_info` on output 1 (point count, `pscale` range) and output 2 (constraint prim count, `type` values). `pscale` larger than the edge length causes self-intersection and jitter.

## Constraint nodes

`vellumconstraints` is one node whose `constrainttype` decides the material. The Tab-menu entries "Vellum Configure Cloth / Hair / Balloon / Strut Softbody / Tetrahedral Softbody" are just presets of this node — reproduce them by setting parms (below).

| `constrainttype` value | Use | Notes |
|---|---|---|
| "cloth" | Cloth (stretch + bend on a triangle mesh) | `stretchtype` distance / tristretch; `docompress` for separate compression |
| "hair" / "string" | Hair, rope, wire (polylines). Hair adds bend+twist via orientation | `computeorient`, `orientframe` |
| "distance" / "bend" / "tristretch" | Single components of cloth | |
| "pin" | Pin points to their animated position | `pingroup`, `pintype` ("hard" permanent / "stopped" / "soft"), `matchanimation` |
| "attach" | Attach points to another geometry | `targetpath`, `targetgroup`, `useclosestpt`, `maxdist` |
| "stitch" / "weld" | Join seams or broken pieces (weld merges points in the solve) | breakable |
| "glue" | Glue nearby pieces/points | `glue_radius`, `glue_numpt`, `glue_constraintsperpt` |
| "pressure" | Global volume (balloons) | stiffness drives inflation; `restlength` = volume |
| "struts" | Interior struts for strut softbody | `strut_maxlen`, `strut_constraintsperpt` |
| "tetstretch" / "tetvolume" / "tetfiber" | Tetrahedral softbody (needs tet mesh) | `preservevol`, `linear` |
| "shapematch" | Rigid-ish pieces | |

Common parms: `group`/`grouptype`, `domass` ("calcvarying" by density), `density`, `dothickness` ("calcuniform" from edge length × `thicknessscale`), `thickness`, `stretchstiffness` + `stretchstiffnessexp` (value × 10^exp; exp is an int menu: default 10), `stretchdampingratio`, `bendstiffness` + `bendstiffnessexp`, `benddampingratio`, `stretchrestscale` / `bendrestscale` (shrink/grow rest), plasticity (`stretchplasticity`, `bendplasticity`), breaking (`dobreaking`, `breakthreshold`, `breaktypeall` / `breaktypestretch`: "stretchstress", "stretchdistance", "stretchratio", "bendangle").

Other constraint SOPs:

| Node | Inputs → outputs | Use |
|---|---|---|
| `vellumconstraints_grain` (Configure Grain) | 3 streams | Points for grains/fluid: `type` grain/fluid, `grainsize`, `createpoints` (fill volume), `density`, `friction`, fluid `surfacetension`, `doviscosity` |
| `grainsource` | geo → points | Packed particle points (`particlesep`, `mode` solid/sheet/strand, `relaxpoints`) |
| `vellumattachconstraints` | 1-3 streams + target via `targetpath` | Interactive attach / stitch (`targettype` point-to-point, point-to-surface, stitch) |
| `vellumconstraintproperty` | 3 streams | Override properties per `bindgroup` (stiffness, damping, rest length, break threshold, `remove`), or by VEXpression (`uselocal`, `localexpression`) — also works animated |
| `vellumrestblend` | 1-3 streams + 4 rest geometry | Blend rest state toward new shape (`blend`) — shaping, morphing, sculpted rest |
| `vellumdrape` | 3 streams | Pre-sim drape/stitch panels to rest on a body; `dofreeze` + `freezeframe` bakes the draped state |
| `vellumpack` / `vellumunpack` | geometry+constraints ↔ one packed stream | Keep streams together through merges/switches |
| `tetconform` | polygon mesh → tet mesh | Required before "tetstretch"/"tetvolume" |

## Solver: `vellumsolver`

Inputs 1 geometry, 2 constraints, 3 collisions; outputs the same three. Key parms (Houdini 21 defaults in brackets):

| Parm | Meaning |
|---|---|
| `startframe` [1] | First frame; earlier frames show the input |
| `substeps` [1] | Substeps per frame — raise for fast motion, high-res cloth, failed collisions (2–5 typical) |
| `niter` [100] | Constraint iterations — stiffness/convergence; cheap. Need ≈ longest edge path for stiff cloth |
| `smoothiter` [10] | Smoothing iterations (spread error) |
| `collisionsiter` [10] / `postcollisioniter` [3] | Collision passes interleaved / after constraints — raise for poke-through |
| `enablecollisions`, `doselfcollisions`, `layershock` | Collision toggles; `layer` point attribute + layer shock for stacked cloth |
| `useground` + `groundpos` | Built-in ground plane |
| `gravity`, `wind`, `windspeed`, `winddrag`, `veldamping` | Forces |
| `static_threshold` / `dynamic_scale` | Friction (external), `friction` / `selffriction` toggles |
| `integration` ("firstorder"/"secondorder"), `domaxaccel` + `maxaccel` | Stability |
| `simulationtype` ("dynamic" / "quasistatic") | Quasistatic = settle to equilibrium (draping, posing) |
| `cachemaxsize`, `resimulate` (button) | Memory cache; reset |

Integer substeps × iterations is the cost; 2 substeps / 10 collision passes beats 1 substep / 20 passes.

## Recipes

**Cloth over a collider**
1. Mesh with even triangles (`remesh` SOP; quads OK but triangulated internally). Make sure it does not start intersecting the collider.
2. `vellumconstraints`: `constrainttype`="cloth", `domass`="calcvarying", `density` 0.1, `dothickness`="calcuniform", `docompress` on, `bendstiffness` 1 / `bendstiffnessexp` −4 (the Configure Cloth preset).
3. Collider (animated is fine) → input 3 of the constraint node (it passes through) or of the solver.
4. `vellumsolver` (3→3), `useground` if needed; substeps 2–5 for fast colliders.
5. `vellumio` (cache) → `vellumpostprocess` (`subdivide`, `doextrude` for thickness, `doweld`).

**Pin cloth to animation (flag, curtain, garment on a character)**: animated cloth points → `vellumconstraints` cloth with `pingroup` set to a **point** group of the pinned points and `pintype`="hard" (tested: a prim group silently pins nothing and the cloth falls). With `matchanimation` on, pinned points follow input animation; or add a separate "pin" constraint (`constrainttype`="pin") for "soft" pins with stiffness. Garments: draw panels → `vellumdrape` (stitch/weld seams onto the body) → freeze → cloth constraints → solver with the animated body in input 3.

**Tearing cloth**: `edgefracture` (pre-cut) → cloth constraints → `vellumconstraints` "weld" with `dobreaking` on and `breakthreshold` (stretch stress) → solver. Or use `dobreaking` directly on the cloth stretch constraints. Keep the solver's `normalizestress` on so thresholds survive substep/resolution changes.

**Balloon / inflating object**: closed mesh → cloth (`stretchstiffness` 6, `stretchstiffnessexp` 2) → second `vellumconstraints` with `constrainttype`="pressure". Animate inflation through `vellumconstraintproperty` (`dorestlength` / `restlength` scale) or the `pressurescale` point attribute.

**Strut softbody**: cloth constraint → second `vellumconstraints` `constrainttype`="struts" (`stretchstiffness` 1 / exp 1, `compressstiffness` 1 / exp 1, damping 0.01). Cheap, keeps shape, does not preserve volume.

**Tetrahedral softbody** (local volume preservation, organic): reduce/remesh the mesh (`polyreduce::2.0`, `remesh`), `tetconform` → `vellumconstraints` `constrainttype`="tetstretch", `preservevol` on, `linear`="normarap", `domass`="calcvarying", `density` 100. Deform the render mesh afterwards with a point deform from the tet result.

**Hair / ropes / wires**: polylines (resample to even segments) → `vellumconstraints` `constrainttype`="hair" (preset: `density` 0.001, `bendstiffness` 1, `benddampingratio` 0.05, `stretchdampingratio` 0.01). Pin roots: put root points in a group (e.g. points whose vertex index on the curve is 0) and set `pingroup`. "string" is cheaper when twist doesn't matter. Wire rendering: `vellumpostprocess` `wire_div` or `sweep::2.0`.

**Grains (sand, snow piles)**: closed geo → `vellumconstraints_grain` with `createpoints` on, `grainsize` (≈ smallest visible clump), `friction` → solver (substeps 2+). Add "glue" constraints for clumping/wet sand; `breakthreshold` lets clumps crumble. **Vellum fluid**: same node with `type`="fluid".

**Glue pieces / sticky objects**: `vellumconstraints` `constrainttype`="glue" with `glue_radius` ≈ gap size, `dobreaking` for release.

## Caching & post

- `vellumio::2.0`: same three streams. `storage` "packed" (geometry + constraints — needed to restart/continue) or "geometry" (smaller). Turn on `cachesim` for simulations. Run it with `run_rop` (it has an `execute` button) and pass the frame range; then `loadfromdisk` is on.
- `vellumpostprocess` (inputs 1-3 → geometry): `doweld`, `subdivide` ("catmull"/"loop") + `depth`, `dodetangle`, `doextrude` + `extrude_scale`, stress bake (`bake_stretch_stress_enable`).
- Reset after any upstream change: `execute_python` → `hou.node(path).parm("resimulate").pressButton()`.

## Failure diagnosis

| Symptom | Fix |
|---|---|
| Cloth too stretchy / rubbery | Raise `niter` (and substeps); `stretchstiffnessexp` back to 10; check `domass` didn't make huge masses |
| Poke-through / pass-through collider | Collider must be closed; raise `substeps`, `collisionsiter`, `postcollisioniter`; increase `thickness`; collider not intersecting at start frame |
| Jitter / explosion at frame 1 | Overlapping geometry or `pscale` > edge length; self-intersections in input; lower thickness or untangle input |
| Pinned points don't follow | Input 1 isn't animated, `pingroup` empty, or `matchanimation` off |
| Simulation identical after edits | Cache not reset — press `resimulate` / timeline orange |
| Hair spins or kinks | Missing/unstable orientation: keep `computeorient` on; even segment length |
| Grains explode | `grainsize` doesn't match point spacing; overlapping points — use `createpoints` or `correctradius` |
| Balloon collapses | Pressure constraint missing or `stretchstiffness` too low |

## Agent cautions

- Sims cook frame by frame on Houdini's main thread. Before reading results, step frames (`hou.setFrame` in `execute_python`) or cache with `run_rop` on `vellumio::2.0` — never assume frame N is cooked.
- Verify with `get_geometry_info` + `capture_viewport` at 3–4 frames (start, impact, end) and `check_errors` on the solver.
- Start low-res (fewer points, substeps 1) to tune, then scale; resolution changes keep behaviour only if mass/thickness are computed ("calcvarying" / "calcuniform").
- Units are metres/kilograms; tiny or huge scenes need scaled densities and gravity sanity checks.
- For DOP-level Vellum (emission, mixing with other solvers) see run_skill("dop-simulation").
