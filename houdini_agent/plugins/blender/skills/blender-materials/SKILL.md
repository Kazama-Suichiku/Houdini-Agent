---
name: blender-materials
description: Blender materials and shader nodes from Python — creating node materials, Principled BSDF socket names (4.x), image textures (loading, colour space, normal maps, packing vs relative paths), glTF-exportable PBR setup (base colour, ORM, normal, emission, alpha), procedural textures (Noise, Voronoi, Color Ramp, Bump), EEVEE vs Cycles differences (transparency, displacement), material slots and per-face assignment, world / HDRI lighting. Load before creating or editing materials, textures or world lighting.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender — materials and shading

Quick path: `blender_create_object(material="Rock")` / `blender_modify_objects(material="Rock")` assign (and create, if missing) a Principled material. Read a graph with `blender_node_graph(material="Rock")` (`world=` for worlds, `node=` for one node's settings and sockets) and change it with `blender_node_edit(material="Rock", ops=[…])` — add / set / connect / disconnect / delete / frame / layout, atomic, e.g. `{"op": "add", "type": "TexNoise", "id": "n", "inputs": {"Scale": 8}}`, `{"op": "connect", "from": "n.Fac", "to": "Principled BSDF.Roughness"}`, `{"op": "set", "node": "Principled BSDF", "inputs": {"Metallic": 1}}`. `blender_execute_python` (Python below) for batch work across many materials. Socket names of any node: `blender_api_describe(name="ShaderNodeBsdfPrincipled")`. Preview: `blender_capture_view(shading="material")` (EEVEE) or `blender_render`.

## New node material

```python
mat = D.materials.get("Rock") or D.materials.new("Rock")
mat.use_nodes = True                        # creates "Principled BSDF" + "Material Output"
nt = mat.node_tree; N, L = nt.nodes, nt.links
bsdf = N["Principled BSDF"]; out = N["Material Output"]
bsdf.inputs["Base Color"].default_value = (0.8, 0.3, 0.2, 1.0)    # linear RGBA
bsdf.inputs["Roughness"].default_value = 0.6
```
Find nodes by type, not by name, in materials you did not create: `next(n for n in N if n.type == 'BSDF_PRINCIPLED')`, `next(n for n in N if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)`. Colours in sockets are **linear**; convert sRGB hex values (`c/255` then `((c+0.055)/1.055)**2.4` above 0.04045, `c/12.92` below).

### Principled BSDF inputs (4.0+)
`Base Color`, `Metallic`, `Roughness`, `IOR`, `Alpha`, `Normal`, `Weight`, `Diffuse Roughness`, `Subsurface Weight`, `Subsurface Radius`, `Subsurface Scale`, `Subsurface IOR`, `Subsurface Anisotropy`, `Specular IOR Level`, `Specular Tint` (colour), `Anisotropic`, `Anisotropic Rotation`, `Tangent`, `Transmission Weight`, `Coat Weight`, `Coat Roughness`, `Coat IOR`, `Coat Tint`, `Coat Normal`, `Sheen Weight`, `Sheen Roughness`, `Sheen Tint`, `Emission Color`, `Emission Strength`, `Thin Film Thickness`, `Thin Film IOR` (list from 4.5; earlier 4.x may lack the newest — check with `blender_api_describe`).

Removed 3.x names → use: `Subsurface` → `Subsurface Weight`, `Specular` → `Specular IOR Level` (0.5 = F0 from IOR), `Clearcoat` → `Coat Weight`, `Transmission` → `Transmission Weight`, `Sheen` → `Sheen Weight`, `Emission` → `Emission Color` (default strength is 0 in 4.x — set `Emission Strength`). Node settings: `distribution` `'GGX'`/`'MULTI_GGX'`, `subsurface_method` `'BURLEY'`/`'RANDOM_WALK'`/`'RANDOM_WALK_SKIN'`.

## Image textures

```python
img = D.images.load(r"D:\tex\rock_basecolor.png", check_existing=True)   # reuse if already loaded
tex = N.new('ShaderNodeTexImage'); tex.image = img; tex.location = (-500, 300)
L.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

rough = N.new('ShaderNodeTexImage'); rough.image = D.images.load(r"D:\tex\rock_roughness.png", check_existing=True)
rough.image.colorspace_settings.name = 'Non-Color'                         # every data map
L.new(rough.outputs["Color"], bsdf.inputs["Roughness"])

nrm_tex = N.new('ShaderNodeTexImage'); nrm_tex.image = D.images.load(r"D:\tex\rock_normal.png", check_existing=True)
nrm_tex.image.colorspace_settings.name = 'Non-Color'
nmap = N.new('ShaderNodeNormalMap'); nmap.space = 'TANGENT'              # in: Strength, Color; out: Normal
L.new(nrm_tex.outputs["Color"], nmap.inputs["Color"]); L.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
```
- Colour space: `'sRGB'` for base colour / emission; `'Non-Color'` for roughness, metallic, AO, ORM, normal, height, masks. Colour space is per **image**, so one file used both ways needs two image datablocks.
- Normal maps: OpenGL convention (+Y green). DirectX maps: invert green (`ShaderNodeSeparateColor` → `ShaderNodeMath` `SUBTRACT` 1−G → `ShaderNodeCombineColor`).
- Image node: `interpolation` `'Linear'`/`'Closest'`/`'Cubic'`/`'Smart'`, `projection` `'FLAT'`/`'BOX'` (+ `projection_blend`), `extension` `'REPEAT'`/`'EXTEND'`/`'CLIP'`/`'MIRROR'`. Alpha: `tex.outputs["Alpha"]`, `img.alpha_mode` `'STRAIGHT'`/`'PREMUL'`/`'CHANNEL_PACKED'`/`'NONE'`.
- UV / tiling: `ShaderNodeTexCoord` (`UV`, `Object`, `Generated` …) → `ShaderNodeMapping` (`vector_type`, inputs `Location`/`Rotation`/`Scale`) → texture `Vector`. Named UV map: `ShaderNodeUVMap.uv_map`.
- Paths: `img.filepath` absolute by default. Make portable after saving the .blend: `bpy.ops.file.make_paths_relative()` (paths become `//tex/...`); embed instead: `img.pack()` (or `bpy.ops.file.pack_all()`); unsaved generated images must be packed or saved (`img.filepath_raw = path; img.file_format = 'PNG'; img.save()`), otherwise they are lost.
- Missing textures show pink. Check: `[i.name for i in D.images if i.source == 'FILE' and not i.packed_file and not os.path.exists(bpy.path.abspath(i.filepath))]`.

## glTF-compatible PBR (export to engines)
The glTF exporter reads the Principled BSDF directly and follows links back to Image Texture nodes. Keep it to this shape:

| glTF | Blender graph |
|---|---|
| baseColorTexture (+ factor) | Image (sRGB) → `Base Color`; optional Mix Multiply by a colour or `Color Attribute` |
| metallicRoughnessTexture | ORM image (Non-Color) → `ShaderNodeSeparateColor` (`mode='RGB'`): `Green` → `Roughness`, `Blue` → `Metallic` |
| occlusionTexture | ORM `Red` → `Occlusion` input of a node group named exactly **`glTF Material Output`** (shader group with Float inputs `Occlusion`, `Thickness`); not linked to the BSDF |
| normalTexture | Image (Non-Color) → `ShaderNodeNormalMap` (tangent space) → `Normal` |
| emissiveTexture / strength | Image → `Emission Color`; `Emission Strength` (>1 exports `KHR_materials_emissive_strength`) |
| alpha | Image `Alpha` → `Alpha`. Constant 1 → OPAQUE; any other → BLEND; mask (MASK + cutoff) = `Math` `ROUND` (0.5) or `1 − (alpha < cutoff)` / `GREATER_THAN` before `Alpha` |
| extensions | `Transmission Weight`, `IOR`, `Coat *`, `Sheen *`, `Specular *`, `Anisotropic*` map to KHR extensions |
| UV transform | `ShaderNodeMapping` before the texture → `KHR_texture_transform` |
| doubleSided | `mat.use_backface_culling == False` (default) → doubleSided true |

Procedural nodes, Bump, Color Ramp and most math are **not** exported — bake them to images first. One UV map per texture; `Vertex Color` / `Color Attribute` multiplied into base colour exports as COLOR_0.

```python
grp = D.node_groups.get("glTF Material Output")
if grp is None:
    grp = D.node_groups.new("glTF Material Output", 'ShaderNodeTree')
    grp.interface.new_socket("Occlusion", in_out='INPUT', socket_type='NodeSocketFloat')
    grp.interface.new_socket("Thickness", in_out='INPUT', socket_type='NodeSocketFloat')
gltf = N.new('ShaderNodeGroup'); gltf.node_tree = grp
sep = N.new('ShaderNodeSeparateColor'); L.new(orm.outputs["Color"], sep.inputs["Color"])
L.new(sep.outputs["Red"], gltf.inputs["Occlusion"])
L.new(sep.outputs["Green"], bsdf.inputs["Roughness"]); L.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
```

## Procedural textures (render-only, not exported)
| Node | Key |
|---|---|
| `ShaderNodeTexNoise` | in `Vector`, `W`, `Scale`, `Detail`, `Roughness`, `Lacunarity`, `Offset`, `Gain`, `Distortion`; out `Fac`, `Color`; `noise_type` `'FBM'`/`'MULTIFRACTAL'`/`'RIDGED_MULTIFRACTAL'`/`'HYBRID_MULTIFRACTAL'`/`'HETERO_TERRAIN'`, `noise_dimensions` `'1D'`…`'4D'`, `normalize` |
| `ShaderNodeTexVoronoi` | out `Distance`, `Color`, `Position`, `W`, `Radius`; `feature` `'F1'`/`'F2'`/`'SMOOTH_F1'`/`'DISTANCE_TO_EDGE'`/`'N_SPHERE_RADIUS'`, `distance` `'EUCLIDEAN'`/`'MANHATTAN'`/`'CHEBYCHEV'`/`'MINKOWSKI'`; in `Scale`, `Randomness` … |
| `ShaderNodeValToRGB` (Color Ramp) | in `Fac`; out `Color`, `Alpha`; `cr.color_ramp.elements[0].position/.color`, `elements.new(0.5)`, `color_ramp.interpolation` `'LINEAR'`/`'CONSTANT'`/`'EASE'`/`'B_SPLINE'`/`'CARDINAL'` |
| `ShaderNodeBump` | in `Strength`, `Distance`, `Filter Width` (4.5), `Height`, `Normal`; out `Normal` |
| `ShaderNodeMix` | `data_type` `'FLOAT'`/`'VECTOR'`/`'RGBA'`, `blend_type` (`'MIX'`, `'MULTIPLY'`, `'OVERLAY'` …). Socket names repeat per type and `inputs["..."]` matches names only — use indices: RGBA → `inputs[0]` Factor, `inputs[6]` A, `inputs[7]` B, `outputs[2]` Result (identifiers `Factor_Float`, `A_Color`, `B_Color`, `Result_Color`; FLOAT → `inputs[2]`/`[3]`, `outputs[0]`) (legacy `ShaderNodeMixRGB` still exists; prefer `ShaderNodeMix`) |
| `ShaderNodeMath`, `ShaderNodeMapRange`, `ShaderNodeHueSaturation`, `ShaderNodeInvert` | `operation` / ranges |
| `ShaderNodeAmbientOcclusion`, `ShaderNodeNewGeometry` (`Pointiness` Cycles only) | edge wear masks |

## EEVEE vs Cycles
| Topic | EEVEE (4.2+ "EEVEE Next") | Cycles |
|---|---|---|
| Transparency | `mat.surface_render_method = 'DITHERED'` (default; correct sorting, alpha clip/hash look) or `'BLENDED'` (true blending, sorted per object; `use_transparency_overlap`); `use_transparent_shadow` for shadows. `blend_method` is legacy | automatic from `Alpha` / Transparent BSDF |
| Backfaces | `use_backface_culling`, `use_backface_culling_shadow` | ignored (use `Backfacing` + Transparent) |
| Displacement | `mat.displacement_method` `'BUMP'` / `'DISPLACEMENT'` / `'BOTH'` — EEVEE 4.2+ supports true displacement; mesh needs real density (Subdivision) | same property; adaptive subdivision needs `scene.cycles.feature_set='EXPERIMENTAL'` in 4.x |
| Refraction / thickness | `use_raytrace_refraction`, `thickness_mode` `'SPHERE'`/`'SLAB'`; scene `eevee.use_raytracing` | physical |
| Samples | `scene.eevee.taa_render_samples` | `scene.cycles.samples`, `use_denoising` |

Displacement graph: height image (Non-Color) → `ShaderNodeDisplacement` (`Height`, `Midlevel`, `Scale`, `Normal`; `space` `'OBJECT'`/`'WORLD'`) → output `Displacement`.

## Slots and per-face assignment
```python
me = ob.data
me.materials.clear(); me.materials.append(D.materials["Body"]); me.materials.append(D.materials["Trim"])
for poly in me.polygons:                                 # OBJECT mode; bmesh: face.material_index
    poly.material_index = 1 if poly.center.z > 1.0 else 0
me.update()
```
`ob.material_slots[i].material`, `.link` `'DATA'` (default, shared by linked duplicates) / `'OBJECT'`. `ob.active_material` is the active slot. Join / boolean keep indices only if slot order matches. The tool's `material=` replaces **all** slots — do not use it on multi-material objects.

## World / HDRI
```python
w = C.scene.world or D.worlds.new("World"); C.scene.world = w
w.use_nodes = True; N, L = w.node_tree.nodes, w.node_tree.links
bg = next(n for n in N if n.type == 'BACKGROUND'); wout = next(n for n in N if n.type == 'OUTPUT_WORLD')
env = N.new('ShaderNodeTexEnvironment'); env.image = D.images.load(r"D:\hdri\studio.exr", check_existing=True)   # projection 'EQUIRECTANGULAR'
mapn = N.new('ShaderNodeMapping'); coord = N.new('ShaderNodeTexCoord')
L.new(coord.outputs["Generated"], mapn.inputs["Vector"]); L.new(mapn.outputs["Vector"], env.inputs["Vector"])
mapn.inputs["Rotation"].default_value[2] = math.radians(90)        # rotate HDRI around Z
L.new(env.outputs["Color"], bg.inputs["Color"]); bg.inputs["Strength"].default_value = 1.0
```
Procedural sky: `ShaderNodeTexSky` (`sky_type` `'NISHITA'`/`'HOSEK_WILKIE'`/`'PREETHAM'`). Plain colour: `bg.inputs["Color"].default_value`. Keep HDRI images in linear colour space (default for .exr/.hdr). View transform (`scene.view_settings.view_transform`, default `'AgX'`) changes the look of every render — leave it unless asked.
