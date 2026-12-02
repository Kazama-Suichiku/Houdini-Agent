---
name: ue-landscape
description: Unreal Editor Python for terrain work — getting a Landscape (there is no create-from-scratch API), reading heights, heightmap/weightmap import via render targets (GPU only), landscape material parameters, Houdini heightfield sizing/height-scale mapping, foliage instances and foliage types, procedural foliage, and Water plugin bodies (river/lake/ocean splines, widths, depths); load before scripting landscape, foliage or water from ue_execute_python. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE Landscape, Foliage & Water from Python

## When to use / prerequisites
- Terrain, foliage or water tasks in the open editor via `ue_execute_python`. Load `ue-editor-core` first.
- Plugins: Landscape + Foliage are built in; Water (and Landmass, which Water brushes use) must be enabled.
- **Headless (-nullrhi) editors cannot do any render-target step**: render targets have no resource, so
  heightmap/weightmap import returns False, and `landscape_export_heightmap_to_render_target` **crashes the
  editor** (Canvas assertion). Height edits (RT import, `editor_apply_spline`) also need the GPU edit-layer
  merge before collision/line traces see them. Everything in ```python blocks below is verified headless;
  ```text blocks marked UNVERIFIED need a GPU editor.
- Houdini side: build/export the terrain with the `terrain-heightfield` and `game-engine-export` skills.

## Entry points (5.7, non-deprecated)
| Need | API |
|---|---|
| Landscape actors | `unreal.Landscape` (parent, no components in World Partition) + `unreal.LandscapeStreamingProxy` (the tiles); both are `LandscapeProxy` |
| New level with a landscape | `LevelEditorSubsystem.new_level_from_template(path, '/Engine/Maps/Templates/OpenWorld')` |
| Height / weight import | `LandscapeProxy.landscape_import_heightmap_from_render_target(rt, import_height_from_rg_channel=False, edit_layer_index=0)`, `landscape_import_weightmap_from_render_target(rt, layer_name, edit_layer_index=0)` (GPU) |
| Material | `landscape_material` property; `set_landscape_material_scalar/vector/texture_parameter_value` (per proxy!) |
| Read heights | `SystemLibrary.line_trace_single` against `LandscapeHeightfieldCollisionComponent` |
| Paint layers | `Landscape.get_target_layer_names()`, `LandscapeComponent.editor_get_paint_layer_weight_by_name_at_location` (read only) |
| Foliage | `InstancedFoliageActor.add_instances(world, foliage_type, transforms)` / `remove_all_instances`; `FoliageType_InstancedStaticMesh` asset via `FoliageType_InstancedStaticMeshFactory` |
| Procedural foliage | `ProceduralFoliageSpawner` (+Factory), `ProceduralFoliageVolume`, `ProceduralFoliageEditorLibrary.resimulate_procedural_foliage_volumes` |
| Water | spawn `WaterBodyRiver / WaterBodyLake / WaterBodyOcean`; `get_water_spline()`, `get_water_body_component()`; `WaterBodyRiverComponent.set_river_width/depth_at_spline_input_key` |

## Recipes

### 1. Get a landscape (no create-from-scratch API)
5.7 exposes **no** Python/Blueprint call that builds landscape components. `spawn_actor_from_class(unreal.Landscape)`
only yields a `LandscapePlaceholder` (it opens Landscape mode in the UI). Working routes:
- **Best for Houdini terrain:** the user creates it once in Landscape Mode → *Import from File* (16-bit PNG/R16, it
  sets size + scale), then Python edits material/foliage/water on it.
- **Fully scripted:** a new level from the `OpenWorld` template already contains a 2017×2017-vertex (≈2 km) World
  Partition landscape: 1 `Landscape` + 64 `LandscapeStreamingProxy`, location (-100800,-100800,100), scale 100.
  Then reshape it with the GPU height import (recipe 4).

```python
LS_OPEN_WORLD_TEMPLATE = '/Engine/Maps/Templates/OpenWorld'


def ls_world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def ls_actors(cls):
    return [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
            if isinstance(a, cls)]


def ls_find_landscape():
    """The parent ALandscape of the current level (None if the level has no landscape)."""
    for a in ls_actors(unreal.Landscape):
        return a
    return None


def ls_proxies():
    """Landscape + all streaming proxies (World Partition tiles). Per-proxy calls must loop over these."""
    return ls_actors(unreal.LandscapeProxy)


def ls_new_level_with_landscape(level_path):
    """Create (and open) a new World Partition level that already has a 2017x2017 landscape."""
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.new_level_from_template(level_path, LS_OPEN_WORLD_TEMPLATE):
        raise RuntimeError('new_level_from_template failed: ' + level_path)
    return ls_find_landscape()


def ls_info(landscape=None):
    """Size in vertices from the proxies' bounds, location, scale, tile count."""
    landscape = landscape or ls_find_landscape()
    lo, hi = None, None
    for p in ls_proxies():
        o, e = p.get_actor_bounds(False)
        a, b = o - e, o + e
        lo = a if lo is None else unreal.Vector(min(lo.x, a.x), min(lo.y, a.y), min(lo.z, a.z))
        hi = b if hi is None else unreal.Vector(max(hi.x, b.x), max(hi.y, b.y), max(hi.z, b.z))
    s = landscape.get_actor_scale3d()
    return {'verts_x': int(round((hi.x - lo.x) / s.x)) + 1, 'verts_y': int(round((hi.y - lo.y) / s.y)) + 1,
            'location': landscape.get_actor_location(), 'scale': s,
            'proxies': len(ls_proxies()) - 1,
            'components': sum(len(p.get_components_by_class(unreal.LandscapeComponent)) for p in ls_proxies())}
```
<!-- ue-check:
land = ls_new_level_with_landscape('/Game/SkillTest/ue-landscape/Maps/LS_SkillTest')
info = ls_info(land)
print(info['verts_x'], info['verts_y'], info['proxies'], info['components'], info['scale'])
assert land and info['verts_x'] == 2017 and info['components'] == 256
-->

### 2. Read heights and convert height values
Heightmap values are uint16; `32768` is local Z = 0. `world_z = actor_z + (h - 32768) / 128 * scale_z`
(LANDSCAPE_ZSCALE = 1/128). With the default Z scale 100 the full 16-bit range is ±256 m.
Line traces hit landscape collision headless (ignore water bodies, they have collision too).

```python
def ls_h16_to_world_z(h16, landscape):
    return landscape.get_actor_location().z + (h16 - 32768.0) / 128.0 * landscape.get_actor_scale3d().z


def ls_world_z_to_h16(z, landscape):
    v = 32768.0 + (z - landscape.get_actor_location().z) * 128.0 / landscape.get_actor_scale3d().z
    return max(0, min(65535, int(round(v))))


def ls_height_at(x, y, ignore_water=True):
    """World Z of the landscape surface at (x, y) via a complex line trace (None if no hit)."""
    ignore = ls_actors(unreal.WaterBody) if ignore_water else []
    hit = unreal.SystemLibrary.line_trace_single(
        ls_world(), unreal.Vector(x, y, 1.0e6), unreal.Vector(x, y, -1.0e6),
        unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, ignore, unreal.DrawDebugTrace.NONE, True)
    t = hit.to_tuple()          # (blocking_hit, initial_overlap, time, distance, location, impact_point, ...)
    return t[4].z if t[0] else None
```
<!-- ue-check:
land = ls_find_landscape()
z = ls_height_at(1000.0, -2000.0)
h = ls_world_z_to_h16(z, land)
print('z', z, 'h16', h, 'back', ls_h16_to_world_z(h, land))
assert z is not None and abs(ls_h16_to_world_z(h, land) - z) < 1.0
-->

### 3. Landscape material and its parameters
Set `landscape_material` on the parent `Landscape` (proxies inherit it). MID parameter setters only touch the
proxy's own components — the parent of a World Partition landscape has none, so **loop over all proxies** and
enable `use_dynamic_material_instance` first.

```python
def ls_set_material(material, landscape=None):
    landscape = landscape or ls_find_landscape()
    landscape.set_editor_property('landscape_material', material)
    landscape.set_editor_property('use_dynamic_material_instance', True)


def ls_set_material_scalar(name, value):
    for p in ls_proxies():
        p.set_landscape_material_scalar_parameter_value(name, value)


def ls_set_material_vector(name, color):
    for p in ls_proxies():
        p.set_landscape_material_vector_parameter_value(name, color)


def ls_read_material_scalar(name):
    """Value on the first component MID (to verify)."""
    for p in ls_proxies():
        for c in p.get_components_by_class(unreal.LandscapeComponent):
            mid = c.get_material_instance_dynamic(0)
            if mid:
                return mid.get_scalar_parameter_value(name)
    return None
```
<!-- ue-check:
at = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary
m = at.create_asset('M_SkillLandscape', '/Game/SkillTest/ue-landscape', unreal.Material, unreal.MaterialFactoryNew())
p = mel.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -300, 0)
p.set_editor_property('parameter_name', 'Tiling')
p.set_editor_property('default_value', 1.0)
mel.connect_material_property(p, '', unreal.MaterialProperty.MP_BASE_COLOR)
mel.recompile_material(m)
ls_set_material(m)
ls_set_material_scalar('Tiling', 4.0)
v = ls_read_material_scalar('Tiling')
print('Tiling on component MID =', v)
assert abs(v - 4.0) < 1e-4
-->

### 4. Heightmap from a 16-bit PNG (texture → render target → landscape)
There is no file-import call. Steps: import the PNG as a texture (keep 16-bit: `TC_GRAYSCALE`, sRGB off, no mips),
draw it into a float render target with a material that outputs `R * 65535`, then import the RT.
Engine source (`LandscapeEdit.cpp`) rules for `landscape_import_heightmap_from_render_target`:
- formats: `RTF_RGBA16F`, `RTF_RGBA32F` → height = `uint16(R)` (R is the **raw 0..65535 value**, not 0..1);
  with `import_height_from_rg_channel=True` → `R*255<<8 | G*255` (R/G as 0..1 bytes). `RTF_RGBA8` → always `R<<8|G`.
  Use **RTF_RGBA32F**: half floats step by 32 near 65535.
- it imports `min(landscape verts, RT size)` per axis starting at the landscape's min corner → make the RT exactly
  the landscape vertex size (e.g. 2017×2017); the material stretches the texture with UV 0..1.
- whole landscape in one call (any proxy works); `edit_layer_index` selects the edit layer.
Weightmaps: `landscape_import_weightmap_from_render_target(rt, 'LayerName')` reads **R as 0..1**, the RT must be
**≥** landscape size, and the layer must already have a LayerInfo object — Python cannot add target layers
(`Landscape.target_layers` and `LandscapeLayerInfoObject.layer_name` are read-only): create paint layers in the UI.

```python
def ls_import_height_texture(png_path, folder, name):
    """Import a 16-bit grayscale PNG as a lossless G16 texture (for RT drawing / inspection).
    Uses the Interchange manager directly (returns the objects; `AssetImportTask` from ue-import works too)."""
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    params.destination_name = name
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    mgr.import_asset(folder, unreal.InterchangeManager.create_source_data(png_path), params)
    tex = unreal.load_asset(folder + '/' + name)
    tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_GRAYSCALE)
    tex.set_editor_property('srgb', False)
    tex.set_editor_property('mip_gen_settings', unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
    return tex


def ls_texture_range16(tex):
    """(min, max) of the source pixels as uint16 — proves the import kept 16 bits."""
    lo, hi = tex.compute_texture_source_channel_min_max()
    return int(round(lo.r * 65535)), int(round(hi.r * 65535))


def ls_make_height_draw_material(folder, name='M_HeightToRT'):
    """Unlit material: Emissive = Texture('Height').R * 65535, for draw_material_to_render_target."""
    at = unreal.AssetToolsHelpers.get_asset_tools()
    mel = unreal.MaterialEditingLibrary
    m = at.create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property('shading_model', unreal.MaterialShadingModel.MSM_UNLIT)
    tex = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -500, 0)
    tex.set_editor_property('parameter_name', 'Height')
    tex.set_editor_property('sampler_type', unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    mul = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, -200, 0)
    mul.set_editor_property('const_b', 65535.0)
    mel.connect_material_expressions(tex, 'R', mul, 'A')
    mel.connect_material_property(mul, '', unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)
    return m
```
<!-- ue-check:
tex = ls_import_height_texture(FIXTURES + '/height16.png', '/Game/SkillTest/ue-landscape', 'T_Height16')
print('size', tex.blueprint_get_size_x(), tex.blueprint_get_size_y(), 'range16', ls_texture_range16(tex))
lo, hi = ls_texture_range16(tex)
assert tex.blueprint_get_size_x() == 253 and lo == 32768 and 52000 < hi < 53500
m = ls_make_height_draw_material('/Game/SkillTest/ue-landscape')
print('texture params', unreal.MaterialEditingLibrary.get_texture_parameter_names(m))
assert 'Height' in [str(n) for n in unreal.MaterialEditingLibrary.get_texture_parameter_names(m)]
-->

UNVERIFIED (needs a GPU editor; headless returns False / crashes):
```text
world = ls_world(); land = ls_find_landscape(); info = ls_info(land)
rt = unreal.RenderingLibrary.create_render_target2d(world, info['verts_x'], info['verts_y'],
        unreal.TextureRenderTargetFormat.RTF_RGBA32F, clear_color=unreal.LinearColor(32768, 0, 0, 1))
mid = unreal.MaterialLibrary.create_dynamic_material_instance(world, ls_make_height_draw_material(FOLDER))
mid.set_texture_parameter_value('Height', tex)
unreal.RenderingLibrary.draw_material_to_render_target(world, rt, mid)
ok = land.landscape_import_heightmap_from_render_target(rt, False, 0)     # True on success
# weightmap: R in 0..1, RT >= landscape size, layer must exist with a LayerInfo:
# land.landscape_import_weightmap_from_render_target(rt_w, 'Grass', 0)
# export back (GPU only, CRASHES under -nullrhi): land.landscape_export_heightmap_to_render_target(rt, False, True)
# then unreal.RenderingLibrary.export_render_target(world, rt, dir, 'height.hdr')
# spline deform (needs edit layer name; height change only visible after GPU merge):
# land.editor_apply_spline(spline_comp, 500, 500, 500, 500, 0, 0, 20, True, True, None, 'Layer')
```

### 5. Houdini heightfield → UE landscape (sizing and scale)
```text
Sizes (vertices per side) UE likes: 127, 253, 505, 1009, 2017, 4033, 8129  (= n_components * quads + 1).
  e.g. 1009 = 8x8 components of 126 quads; 2017 = 16x16 x 126 (OpenWorld template).
  Houdini: HeightField resolution = that vertex count; grid spacing (m) -> UE scale X/Y = spacing * 100.
Axes: Houdini Y-up metres (heightfield lies in XZ) -> UE Z-up centimetres (X fwd, Y right). Heightfield
  x -> UE X, Houdini z -> UE Y; check image row order once (PNG row 0 = UE min Y); flip in Houdini if mirrored.
Height: range_cm = (hmax - hmin) * 100.  UE Z scale = range_cm / 512 (65535 steps * scale/128 cm).
  Write PNG value h16 = (h_cm - mid_cm) * 128 / scale_z + 32768, mid_cm = (hmax+hmin)/2*100,
  and place the Landscape actor at Z = mid_cm.  Default scale 100 => +-256 m, 0.78 cm per step.
Export 16-bit PNG (or .r16 raw, little-endian) from Houdini: see skills terrain-heightfield, game-engine-export.
Layers/masks -> 8-bit PNG per layer, same resolution, imported as weightmaps.
```

### 6. Foliage instances (InstancedFoliageActor)
`add_instances` works headless and in World Partition (creates partitioned `InstancedFoliageActor`s per grid cell).
Count via the foliage ISM components; `FoliageStatistics.foliage_overlapping_*` returned 0 in tests (octree not
updated within the call) — don't rely on it.

```python
def ls_make_foliage_type(folder, name, mesh, **props):
    """FoliageType_InstancedStaticMesh asset; props e.g. density=, scale_x=unreal.FloatInterval(0.8,1.2), align_to_normal=."""
    at = unreal.AssetToolsHelpers.get_asset_tools()
    path = folder + '/' + name
    ft = unreal.load_asset(path) if unreal.EditorAssetLibrary.does_asset_exist(path) else at.create_asset(
        name, folder, unreal.FoliageType_InstancedStaticMesh, unreal.FoliageType_InstancedStaticMeshFactory())
    ft.set_editor_property('mesh', mesh)
    for k, v in props.items():
        ft.set_editor_property(k, v)
    return ft


def ls_transforms_from_points_json(path):
    """[{"p":[x,y,z] cm, "yaw": deg, "s": scale}] (e.g. exported from Houdini points) -> [Transform]."""
    import json
    with open(path, encoding='utf-8') as f:
        pts = json.load(f)
    return [unreal.Transform(unreal.Vector(*p['p']), unreal.Rotator(0.0, 0.0, p.get('yaw', 0.0)),
                             unreal.Vector(p.get('s', 1.0), p.get('s', 1.0), p.get('s', 1.0))) for p in pts]


def ls_add_foliage(foliage_type, transforms):
    unreal.InstancedFoliageActor.add_instances(ls_world(), foliage_type, transforms)


def ls_foliage_count(mesh=None):
    n = 0
    for ifa in ls_actors(unreal.InstancedFoliageActor):
        for c in ifa.get_components_by_class(unreal.InstancedStaticMeshComponent):
            if mesh is None or c.get_editor_property('static_mesh') == mesh:
                n += c.get_instance_count()
    return n


def ls_clear_foliage(foliage_type):
    unreal.InstancedFoliageActor.remove_all_instances(ls_world(), foliage_type)
```
<!-- ue-check:
mesh = unreal.load_asset('/Engine/BasicShapes/Cone')
ft = ls_make_foliage_type('/Game/SkillTest/ue-landscape', 'FT_SkillCone', mesh, random_yaw=False)
xf = ls_transforms_from_points_json(FIXTURES + '/points.json')
ls_add_foliage(ft, xf)
n = ls_foliage_count(mesh)
ls_clear_foliage(ft)
print('added', len(xf), 'counted', n, 'after clear', ls_foliage_count(mesh))
assert n == 25 and ls_foliage_count(mesh) == 0
-->

Procedural foliage (high level; in a headless WP test the resimulate ran without error but spawned 0 instances —
UNVERIFIED, check `ls_foliage_count()` afterwards):
```text
sp = at.create_asset('PFS_Forest', folder, unreal.ProceduralFoliageSpawner, unreal.ProceduralFoliageSpawnerFactory())
fto = unreal.FoliageTypeObject(); fto.set_editor_property('foliage_type_object', foliage_type)
sp.set_editor_property('foliage_types', [fto]); sp.set_editor_property('tile_size', 10000.0)
vol = eas.spawn_actor_from_class(unreal.ProceduralFoliageVolume, loc); vol.set_actor_scale3d(unreal.Vector(50, 50, 20))
vol.get_component_by_class(unreal.ProceduralFoliageComponent).set_editor_property('foliage_spawner', sp)
unreal.ProceduralFoliageEditorLibrary.resimulate_procedural_foliage_volumes([vol])   # clear_procedural_foliage_volumes to undo
```
For rule-based scattering prefer PCG (skill `ue-pcg`).

### 7. Water bodies (Water plugin)
Spawning a body auto-creates a `WaterZone` and `WaterBrushManager`. Defaults: river 3 points (width 2048),
lake/ocean closed 4-point loops. Edit the spline, then sync. Works headless (rendering/terrain carving don't).

```python
LS_WATER_CLASSES = {'river': 'WaterBodyRiver', 'lake': 'WaterBodyLake', 'ocean': 'WaterBodyOcean'}


def ls_spawn_water(kind, location, label):
    cls = getattr(unreal, LS_WATER_CLASSES[kind])
    a = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(cls, location)
    a.set_actor_label(label)
    return a


def ls_set_water_spline(body, points_world):
    """Replace the spline points (world cm). Lakes/oceans stay closed loops."""
    sp = body.get_water_spline()
    sp.clear_spline_points(False)
    for p in points_world:
        sp.add_spline_point(unreal.Vector(*p), unreal.SplineCoordinateSpace.WORLD, False)
    sp.update_spline()
    sp.k2_synchronize_and_broadcast_data_change()
    body.get_water_body_component().on_water_body_changed(True)
    return sp


def ls_set_river_profile(river, widths, depths):
    """Per spline point (input key i) width/depth in cm."""
    wc = river.get_water_body_component()
    for i, (w, d) in enumerate(zip(widths, depths)):
        wc.set_river_width_at_spline_input_key(float(i), w)
        wc.set_river_depth_at_spline_input_key(float(i), d)
    wc.on_water_body_changed(True)
```
<!-- ue-check:
r = ls_spawn_water('river', unreal.Vector(0, 0, 0), 'SKT_River')
sp = ls_set_water_spline(r, [(0, 0, 300), (3000, 500, 250), (6000, -500, 200), (9000, 0, 150)])
ls_set_river_profile(r, [800, 1000, 1200, 1400], [300, 300, 400, 400])
wc = r.get_water_body_component()
print('river pts', sp.get_number_of_spline_points(), sp.get_location_at_spline_point(3, unreal.SplineCoordinateSpace.WORLD),
      'widths', [wc.get_river_width_at_spline_input_key(float(i)) for i in range(4)])
lake = ls_spawn_water('lake', unreal.Vector(20000, 0, 100), 'SKT_Lake')
ls_set_water_spline(lake, [(19000, -1000, 100), (21000, -1000, 100), (21500, 1000, 100), (19000, 1200, 100)])
print('lake', lake.get_water_body_type(), lake.get_water_spline().get_number_of_spline_points(), lake.get_water_spline().is_closed_loop())
assert sp.get_number_of_spline_points() == 4 and abs(wc.get_river_width_at_spline_input_key(3.0) - 1400) < 1e-3
assert lake.get_water_spline().is_closed_loop() and len(ls_actors(unreal.WaterZone)) >= 1
-->

Key water settings (`get_water_body_component()` properties): `water_material`, `affects_landscape` (carves terrain
via Landmass brush — GPU), `fixed_water_depth`, `collision_height_offset`, `water_zone_override`;
`WaterBody.set_water_material(m)`, `set_water_waves(asset)`. `WaterSubsystem` (ocean flood height etc.) is a
world subsystem — not reachable through `get_editor_subsystem` or the World object in Python.

### 8. Leave the landscape level (before deleting its folder)
```python
def ls_open_blank_map():
    """Switch the editor to an unsaved blank map (so a landscape level's package can be deleted/reloaded)."""
    return unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
```
<!-- ue-check:
w = ls_open_blank_map()
print('now in', w.get_name(), 'landscape:', ls_find_landscape())
assert ls_find_landscape() is None
-->

## Pitfalls & limits
- No create-landscape, add-paint-layer, sculpt or heightmap-from-file API in Python 5.7 (target layers/layer names
  read-only). Use the template level or ask the user to create/import in Landscape Mode.
- RT import/export and `editor_apply_spline` need a real RHI; under `-nullrhi` import returns False
  ("Render Target must be non null"), export **crashes**. Never call export headless.
- `editor_apply_spline` with the default `edit_layer_name=None` fails on edit-layer landscapes (all 5.7
  landscapes) — pass the edit layer name (template: `'Layer'`).
- WP landscapes: parent `Landscape` has 0 components; MID parameter setters and per-component reads must loop
  over `LandscapeStreamingProxy` actors. `landscape_material` set on the parent propagates.
- Line traces also hit water bodies and other meshes — pass ignore lists.
- `spawn_actor_from_class(unreal.Landscape)` → `LandscapePlaceholder`, useless from Python.
- PCG in headless (`-nullrhi`) editors only: after an `AssetImportTask` import or `merge_static_mesh_actors`, PCG components created later in that session never generate (`generated` and `generation_in_progress` stay False; older components keep working). A normal editor (D3D12) is not affected — verified.
- 16-bit non-power-of-two PNGs import as UI textures (`TC_EDITOR_ICON`, sRGB on) — always reset to
  `TC_GRAYSCALE` + sRGB off for height data.
- Water: the project's collision profile should contain `WaterBodyCollision` (log error otherwise; add via
  Project Settings). WaterSubsystem is a world subsystem.
- Deprecated: `EditorLevelLibrary.*` (use EditorActorSubsystem / LevelEditorSubsystem / UnrealEditorSubsystem),
  `LandscapeProxy.change_lod_distance_factor`, `change_component_screen_size_to_use_sub_sections`.
