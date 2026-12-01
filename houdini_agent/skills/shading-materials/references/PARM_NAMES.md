# Principled Shader 2.0 — internal parm names (scripting reference)

Companion to SKILL.md. Names follow the node's internal parameter ids
(`shader.parm("...")` / `setParmTemplateGroup`). When a name differs across
Houdini versions, probe candidates rather than hard-coding.

## Basic / color

| UI | Internal parm |
|---|---|
| Base Color | `basecolor` (+ `basecolor_useTexture`, `basecolor_texture`, `basecolor_usePointColor`) |
| Use Point Color | `basecolor_usePointColor`, `basecolor_usePackedColor` |
| Shade Both Sides As Front | (toggle in Basic) |

## Specular / reflection

| UI | Internal parm |
|---|---|
| IOR | `ior` |
| Roughness | `rough` (+ `rough_useTexture`, `rough_texture`) |
| Anisotropy | `aniso`, `aniso_dir` (+ texture slots) |
| Metallic | `metallic` (+ texture slots) |
| Reflectivity | `reflect` |
| Reflect Tint | `reflect_tint` (toggle `reflect_tint_enable`) |
| Coat | `coat`, `coat_rough` |

## Transparency / SSS / sheen / emission

| UI | Internal parm |
|---|---|
| Transparency | `transparency` (+ slots), `transmission_color`? probe `transmit` family |
| At Distance | `transmit_dist`-family (probe) |
| Dispersion | `dispersion`-family (probe) |
| Subsurface | `subsurface`, `sss_mode`-family, `sss_distance`, `sss_color`, `sss_phase` (probe suffixes) |
| Sheen | `sheen`, `sheen_tint` |
| Emission | `emit_color`-family: `emission_color`/`emitcolor`, `emission_int`/`emitint`, `emission_enable` family — probe |

⚠ Several emission/SSS ids vary between majors — the reliable pattern is:

```python
def find_parm(shader, hints):
    for h in hints:
        if shader.parm(h) is not None:
            return h
    return None

hints = ["emission_color", "emitcolor", "emit_color"]
```

## Texture slot family (per surface param `<p>`)

- `<p>_useTexture` (toggle, 0/1)
- `<p>_texture` (string path; supports UDIM `map_<UDIM>.rat`)
- `<p>_textureColorSpace` / `<p>_colorspace` — set `"Raw"` for data maps
  (rough/metal/normal/height), leave sRGB for color maps
- `<p>_textureFilter` / `<p>_textureFilterWidth` (`box gauss bartlett sinc
  hanning blackman blackmanharris catrom mitchell point`)
- `<p>_textureWrap` (`repeat streak decal`)

## Bump & normals

| UI | Internal parm |
|---|---|
| Enable | `baseBumpAndNormal_enable` |
| Type | `baseBumpAndNormal_type` (`bump` / `normal`) |
| Texture | `baseNormal_texture` (+ Color Space / Wrap / Filter family) |
| Normal Space | `baseNormal_space` (`0 to 1` / `-1 to 1`) |
| Vector Space | `baseNormal_vectorSpace` (`uvtangent` / `object`) |
| Flip X / Y | `baseNormal_flipx` / `baseNormal_flipy` |
| Offset / Effect Scale | `baseBumpAndNormal_offset` / `baseBumpAndNormal_scale` |
| Channel | `baseBumpAndNormal_channel` (`lum` / `r` / `g` / `b`) |
| Separate Coat Normals | `coatBumpAndNormal_enable` family (`coat…`) |
| Round Edge Radius | `roundedge_enable` / `roundedge_radius` |

## Displacement

| UI | Internal parm |
|---|---|
| Enable | `baseDisplace_enable`-family (probe) |
| Texture Type | `baseDisplace_type`-family (`displacealongnormal` / `vectordisplacement`) |
| Texture | `baseDisplace_texture`-family |
| Vector Space | `baseDisplace_vectorSpace`-family |
| Offset / Effect Scale | `…_offset` / `…_scale` |
| True Displacement | `trueDisplacement`-family (render-time geometry edit) |
| Displacement Bound | `displacement_bound`-family (camera-space max) |

## Opacity / alpha (glTF modes)

`opacity_scale`, `opacity_color`-family, `opacity_usePointAlpha`,
`alpha_mode`-family (`blend` / `mask` / `opaque`), `alpha_cutoff`.

## Assignment paths (scripting)

```python
# object level
geo.parm("shop_materialpath").set("/mat/agent_mat")

# material SOP
mat = geo_node.createNode("material")
# bind per group via its material bindings table parms

# LOP / USD
# material LOP: bindings section → primitive pattern + material path
```

Verify assignment after setting: `geo.parm("shop_materialpath").eval()`.
