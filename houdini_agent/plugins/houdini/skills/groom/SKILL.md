---
name: groom
description: 'Hair, fur and feathers in Houdini 21 — SOP grooming chain on a skin (Hair Generate guides → Guide Initialize → Guide Process length/lift/wave/frizz → Hair Clump → Hair Generate final strands), Guide Groom brushing, Guide Mask, Guide Deform onto an animated skin, guide simulation with Vellum hair constraints (or the Guide Simulate object), OBJ-level groom objects and Groom Fetch/Pack, rendering curves in Karma (width, curve basis, Houdini Procedural Hair, hair shaders), hair cards / Unreal groom export, the H21 feather toolset (template from shape → feather guides → template interpolate → width/clump/deintersect), and APEX Add Groom. Every node type and parameter is verified against Houdini 21.0. Use for hair, fur, groom, guides, strands, clumping, frizz, hair sim, feathers, plumage, hair cards, Karma hair tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 grooming SOPs (guide*, hair*, feather*), Vellum hair, Solaris/Karma. Versioned types (guidegroom::2.0, hairgen::2.0, hairclump::2.0) are the current ones — pass the full name to create_node.'
---

# Hair, fur & feathers (Houdini 21)

Grooming is curves on a skin. Almost every groom SOP takes **three streams and passes them through on the same outputs: 1 Guides, 2 Skin, 3 Skin VDB** (optional collision SDF). Wire output 1→input 1 and output 2→input 2 down the chain. Guides carry prim attributes `skinprim` / `skinprimuv` (where the root sits on the skin) and point `width`; keep the skin's topology fixed after guides are made.

Two ways to organise a groom:

- **SOP chain in one Geometry object** (best for agent work, fully procedural) — described below.
- **OBJ groom objects** made by the *Hair Utils* shelf: `guidegroom` (OBJ), `hairgen` (OBJ), `guidedeform` (OBJ), `guidesim` (OBJ), `groommerge`. They exchange a packed "groom data" stream; read it in SOPs with `groomfetch` (outputs rest guides, rest skin, animated guides, animated skin), or (un)pack with `packgroom` / `unpackgroom`.

## Skin preparation

Polygon mesh, real-world scale (metres), clean normals, **UVs** if you want texture-driven masks. Animated skin must share point/prim order with the rest skin. Paint masks with `attribpaint` on the skin (float point attributes such as `density`, `mask`) — groom parms with an *Override* menu (`densityoverride`, `blendoverride` …) can read them as *Skin Attribute* or a texture.

## Core SOP chain (verified to cook in 21.0)

| Step | Node | Inputs → outputs | Key parms |
|---|---|---|---|
| 1 Guides from skin | `hairgen::2.0` with guides off | 1 skin → 1 curves, 2 skin | `useguides`=0, `growunguided`=1, `density` (per unit area, low: 100–500), `unguidedlength`, `unguidedsegments` |
| 1' Hand-drawn guides | `guidegroom::2.0` | 1 guides (optional), 2 skin, 3 VDB | `tool` (draw / plant / sculpt / brush … — interactive viewport state), `collidewithskin`, `usemask` |
| 2 Comb direction | `guideinit` | 3 streams | `winddirx/y/z`, `windamount`, `lift`, `alongskin` |
| 3 Style operations | `guideprocess` | 3 streams | multiparm `operations`; per op `op#` = setdirvec / setlift / setlength / displace / makewavy / straighten / smooth / frizz / bend / simattrib; each op has `blend`, masks (`useskinmask`, `usecurvemask`, `usenoisemask`) |
| 4 Masks | `guidemask` | 4th input = masking geometry | `outattrib` (default `mask`), noise / length masks |
| 5 Clumping | `hairclump::2.0` | 4th input = custom clump curves | `clumpsize`, `tightness`, `iterations`, `crossoverrate`, `method` |
| 6 Final strands | `hairgen::2.0` | 1 rest skin, 2 guides, 3 animated skin, 4 volumes, 5 interpolation mesh → hair curves, skin | `density` or `forcecount`+`count`, `influenceradius`, `influencedecay`, `maxguidecount`, `clumpcrossover`, `thickness` (writes `width`, default 0.001), `prune`/`pruningratio` |

Note the **input swap** on the final `hairgen::2.0`: skin goes to input 1, guides to input 2.

```python
geo  = hou.node("/obj/groom")
skin = geo.node("SKIN")                           # existing null with the skin mesh
g = geo.createNode("hairgen::2.0", "guides"); g.setInput(0, skin)
g.parm("useguides").set(0); g.parm("growunguided").set(1)
g.parm("density").set(200); g.parm("unguidedlength").set(0.08); g.parm("unguidedsegments").set(8)
gi = geo.createNode("guideinit");    gi.setInput(0, g, 0);  gi.setInput(1, g, 1)
gp = geo.createNode("guideprocess"); gp.setInput(0, gi, 0); gp.setInput(1, gi, 1)
gp.parm("operations").set(2); gp.parm("op2").set("frizz")      # op1 stays "setdirvec"
hc = geo.createNode("hairclump::2.0"); hc.setInput(0, gp, 0); hc.setInput(1, gp, 1)
hair = geo.createNode("hairgen::2.0", "hair"); hair.setInput(0, hc, 1); hair.setInput(1, hc, 0)
hair.parm("density").set(5000)
```

Iterate on **guides** (cheap) with the final `hairgen::2.0` bypassed or at low density; raise density only for the final look. Check counts with `get_geometry_info` (prims = strands, points/prims = points per strand). In the viewport, enable *Shade Open Curves* on the object (`vport_shadeopen`) to see strands with width.

Frizz parms are prefixed per op: `frizz_amp#`, `frizz_freq#` (`#` = operation index). Lengths vary by the Set Length op or a painted skin attribute; white "guard hairs" can be flagged with a `whitehair` attribute (value 1) that the hair shader picks up.

## Animation: deform and simulate

- **Deform** groomed guides with the animated skin: `guidedeform` — 1 rest guides (geometry to deform), 2 rest skin, 3 animated skin → deformed guides (`mode` = skin). Then feed final `hairgen::2.0` input 3 with the animated skin (input 1 stays the rest skin), or generate on rest and deform the full hair with another `guidedeform` (`inputtype` = hair).
- **Simulate** guides with Vellum (SOP level):
  1. Root group — prim vertex 0 of every curve:
     ```vex
     // Point wrangle on the deformed guides
     if (vertexprimindex(0, pointvertex(0, @ptnum)) == 0) setpointgroup(0, "root", @ptnum, 1);
     ```
  2. `vellumconstraints` with `constrainttype` = hair, `pingroup` = root, `matchanimation` on (roots follow the animated skin); tune `stretchstiffness`, `bendstiffness`, `thickness`.
  3. Collide with the animated skin on input 3; `vellumsolver` (substeps ≥ 2 for fast motion), cache with `filecache`.
  4. Generate final hair from the simulated guides (input 2) plus the animated skin (input 3).
- The **Guide Simulate** object (OBJ `guidesim`) wraps the same Vellum-hair setup with UI parms (`enabledynamics`, `klinear`, `kangular`, `friction`, `enablewind`, `windstrength`, `usefreezeframe`).

## Rendering in Karma (Solaris)

- SOP Import LOP brings curves as USD `BasisCurves`; point `width` becomes the USD `primvars:widths`. Missing width → `setmissingwidths` (default 0.01 = 1 cm, far too thick for hair). Always set `thickness` on `hairgen::2.0` (0.0005–0.002 m typical) or write `width` yourself.
- Polyline strands are linear curves. Smooth them at render time with the **Render Geometry Settings** LOP: *Render Curves As* (Rounded Curves / Flat Ribbons / Oriented Ribbons) and *Override Curves Basis* (Force B-Spline / Force Catmull-Rom …) — cubic bases need ≥ 4 points per curve.
- Shading: Karma Hair (`kma_hair`) for strands, `kma_fur` for fur, or MaterialX `mtlxchiang_hair_bsdf` with `mtlxchiang_hair_absorption_from_color` / `mtlxdeon_hair_absorption_from_melanin` (works in Karma CPU and XPU).
- Render-time generation: `houdinihairprocedural` (Houdini Procedural: Hair LOP) — `procmode` Generate (from guides, best for short fur) or Deform (existing render curves); needs `guideprims`, `skinprims`, rest primvars; Deform also needs `skinprim` / `skinprimuv` on the guides. Generated prims have render purpose — they appear only in the Karma render, not the GL viewport.
- Game engines: `haircardgen` (Hair Card Generate) builds cards from clumps; `labs::unreal_groom_export::1.0` writes an Alembic groom (strands + guides + skin) for Unreal.

## Feathers (H21 toolset)

Feathers = guide curves + feather templates (shaft + barbs). Main chain:

1. **Template**: `feathertemplatefromshape` (shape curves → feather) — usually via the *Feather Template* tool; end with a null (e.g. `FEATHERGEO`). `feathershapeorg` organises shape/profile curves.
2. **Guides**: `guidegroom::2.0` with `feathers` on, `templategeosop` = template null, `templategroup` = template name, press `setfeathersettings` (adds the orientation attributes needed to align feathers). Guides get a `templatenames` prim attribute.
3. **Interpolate**: `hairgen::2.0` (input 1 skin, input 2 guides) + `guideinterpolationmesh` into input 5 with `skininterp` and `useinterpmesh` on and `skinguidemode` = weightarrays.
4. **Feathers on curves**: `feathertemplateinterpolate` (inputs 1–2 from hairgen, input 4 = templates) or `feathertemplateassign`.
5. **Look**: `featherwidth` (shaft/barb width), `featherclump`, `feathernoise`, `featherdeintersect`, `feathersurfaceblend`, `feathervisualize`; `featheruncondense` / `featherprimitive` for full barb geometry.
6. **Animation / sim**: `featherdeform` (deform feathers by rest/animated deformers); simulate a resampled proxy (`featherresample`, `feathersurface`) as Vellum cloth, then deform the full feathers with it.
7. **Render**: `houdinifeatherprocedural` LOP (render-time barbs; Karma CPU/XPU), shaded with `kma_hair`.

## APEX groom hooks

- `apex::addgroom` — inputs 1 APEX character stream (packed character), 2 groom curves, 3 groom surfaces (feathers). Adds animatable joints that drive selected "control group" curves; the rest follow. Parms: `shortcurvemode` (none / cull) + `lengththreshold`, `outputcurves`, `outputsurfaces` (turn off for plain hair), `joint_nameprefix` (default "feather_"), `skinvectorattrib`, `rig_setup`.
- `apex::fetchgroom` — companion node with a single `output` parm; undocumented in 21.0, inspect before relying on it.

## Agent cautions

- Groom cooking is heavy (VEX arrays): keep final density low while iterating, cache guides with `filecache`, set `HOUDINI_VEX_MEMORYCACHESIZE` low only if memory errors appear.
- Never brush with `guidegroom::2.0` programmatically — its strokes are viewport state data. Use procedural guides + `guideprocess` / masks instead and explain to the user where to brush if they want manual styling.
- Verify with `get_geometry_info` (strand count, `width` present, `skinprim` present) and `capture_viewport`; a hair render needs Karma — use `run_rop` on a USD Render ROP for a still.
