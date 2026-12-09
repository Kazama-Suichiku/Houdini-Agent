---
name: shading-materials
description: Houdini material/shading reference — principledshader::2.0 parameter semantics, texture color-space rules (data maps must be Raw), normal-map space and channel conventions, material assignment paths (shop_materialpath etc.), per official SideFX docs. Use when building or fixing materials, wiring textures, assigning shaders, or when renders look wrong (too bright, flat, untextured).
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Karma (USD/MaterialX) and Mantra; principledshader::2.0 since H16
---

# Materials & Shading Reference (SideFX official)

## Principled Shader 2.0 — parameter semantics

All parameters are 0–1 plausible ranges. Texture values **multiply** the
parameter value. Node: `principledshader::2.0` (VOP, usable in /mat and in
LOP MaterialX context; since H16).

| Param | Semantics (official) |
|---|---|
| Base Color | metallic=0 → controls diffuse color; metallic=1 → drives reflection color/tint (diffuse fades out). `Use Point Color` tints with `Cd`. |
| IOR | Refraction bending + frontal reflectivity; effect diminishes as metallic→1. Exactly `1.0` disables reflections (speed win). |
| Roughness | 0 = mirror, 1 = fully dull (micro-bump scattering). THE shininess control — vary this via texture, not Reflect. |
| Anisotropy / Direction | Stretched reflections (brushed metal); needs roughness>0; direction 0=U, 0.5=90° toward V; has its own Point filter default. |
| Metallic | 1 = diffuse fades, Base Color drives tinted reflections. |
| Reflectivity | Facing-angle reflectance (IOR-linked). Exactly 0 disables reflections; black texture areas do the same. |
| Reflect Tint | Tints reflections with Base Color (non-typical for dielectrics). |
| Coat / Coat Roughness | Clear-coat layer; Separate Coat Normals allows scratched coat + smooth base. |
| Transparency / Transmission Color / At Distance | Absorption tinting: color components 0 = never absorbed, 1 = fully absorbed at `At Distance` — unsaturated colors work best. |
| Dispersion | Spectral separation of refraction (needs transparent surface). |
| Surface Priority | Nested-dielectrics override order (lower = higher priority; needs "Enable Absorption and Nested Dielectrics" on the Mantra ROP). |
| Subsurface / Mode / Distance / Color / Phase | SSS amount; modes: Full SSS (Burley), Single Scattering (fast), **Random Walk (Karma only** — wants closed manifold geometry; internal geometry causes darkening). Phase: +1 forward (skin), −1 back (marble). |
| Sheen / Sheen Tint | Grazing-angle reflections for cloth; tint uses Base Color. |
| Emission Color / Intensity / Illuminates Objects | Self-lit surface; the illuminates toggle controls whether it lights other objects. |
| Opacity Scale/Color, Use Point Alpha | Standard alpha; Alpha attribute multiplies via Use Point Alpha. |
| Alpha Mode | glTF spec: `blend` / `mask` (+ Alpha Cutoff) / `opaque`. |
| Fake Caustics | Transparent shadows without real caustics (Transmission Tint + Shadow controls). |

## Texture wiring on the shader

Each surface param has a **Use Texture** toggle + **Texture Path** +
**Texture Color Space** + wrap/filter family:

- Wrap (string values): `repeat` / `streak` (clamp) / `decal` (border color).
- Filters (string values): `box gauss bartlett sinc hanning blackman
  blackmanharris catrom mitchell point`.
- UDIM expansion: `1000 + int(u)+1 + int(v)*10` → `map_<UDIM>.rat` style,
  e.g. `map_<UDIM>.rat` with u=3.1, v=4.15 → `map_1044.rat`.
- Bump & Normal section: Texture Type `Bump` (R/G/B/luminance channel as
  height) vs `Normal` (RGB normal). For Normal:
  - **Normal Space**: `0 to 1` (typical baked textures) or `-1 to 1`
    (natural stored range).
  - **Vector Space**: `UV Tangent Space` (deform-safe, default choice) or
    `Object Space`.
  - Flip X / Flip Y for packages with flipped green channel.
  - Offset (pre-scale bias) + Effect Scale.
- Displacement section: Texture Type `Displace Along Normal` (scalar height)
  or `Vector Displacement`; **True Displacement** actually moves geometry at
  render time (silhouette changes); off = bump only. **Displacement Bound**
  (camera-space max movement) must exceed real displacement or artifacts.
- Round Edge Radius: normal averaging to fake bevels.

## Texture color-space rules (critical for correct renders)

Color data must be interpreted as sRGB; **data maps must be Raw**:

| Map | Color space | Why |
|---|---|---|
| base color / diffuse / emission color | sRGB (auto) | Real color |
| roughness / metallic / specular / coat / opacity / height | **Raw** | Data — sRGB gamma would distort values |
| normal maps | **Raw** | Data |
| vector displacement | **Raw** | Data |

Wrong space on data maps is the #1 cause of "renders look flat / highlight
behavior wrong": gamma-compressed roughness mis-shapes speculars. In
`principledshader::2.0` set each texture's **Texture Color Space** accordingly
(parm `<p>_textureColorSpace` on the texture slots, e.g. `rough_textureColorSpace`
= `raw`; normal map: `baseNormal_colorspace`); when scripting unknown versions,
probe candidate parm names instead of hard-coding.

## Material assignment paths

| Where | How |
|---|---|
| Object level (SOP geo) | geo node parm `shop_materialpath` (or `materialpath` on some contexts) → /mat node path |
| SOP level | `material` SOP (bind by primitive group; supports multiple materials via Material Stylesheets) |
| LOP/USD | `assignmaterial` LOP binding (materials authored in `materiallibrary`; `principledshader` maps to USD previewsurface / MaterialX nodes) |
| Override per primitive | `shop_materialpath` primitive attribute or stylesheets (SOP); in USD prefer `assignmaterial` bindings |

The classic failure: shader built in `/mat` but `shop_materialpath` left
empty (renders all default gray) — always set AND verify the assignment.

## Cross-references

- Node page: sidefx.com/docs/houdini/nodes/vop/principledshader.html
- MaterialX / USD materials: nodes/vop/materialx and Solaris book
  (solaris/index.html); Karma docs: solaris/karma.html + karmaxpu.html
- Classic shader (legacy): nodes/vop/classicshader.html
- Texture interpolation/UDIM: official "Textures" section on the node page
- For viewport verification use `capture_viewport` after assigning materials.
