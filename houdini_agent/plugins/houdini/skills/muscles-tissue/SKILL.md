---
name: muscles-tissue
description: 'Character FX muscles and soft tissue in Houdini 21 — the new Otis Muscle and Tissue system (Muscle ID → Muscle Solidify → Fiber Groom → Muscle Properties Otis / Muscle Constraint Properties Otis → auto tension lines + Muscle Flex → Tissue Solidify Otis (fascia or fused tissue) → Tissue Properties Otis → Otis Muscle and Tissue Configure → Otis Solver → Skin Deform with skin sliding), geometry preparation (T-pose attribute, triangulated bones, pre-roll, muscle transfer from Otto), starter recipes, and the legacy multi-pass Vellum muscle/tissue/skin chain. Every node type and parameter is verified against Houdini 21.0. Use for muscle, tissue, fascia, fat jiggle, skin sliding, anatomy, creature FX, Otis solver, muscle flex, muscle simulation tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 muscle/tissue SOPs. The Otis Solver is not available in Houdini Core (FX/Indie only). Legacy Vellum muscle nodes still ship but the Otis nodes are the current workflow.'
---

# Muscles & tissue (Houdini 21)

H21 ships the **Otis Muscle and Tissue** system: muscles, a tissue *core* layer (shrink-wrapped around muscles + bones) and a tissue *solid* (fat) layer are solved **in one pass** by the GPU-accelerated `otissolver` (Vertex Block Descent, FEM-like quality). The older Vellum workflow (separate muscle → tissue → skin passes) still exists as "legacy". Do not mix their property nodes: Vellum and Otis parameter ranges differ.

Everything is SOP-level; sim nodes are SOP solvers (no DOP network to build).

## Required inputs (all real-world scale, metres)

| Asset | Requirements |
|---|---|
| Muscle surfaces | Closed, manifold, non-intersecting **polygons** (unpack / convert polysoups). One connected piece per muscle, each with a unique `muscle_id` string |
| Rest bones (T-pose) | **Triangulated**, same topology as the animated bones, `tpose` point attribute, an id string (recipes reuse `muscle_id`) |
| Animated bones | Same topology as rest bones (deform the triangulated rest bones with `surfacedeform` or `bonedeform`) |
| Render skin (rest + animated) | Production mesh; must be **open** (cut at neck/hands/feet) or given a group that is not the whole mesh, otherwise `tissuesolidifyotis` errors |

Centimetre assets: scale by 0.01 with `xform` before the setup and by 100 after.

## Preparation nodes

| Node | Use | Key parms |
|---|---|---|
| `muscleid` | Name muscles / bones; L_/R_/C_ prefixes, symmetry | `idstring` (default `muscle_id`), `useinputattr` + `attrinname` (e.g. `path`), `extractpathelem`, `elemposfromend`, `usesymmetry` |
| `muscletpose` | Store (`setswitch`=1, "Set T-Pose") or extract (`setswitch`=0, "Extract T-Pose") the `tpose` attribute | `attribname`, `initframe` |
| `musclepreroll` | Blend animated bones from T-pose into the shot animation | `initframe`, `holdframes`, `prerollframes` |
| `muscletransfer` | Transfer muscles from a template body (e.g. Otto) to your character: 1 muscles, 2/3 interior source/target, 4/5 skin source/target | |
| `musclemirror`, `musclemerge`, `muscleadjustvolume` | Mirror half a setup; merge muscle groups; shrink rest muscles to leave room for fat | |

## Otis workflow (current)

| Stage | Node | Inputs → outputs | Key parms |
|---|---|---|---|
| Tet muscles | `musclesolidify` | muscle surfaces → 1 solid muscles (+ `tpose`), 2 surfaces with id | remesh `minsize` / `maxsize` (tet size), `tposeswitch`, `initframe` |
| Fibers | `fibergroom` | solid muscles (+ optional curves) | paint fiber directions interactively (strokes) |
| Material | `musclepropertiesotis` | muscles | multiparm `numprops`: per tab `group#`, shape/volume stiffness, damping, mass density, fiber stiffness, tendon mask — tab 1 = defaults for all, later tabs override (Absolute) or multiply (Relative) |
| Attachments | `muscleconstraintpropertiesotis` | 1 muscles, 2 bones | multiparm `numprops`: muscle-end stiffness/distance, muscle-to-muscle glue, muscle-to-tissue mask; `boneidattrib`, `tposeattrib` |
| Activation | `muscleautotensionlines` → `muscletensionlinesactivate` → `muscleflex::2.0` | lines; activate: 2nd input animated bones; flex: 1 muscles, 2 animation source, 3 tension lines | activation attribute `muscletension` (`attribname`) |
| Tissue layers | `tissuesolidifyotis` | 1 skin, 2 muscles, 3 bones → 1 tissue tets, 2 inner surface | `method` = fused (tissue + core) / separated / coreonly / fascia, `remeshexterior_minsize`/`remeshexterior_maxsize`, `innershrinkwrap_iterations`, `innershrinkwrap_slopelimit`, `tissue_minthickness`, `visualization` |
| Tissue material | `tissuepropertiesotis` | tissue | `presetproperties` (none / weak / blubber / sponge / firm), core vs solid stiffness, tissue-to-muscle / tissue-to-bone attachment, `restscale` / `corerestscale` (shrinkage) |
| Configure | `otisconfiguremuscleandtissue` | 1 muscles, 2 tissue, 3 animated bones → 1 Otis geometry, 2 constraints | `refframe`, `restblend`, `muscles_simulate`, `muscleends_enable`, `muscleglue_enable`, `tissuetobones_enable`, `tissuetomuscle_enable`, `tissuerigidpoints_enable` + `tissuerigidpoints_group`, `alwaysshowvis` |
| Solve | `otissolver` | both outputs of configure → both outputs | `startframe`, `substeps` (default 20; docs suggest 40 at 24 fps), `iter` (10), `simulationtype` (dynamic / quasistatic), `gravity`, `groundplane`, `cacheenabled`, `resimulate` |

**Fascia vs tissue**: `method` = fascia builds only the core layer — fast, tight, for validating muscles and collisions. `method` = fused builds core + fat — final quality with jiggle and lag. Tissue output groups: `tissue_outer_surface`, `tissue_inner_surface`, `tissue_core`, `tissue_shell`, `surface_triangles`.

Two-pass option: one configure node with only muscles + bones, a second with muscles + tissue + bones and `muscles_simulate` off (simulated muscles become passive colliders).

Rest-scale tip: when `restscale` ≠ 1, keyframe `restblend` on the configure node from 0 (first frame) to 1 over a few frames and enable the rest-shape option on the solver's Target tab to avoid snapping.

Without a flex stage the configure node warns "Muscle input is missing muscletension" — muscles then only react passively.

## Skin post-processing

1. Cache the sim (`filecache`). Optionally keep only surfaces: `tetrasurface` (Convert Tets) or `blast` everything except `tissue_outer_surface`.
2. `skindeform`: 1 animated render skin, 2 simulated tissue outer surface (or muscles), 3 bones. Parms: `refframe` (start frame), `usemask` + `maskattrib` (keep head/hands on the incoming animation), `skinsliding` + `skinsliding_tension` (quasistatic sliding). Both skin inputs need `tpose`.
3. Detail / fixes: `wrinkledeformer` (procedural wrinkles), `deltamush`, `shotsculpt` (per-frame sculpt fixes with blendshape targets).

## Starter recipes (Tab menu → Character FX → Muscles)

- `sidefx::recipe::muscles::otismuscleandtissue` — Otis Muscle and Tissue Simulation: generic template with null inputs `MUSCLE_SURFACES`, `REST_BONES_TRIANGULATED`, `ANIM_BONES_TRIANGULATED`, `REST_SKIN`, `ANIM_SKIN` (demo uses the Capybara). Place it inside a Geometry object.
- `sidefx::recipe::muscles::testgeometry_otto_muscleandtissuesim` — bipedal Otto (`testgeometry_otto`) full sim.
- `sidefx::recipe::muscles::testgeometry_otto_muscletransfer` — transfer Otto's muscles to your biped.

In a GUI session they can be placed with `hou.data.applyTabToolRecipe("sidefx::recipe::muscles::otismuscleandtissue", parent=hou.node("/obj/char"))` (needs the UI; fails in plain hython). SideFX recommends plugging your assets into a recipe rather than building from scratch — do that, then tune.

## Legacy Vellum workflow (multi-pass)

Muscles: `muscleproperties` (Muscle Properties Vellum), `muscleconstraintpropertiesvellum`, `vellumconfiguremuscles` / `musclesolvervellum`. Tissue: `tissuesolidify::2.0` (Tissue Solidify Vellum), `tissueproperties`, `vellumconfiguretissue` / `tissuesolvervellum`. Skin: `skinsolidify::2.0`, `skinproperties`, `skinsolvervellum`. `frankenmuscle` / `frankenmusclepaint` assign several `muscle_id` sub-regions inside one solid tet mesh so each behaves as its own muscle. Migration to Otis is manual: swap each *Vellum* property node for its *Otis* twin and replace solvers with configure + `otissolver`; values do not transfer. Deprecated/hidden types (`muscle`, `musclesolver`, `tissuesolver`, `fascia`, `solidembed`, `musclecapture`) are pre-H20 — never create them.

## Related simpler options

- `armaturecapture` + `armaturedeform`: quasistatic tissue deformation driven by a skeleton pose (no muscles) — also the data generator for the ML Deformer (see ml-tools skill).
- KineFX `kinefx::secondarymotion` for cheap jiggle without a sim.

## Agent cautions

- The Otis solver is GPU-accelerated (OpenCL) and unavailable in Houdini Core; check `node.errors()` after the first frame.
- Build at low resolution first (large `maxsize` on solidify nodes); tet counts explode quickly (a 0.4 m test body at default exterior remesh is ~16k points / 98k prims).
- Verify each stage with `get_geometry_info` (`muscle_id` / `tpose` present, groups on tissue) and `capture_viewport`; inspect the configure node's visualisations (`alwaysshowvis`) before simulating.
- Simulations are frame-sequential: set the playbar range (`hou.playbar.setFrameRange`) and step from `startframe`; long sims should go through a cached `filecache` rendered with `run_rop` (background).
