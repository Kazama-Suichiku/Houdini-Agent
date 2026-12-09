---
name: solaris-usd
description: Solaris/USD/Karma reference — LOP node families, USD concepts mapped to Houdini, primitive pattern-matching syntax, SOP-to-USD import controls, Karma render settings and AOVs, MaterialX lookdev, per official SideFX docs. Use for any /stage task, USD export, Karma rendering, or lookdev.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Solaris/LOP context (/stage); Karma & Karma XPU
---

# Solaris / USD / Karma Reference (SideFX official)

Solaris = Houdini's USD-based scene building + lookdev + Karma rendering,
living in `/stage` as **LOP networks**. LOPs generate/modify USD stage data.

## Core concept mapping (USD ↔ Houdini)

| USD | Houdini |
|---|---|
| Stage | The USD data being built in /stage (one LOP network's output) |
| Prim | Scene-graph node (`/Root/char/body`); typed (Xform, Mesh, Material…) |
| Layer | File (or in-memory) of prims composing the stage (`.usda/.usdc`; stronger layers win) |
| Reference / Payload / Inherit | Composition arcs: external file reuse / deferred load / class-based specialization |
| Variant set | Named alternatives on a prim (e.g. `modelingVariant=damaged`) |
| Purpose | render/proxy/guide per-prim variant for cheap viewport vs full render |
| MetersPerUnit / upAxis | Stage metadata (defaults 0.01? actually 1.0 & Y-up = matches Houdini) |
| Opinion | One layer's value for a prim attribute; resolution = strongest opinion |

## LOP node families (the working vocabulary)

- **Import**: `sopimport` (SOP geo → prims; geometry/setup/primvars tabs),
  `reference` (external usd; Reference Type = payload for deferred loads),
  `sublayer` (stack layers), `instancer`, `sceneimport` (OBJ scene → stage).
- **Scene assembly**: `xform` (transform prims by pattern), `edit`-family
  (`edit`, `editproperties`, `configureprimitive` — direct edits via
  "configuration" ops), `duplicate` / `instancer`, `splitprimitive` /
  `graftbranches` / `restructurescenegraph` for hierarchy changes,
  `collection` (named prim lists).
- **Materials**: `materiallibrary` (author MaterialX/principledshader
  networks), `assignmaterial` (bind to prim patterns), `editmaterial`,
  `materiallinker`, `materialvariation`; MaterialX VOPs (`mtlx*`) live
  inside `materiallibrary`.
- **Lighting**: `domelight`, `distantlight`, `light` (type menu: disk/sphere/
  rectangle/cylinder…), `geometrylight`, `portallight`, `lightfilterlibrary`,
  `lightlinker`.
- **Cameras**: `camera` LOP (focal/exposure/transforms), constrained via
  `lookatconstraint` / `parentconstraint` / `followpathconstraint`.
- **Rendering**: `karmarenderproperties` (render settings as prims),
  Render Gallery live renders, `husk`-based ROP renders
  (`karma` ROP), render products/varieties via `renderproduct`.
- **Utilities**: `prune` (deactivate), `configureprimitive` (visibility/
  purpose), `isolatescene`, `stagemanager` (shot/asset workflow), Component
  Builder (`componentgeometry` → `componentmaterial` → `componentoutput`:
  SOP-based USD model with materials/variants/payloads — the official
  asset-authoring flow), `configurelayer` (layer metadata/save info),
  `switch`/`setvariant`/`addvariant`, `inlineusd` (raw usda text).

Exact node names vary slightly per Houdini version — call
`search_node_types` in the Lop category before createNode, or read the node
list at sidefx.com/docs/houdini/nodes/lop/index.html.

## Primitive pattern matching (official `pattern.html` syntax)

Used by material bindings, xform/edit targets, collections, prune:

- `/Root/geo1` absolute path; relative under context prim.
- `/Root/geo*` wildcards; `*` matches across `/` only with `**`.
- `{geo*, light*}` brace alternation; `[12]`/`[1-5]` character classes.
- Exclusion with `^`: `/Root/* ^/Root/keep*` = everything except keep*.
- Collections: `/Root/collection geo.name` style references and
  `%collection` usage in patterns.
- Primvars/attrs as pattern sources (`@primvar=value` style in some nodes).

## SOP → USD conversion (sop_import.html essentials)

- `sopimport` maps SOP prims: polygons→Mesh, volumes→OpenVDB assets,
  curves→BasisCurves, points→PointInstancer-ready, packed→instance
  sources; `name` attribute → prim names (assemble first for hierarchy);
  `path` attribute overrides.
- Attributes → primvars (`primvars:` prefix); `Cd` → displayColor by
  default toggle; N → normals.
- Types/UVs/normals preserved; subd via `UsdGeomSet`-style scheme (mesh
  subdivisionScheme param on import).
- Purpose handling: set purpose (`proxy`/`render`/`guide`) on imported
  branches with `configureprimitive` (proxy geometry for cheap viewport).
- Big scenes: pack first, import as instance sources, payloads for deferred
  loads, prune unused.

## Karma (CPU) / Karma XPU

- Render via `karma` ROP (husk backend) or live Render Gallery.
- Settings prim-driven: `karmarenderproperties` sets samples/clamps/limits
  (min/max samples, volume step quality, clamp indirect).
- **XPU**: GPU+CPU hybrid; needs device selection (OCIO/device prefs),
  supports a MaterialX/USD-native subset — some Karma CPU shader features
  (custom VEX-based shaders) are CPU-only. Pre-compiling kernels reduces
  time-to-first-pixel (support/karma_precompile.html).
- **AOVs / render vars**: `renderproduct` + LOP image filters;
  Cryptomatte built-in (support/cryptomatte.html); LPEs via
  light path expressions.
- Lights: physically-based units; dome/portal optimization
  (support/portallights.html); light instancing for thousands of lights;
  geometry lights from arbitrary prims.
- MaterialX is the Karma-native shading path (VOP equivalents of MaterialX
  nodes build USD-shader networks — see run_skill("shading-materials") for
  principledshader mapping; Karma-specific surface models live under the
  MaterialX standard shaders).
- Procedurals at render time: ocean, RBD, crowds procedurals expand on the
  farm without baking.

## Agent-relevant notes (project)

- /stage work uses the same bridge tools (create_node in Lop context via
  full paths `/stage/...`); `get_network_structure` works on LOP networks.
- USD text inspection: `execute_python` with `hou.node(...)`; stage
  iteration via `hou.LopNode.stage()` (returns a read-only `pxr.Usd.Stage`;
  use the `pxr` Python API on it).
- Karma renders are long-running; prefer background render + per-frame
  verification (see run_skill("dop-simulation") for background discipline, and
  run_skill("agent-runtime") for output-size etiquette).

## Cross-references

- Solaris book: sidefx.com/docs/houdini/solaris/ (usd.html, about_lops.html,
  pattern.html, sop_import.html, component_builder.html, performance.html)
- Karma: solaris/karma.html + karmaxpu.html + kug/ (user guide)
- MaterialX: solaris/materialx.html · shader translation:
  solaris/shader_framework.html
- AOVs: solaris/support/aovs.html · Cryptomatte: support/cryptomatte.html
- USD glossary: solaris/glossary.html
