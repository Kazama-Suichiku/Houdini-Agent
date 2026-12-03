---
name: ue-landscape
description: Unreal Editor Python for terrain work — creating landscapes, paint layers, importing height / weight files and landscape splines (roads, paths; Houdini Agent helper plugin; template level as fallback), layered landscape materials (LandscapeLayerBlend), reading heights, landscape material parameters, Houdini heightfield sizing/height-scale mapping, foliage instances and foliage types, procedural foliage, and Water plugin bodies (river/lake/ocean splines, widths, depths); load before scripting landscape, foliage or water from ue_execute_python. Verified on UE 5.7.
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
- **UE's Python API cannot create a landscape, add paint layers, import height / weight data from a file or add
  landscape splines.**
  The Houdini Agent helper plugin does (`unreal.HoudiniAgentLandscapeLibrary`). It is loaded automatically when the
  agent opens UE (`ue_setup` launch / create_project); `ue_status` says when it is missing (UE opened by the user) —
  then `ue_setup(action='install_helper')` after asking the user, or use the template level (recipe 1, fallback).
- Height / weight edits on edit-layer landscapes are merged by the editor over the next frames: read results back
  (bounds, traces, layer weights) in a **later** ue_execute_python call. A headless (`-nullrhi`) editor does not merge.
- Houdini side: build/export the terrain with the `terrain-heightfield` and `game-engine-export` skills.

## Entry points (5.7, non-deprecated)
| Need | API |
|---|---|
| Landscape actors | `unreal.Landscape` (parent, no components in World Partition) + `unreal.LandscapeStreamingProxy` (the tiles); both are `LandscapeProxy` |
| Create landscape, paint layers, height / weight files | helper: `unreal.HoudiniAgentLandscapeLibrary` — `create_landscape`, `add_paint_layer`, `import_heightmap`, `import_weightmap`, `get_last_error` |
| Landscape splines (roads, paths) | helper: `add_spline_path`, `get_spline_control_points`, `get_spline_segments`, `update_splines` |
| Layered material | `MaterialExpressionLandscapeLayerBlend` + `unreal.LayerBlendInput` (recipe 3b) |
| New level with a landscape (no helper) | `LevelEditorSubsystem.new_level_from_template(path, '/Engine/Maps/Templates/OpenWorld')` |
| Material | `landscape_material` property; `set_landscape_material_scalar/vector/texture_parameter_value` (per proxy!) |
| Read heights | `SystemLibrary.line_trace_single` against `LandscapeHeightfieldCollisionComponent` |
| Read paint layers | `Landscape.get_target_layer_names()`, `LandscapeComponent.editor_get_paint_layer_weight_by_name_at_location` |
| Foliage | `InstancedFoliageActor.add_instances(world, foliage_type, transforms)` / `remove_all_instances`; `FoliageType_InstancedStaticMesh` asset via `FoliageType_InstancedStaticMeshFactory` |
| Procedural foliage | `ProceduralFoliageSpawner` (+Factory), `ProceduralFoliageVolume`, `ProceduralFoliageEditorLibrary.resimulate_procedural_foliage_volumes` |
| Water | spawn `WaterBodyRiver / WaterBodyLake / WaterBodyOcean`; `get_water_spline()`, `get_water_body_component()`; `WaterBodyRiverComponent.set_river_width/depth_at_spline_input_key` |

## Recipes

### 1. Create a landscape
With the helper plugin: `create_landscape(height_file, size_x, size_y, location, scale, sections_per_component,
quads_per_section, material, label, grid_size_in_components)` builds it like Landscape mode > New > Import.
- `height_file`: raw 16-bit little-endian `.r16`, `size_x * size_y` values, row-major (X fastest); `''` = flat.
- sizes are vertex counts: `size - 1` must be a multiple of `sections * quads` (quads 7/15/31/63/127/255,
  sections 1 or 2): 253 = 4×(1×63)+1, 505 = 4×(2×63)+1, 1009 = 8×126+1, 2017 = 16×126+1.
- `location` is the corner (vertex 0,0); `scale` = (cm per quad X, Y, Z scale) — see recipe 4.
- World Partition levels: split into streaming proxies of `grid_size_in_components` (2 is what Landscape mode uses).
  The editor loads only the proxies around the view. The helper's landscape calls (layers, heights, weights,
  splines, `get_landscape_extent`) first load **all** proxies of the level, so they cover the whole landscape; after
  changing a landscape, save it with `ls_save` (recipe 1f) — not just the level.
- Every call returns its result (None / False on failure); `get_last_error()` says why.
Without the helper (`spawn_actor_from_class(unreal.Landscape)` only gives a useless `LandscapePlaceholder`): a new
level from the `OpenWorld` template contains a 2017×2017 World Partition landscape (1 `Landscape` + 64
`LandscapeStreamingProxy`, location (-100800,-100800,100), scale 100) — shape it later once the helper is loaded.

```python
import struct, tempfile, os

LS_OPEN_WORLD_TEMPLATE = '/Engine/Maps/Templates/OpenWorld'


def ls_helper():
    """The helper plugin's library, or a clear error (it is loaded when the agent opens UE)."""
    lib = getattr(unreal, 'HoudiniAgentLandscapeLibrary', None)
    if lib is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch") '
                           'or install it with ue_setup(action="install_helper") (ask the user first)')
    return lib


def ls_write_r16(path, size_x, size_y, fn):
    """Write a raw .r16 height file from fn(x, y) -> 0..65535 (32768 = local Z 0). Normally Houdini writes it."""
    with open(path, 'wb') as f:
        f.write(b''.join(struct.pack('<H', max(0, min(65535, int(fn(x, y))))) for y in range(size_y) for x in range(size_x)))
    return path


def ls_create_landscape(height_file, size_x, size_y, location=(0, 0, 0), scale=(100, 100, 100),
                        sections=1, quads=63, material=None, label='Landscape', grid=2):
    lib = ls_helper()
    land = lib.create_landscape(height_file, size_x, size_y, unreal.Vector(*location), unreal.Vector(*scale),
                                sections, quads, material, label, grid)
    if land is None:
        raise RuntimeError('create_landscape: ' + lib.get_last_error())
    return land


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
    """Size in vertices (whole landscape, loaded or not), location, scale, tile count."""
    landscape = landscape or ls_find_landscape()
    lib = getattr(unreal, 'HoudiniAgentLandscapeLibrary', None)
    if lib is not None:
        e = lib.get_landscape_extent(landscape)        # loads every World Partition proxy first
        s = landscape.get_actor_scale3d()
        return {'verts_x': e.z - e.x + 1, 'verts_y': e.w - e.y + 1, 'location': landscape.get_actor_location(),
                'scale': s, 'proxies': len(ls_proxies()) - 1,
                'components': sum(len(p.get_components_by_class(unreal.LandscapeComponent)) for p in ls_proxies())}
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
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Game/SkillTest/ue-landscape/Maps/LS_Helper', False)
r16 = ls_write_r16(os.path.join(tempfile.gettempdir(), 'ls_skill_hill.r16'), 253, 253,
                   lambda x, y: 32768 + 8000 * max(0.0, 1 - ((x - 126) ** 2 + (y - 126) ** 2) / 90.0 ** 2))
land = ls_create_landscape(r16, 253, 253, (0, 0, 0), (100, 100, 100), 1, 63, None, 'SkillTerrain')
o, e = land.get_actor_bounds(False)
print(land.get_actor_label(), 'z range', round(o.z - e.z), round(o.z + e.z), 'components', len(land.get_components_by_class(unreal.LandscapeComponent)))
assert land.get_actor_label() == 'SkillTerrain' and abs((o.z + e.z) - 8000 / 128 * 100) < 5
bad = ls_helper().create_landscape('', 250, 250, unreal.Vector(0, 0, 0), unreal.Vector(100, 100, 100), 1, 63, None, 'Bad', 2)
print('bad size ->', bad, ls_helper().get_last_error())
assert bad is None and 'multiples of 63' in ls_helper().get_last_error()
land2 = ls_new_level_with_landscape('/Game/SkillTest/ue-landscape/Maps/LS_SkillTest')
info = ls_info(land2)
print('template', info['verts_x'], info['verts_y'], info['proxies'], info['components'], info['scale'])
assert land2 and info['verts_x'] == 2017 and info['components'] == 256
-->

### 1b. Paint layers, weights and new heights (helper)
`add_paint_layer(landscape, name)` creates the layer info asset (saved with the level as
`<Level>_sharedassets/<Name>_LayerInfo`) and the target layer; the landscape material needs a layer of the same name
(`LandscapeLayerBlend` / `LandscapeLayerSample`, recipe 3b) to show it. `import_weightmap(landscape, name, file)` writes a raw
`.r8` (or `.r16`) weightmap over the whole landscape; `import_heightmap(landscape, file)` replaces the heights.
Both go into the first edit layer and are undoable. Read the results back in a later call.

```python
def ls_add_paint_layers(landscape, names):
    lib = ls_helper()
    out = {}
    for n in names:
        info = lib.add_paint_layer(landscape, n)
        if info is None:
            raise RuntimeError('add_paint_layer %s: %s' % (n, lib.get_last_error()))
        out[n] = info
    return out


def ls_import_weights(landscape, weight_files):
    """weight_files: {layer name: raw .r8 path} — one byte per vertex, 255 = full weight."""
    lib = ls_helper()
    for name, path in weight_files.items():
        if not lib.import_weightmap(landscape, name, path):
            raise RuntimeError('import_weightmap %s: %s' % (name, lib.get_last_error()))


def ls_import_heights(landscape, height_file):
    lib = ls_helper()
    if not lib.import_heightmap(landscape, height_file):
        raise RuntimeError('import_heightmap: ' + lib.get_last_error())


def ls_rock_weight(landscape, x, y, layer):
    return max(c.editor_get_paint_layer_weight_by_name_at_location(unreal.Vector(x, y, 0), layer)
               for c in landscape.get_components_by_class(unreal.LandscapeComponent))
```
<!-- ue-check:
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Game/SkillTest/ue-landscape/Maps/LS_Layers', False)
land = ls_create_landscape('', 253, 253, (0, 0, 0), (100, 100, 100), 1, 63, None, 'LayerTerrain')
infos = ls_add_paint_layers(land, ['Grass', 'Rock'])
print('layers', land.get_target_layer_names(), [i.get_path_name() for i in infos.values()])
assert set(map(str, land.get_target_layer_names())) == {'Grass', 'Rock'}
w = os.path.join(tempfile.gettempdir(), 'ls_skill_rock.r8')
with open(w, 'wb') as f:
    f.write(bytes(255 if x > 126 else 0 for y in range(253) for x in range(253)))
ls_import_weights(land, {'Rock': w})
ls_import_heights(land, ls_write_r16(os.path.join(tempfile.gettempdir(), 'ls_skill_up.r16'), 253, 253, lambda x, y: 36768))
print('missing layer ->', ls_helper().import_weightmap(land, 'Nope', w), ls_helper().get_last_error())
-->
<!-- ue-wait: 5 -->

### 1c. Read back the weights and new heights (in the next call)
```python
def ls_rendering_available():
    return '-nullrhi' not in unreal.SystemLibrary.get_command_line().lower()


def ls_z_range(landscape):
    o, e = landscape.get_actor_bounds(False)
    return round(o.z - e.z), round(o.z + e.z)
```
<!-- ue-check:
land = ls_find_landscape()
if ls_rendering_available():
    print('rock left/right', ls_rock_weight(land, 5000, 12600, 'Rock'), ls_rock_weight(land, 20000, 12600, 'Rock'),
          'z range', ls_z_range(land))
    assert ls_rock_weight(land, 20000, 12600, 'Rock') > 0.9 and ls_rock_weight(land, 5000, 12600, 'Rock') < 0.1
    assert abs(sum(ls_z_range(land)) / 2 - 4000 / 128 * 100) < 150
else:
    print('headless editor: edit layers are not merged, nothing to read back')
-->

### 1d. Landscape splines: roads, paths, riverbeds (helper)
UE Python cannot add landscape spline control points or segments. The helper does what the Splines tool does:
`add_spline_path(landscape, world_points, width, side_falloff, end_falloff, paint_layer, raise_terrain,
lower_terrain, closed, mesh)` — one control point per point (world cm, e.g. a Houdini curve), joined in order,
rotations and tangents automatic. `width` / falloffs in cm (width is the half-width the Splines tool shows).
`paint_layer` (an added paint layer, or `''`) is painted under the spline; `raise_terrain` / `lower_terrain` flatten
the landscape to the spline; `mesh` (a StaticMesh or None) is deformed along every segment (road pieces).
- The terrain change goes into a `Splines` edit layer that it adds when missing; read results in a later call.
- In World Partition levels each path gets its own `LandscapeSplineActor` (like the Splines tool).

```python
def ls_add_spline(landscape, points, width=500.0, side_falloff=300.0, end_falloff=300.0, paint_layer='',
                  raise_terrain=True, lower_terrain=True, closed=False, mesh=None):
    """points: [(x, y, z), ...] world cm. Returns the new control points."""
    lib = ls_helper()
    cps = lib.add_spline_path(landscape, [unreal.Vector(*p) for p in points], width, side_falloff, end_falloff,
                              paint_layer or 'None', raise_terrain, lower_terrain, closed, mesh)
    if not cps:
        raise RuntimeError('add_spline_path: ' + lib.get_last_error())
    return cps
```
<!-- ue-check:
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).new_level('/Game/SkillTest/ue-landscape/Maps/LS_Splines', False)
land = ls_create_landscape('', 253, 253, (0, 0, 0), (100, 100, 100), 1, 63, None, 'SplineTerrain')
ls_add_paint_layers(land, ['Road'])
cps = ls_add_spline(land, [(2000, 11000, 1000), (11000, 8000, 1000), (23000, 11000, 1000)], 600, 400, 300, 'Road')
print('control points', len(cps), 'segments', len(ls_helper().get_spline_segments(land)))
assert len(cps) == 3 and len(ls_helper().get_spline_segments(land)) == 2
bad = ls_helper().add_spline_path(land, [unreal.Vector(0, 0, 0)], 1, 1, 1, 'None', True, True, False, None)
print('one point ->', len(bad), ls_helper().get_last_error())
assert not bad and 'at least 2' in ls_helper().get_last_error()
-->
<!-- ue-wait: 5 -->

### 1e. Edit existing splines (helper)
`get_spline_control_points(landscape)` / `get_spline_segments(landscape)` return every spline of the landscape (the
Python API cannot reach them). Change control points (`location` — local to the spline owner, world when the
landscape sits at the origin unrotated —, `width`, `side_falloff`, `end_falloff`, `layer_name`, `raise_terrain`,
`lower_terrain`) or segments (`layer_name`, `spline_meshes`, `raise_terrain`, `lower_terrain`) with
`set_editor_property`, then `update_splines(landscape)` rebuilds them and re-applies the terrain change.

```python
def ls_spline_points(landscape):
    return list(ls_helper().get_spline_control_points(landscape))


def ls_update_splines(landscape):
    """Re-apply all splines after changing control point / segment properties; returns the control point count."""
    return ls_helper().update_splines(landscape)
```
<!-- ue-check:
def _z(x, y):
    t = unreal.SystemLibrary.line_trace_single(ls_world(), unreal.Vector(x, y, 1e6), unreal.Vector(x, y, -1e6),
        unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True, [], unreal.DrawDebugTrace.NONE, True).to_tuple()
    return round(t[4].z) if t[0] else None
land = ls_find_landscape()
if ls_rendering_available():
    print('on spline', _z(7000, 9300), 'off spline', _z(7000, 20000), 'road weight', ls_rock_weight(land, 7000, 9300, 'Road'))
    assert abs(_z(7000, 9300) - 1000) < 30 and abs(_z(7000, 20000)) < 30 and ls_rock_weight(land, 7000, 9300, 'Road') > 0.9
else:
    print('headless editor: edit layers are not merged, nothing to read back')
pts = ls_spline_points(land)
for cp in pts:
    loc = cp.get_editor_property('location')
    cp.set_editor_property('location', unreal.Vector(loc.x, loc.y, 500))
    cp.set_editor_property('width', 300.0)
print('points', len(pts), 'updated', ls_update_splines(land), [round(p.get_editor_property('location').z) for p in pts])
assert len(pts) == 3 and ls_update_splines(land) == 3
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level('/Game/SkillTest/ue-landscape/Maps/LS_SkillTest')
-->
<!-- ue-wait: 5 -->

### 1f. Save a landscape (World Partition: all proxies)
In a World Partition level the landscape is the parent `Landscape` plus one `LandscapeStreamingProxy` package per
tile, and the editor only loads the tiles around the view. Changing the material or layers on the parent and then
saving the level leaves the unloaded tiles with the old settings: the next time UE opens the level it fixes them up
("shared properties out of sync … resave"), re-merges their edit layers while their textures are still streaming in,
and can crash (`LandscapeEditLayers.cpp` assertion `IsFullyStreamedIn`). `save_landscape` loads every tile, merges
the edit layers waiting for all textures, and saves the landscape, every changed tile and new layer info assets
(no dialogs). Call it after any landscape change: material, paint layers, heights, weights, splines.

```python
def ls_save(landscape=None):
    """Load all proxies, merge, save landscape + changed proxies + layer infos. Returns the number of packages saved."""
    landscape = landscape or ls_find_landscape()
    n = ls_helper().save_landscape(landscape)
    if n < 0:
        raise RuntimeError('save_landscape: ' + ls_helper().get_last_error())
    return n
```
<!-- ue-check:
WP = '/Game/SkillTest/ue-landscape/Maps/LS_WPSave'
land = ls_new_level_with_landscape(WP)
unreal.EditorLoadingAndSavingUtils.save_current_level()
unreal.EditorLoadingAndSavingUtils.load_map(WP)
land = ls_find_landscape()
at_open = len(ls_actors(unreal.LandscapeStreamingProxy))
info = ls_info(land)
print('tiles loaded at open', at_open, '-> after get_landscape_extent', len(ls_actors(unreal.LandscapeStreamingProxy)), info['verts_x'], info['verts_y'])
assert info['verts_x'] == 2017 and len(ls_actors(unreal.LandscapeStreamingProxy)) == 64
ls_add_paint_layers(land, ['Grass'])
w = os.path.join(tempfile.gettempdir(), 'ls_skill_grass.r8')
with open(w, 'wb') as f:
    f.write(bytes([200]) * (2017 * 2017))
ls_import_weights(land, {'Grass': w})
land.set_editor_property('landscape_material', unreal.load_asset('/Engine/EngineMaterials/WorldGridMaterial'))
saved = ls_save(land)
print('saved packages', saved)
assert saved > 0
unreal.EditorLoadingAndSavingUtils.load_map(WP)
land = ls_find_landscape()
again = ls_save(land)
mats = {p.get_editor_property('landscape_material').get_name() for p in ls_actors(unreal.LandscapeStreamingProxy)}
print('after reopening: packages to save', again, 'tile materials', mats)
assert mats == {'WorldGridMaterial'}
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

### 3b. Layered landscape material (paint layers → LandscapeLayerBlend)
Paint layers show only when the landscape material has a layer of the same name. Python can build that material:
a `MaterialExpressionLandscapeLayerBlend` whose `layers` is a list of `unreal.LayerBlendInput` (`layer_name`,
`blend_type`); each layer becomes an input pin `Layer <name>`. Feed each pin a color / texture sample, then use the
blend as base color (repeat with a second blend for normals / roughness when needed).

```python
def ls_make_layer_material(folder, name, layers):
    """layers: {layer name: (r, g, b) color or a Texture2D}. Returns the material (base color from the blend)."""
    mel = unreal.MaterialEditingLibrary
    m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
    lb = mel.create_material_expression(m, unreal.MaterialExpressionLandscapeLayerBlend, -300, 0)
    inputs = []
    for n in layers:
        li = unreal.LayerBlendInput()
        li.set_editor_property('layer_name', n)
        li.set_editor_property('blend_type', unreal.LandscapeLayerBlendType.LB_WEIGHT_BLEND)
        inputs.append(li)
    lb.set_editor_property('layers', inputs)
    for i, (n, src) in enumerate(layers.items()):
        if isinstance(src, unreal.Texture):
            e = mel.create_material_expression(m, unreal.MaterialExpressionTextureSample, -700, i * 250)
            e.set_editor_property('texture', src)
        else:
            e = mel.create_material_expression(m, unreal.MaterialExpressionConstant3Vector, -700, i * 250)
            e.set_editor_property('constant', unreal.LinearColor(*src, 1.0))
        mel.connect_material_expressions(e, '', lb, 'Layer %s' % n)
    mel.connect_material_property(lb, '', unreal.MaterialProperty.MP_BASE_COLOR)
    mel.recompile_material(m)
    return m
```
<!-- ue-check:
m = ls_make_layer_material('/Game/SkillTest/ue-landscape', 'M_SkillLayers', {'Grass': (0.1, 0.5, 0.1), 'Rock': (0.4, 0.4, 0.4)})
mel = unreal.MaterialEditingLibrary
lb = mel.get_material_property_input_node(m, unreal.MaterialProperty.MP_BASE_COLOR)
names = [str(x) for x in mel.get_material_expression_input_names(lb)]
fed = [e.get_class().get_name() for e in mel.get_inputs_for_material_expression(m, lb) if e]
print(lb.get_class().get_name(), names, fed)
assert names == ['Layer Grass', 'Layer Rock'] and fed == ['MaterialExpressionConstant3Vector'] * 2
-->

### 4. Houdini heightfield → UE landscape (sizing and scale)
```text
Sizes (vertices per side) UE likes: 127, 253, 505, 1009, 2017, 4033, 8129  (= n_components * quads + 1).
  e.g. 1009 = 8x8 components of 126 quads; 2017 = 16x16 x 126 (OpenWorld template).
  Houdini: HeightField resolution = that vertex count; grid spacing (m) -> UE scale X/Y = spacing * 100.
Axes: Houdini Y-up metres (heightfield lies in XZ) -> UE Z-up centimetres (X fwd, Y right). Heightfield
  x -> UE X, Houdini z -> UE Y; check image row order once (PNG row 0 = UE min Y); flip in Houdini if mirrored.
Height: range_cm = (hmax - hmin) * 100.  UE Z scale = range_cm / 512 (65535 steps * scale/128 cm).
  Write PNG value h16 = (h_cm - mid_cm) * 128 / scale_z + 32768, mid_cm = (hmax+hmin)/2*100,
  and place the Landscape actor at Z = mid_cm.  Default scale 100 => +-256 m, 0.78 cm per step.
Export from Houdini as raw files the helper reads directly: heights .r16 (uint16 little-endian, row-major,
  X fastest), masks .r8 per paint layer (uint8, 255 = full), same vertex resolution. See terrain-heightfield,
  game-engine-export.
```

### 5. Foliage instances (InstancedFoliageActor)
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

### 6. Water bodies (Water plugin)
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
    """Per spline point (input key i) width/depth in cm. UE 5.5 has no Python setter for these (5.6+)."""
    wc = river.get_water_body_component()
    if not hasattr(wc, 'set_river_width_at_spline_input_key'):
        raise RuntimeError('UE 5.5: river width / depth per point can only be set in the Details panel '
                           '(Water Spline Metadata); 5.6+ has set_river_width/depth_at_spline_input_key')
    for i, (w, d) in enumerate(zip(widths, depths)):
        wc.set_river_width_at_spline_input_key(float(i), w)
        wc.set_river_depth_at_spline_input_key(float(i), d)
    wc.on_water_body_changed(True)
```
<!-- ue-check:
r = ls_spawn_water('river', unreal.Vector(0, 0, 0), 'SKT_River')
sp = ls_set_water_spline(r, [(0, 0, 300), (3000, 500, 250), (6000, -500, 200), (9000, 0, 150)])
wc = r.get_water_body_component()
per_point = hasattr(wc, 'set_river_width_at_spline_input_key')      # 5.6+
if per_point:
    ls_set_river_profile(r, [800, 1000, 1200, 1400], [300, 300, 400, 400])
print('river pts', sp.get_number_of_spline_points(), sp.get_location_at_spline_point(3, unreal.SplineCoordinateSpace.WORLD),
      'widths', [wc.get_river_width_at_spline_input_key(float(i)) for i in range(4)] if per_point else 'n/a (5.5)')
lake = ls_spawn_water('lake', unreal.Vector(20000, 0, 100), 'SKT_Lake')
ls_set_water_spline(lake, [(19000, -1000, 100), (21000, -1000, 100), (21500, 1000, 100), (19000, 1200, 100)])
print('lake', lake.get_water_body_type(), lake.get_water_spline().get_number_of_spline_points(), lake.get_water_spline().is_closed_loop())
assert sp.get_number_of_spline_points() == 4 and (not per_point or abs(wc.get_river_width_at_spline_input_key(3.0) - 1400) < 1e-3)
assert lake.get_water_spline().is_closed_loop() and len(ls_actors(unreal.WaterZone)) >= 1
-->

Key water settings (`get_water_body_component()` properties): `water_material`, `affects_landscape` (carves terrain
via Landmass brush — GPU), `fixed_water_depth`, `collision_height_offset`, `water_zone_override`;
`WaterBody.set_water_material(m)`, `set_water_waves(asset)`. `WaterSubsystem` (ocean flood height etc.) is a
world subsystem — not reachable through `get_editor_subsystem` or the World object in Python.

### 7. Leave the landscape level (before deleting its folder)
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
- UE Python itself has no create-landscape, add-paint-layer, heightmap-from-file or add-spline call
  (`Landscape.target_layers` and `LandscapeLayerInfoObject.layer_name` are read-only, spline control points can't be
  created or listed) — that is what the helper plugin is for. No sculpt API.
- Spline control point `location` is local to the spline owner (the landscape, or the LandscapeSplineActor in WP).
- `landscape_export_heightmap_to_render_target` **crashes** a headless editor; RT-based imports need a GPU — use the
  helper's file imports instead.
- `editor_apply_spline` with the default `edit_layer_name=None` fails on edit-layer landscapes (all 5.7
  landscapes) — pass the edit layer name (template: `'Layer'`).
- WP landscapes: parent `Landscape` has 0 components; MID parameter setters and per-component reads must loop
  over `LandscapeStreamingProxy` actors. `landscape_material` set on the parent propagates — to loaded tiles only;
  save with `ls_save` (recipe 1f) so the other tiles get it too.
- WP landscapes: the editor loads only the tiles near the view, so sizes from the loaded proxies' bounds, and
  `ULandscapeInfo` edits, cover part of the landscape. The helper loads all tiles first; `get_landscape_extent`
  gives the whole size.
- Line traces also hit water bodies and other meshes — pass ignore lists.
- `spawn_actor_from_class(unreal.Landscape)` → `LandscapePlaceholder`, useless from Python.
- PCG in headless (`-nullrhi`) editors only: after an `AssetImportTask` import or `merge_static_mesh_actors`, PCG components created later in that session never generate (`generated` and `generation_in_progress` stay False; older components keep working). A normal editor (D3D12) is not affected — verified.
- 16-bit non-power-of-two PNGs import as UI textures (`TC_EDITOR_ICON`, sRGB on) — always reset to
  `TC_GRAYSCALE` + sRGB off for height data.
- Water: the project's collision profile should contain `WaterBodyCollision` (log error otherwise; add via
  Project Settings). WaterSubsystem is a world subsystem.
- Deprecated: `EditorLevelLibrary.*` (use EditorActorSubsystem / LevelEditorSubsystem / UnrealEditorSubsystem),
  `LandscapeProxy.change_lod_distance_factor`, `change_component_screen_size_to_use_sub_sections`.
