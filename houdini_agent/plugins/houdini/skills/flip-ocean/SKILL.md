---
name: flip-ocean
description: 'Liquids and oceans in Houdini 21 — the SOP-level FLIP workflow (FLIP Container, FLIP Boundary source/sink by velocity or pressure, FLIP Collide, FLIP Solver SOP with waterline and boundary-flow input), particle separation and resolution, viscosity, surface tension, narrow band, upres, Fluid Compress + File Cache, meshing with Particle Fluid Surface or VDB from Particle Fluid, SOP whitewater (source / solver / post-process), and oceans (Ocean Spectrum layers, Ocean Waves, Ocean Evaluate, guided ocean FLIP tanks, cusp foam). Every node type and parameter name is verified against Houdini 21.0.440. Use for water, liquid, fluid sim, FLIP, splash, pouring, filling a glass, river, honey, lava, viscous, melting, ocean, sea, waves, wave tank, beach, boat wake, whitewater, foam, spray, meshing fluid or any flipsolver task.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0. FLIP runs fully in SOPs (flipcontainer / flipboundary / flipcollide / flipsolver SOPs); the DOP FLIP network still exists for legacy setups. Ocean tools are SOPs.'
---

# FLIP Fluids & Oceans (Houdini 21)

Houdini 21 has a complete **SOP FLIP** workflow — container, sources, collisions and solver are SOPs in one geo network, and SOP whitewater works on its output. Prefer it over a DOP network. Note: the `flipsource` SOP ("FLIP DOP Source") only prepares volumes/particles for the old DOP workflow; SOP sources are `flipboundary`.

## Data model (three streams)

FLIP SOPs pass **Sources, Container, Collisions** as outputs/inputs 1-3 (wire N to N). `flipsolver` outputs:
1. **Fluid Particles** — points (`v`, `pscale`, optional `id`, `age`, "vorticity", `rest`, `viscosity`, `density`) plus volumes `surface` (SDF), `vel`, `pressure`;
2. Container; 3. Collisions (pass these on to surfacing/whitewater).

Resolution is one number: `particlesep` on `flipcontainer` (voxel = `particlesep` × `gridscale`). Halving it ≈ 8× particles and 10×+ time. Keep the same `particlesep` on every downstream node that has it (solver override, `fluidcompress`, `particlefluidsurface`).

## Nodes

| Node | Inputs → outputs | Key parms |
|---|---|---|
| `flipcontainer` | 1 optional domain geometry (any closed shape, may deform) → Sources, Container, Collisions | `particlesep` [0.1], `gridscale` [2], `size` / `t` (box domain), `gravity`, `density` [1000], `dosurfacetension` + `surfacetension`, `viscosity` (toggle) + `default_viscosity`, `dovaryingviscosity` (point `viscosity`), `dovaryingdensity`, `enableslip`, `dovorticity`, `doid`, `doage`, `dorest` |
| `flipboundary` | 3 streams + 4 closed source geometry → 3 streams | `type` source / sink, `boundarytype` none / vel / pressure, `normalvel`, `velocity` (additional), `scalevel`, `computevel` (from deformation), `pressure`, `hydro_pressure` + `hydro_offset` (fill to a water level), `activate` |
| `flipcollide` | 3 streams + 4 collider (mesh, VDB or volume; animated OK) → 3 streams | `velscale`, `dovolume` (delete particles inside), `dosurface`, `computevel`, `activate` |
| `flipsolver` | 1-3 streams + 4 boundary flow (ocean evaluate volumes or a low-res sim) → particles, container, collisions | see below |
| `fluidcompress` | 3 streams → compressed | `particlesep` (match), `particleband` cull depth, `particlekeepattribs`, `dopack`, `poscompression` |
| `particlefluidsurface::3.0` | 1 particles+volumes, 2 container, 3 collisions, 4 masks → mesh | `surfmethod` (Average Position / Spherical / "nps" Neural Point Surface + `model`), `particlesep`, `voxelsize` [0.75], `influenceradius`, `conversion` (default polygon soup; vdb, poly …), `dodilate` / `dosmooth` / `doerode`, `docontainer` + `closedcontainer`, `docollisions`, `transferattribs`, `flattengeo` + `waterlevel` (flatten to an ocean plane at the domain edge) |
| `vdbfromparticlefluid` | particles → SDF VDB | `particlesep`, `voxelsize`, `influenceradius` — memory-friendly tiled alternative; convert with `convertvdb` |
| `particlefluidtank` | — → particles filling a box to `waterlevel` | quick initial water body |

### `flipsolver` key parms (H21 defaults)

`startframe`; `overrideres` + `particlesep`; `substeps` [2] max, `minimumsubsteps`, `substep` (global), `timescale`; waterline: `dowaterline`, `waterline`, `waterorigin`, `water_velocity` (moving water level kept constant at the domain edge); boundary flow from input 4: `boundarytype` (velocity = Velocity Driven / pressure = Pressure Driven [default], more turbulent), `velocityband`, `pressureband`, `sourceband`; `useground` (none / ground / heightfield) + `ground_pos`; `collision` (none / particle / movetoiso), `enablestick`; `veltransfer` (flip / apic [default]), `smoothing`; `partsep` particle separation pass; `dodroplets`; `doreseeding`; `donarrowband` [on]; `doincompressibleair` (bubbles, glugging); `useadaptivepressure`; `cachemaxsize` [5000]; `resimulate` (button); checkpoints `explicitcache`.

## Minimal network (tested in hython 21.0.440)

```python
geo = hou.node("/obj").createNode("geo", "flip_sim")
tank = geo.createNode("flipcontainer")
tank.parm("particlesep").set(0.1)
tank.parmTuple("size").set((4, 3, 4))
src = geo.createNode("sphere"); src.parm("type").set("polymesh"); src.parm("ty").set(1)
bnd = geo.createNode("flipboundary")
for i in range(3):
    bnd.setInput(i, tank, i)
bnd.setInput(3, src)
bnd.parm("boundarytype").set("vel")
bnd.parm("normalvel").set(1)                 # at least one velocity > 0 or nothing is emitted
sol = geo.createNode("flipsolver")
for i in range(3):
    sol.setInput(i, bnd, i)
sol.parm("useground").set("ground")
srf = geo.createNode("particlefluidsurface")
for i in range(3):
    srf.setInput(i, sol, i)
```

## Recipes

**Emitter / pouring / filling a glass**: as above; container large enough for splashes; glass as `flipcollide` (closed, thick walls ≥ 2 voxels). Velocity sourcing keeps emitting; pressure sourcing (`boundarytype` pressure) fills until `pressure` is reached and can overflow; `hydro_pressure` + `hydro_offset` fills to a set water level. Animate `pressure` from low to 1 to avoid an initial blast. Sink: second `flipboundary` with `type` sink.

**River / moving water body / boat in water**: `flipcontainer` box → `flipcollide` (boat or terrain) → `flipsolver` with `dowaterline` on, `waterline` height, `water_velocity` for flow. Particles are created/removed at the domain border to keep the level.

**Viscous (honey, lava, melting)**: `flipcontainer` `viscosity` on, `default_viscosity` (SideFX honey example: 2000; their melting example uses 100 for the liquid part and 100000 for the still-solid part); for melting use `dovaryingviscosity` and a per-point `viscosity` attribute on the source (wrangle: high above a threshold, low below), sourced as a full object with `flipboundary`. Keep `useadaptiveviscosity` on; turn `donarrowband` off for small fully-particled fluids. Surface tension (`dosurfacetension`) only matters for small-scale drops.

**Upres region**: cache the low-res sim. Box around the region of interest → second `flipcontainer` (smaller `particlesep`, e.g. 1/4) → `flipcollide` → second `flipsolver` with input 4 = low-res solver output 1 (and `overrideres` linked to the new container's separation).

**Narrow band**: on by default — only a band of particles below the surface is simulated, the rest is fields. Static attributes such as `id` don't survive (particles are recreated); custom per-particle attributes need attribute-field pairs created in `flipcontainer`.

## Caching and meshing

1. `fluidcompress` (same `particlesep`) → `filecache::2.0` (`cachesim` on) — one File Cache per stream if container/collisions are also needed later. Run with `run_rop` and a frame range.
2. Surface from the cache: `particlefluidsurface::3.0` (inputs from the cache + container/collisions), `conversion` poly or vdb; `docollisions` subtracts colliders so water doesn't sit inside the glass; for ocean tanks use `flattengeo` / `waterlevel` and container clipping to remove the source band.
3. Cache the mesh separately (second `filecache::2.0`) — surfacing is expensive.

## Whitewater (SOP)

`whitewatersource::3.0` (inputs 1 liquid sim, 2 container, 3 collisions, 4 extra source points) → `whitewatersolver` (3 streams) → `whitewaterpostprocess` (`output` 0 particles / 1 fog volume / 2 mesh).
- Source: emission from `enablecurvature` (wave crests), `enableacceleration`, `enablevorticity`, optional `enablepressure`, `enablesplash`, `enabledeformation`; `limitbydepth`; `speedrange`. Outputs `emit`, `surface`, `vel`, `pressure` volumes.
- Solver: `scale` [0.1] whitewater scale (particle spacing, cubic cost), `emissionamount`, `lifespan`, `enable_wind` + `wind` / `windspeed`, foam `enableerosion`, `enablerepellants`, `buoyancy`, `voxelsize`.
- Too little whitewater usually means the base FLIP sim lacks energy — fix the liquid sim before cranking emission.

## Oceans

| Node | Inputs → outputs | Key parms |
|---|---|---|
| `oceanspectrum` | 1 instancing points (local waves), 2 mask → spectrum volumes (one layer) | `res` [7] resolution exponent (8–10 for detail), `gridsize` [50] (tile size; smaller than the ocean = visible repetition), `depth`, `seed`, `spectrumtype` (phillips / tma [default]), `winddir`, `windspeed`, `dirbias`, `dirmove`, `swell`, `fetch`, `chopscale`, `ampscale`, `mink` (min wavelength), `loop` + `loopperiod` |
| `oceanwaves` | points/mask → spectrum layer | Directed wave trains: `nwaves`, `wavesize`, `wavedir`, `wavespeed`, `pointamp` |
| `oceanevaluate::2.0` | 1 geometry to deform (grid), 2 spectrum (merge several for layers) → displaced geometry / volumes | `time`, `downsample`, `deformgeo`, `previewgrid`, `pointvel`, `cusp` (foam attribute), volumes `surface` / `vel` / `pressure` with `size`, `t`, `uniformsamples`, `divsize`; displacement-map bake `copoutput`, `bakeres` |
| `oceanfoam` | spectrum → foam particles | `mode` emit / solve, `density`, `mincusp`, `life`, `driftrate`, `region` grid/camera |
| `oceansource::2.0` | spectrum (+ collisions) → initial / maintain particles+vel | Particle layer for DOP-style flat tanks |

**Deforming ocean surface (no sim)**: `grid` (size of the shot, rows/cols 300–1000) → `oceanevaluate::2.0` input 1, `oceanspectrum` input 2. Combine a large swell spectrum and a small chop spectrum via `merge` before input 2 (layers). Tile size (`gridsize`) ≥ visible area or repetition shows. For render, displacement-map bake or render the deformed grid.

**Guided FLIP ocean (wave tank, beach, boat interaction)**: `oceanspectrum` → `oceanevaluate::2.0` with `surface`, `vel` and `pressure` on, `size` larger than the FLIP domain, `uniformsamples` "size" + `divsize` ≈ 0.1 → `flipsolver` input 4; `flipcontainer` sized to the area (domain can be any shape), `dowaterline` off, `boundarytype` velocity (calmer) or pressure (more turbulent); add `flipcollide` for the boat/rocks; whitewater after. The Tab menu tools "FLIP Configure Ocean Layer", "FLIP Configure Beach Tank", "FLIP Configure Wave Tank", "FLIP Configure Tank" and "FLIP Configure Lava" build complete example networks (they are tools, not node types — create_node cannot make them).

**Foam on a non-simulated ocean**: `oceanevaluate::2.0` with `cusp` on → `oceanfoam`.

## Failure diagnosis

| Symptom | Fix |
|---|---|
| No particles from the source | Source not closed/solid, all velocities 0 with `boundarytype` vel, `activate` 0, source outside the container |
| Particles leak through collider | Collider open or thinner than 2 voxels; lower `particlesep`; reduce source pressure/velocity; `dovolume` on |
| Fluid explodes / jittery | Pressure sourcing too strong; raise `substeps`; overlapping source and collider |
| Fluid gains/loses volume | Reseeding/narrow band artefacts: keep `doreseeding` on; check sinks and container edges deleting particles |
| Blobby mesh | Mismatched `particlesep` on the surfacer; raise `influenceradius` smoothing filters or try `surfmethod` "nps" |
| Ocean repeats | `gridsize` too small; add a second spectrum with different `gridsize`/`seed` |
| Guided ocean drifts from spectrum | Waterline still on; ocean volumes don't cover the domain; wrong `boundarytype` |
| No whitewater | Base sim too calm; `speedrange`/curvature ranges wrong — use the source's compute-range buttons |

## Agent cautions

- Check scale first: FLIP is physical (metres, kg/m³, gravity 9.81). A 100-unit "glass" behaves like a lake.
- Preview a few frames at coarse `particlesep` (`hou.setFrame` in `execute_python`) before a long cache; cache via `run_rop` on `filecache::2.0`.
- Press `resimulate` after upstream edits; verify with `get_geometry_info` (particle count growing, `surface` volume present), `capture_viewport` at 3–4 frames and `check_errors` on the solver.
- Surfacing and whitewater read cached particles — never chain them live on an uncached multi-frame sim.
