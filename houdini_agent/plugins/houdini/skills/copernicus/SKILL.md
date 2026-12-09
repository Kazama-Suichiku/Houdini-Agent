---
name: copernicus
description: Copernicus (COP) reference — Houdini's GPU-accelerated 2D/3D image & volume processing framework — layer/graph model, key COP node families, HF terrain integration, stamping/scatter to SOPs, per official SideFX docs. Use for image processing, texture generation, heightfield-from-image workflows, or any /img task (H20.5+).
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: COP context (/img); Copernicus since H20.5 — NOT the legacy Cop2 context
---

# Copernicus (COP) Reference (SideFX official)

Copernicus = Houdini's modern GPU image-processing framework (H20.5+):
layer-based graphs in `/img` (COP context) processing 2D images AND 3D
volume grids on the GPU — near-realtime iteration, resolution-independent.

## Model (differs from legacy Cop2)

- **Layers** are the data unit: float/half images (RGBA + arbitrary channel
  counts) and **3D volume layers** (voxel grids) in the same graph.
- Graph = COP nodes wiring layers; the viewer streams live results
  (interactive-speed edits, unlike script-driven Cop2).
- Everything computes on GPU; node graphs export to files (EXR/PNG/…), to
  SOP geometry (heightfields!), or feed Karma directly.

## Node families (working vocabulary)

- **Generators**: solid/ramp/noise/grid/checker/cellular/graph-paper
  generators, pattern nodes (bricker/checkered-style), blackbody ramps.
- **Filters**: blur/sharpen, convolve, remap/levels/curves, hue/sat,
  `colorcorrect`, channel ops (`channelsplit`/`channeljoin`/`channelextract`), `blend`/comp ops
  (over/under/atop masks), resample/resize, warp (UV/mesh-displacement
  driven), morphology (dilate/erode), gradient/edges, glitches/stylize
  families.
- **VDB/volume ops**: `layerfromvdb` / `vdbfromlayer` / `vdbreshape`-style nodes (also
  Labs ZibraVDB interop — see run_skill("labs-nodes") TOPs section), volume
  math, fog/volume visualization.
- **HF terrain integration** (pairs with run_skill("terrain-heightfield")):
  import/export height/mask layers as images; process terrain masks with
  image tools (blurs, thresholds, gradients) then push back into HF — the
  official "Copernicus heightfields and terrains" workflow
  (heightfields_cop/index.html).
- **SOP interop**: stamp geometry attributes to images
  (attribute→imageplane style), scatter/stamp image-driven geometry to
  SOPs, read SOP geometry as masks/UV references.
- **Text/QR/shapes**: text layers, shape generators for masks/IDs.
- **Batch/UDIM**: UDIM-aware layers (per-tile processing), image sequences
  (frame ranges on layers), COP render ROPs to EXR sequences.

## Reading/inspecting in-session

- `execute_python`: COP nodes via HOM (`hou.node("/img/...")`) — COP APIs
  are thinner than SOPs; safer to inspect baked outputs (files) or view
  layer stats via the node info. Verify exact HOM availability per version.
- Viewport verification: `capture_viewport` on an /img pane is pane-type
  dependent — prefer rendering outputs to disk and checking files.

## Agent-relevant cautions (project)

- Copernicus requires GPU; headless/remote sessions may fail or fall back —
  check for COP cook errors after creation (see run_skill("houdini-python-common")
  cook semantics).
- Node names/params evolved quickly between 20.5/21/22 — call
  `search_node_types` (Cop category) before createNode; docs at
  nodes/cop/index.html.
- For terrain textures, remember color-space rules (run_skill("shading-materials"))
  — height/masks are DATA (Raw), color exports sRGB.

## Cross-references

- Copernicus book: sidefx.com/docs/houdini/copernicus/index.html
- HF-terrain workflow: heightfields_cop/index.html
- Node pages: nodes/cop/index.html
- Legacy Cop2 context (old compositing) is separate — do not mix node names
  between cop2/ and cop/ categories.
