---
name: rbd-destruction
description: 'Rigid-body destruction in SOPs for Houdini 21 — RBD Material Fracture (concrete, glass, wood, custom cutters), interior detail and proxy geometry, constraint networks (Constraints from Rules / Curves / Lines, Constraint Properties glue / hard / soft, cone twist), RBD Configure (active, animated, deforming, density, bounce, friction), the RBD Bullet Solver SOP (substeps, ground, collisions, breaking thresholds, emission, guides), activation, Debris Source, RBD I/O caching and transferring the sim back to high-res geometry. Every node type and parameter name is verified against Houdini 21.0.440. Use for destruction, fracture, shatter, break, crumble, collapse, demolition, wall or building destruction, glass smash, wood splinter, rigid bodies, bullet, debris, rubble or any rbdbulletsolver task.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 (SOP-level RBD tools + RBD Bullet Solver SOP). Bare type names resolve to the newest version (rbdmaterialfracture → ::3.0, rbdio → ::2.0).'
---

# RBD Destruction (Houdini 21, SOP workflow)

Fracture, constrain, configure and simulate inside one geo network with the `rbd*` SOPs; the `rbdbulletsolver` SOP wraps a Bullet DOP network. DOP-level RBD (`rbdpackedobject`, `bulletrbdsolver`) is only needed for mixing with other DOP solvers — see run_skill("dop-simulation").

## Data model (three streams + sim points)

All RBD SOPs take and return the same streams, in order — wire output N to input N:

1. **Geometry** — render (high-res) pieces; each piece identified by the prim/point `name` attribute ("piece0", …). Physical attributes: `active` (0 = static until released), `animated`, "deforming", `density`, `friction`, `bounce`.
2. **Constraint Geometry** — one point per piece (point `name` = piece name) and 2-point polylines between them. Prim attributes: `constraint_name` (Glue / Hard / Soft — matched against the solver's constraint data), "constraint_type" (all / position / rotation), `strength`, `restlength`, `impulse_halflife`, `propagate_rate`.
3. **Proxy Geometry** — optional simplified collision shapes (convex pieces or packed spheres) with the same `name`s; when connected, Bullet collides with the proxy and transforms the render pieces.
4. (Solver output only) **Simulation Points** — one point per piece with `P`, `orient`, `pivot`, `v`, `w`, `name`: the whole sim in a few KB.

Check with `get_geometry_info`: piece count = unique `name` values, constraints present on output 2, proxy piece count equals geometry piece count.

## Fracturing

`rbdmaterialfracture::3.0` — inputs 1 geometry, 2 constraints, 3 proxy, 4 extra Voronoi points (concrete) / impact points (glass) / cutter geometry (custom); outputs the three streams with glue constraints already built. `materialtype`: concrete / glass / wood / custom.

| Material | Key parms |
|---|---|
| Concrete (Voronoi, multi-level) | `concrete_fracturelevel` (number of levels, default 2); per level `concrete_scatterpts#` [5], `concrete_fractureratio#`, `concrete_fractureseed#`, `concrete_scatterfrom#` (volume / attribute — paint `density` with `rbdpaint` and scatter from it), `concrete_useptsinput#`; `concrete_enablechipping` + `concrete_chippingratio`; `concrete_edgedetail`; `concrete_interiordetail` + `concrete_interiornoiseamp`; `concrete_proxygeometry` (0 Default / 1 Convex Decomposition / 2 Packed Spheres) |
| Glass (radial + concentric cracks from impact points) | `glass_impactscatterpoints` or input 4 points, `glass_radialcracknum`, `glass_impactspread`, `glass_minwidth`, `glass_enablechipping` |
| Wood (grain + cuts + splinters) | `wood_grainspacing`, `wood_cutspacing`, `wood_splinterdensity`, `wood_splinterlength`, `wood_enablecluster` |
| Custom | cutter geometry in input 4 (`custom_usecutterinput`), `cuttingsurface`, `custom_scatterpts` |

Constraint parms on the same node: `constraintsenable`, `constraintsearchradius`, `concrete_primarystrength` [10000], `concrete_chippingstrength` [5000], `concrete_strengthvariance`, `concrete_nextconstraint` (switch to Soft when glue breaks — bendy rebar look); glass `glass_radialstrength` / `glass_concentricstrength`. Interior faces go to the `inside` group.

Other fracture/prep SOPs: `voronoifracture` + `voronoifracturepoints` (manual Voronoi), `booleanfracture` (cut by surfaces), `rbdinteriordetail` (add noise to inside faces after the fact), `rbdcluster::2.0` (merge pieces into clusters, `clustertype` combine pieces / group constraints), `rbdconnectedfaces` / `rbddisconnectedfaces`, `rbdexplodedview` (inspect pieces and constraints), `rbdpaint` (paint density/strength).

## Constraints

| Node | Use | Key parms |
|---|---|---|
| `rbdconstraintsfromrules` | Procedural network between touching pieces (input 4: bounding geometry) | `connectiontype` (surface / hinge / centroid), `rule_searchradius`, `rule_maxconnections`, `rule_usegroups` + `rule_group1`/`rule_group2`, `rule_usebbox` |
| `rbdconstraintsfromcurves` / `rbdconstraintsfromlines` | Draw or feed curves (input 4) where pieces connect | |
| `rbdconstraintproperties::2.0` | Set type and properties on a constraint group | `constraintgroup`, `constrainttype` (glue / hard / soft), `glue_strength`, `glue_halflife`, `glue_propagationrate`, `hard_cfm`/`hard_erp`, `soft_stiffness`, `soft_dampingratio`, `dousenextconstraint` + `next_constrainttype`, soft plasticity (`soft_enableplasticity`, `soft_plasticthreshold`) |
| `rbdconetwistconstraintproperties` | Ragdoll-like limited joints | `max_twist`, `max_out_rotation`, `max_up_rotation`, `softness`, `angularlimitstiffness`, `motor_enabled` |
| `rbdconvertconstraints` | Convert centroid ↔ surface-point ↔ face constraints | |

Constraint semantics: **Glue** = rigid bond that breaks when accumulated impulse exceeds `strength` (units roughly kg·m/s — scale with mass; 10–100 crumbly, 10000+ solid); `glue_halflife` makes impulse decay so only sudden hits break it; propagation spreads breaks. **Hard** = fixed pin/hinge, never breaks on its own. **Soft** = spring (`soft_stiffness`, `soft_dampingratio`) with optional plasticity — breaking for hard/soft comes from the solver's break rules.

## Configure

`rbdconfigure` — inputs 1-3 streams + 4 static-bounds geometry. Multiparm of property sets per group: `addactive#`/`active#`, `useactivebounds#`, `addanimated#`/`animated#`, `adddeforming#`/`deforming#`, `addgeorep#`/`georep#` (convexhull / concave / box / sphere / compound …), `adddensity#`/`density#` (kg/m³; preset material types via `type#`), `addbounce#`/`bounce#`, `addfriction#`/`friction#`, `pintype#`. `createpackedfragments` packs the pieces (recommended).

## Solver: `rbdbulletsolver`

Inputs 1 geometry, 2 constraints, 3 proxy, 4 collision geometry, 5 guide sim; outputs geometry, constraints, proxy, simulation points.

| Parm (default) | Meaning |
|---|---|
| `substeps` [10], `numiteration` [10], `timescale` | Accuracy: raise substeps for thin/fast pieces, iterations for stiff constraint networks |
| `startframe`, `solvefirstframe` | |
| `density` [1000], `bounce` [0.25], `friction` [1], `margin` [0.02] | Defaults when pieces lack attributes |
| `overwritefromsop` + `overwriteattributes` ["active animated deforming __pin __guide_*"] | These attributes are re-read from the SOP input every frame — animate `active` in SOPs to release pieces over time |
| `useground` (0 None / 1 Ground Plane / 2 Height Field), `ground_pos`, `ground_friction` | |
| `usecollisions`, `collision_initialstate` (static / animatedstatic / deformingstatic), `collision_bullet_georep` (convexhull / concave …) | Collider in input 4; use concave for non-convex static colliders |
| `addgravity`/`gravity`, `adddrag` + `drag_airresist`, `adddragspin` | Forces |
| multiparm `breaks`: `constraint_names#` ["Soft Hard"], `constraint_usedistance#` + `constraint_distancethreshold#`, `constraint_useangle#`, `constraint_useforce#` + `constraint_forcethreshold#`, `constraint_useimpact#` + `constraint_impactthreshold#`, `constraint_usetorque#` | Breaking rules for hard/soft constraints |
| `useemission` | Emit new RBDs every frame from time-dependent inputs |
| `useguides` + `guide_*` | Guided sim from input 5 (low-res or animated pieces) |
| `bullet_linear_sleep_threshold`, `bullet_angular_sleep_threshold` | Sleeping (jittery stacks settle) |
| `cachemaxsize`, `resetsim` (button) | |

## Minimal network (tested in hython 21.0.440)

```python
geo = hou.node("/obj").createNode("geo", "rbd_sim")
box = geo.createNode("box"); box.parm("ty").set(2)
frac = geo.createNode("rbdmaterialfracture"); frac.setInput(0, box)
frac.parm("concrete_scatterpts1").set(20)     # level-1 points
sol = geo.createNode("rbdbulletsolver")
for i in range(3):
    sol.setInput(i, frac, i)                    # geometry, constraints, proxy
sol.parm("useground").set(1)
io = geo.createNode("rbdio")
for i in range(4):
    io.setInput(i, sol, i)
io.setDisplayFlag(True); io.setRenderFlag(True)
```

Result: 100 named pieces (two concrete fracture levels), one Glue constraint network (`strength` 10000 by default, so the box lands intact — lower it to see breakage).

## Recipes

**Concrete wall hit by a ball**
1. Wall mesh (closed, real-world scale) → `rbdmaterialfracture` (`materialtype` concrete, `concrete_scatterpts#` (level 1) 20–50, level 2 for small chunks, `concrete_interiordetail` on for close-ups, `concrete_proxygeometry` 1 if pieces are concave).
2. Optional weak zone: `rbdpaint` density before the fracture + `concrete_scatterfrom#`=attribute.
3. `rbdconstraintproperties::2.0` to lower `glue_strength` (e.g. 300–3000) where it should break; `concrete_nextconstraint` for bendy rebar.
4. `rbdconfigure`: ground-contact row of pieces `active` 0 or `animated` (use `useactivebounds#`).
5. Ball: its own `rbdconfigure` with initial `v` (attribute) merged into the same streams, or an animated collider in input 4 (`collision_initialstate` animatedstatic).
6. `rbdbulletsolver` (`useground` 1) → `rbdio::2.0` → check frames.

**Glass smash**: pane → `rbdmaterialfracture` `materialtype` glass, impact points in input 4 (where the object hits) → solver with substeps 20+ (thin pieces).

**Wood break**: plank → `materialtype` wood (grain along the long axis: `wood_grainfracturedir` vector + `wood_graindirvector`), Soft next-constraint for splintery bending.

**Progressive activation**: in a wrangle before the solver set `i@active` from distance to an animated null/bbox (leave `overwritefromsop` on), or rely on glue breaks — glued pieces stay attached until impact.

**Debris**: `debrissource::2.0` on the solver output 1 (or rest geometry + sim points in input 2) emits points from the `inside` faces where pieces separate (`distthreshold`, `scatter_densityscale`, `lifespan`). Simulate those points as particles (run_skill("sop-particles")) or copy small instanced chunks onto them, and/or feed them to Pyro for dust.

## Caching and high-res transfer

- `rbdio::2.0` (4 streams): `storage` "points" caches only the simulation points (tiny) and re-transforms the input pieces on load; "packed" stores packed geometry + constraints + proxy. Run with `run_rop` (it has an `execute` button) and a frame range; `loadfromdisk` turns on after saving.
- Hi-res: fracture/sim the proxy or low-res pieces, then `rbdmatchtransforms` (input 4 reference geometry) / `rbddeformpieces` / `rbdio` points mode to drive the render pieces by `name`; unpack with `rbdunpack` when downstream tools need polygons. Names must match one-to-one.

## Failure diagnosis

| Symptom | Fix |
|---|---|
| Everything explodes at frame 1 | Overlapping/intersecting pieces or proxies; non-closed input mesh; collision `margin` too big for small pieces — use convex decomposition proxy, reduce margin |
| Object falls as one block, nothing breaks | Glue `strength` too high for the masses involved; impact too soft; check constraint `constraint_name` matches solver data (Glue) |
| Crumbles under its own weight | Glue too weak; ground row not inactive; add `glue_halflife` so weight alone doesn't accumulate breaking impulse |
| Pieces sink into ground / jitter | Raise `substeps`; convex hull of a concave piece — use proxy; enable sleeping |
| Pieces pass through thin collider | `collision_bullet_georep` concave for static thin walls; more substeps |
| Pieces don't move at all | `active` 0 everywhere or `animated` 1; `startframe` later than the play range |
| Hi-res pieces not following | `name` mismatch between render pieces and sim points/proxy |

## Agent cautions

- Fracturing is heavy: start with few points (`concrete_scatterpts#` 10–20, one level), confirm with `capture_viewport`, then increase.
- After changes press `resetsim` (`hou.node(path).parm("resetsim").pressButton()` — note: not "resimulate" on this solver), then step frames with `hou.setFrame` or cache via `run_rop` on `rbdio::2.0`.
- Verify with `get_geometry_info` on solver output 1 (bounds over time) and output 4 (sim point count = piece count), plus `check_errors`.
- Keep scale real (metres, kg/m³ densities); glue strengths and thresholds are mass-dependent.
