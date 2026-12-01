# HeightField — official docs index & extra parameter detail

Companion to SKILL.md. Everything here is from sidefx.com/docs/houdini (H22).

## Doc URLs

- Overview & concepts: https://www.sidefx.com/docs/houdini/heightfields/index.html
- Node pages: https://www.sidefx.com/docs/houdini/nodes/sop/heightfield_erode.html
  (pattern: nodes/sop/<node_name>.html)
- Masking: …/heightfields/masking.html · Erosion: …/heightfields/erosion.html
- Scattering (SOP): …/heightfields/scattersop.html · (Solaris): …/heightfields/scattersolaris.html
- VEX snippets: …/heightfields/vexsnippets.html
- Layers: …/heightfields/layers.html · Resampling: …/heightfields/resampling.html
- Shallow Water Solver: …/heightfields/shallowintro.html
- Texturing: …/heightfields/texturebasics.html · texturelayers.html
- Copernicus HF (image-context terrain): …/heightfields_cop/index.html

## heightfield_erode — key parameter groups (official)

- **Hydro / rainfall**: `amount` (rain per frame; extreme values flood the
  terrain → less visible erosion), `density` (drop packing: low = many fine
  gullies, high = fewer wider cracks), `evaporation`, `initial water level`,
  `flow accumulation` (smooths flow before channeling).
- **Thermal**: `thermal_amount` (talus slumping), `thermal_depth`,
  `angle of repose` (slope threshold beyond which material slides).
- **Deposition / debris**: sediment drop-out controls; debris layer thickness.
- **Bindings (Layer Bindings tab)**: `height`, `water`, `bedrock`, `sediment`,
  `debris`, `flow`, `flowdirection`, `hardness`/erodibility mask — each can be
  renamed; auxiliary outputs create new primitives with chosen names.
- **Performance**: OpenCL toggle; sim `substeps`; resolution dominates cost —
  erode at moderate res, `heightfield_resample` up, refine.

## heightfield_noise — noise types (official)

Perlin / Perlin Flow / Simplex / Sparse Convolution / Alligator / Chebyshev
Cellular F1 / Cellular F2-F1 / Manhattan / Quadrature / …
- Cellular & Alligator: primary structure (ridged/rocky plates).
- Perlin/Simplex/Sparse: detail refinement on top of structure.
- `element_size` small → high frequency (spikes); large → broad forms.
- Amplitude × Combine Mode interplay: `maximum` clips negatives → water level.

## Mask by Feature — criteria set (official)

height range, height band, slope range, curvature (concave/convex), flow
accumulation, occlusion, direction (aspect). Multiple active criteria
intersect. Output is a mask layer (default `mask`, rename freely).

## Scattering on HF (official notes)

- SOP path: HF → `heightfield_scatter` (uses `mask` to restrict; `pscale`/
  `orientation` attributes; outputs points for copy-to-points).
- Point removal: `heightfield_scatterptremove`-style workflows via groups by
  overlap/slope.
- Solaris path: import HF to USD (auto-convert), scatter with LOP nodes,
  render in Karma — HF renders directly but conversion gives texture control.

## Shallow Water Solver (when erosion isn't enough)

Separate SOP family (SWS nodes): real shallow-water sim on HF grids —
flooding regions, dam breaks, water flowing over rocks. Outputs animated
`water`/`foam` layers; can feed back into erode-style setups. See
…/heightfields/shallowintro.html + shallowfields/shallowoutput for
conversion of SWS outputs to geometry.

## VEX snippet patterns (official vexsnippets.html)

- Bind `@height` (name must match the layer primitive name).
- Typical ops: `@height += noise(...)*amp;` · slope via `gradient(@height)`
  equivalents · masks: write `@mask` · per-layer math via multiple bindings.
- Volume wrangle run-over: the volume primitive itself (set Run Over = the
  layer name in Bindings, not points).
