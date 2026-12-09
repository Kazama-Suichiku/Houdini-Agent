---
name: dop-simulation
description: 'Houdini simulation overview — DOP networks vs SOP-level solvers, timestep/substeps, File Cache 2.0 and solver I/O caching, reset and time semantics. Solver details live in the vellum, pyro, rbd-destruction, flip-ocean and sop-particles skills. Use for choosing a simulation setup, caching any sim to disk, or fixing playback / reset / stale-cache problems.'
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

## Solver skills

Load the solver's own skill before building or tuning a sim:

| Sim | Skill | SOP-level solver |
|---|---|---|
| Cloth, softbody, hair, grains | run_skill("vellum") | `vellumsolver` |
| Smoke, fire, explosions | run_skill("pyro") | `pyrosolver` |
| Fracture and rigid bodies | run_skill("rbd-destruction") | `rbdbulletsolver` |
| Liquids, oceans | run_skill("flip-ocean") | |
| Particles | run_skill("sop-particles") | |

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
