---
name: pyro
description: 'Sparse Pyro in SOPs for Houdini 21 — smoke, fire, explosions and smoke trails with the Pyro Solver SOP. Covers the field model (density, temperature, flame, vel, divergence), sourcing with Pyro Source + Volume Rasterize Attributes and the solver source list, Pyro Burst Source / Trail Path / Trail Source for explosions, shaping (dissipation, disturbance, turbulence, shredding, buoyancy, wind), combustion outputs, collisions, voxel-size guidance, upres by guiding, caching with File Cache, Pyro Post-Process and Pyro Bake Volume for render. Every node type and parameter name is verified against Houdini 21.0.440. Use for smoke, fire, flames, candle, campfire, chimney, explosion, fireball, blast, muzzle flash, smoke trail, dust plume, steam, mist or any pyrosolver task.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 (SOP-level sparse Pyro Solver). Build everything inside one geo network; no DOP network needed.'
---

# Pyro (Houdini 21, SOP workflow)

The `pyrosolver` SOP wraps the sparse pyro DOP solver: source points → source volumes → solver → cache → look/post. It is the recommended setup (the Simple FX shelf builds exactly this). Pyro is a grid (Eulerian) solver — use FLIP for liquids.

## Field model

| Field | Meaning |
|---|---|
| `density` | Smoke / soot thickness (rendered as smoke) |
| `temperature` | Heat; drives buoyancy and fire colour/emission |
| `flame` | Remaining lifetime of reactants (rendered as fire). Fed by the `burn` source attribute; the solver burns it down over `flames_lifespan` seconds and emits smoke, heat and expansion |
| `vel` | Velocity (vector); source attribute is `v` |
| `divergence` | Expansion (explosions push outward) |
| `Cd` | Optional smoke colour |

Sparse mode only simulates tiles (16³ voxels) where the reference fields (`resize_field`, default "density flame") are non-zero plus padding — empty space is free, but a source that is everywhere makes the whole box active.

## Nodes

| Node | Inputs → outputs | Key parms |
|---|---|---|
| `pyrosource` | 1 geometry, 2 rest geo (opt.) → points | `mode` (0 Surface Scatter, 1 Keep Input [default], 2 Volume Scatter), `particlesep`, `particlescale`; multiparm `attributes` with `attribute#` (menu: density, temperature, burn, fuel, Cd, Alpha, v, custom), `fval#`/`vval#`, `scale#` |
| `volumerasterizeattributes` | points → VDBs | `attributes` (space list, e.g. "density temperature burn v"), `voxelsize`, `particlescale`, `velocityblur` |
| `pyrosolver` | 1 source volumes, 2 collision geometry/volumes → simulated fields | see table below |
| `pyroburstsource` | points (opt.) → burst source points | `shapetype` (explosion / muzzle / shockwave / rings), `size`, `dir`, `trailingnum`, `startframe`, `expdur`, `outexpscale`, `pscale`, `createvattrib`, `vscale` |
| `pyroscatterfromburst` | burst points → scatter points | quick setups for simulated debris / sparks |
| `pyrotrailpath` → `pyrotrailsource` | ballistic paths → trail source points | `quicksetups` menu (source volume / pyro sim), `trailingsep`, `len` |
| `pyrosourcespread` | points → points | Fire spreading across fuel points (combustion on points) before sourcing |
| `pyropostprocess::2.0` | volumes → processed volumes | `conv_vdb`, `conv_usefp16`, `conv_docull`, `conv_doscale` + `conv_scale` (resample `vel`), `doflamedensity` |
| `pyrobakevolume` | volumes → render-ready volumes + `Pyro_Shader` material | `densityscale`, `shadowint`, `enablefire` + `kfire`, `firetemp0`/`firetemp1`, `enablescatter`, `baketoce` (bake emission to `Ce`), `quicksetup` menu |
| `filecache::2.0` | anything → cached | `cachesim` on for sims, `filetype` `.bgeo.sc` / `.vdb`, `basedir`, `basename`, `version` |

## `pyrosolver` key parms (H21 defaults in brackets)

| Group | Parms |
|---|---|
| Resolution / time | `divsize` [0.1] voxel size, `veldivscale` [1] (2 = half-res velocity, ~1.6× faster), `startframe`, `timescale`, `substeps` [1] max substeps, `cflcond` |
| Mode | `solver` ("sparse" / "dense" / "gpu" = Minimal OpenCL preview), `minimalsolve` |
| Sources | multiparm `numsources` [4 on creation]: `source_activate#`, `source_volume#` (source VDB name), `source_vfield#` (target field), `source_voperator#` (copy / add / sub / mul / div / max / min / average / "guide" = Pull / blend), `source_vscale#`. Defaults: density→`density` add, temperature→`temperature` Pull, burn→`flame` max, v→`vel` add |
| Bounds | `clampsize` + `maxsize`/`t` (limit domain), `resize_padding`, `resize_field` |
| Ground / collision | `closeystatus` (`below` = ground at `closeyat`), `col_type`, `col_divsize`, `col_velscale`, `col_animategeo`, `hfcollider` |
| Dissipation | `enable_dissipation`, `dissipation` [0.1] (fraction per second), `dissipation_usecontrol` |
| Temperature | `tempcooling` [0.5], `tempdiffusion` |
| Buoyancy / wind | `enable_buoyancy`, `buoyancylift` [1], `temperature0` ambient K, `enable_wind`, `wind_strength`, `wind_direction` |
| Combustion (flame outputs) | `flames_lifespan` [2], `soot_doemit` + `soot_amount` (smoke from flame), `temperature_doadd` + `temperature_amount` (heat from flame), `div_doadd` + `div_amount` (expansion) |
| Shaping | `enable_disturbance` + `disturbance`, `disturbance_refscale`, `disturbance_blocksize`; `enable_turbulence` + `turbulence`, `turbulence_swirlsize`; `enable_shredding` + `shredding`; `enable_viscosity` |
| Look (viewport) | `s_densityscale`, `fi_int`, `bind_density`, `bind_flame` |
| Output | `conv_vdb`, `conv_usefp16`, `conv_docull` (cull `vel` outside `density`) |
| Cache | `cacheenabled`, `cachemaxsize`, `resimulate` (button) |

## Voxel size guidance

- Start at ~1/50–1/100 of the effect's final height for look-dev (`divsize` 0.1 on a 5 m plume), use `solver`="gpu" (Minimal OpenCL) for interactive tuning of buoyancy/flames/shaping.
- Halving `divsize` = ~8× voxels and roughly 10–16× time; detail-scale parms (`disturbance_refscale`, `turbulence_swirlsize`, block sizes) are in world units, so they stay valid when you change resolution.
- Rasterize sources at the solver's voxel size or finer (`voxelsize` ≤ `divsize`) and keep `particlesep` ≈ voxel size; otherwise sources look blobby or flicker.
- `veldivscale` 2 is a cheap speed-up for final sims with small loss of motion detail.

## Minimal network (tested in hython 21.0.440)

```python
geo = hou.node("/obj").createNode("geo", "pyro_sim")
src = geo.createNode("sphere"); src.parm("type").set("polymesh")
ps = geo.createNode("pyrosource"); ps.setInput(0, src)
ps.parm("mode").set(2)                       # Volume Scatter
ps.parm("attributes").set(3)
for i, a in enumerate(("density", "temperature", "v"), 1):
    ps.parm("attribute%d" % i).set(a)        # menu token sets the attribute name
ras = geo.createNode("volumerasterizeattributes"); ras.setInput(0, ps)
ras.parm("attributes").set("density temperature v")
sol = geo.createNode("pyrosolver"); sol.setInput(0, ras)
sol.parm("divsize").set(0.1)
sol.setDisplayFlag(True); sol.setRenderFlag(True)
```

The solver outputs native Houdini volumes named density, temperature, flame, vel.x/y/z (VDB only with `conv_vdb`).

## Recipes

**Smoke column / chimney**
1. Emitter mesh → `pyrosource` (`mode` 0 Surface Scatter or 2 Volume Scatter, `particlesep` ≈ `divsize`); add attributes density (1) and temperature (1–2).
2. `attribnoise::2.0` on `density`/`temperature` (animated noise) — constant sources look artificial.
3. `volumerasterizeattributes` with `attributes`="density temperature v".
4. `pyrosolver`: `enable_disturbance` (0.5–2), `dissipation` 0.05–0.2, `buoyancylift` to taste. Ground: `closeystatus`=`below`.
5. `filecache::2.0` (`cachesim` on) → `pyrobakevolume` for render.

**Fire / campfire**: source `burn` (fire fuel, 1) and `temperature` (1–2) with Worley-type noise for a cellular base; rasterize "burn temperature v". On the solver, `flames_lifespan` sets flame height, `temperature_doadd` keeps flames hot, `soot_doemit` adds smoke from the flame tips, `enable_shredding` + `enable_turbulence` break the flame up. Small fires need small `divsize` (0.01–0.03).

**Explosion / fireball**
1. Points → `pyroburstsource` (`shapetype` explosion, `size`, `trailingnum`, `startframe`, `expdur`). Its quick setup "Source Volume" appends the rasterize node; otherwise add `volumerasterizeattributes` with "burn temperature v density" (check which attributes it created with `get_geometry_info`).
2. `pyrosolver`: `div_doadd` on with `div_amount` (expansion, 0.5–2), `temperature_doadd`, `soot_doemit`, `flames_lifespan` short (0.5–1). Raise `substeps` (2–4) — explosions are fast and the CFL limit kicks in.
3. Debris/sparks: `pyroscatterfromburst` quick setups; trails: `pyrotrailpath` → `pyrotrailsource` merged into the same source stream.

**Smoke trail from a moving object (missile, meteor)**: animated geometry → `pyrosource` → `pointvelocity` or trail-computed `v` (use `velocityblur` on the rasterizer for fast emitters so sources don't become dotted lines) → rasterize → solver with low `buoyancylift`, `enable_wind` if needed. Fast emitters need `substeps` > 1.

**Collisions**: wire closed collider geometry (or an SDF VDB named `collision`) into solver input 2; animated colliders keep `col_animategeo` on; `col_velscale` controls how strongly moving colliders push smoke. Use `col_divsize` ≈ `divsize`.

**Upres by guiding (detail on a cached low-res sim)**: cache the low-res sim. Second `pyrosolver` with smaller `divsize`; feed it the original sources plus the low-res `vel`, set that source's operator to "guide" (Pull) with `source_accguidestr#` / `source_decguidestr#`, and add disturbance/turbulence for fine detail. The large-scale motion follows the low-res sim.

## Caching, post and render

- Cache right after the solver with `filecache::2.0` (`cachesim` on, `.bgeo.sc` keeps all fields; `.vdb` only when every primitive is a VDB). Run it with `run_rop` and an explicit frame range.
- Shrink caches: on the solver or `pyropostprocess::2.0` — `conv_vdb`, `conv_usefp16`, `conv_docull` (drop `vel` where there is no smoke), resample `vel` (`conv_doscale`, `conv_scale` 2). Keep `vel` if motion blur is needed.
- `pyrobakevolume` sets up the Pyro Shader look (smoke density, fire emission from temperature/flame, scattering) and assigns it; use `baketoce` when the renderer/USD pipeline wants a plain emission field. Its `quicksetup` menu has render/stage setups for Solaris/Karma.

## Failure diagnosis

| Symptom | Fix |
|---|---|
| Nothing appears | Source volume names don't match `source_volume#` (check `get_geometry_info` on the rasterizer: names must be density/temperature/burn/v); `startframe` after the sourcing; attribute values all 0 |
| Smoke doesn't rise | No `temperature` sourced or `enable_buoyancy` off; `temperature` below ambient |
| Fire shows as smoke only | Source `burn` (→ `flame`) missing, or `flames_lifespan` tiny |
| Blocky / stepping smoke | Sources coarser than the grid; raise rasterizer resolution, add `disturbance`, lower `divsize` |
| Sim cut off at a box face | `clampsize` on, or ground `closeystatus` wrong side |
| Smoke leaks through collider | Collider open or thinner than ~2 voxels; lower `col_divsize`, thicken the mesh |
| Very slow, huge active region | Source has density everywhere / big noise floor; clamp sources, raise `dissipation_clampbelow`, use `clampsize` |
| Flickering sources | `particlesep` and rasterizer voxel size mismatch; enable `velocityblur` for fast sources |

## Agent cautions

- Pyro cooks frame by frame on the main thread; preview a few frames (`hou.setFrame` in `execute_python`) at coarse `divsize` before a long cache, then cache with `run_rop` on the `filecache::2.0` node.
- Verify with `get_geometry_info` (volume names, resolution, bounds) and `capture_viewport` at early/mid/late frames; `check_errors` on the solver.
- After upstream edits press `resimulate` (`hou.node(path).parm("resimulate").pressButton()`) or the result comes from the stale memory cache.
- Agent defaults: keep `solver` "sparse" for finals; never set `divsize` below 0.02 on a multi-metre effect without warning the user about time and disk.
