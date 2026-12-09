# Principled Shader 2.0 — internal parm names (scripting reference)

Companion to SKILL.md. Names follow the node's internal parameter ids
(`shader.parm("...")` / `setParmTemplateGroup`). When a name differs across
Houdini versions, probe candidates rather than hard-coding.

## Basic / color

| UI | Internal parm |
|---|---|
| Base Color | `basecolor` (+ `basecolor_useTexture`, `basecolor_texture`, `basecolor_usePointColor`) |
| Use Point Color | `basecolor_usePointColor`, `basecolor_usePackedColor` |
| Shade Both Sides As Front | `frontface` |

## Specular / reflection

| UI | Internal parm |
|---|---|
| IOR | `ior` |
| Roughness | `rough` (+ `rough_useTexture`, `rough_texture`) |
| Anisotropy | `aniso`, `anisodir` (+ texture slots) |
| Metallic | `metallic` (+ texture slots) |
| Reflectivity | `reflect` |
| Reflect Tint | `reflecttint` |
| Coat | `coat`, `coatrough` |

## Transparency / SSS / sheen / emission

| UI | Internal parm |
|---|---|
| Transparency | `transparency` (+ slots), Transmission Color `transcolor` |
| At Distance | `transdist` |
| Dispersion | `dispersion` |
| Surface Priority | `priority` |
| Subsurface | `sss`, `sssmodel` (`pbrsss` / `pbrsingles` / `pbrrwalksss`), `sssdist`, `ssscolor`, `sssphase` |
| Sheen | `sheen`, `sheentint` |
| Emission | `emitcolor`, `emitint`, `emitillum` (Illuminates Objects) |

⚠ Names above are verified on H21; if ids differ in another major, probe:

```python
def find_parm(shader, hints):
    for h in hints:
        if shader.parm(h) is not None:
            return h
    return None

hints = ["emitcolor"]
```

## Texture slot family (per surface param `<p>`)

- `<p>_useTexture` (toggle, 0/1)
- `<p>_texture` (string path; supports UDIM `map_<UDIM>.rat`)
- `<p>_textureColorSpace` — set `"raw"` for data maps
  (rough/metal/normal/height), leave `auto`/sRGB for color maps
- `<p>_monoChannel` (scalar maps) / `<p>_textureIntensity` (color maps)
- shared filter: `surface_textureFilter` / `surface_textureFilterWidth` (`box gauss
  bartlett sinc hanning blackman catrom mitchell`)
- `<p>_textureWrap` (`repeat streak decal`)

## Bump & normals

| UI | Internal parm |
|---|---|
| Enable | `baseBumpAndNormal_enable` |
| Type | `baseBumpAndNormal_type` (`bump` / `normal`) |
| Texture | `baseNormal_texture` / `baseBump_bumpTexture` (+ `baseNormal_colorspace` / `baseNormal_wrap` / `baseNormal_filter`) |
| Normal Space | `baseNormal_space` (0 = `0 to 1`, 1 = `-1 to 1`) |
| Vector Space | `baseNormal_vectorSpace` (`uvtangent` / `object` / `world`) |
| Flip X / Y | `baseNormal_flipX` / `baseNormal_flipY` |
| Effect Scale | `baseNormal_scale` (normal) / `baseBump_bumpScale` (bump) |
| Channel (bump) | `baseBump_channel` (0 Luminance / 1 Red / 2 Green / 3 Blue) |
| Separate Coat Normals | `separateCoatNormals`, then `coatBumpAndNormal_enable` / `coatNormal_*` / `coatBump_*` |
| Round Edge Radius | `roundedEdge_enable` / `roundedEdge_radius` |

## Displacement

| UI | Internal parm |
|---|---|
| Enable | `dispTex_enable` |
| Texture Type | `dispTex_type` (`disp` = along normal / `vectordisp`) |
| Texture | `dispTex_texture` (+ `dispTex_colorSpace`) |
| Vector Space | `dispTex_vectorSpace` |
| Offset / Effect Scale | `dispTex_offset` / `dispTex_scale` |
| True Displacement | `vm_truedisplace` (render-time geometry edit) |
| Displacement Bound | `vm_displacebound` (camera-space max) |

## Opacity / alpha (glTF modes)

`opac` (Opacity Scale), `opaccolor`, `opacpointalpha`,
`alphablendmode` (`blend` / `mask` / `opaque`), `alphacutoff`.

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
