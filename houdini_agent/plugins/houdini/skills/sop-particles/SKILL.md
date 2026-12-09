---
name: sop-particles
description: Houdini particles reference — POP network DOPs (emitters, forces, POP wrangle), SOP-level particle fluid, particle attributes (id/age/life/v), per official SideFX docs. Use for particle simulations, trails from particles, or particle-based effects.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: POPs in DOP networks; SOP-level particle fluids
---

# SOP Particles Reference (SideFX official)

## Where particles live

- **POP networks** (DOP context): `dopnet` (DOP Network) with `popobject` + `popsolver` and POP nodes
  (emitter/forces/steering) — the full-featured path. Import to SOPs via
  DOP Import.
- **SOP-level**: `particlefluidsurface` / `vdbfromparticles` (surface particle
  fluid caches), `trail` (velocities from positions), and points-as-particles
  workflows via POP-imported caches.

## Particle attributes (the POP contract)

| Attr | Meaning |
|---|---|
| `id` | Unique stable id (survives reorder/death — THE key attr) |
| `age`, `life` | Age in seconds; total lifespan (death at age ≥ life) |
| `v` | Velocity (carried between frames; drives motion blur/advect) |
| `force` | Accumulator for forces this step |
| `pscale` | Per-particle size |
| `Cd`, `alpha` | Color/opacity |
| `hitnum`, `hitpos`-family | Collision info |
| `born`, `dead` | Birth/death flags |

POP nodes maintain these; POP Wrangles modify via VEX (READ-ONLY on
particle attrs in DOP POPs — forces/parameters vary behavior; writing `v`
via bound variables is the exception in specific nodes).

## POP node families

| Family | Nodes / semantics |
|---|---|
| Emitters | `popsource` (`popsource::2.0`; `emittype` from points/surface; `impulserate` per-frame burst vs `constantrate` per-second birth rate; `life`/`lifevar`), `poplocation` (emit from a point in space) |
| Forces | `popforce` (generic), `popwind` (noise + drag), `popattract`/`popreplicate`, `popaxisforce`, `popcurveforce`, curl-noise forces, gravity presets, `popvop`-driven custom forces |
| Behavior | `popgroup` (groups), `popcollisiondetect` (collide against geometry; `response` none/die/stopped/stuck/slide) + `popcollisionbehavior`, `poplimit`/`popsoftlimit` bounds |
| Life | `popkill` (`enablerule` + `rulecode` VEX rule / `enablebounding` / `enablerandom`), `popspeedlimit` |
| Steering | `popsteerseek`/`popsteeravoid`/`popsteerpath`… (crowd-adjacent steering, see run_skill("crowds")) |
| Misc | `popadvectbyvolumes`-style (advect through pyro fields), `popproperty` (declare custom attrs), `popwrangle` (VEX) |

## Solver-side (see run_skill("dop-simulation") for caching)

- POP sims are DOP frame-dependent; substeps for fast collisions;
  collision geometry prep (collision geo SOPs / VDB colliders) improves
  reliability.
- Cache via File Cache after DOP Import (points carry id/age/v — everything
  downstream needs).

## SOP-side particle tools

- `trail` — generates `v` (and motion-blur info) from animated positions —
  often used to SEED POPs or create motion data.
- `particlefluidsurface` — particle fluid → surface mesh (particle
  fluid sim post-step).
- `attribfrommap`/texture-driven emission setups.

## Agent-relevant cautions (project)

- POP sims reset semantics = all DOP sims (see run_skill("dop-simulation")): change
  params → caches stale → Reset Simulation.
- Large POP caches → File Cache with Sequence▸Simulation ON (frames are
  dependent).
- Analysis skills on POP caches: points-only geometry — fine, but check
  cookCount before heavy geometry() reads (run_skill("houdini-python-common")).

## Cross-references

- Sim caching/reset rules → run_skill("dop-simulation")
- POP wrangle VEX bindings → run_skill("vex-language")
- Docs: sidefx.com/docs/houdini/dopparticles/ (incl. popattributes page
  with the FULL attribute list)
