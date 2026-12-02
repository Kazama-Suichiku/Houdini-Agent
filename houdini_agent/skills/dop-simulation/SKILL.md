---
name: dop-simulation
description: Houdini simulation reference — DOP networks vs SOP-level solvers (Pyro Solver SOP, Vellum Solver, RBD), substeps and cache semantics, File Cache / Vellum I/O / RBD I/O caching workflows, per official SideFX docs. Use for any simulation task (pyro, vellum, rbd, grains, particles), caching sims to disk, or fixing playback/reset problems.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Houdini 19+ (File Cache 2.0, SOP-level solvers)
---

# Simulation Reference (SideFX official)

## Where sims live: DOP network vs SOP-level solver

| Form | Nodes | Notes |
|---|---|---|
| DOP network | dopnet OBJ + solvers | Traditional; cross-context. Cache tab: `Cache Simulation` (needed by most solvers), `Cache Memory (MB)`, `Allow Caching To Disk` (writes `.sim` spill files when RAM cap is exceeded), `Cache Substep Data` (keep internal subsampling — useful for accurate display/debugging). |
| SOP-level solver | `pyrosolver`, `vellumsolver`, `rbdbulletsolver` | Officially recommended (Simple FX shelf uses Pyro Solver SOP): single context, exposed solver params, built-in post nodes. Adequate for most scenarios. |
| SOP Solver node | `solver` SOP | Generic iterative SOP network (feedback loop). `Sub Steps` param; `Cache Simulation` optional (pure SOP sims don't need it, useful for scrubbing). |

DOP net simulation params: `Timestep` (smaller = accurate/stable/slower),
`Substeps` (default timestep expression uses this), `Offset Time`,
`Reset Simulation` (Ctrl-click also jumps to start frame).

## Caching to disk — File Cache SOP (2.0)

The universal sim-output cache (combines Geometry ROP + File SOP). Key facts:

- **Load from Disk** reads cached files instead of cooking input. `Save to
  Disk` / `Save to Disk in Background` (internal TOP network, background
  process; `Cancel Cook` stops it). Saving automatically turns Load on.
- **Time Dependent Cache**: ON for animated input (separate file per frame);
  OFF for static (single file).
- **Sequence ▸ Simulation**: ON when frames depend on previous frames
  (simulations!) — frames then cook in order. OFF allows parallel cooking
  (much faster) for independent frames. Caching a sim with this OFF produces
  wrong results.
- `Substeps` (cache-side): fractional sub-frames for motion blur; explicit
  paths must then use `$FF`/`$T` not `$F`.
- Default path: `<Base Folder>/v<Version>/<Base Name>_v<Version>.$F4.bgeo.sc`;
  Base Folder default `$HIP/geo`. Version toggle = variation keep/rollback.
- File type `.bgeo.sc` = safe default (compression, any geometry). `.vdb`
  only when ALL prims are VDB (prim attrs → grid metadata).
- **Missing Frame** (Load): `Report Error` stops downstream cooks;
  `No Geometry` (default) warns + empty output.
- **Save Filters** shrink caches: Delete Attributes (`* ^v` patterns; never
  deletes `P`), Delete Groups, Attribute Casts (lower precision).
- `Initialize Simulation OPs` (Advanced) forces DOP nets / POP SOPs to reset —
  the safe way to re-render a sim from scratch.
- The node never deletes unused files — cleanup is manual.

Solver-specific I/O nodes: `vellumio`, RBD I/O (`rbdio`), etc. — File Cache
variants with extra inputs for constraints/proxy/collision and solver options
(e.g. Vellum **Storage Type**: full constraints+geometry vs Geometry Only —
constraints needed to RESTART a sim, geometry-only is cheaper).

## Pyro

- `pyrosolver` SOP wraps the DOP pyro stack (sourcing, solve, post).
  Quick Setups ▸ Optimize Exports can cut cache size ~90%.
- `pyropostprocess` reduces cache file sizes before saving — official
  recommendation before File Cache on sim volumes.
- `DOP Import Fields` pulls fields back for render; visualization data is not
  built in — `pyrobakevolume` creates it.
- Sparse pyro is the default solver layout.

## Vellum

- `vellumsolver` (3 inputs: geometry / constraint geo / collision).
  Solver Mode `Full` vs `Minimal` (fast substeps, grains/fluids; limitations:
  VDB-collider prepped collision only, no constraint topology changes, no
  attach-to-geo/animated pins, wind only on grains/fluid, POP forces per-frame).
- `Time Scale` (bullet-time), `Global Substeps` (export substepped geometry /
  substepped colliders; more memory), `Substeps` — official note: defaults are
  aggressive; if too stretchy, raise to 2–5 first.
- Constraints live on geometry — restart requires them (see Vellum I/O Storage
  Type above).

## RBD / destruction

- SOP-level RBD workflow: `rbdmaterialfracture` → `rbdconstraintsfromrules` /
  `rbdconstraintproperties` → `rbdbulletsolver` → `rbdio` for caching (constraints/proxy/collision inputs in one node).
- Classic DOP: RBD/Bullet solvers in dopnet; import via DOP Import.

## Reset & time semantics (common pitfalls)

- Changing a parameter on ANY upstream node invalidates sim caches — timeline
  turns orange (out-of-date). `Reset Simulation` clears and recomputes from
  the start frame.
- Frames before `Start Frame` are empty geometry (SOP Solver / Vellum).
- hython/hscript (non-interactive) ignore Allow-Caching-To-Disk by default.
- Memory cache drops oldest frames when full — replaying the whole sim then
  requires disk caching or bigger `Cache Memory (MB)`.

## Agent-relevant cautions (project)

- Sim nodes cook frame-by-frame with state; a tool that "cooks one frame"
  starts/reuses the sim state — call `Reset Simulation` (or
  `solver.reset()`-equivalent via execute_python) before re-caching changed
  parameters, or results silently come from stale state.
- Caching long sims blocks the main thread: prefer `Save to Disk in
  Background` and verify output existence per frame afterwards.
- Geometry analysis skills refuse never-cooked heavy nodes (force_cook gate) —
  after caching, nodes have real cook data and analysis is safe.

## Cross-references

- Caching overview: sidefx.com/docs/houdini/dyno/cache
- File Cache SOP: nodes/sop/filecache.html · Vellum I/O: nodes/sop/vellumio.html
- DOP Network: nodes/manager/dopnet.html · Solver SOP: nodes/sop/solver.html
- Pyro intro (incl. SOP simulation): pyro/intro.html
- Vellum Solver: nodes/sop/vellumsolver.html
