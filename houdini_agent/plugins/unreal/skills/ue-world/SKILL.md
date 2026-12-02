---
name: ue-world
description: Large worlds in UE from Python — World Partition levels (create, query actor descriptors without loading, load / unload regions, spatial loading, runtime grids), Data Layers (create, assign actors, editor visibility / loading, runtime state), HLOD layers, Level Instances (reusable level "prefabs"; creating one / a Packed Level Actor from placed actors needs the helper plugin), classic layers and streaming sublevels for non-partitioned levels. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Large worlds: World Partition, Data Layers, Level Instances

Basics (actors, assets, levels, undo): `ue-editor-core`. Terrain: `ue-landscape`. Procedural scattering: `ue-pcg`.

## Rules
- In a World Partition (WP) level only part of the world is loaded in the editor. `EditorActorSubsystem.get_all_level_actors()` returns **loaded** actors only — query everything with actor descriptors (`WorldPartitionBlueprintLibrary.get_actor_descs()`), then load what you need.
- Actors created in this editor session stay loaded until the level is saved and reopened.
- Each WP actor is saved in its own file (One File Per Actor). Save with `LevelEditorSubsystem.save_current_level()` or `EditorLoadingAndSavingUtils.save_dirty_packages(True, True)`.
- Never delete the open level or its folder (UE crashes); switch level first.
- HLOD building, minimap and navigation builds run as commandlets, not from Python (see Limits).

## World Partition levels and actor descriptors

```python
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
LEVELS = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
WP = unreal.WorldPartitionBlueprintLibrary


def new_wp_level(path):
    """Create, save and open an empty World Partition level."""
    if not LEVELS.new_level(path, True):
        raise RuntimeError("new_level failed: " + path)
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def actor_descs(cls_name=None, box=None):
    """Every actor of the WP level, loaded or not, as dicts. box: ((x0, y0, z0), (x1, y1, z1)) in cm."""
    if box is not None:
        descs = WP.get_intersecting_actor_descs(unreal.Box(unreal.Vector(*box[0]), unreal.Vector(*box[1]))) or []
    else:
        descs = WP.get_actor_descs() or []
    out = []
    for d in descs:
        cls = d.get_editor_property("native_class")
        if cls_name and (cls is None or cls.get_name() != cls_name):
            continue
        b = d.get_editor_property("bounds")
        out.append({"guid": d.get_editor_property("guid"), "label": str(d.get_editor_property("label")),
                    "class": cls.get_name() if cls else None,
                    "spatially_loaded": d.get_editor_property("is_spatially_loaded"),
                    "data_layers": [str(p.export_text()) for p in d.get_editor_property("data_layer_assets")],
                    "min": (b.min.x, b.min.y, b.min.z), "max": (b.max.x, b.max.y, b.max.z)})
    return out


def load_region(box, cls_name=None):
    """Load (in the editor) the actors intersecting a box; returns how many were requested."""
    guids = [d["guid"] for d in actor_descs(cls_name, box)]
    WP.load_actors(guids)
    return len(guids)
```
<!-- ue-check:
new_wp_level("/Game/SkillTest/ue-world/L_World")
cube = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
for i in range(4):
    a = ACTORS.spawn_actor_from_object(cube, unreal.Vector(i * 30000, 0, 0))
    a.set_actor_label("SK_Far_%d" % i)
LEVELS.save_current_level()
LEVELS.load_level("/Game/SkillTest/ue-world/L_World")
loaded = lambda: len([a for a in ACTORS.get_all_level_actors() if isinstance(a, unreal.StaticMeshActor)])
print("descs", [(d["label"], d["min"][0]) for d in actor_descs("StaticMeshActor")], "loaded at open", loaded())
print("requested", load_region(((50000, -1000, -1000), (100000, 1000, 1000)), "StaticMeshActor"), "loaded now", loaded())
WP.unload_actors([d["guid"] for d in actor_descs("StaticMeshActor")])
print("after unload", loaded())
-->

- `WP.pin_actors(guids)` / `unpin_actors` keep actors loaded regardless of the loaded region.
- Not spatially loaded (always loaded, e.g. gameplay managers, sky): `actor.set_editor_property("is_spatially_loaded", False)`. Runtime grid (streaming grid name from World Settings): `actor.set_editor_property("runtime_grid", "Foliage")`.
- World extent: `WP.get_editor_world_bounds()` (a `Box`).

## Data Layers

A Data Layer has an asset (`DataLayerAsset`, shared across levels) and an instance in each level's `WorldDataLayers`. Runtime layers can be loaded / activated in game; editor layers only organise work.

```python
DATA_LAYERS = unreal.get_editor_subsystem(unreal.DataLayerEditorSubsystem)
ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
EAS = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def get_or_create_data_layer(name, folder="/Game/DataLayers"):
    """Data layer instance in the current WP level for asset folder/name (asset and instance created if missing)."""
    path = "%s/%s" % (folder, name)
    asset = EAS.load_asset(path) if EAS.does_asset_exist(path) else \
        ASSET_TOOLS.create_asset(name, folder, unreal.DataLayerAsset, unreal.DataLayerFactory())
    existing = DATA_LAYERS.get_data_layer_instances([asset]) or []
    if existing:
        return existing[0]
    params = unreal.DataLayerCreationParameters()
    params.set_editor_property("data_layer_asset", asset)
    return DATA_LAYERS.create_data_layer_instance(params)


def put_in_data_layer(actors, layer):
    """Assign actors to a data layer instance."""
    for a in actors:
        a.modify()
    return DATA_LAYERS.add_actors_to_data_layer(actors, layer)
```
<!-- ue-check:
new_wp_level("/Game/SkillTest/ue-world/L_Layers")
cube = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
trees = [ACTORS.spawn_actor_from_object(cube, unreal.Vector(i * 300, 0, 0)) for i in range(3)]
layer = get_or_create_data_layer("DL_Trees", "/Game/SkillTest/ue-world")
print(put_in_data_layer(trees, layer), len(DATA_LAYERS.get_actors_from_data_layer(layer)))
print(get_or_create_data_layer("DL_Trees", "/Game/SkillTest/ue-world") == layer)
print(DATA_LAYERS.set_data_layer_visibility(layer, False), DATA_LAYERS.set_data_layer_is_loaded_in_editor(layer, True, False))
-->

Other calls: `get_actors_from_data_layer(layer)`, `remove_actors_from_data_layer(actors, layer)`, `set_data_layer_visibility(layer, bool)`, `set_data_layer_is_loaded_in_editor(layer, bool, False)`, `set_data_layer_initial_runtime_state(layer, unreal.DataLayerRuntimeState.ACTIVATED)`, `set_parent_data_layer(child, parent)`, `get_all_data_layers()`. Layer type (runtime / editor) is the asset's `data_layer_type` property: set it before adding actors.

## HLOD layers
HLODs replace distant cells with merged / instanced / simplified proxies. Create a layer asset, configure it, and assign it to actors (or set it as the default in World Settings):

```python
def create_hlod_layer(name, folder, layer_type=unreal.HLODLayerType.INSTANCING, cell_size=25600, loading_range=76800.0):
    """HLOD layer asset (types: INSTANCING, MESH_MERGE, MESH_SIMPLIFY, MESH_APPROXIMATE)."""
    h = ASSET_TOOLS.create_asset(name, folder, unreal.HLODLayer, unreal.HLODLayerFactory())
    h.set_editor_property("layer_type", layer_type)
    h.set_editor_property("cell_size", cell_size)
    h.set_editor_property("loading_range", loading_range)
    EAS.save_loaded_asset(h)
    return h


def assign_hlod_layer(actors, hlod_layer):
    for a in actors:
        a.modify()
        a.set_editor_property("hlod_layer", hlod_layer)
```
<!-- ue-check:
new_wp_level("/Game/SkillTest/ue-world/L_HLOD")
h = create_hlod_layer("HLOD_Rocks", "/Game/SkillTest/ue-world", unreal.HLODLayerType.MESH_MERGE, 51200)
a = ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cube.Cube"), unreal.Vector(0, 0, 0))
assign_hlod_layer([a], h)
print(h.get_editor_property("layer_type"), h.get_editor_property("cell_size"), a.get_editor_property("hlod_layer").get_name())
-->

## Level Instances (level "prefabs")

Build a group of actors once as its own level, then place it many times. Editing the source level updates every instance.

```python
def place_level_instance(level_path, location=(0, 0, 0), yaw=0.0, label=None):
    """Place a LevelInstance actor that shows an existing level asset."""
    li = ACTORS.spawn_actor_from_class(unreal.LevelInstance, unreal.Vector(*location),
                                       unreal.Rotator(pitch=0, yaw=yaw, roll=0))
    li.set_world_asset(unreal.load_asset(level_path))
    li.load_level_instance()
    if label:
        li.set_actor_label(label)
    return li
```
<!-- ue-check:
LEVELS.new_level("/Game/SkillTest/ue-world/L_Prefab", False)
ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cone.Cone"), unreal.Vector(0, 0, 0))
LEVELS.save_current_level()
new_wp_level("/Game/SkillTest/ue-world/L_Town")
lis = [place_level_instance("/Game/SkillTest/ue-world/L_Prefab", (i * 1000, 0, 0), 45 * i, "Prefab_%d" % i) for i in range(3)]
print([(l.get_actor_label(), l.get_world_asset().get_name()) for l in lis])
-->

Turning placed actors into a level instance ("Create Level Instance" / "Create Packed Level Actor") is not in the Python API, and the editor command always opens a Save As dialog. The Houdini Agent helper plugin does it without a dialog: `unreal.HoudiniAgentEditorLibrary.create_level_instance(actors, level_path, packed, pivot_actor)`.
- The actors move into a new level asset `level_path` (must not exist), which is saved; the current level is left dirty — save it.
- `packed=True` makes a Packed Level Actor: static meshes merged into instanced static meshes, in a Blueprint `BPP_<level>` next to the level (also must not exist).
- The pivot is the bottom centre of the actors' bounds, or `pivot_actor`'s location. Actors keep their world positions.
- It clears the undo history. In WP levels the instance's contents load on the next editor tick (read them in a later call).
- On failure it returns None; `unreal.HoudiniAgentLandscapeLibrary.get_last_error()` says why.

```python
def make_level_instance(actors, level_path, packed=False, pivot_actor=None):
    """Turn placed actors into a LevelInstance (or a Packed Level Actor) — helper plugin."""
    E = getattr(unreal, 'HoudiniAgentEditorLibrary', None)
    if E is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch")')
    li = E.create_level_instance(actors, level_path, packed, pivot_actor)
    if li is None:
        raise RuntimeError('create_level_instance: ' + unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    return li
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentEditorLibrary', None):
    new_wp_level("/Game/SkillTest/ue-world/L_MakeLI")
    cubes = [ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cube.Cube"), unreal.Vector(2000 + i * 300, 0, 50)) for i in range(2)]
    li = make_level_instance(cubes, "/Game/SkillTest/ue-world/LI_Cubes")
    cone = ACTORS.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cone.Cone"), unreal.Vector(5000, 0, 50))
    pla = make_level_instance([cone], "/Game/SkillTest/ue-world/LI_Cone", packed=True)
    print(li.get_actor_label(), li.get_actor_location(), pla.get_class().get_name(),
          [c.get_instance_count() for c in pla.get_components_by_class(unreal.InstancedStaticMeshComponent)])
    assert abs(li.get_actor_location().x - 2150) < 1 and abs(li.get_actor_location().z) < 1
    assert pla.get_class().get_name() == 'BPP_LI_Cone_C'
    assert sum(c.get_instance_count() for c in pla.get_components_by_class(unreal.InstancedStaticMeshComponent)) == 1
    try:
        make_level_instance([ACTORS.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0))], "/Game/SkillTest/ue-world/LI_Cubes")
        raise AssertionError('existing level path accepted')
    except RuntimeError as e:
        print('existing ->', e)
-->
<!-- ue-wait: 2 -->

The actors shown by a loaded level instance live in its own level; `get_all_level_actors()` does not list them.

```python
def level_instance_actors(li, cls=unreal.Actor):
    """Actors inside a loaded LevelInstance (world positions), e.g. to check what it contains."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    name = li.get_world_asset().get_name()
    return [a for a in unreal.GameplayStatics.get_all_actors_of_class(world, cls)
            if a.get_level().get_outer().get_name() == name]
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentEditorLibrary', None):
    li = [a for a in ACTORS.get_all_level_actors() if a.get_actor_label() == 'LI_Cubes'][0]
    xs = sorted(round(a.get_actor_location().x) for a in level_instance_actors(li, unreal.StaticMeshActor))
    print('inside LI_Cubes', xs)
    assert xs == [2000, 2300]
-->

## Non-partitioned levels: layers and sublevels
- Classic layers (outliner organisation, both level types): `LAYERS = unreal.get_editor_subsystem(unreal.LayersSubsystem)`; `LAYERS.create_layer("Rocks")`, `LAYERS.add_actors_to_layer(actors, "Rocks")`, `LAYERS.set_layer_visibility("Rocks", False)`, `LAYERS.get_actors_from_layer("Rocks")`.
- Streaming sublevels (not in WP levels): `unreal.EditorLevelUtils.add_level_to_world(world, "/Game/Maps/Sub_A", unreal.LevelStreamingDynamic)`, `create_new_streaming_level(unreal.LevelStreamingDynamic, path, False)`, `move_actors_to_level(actors, level_streaming)`, `make_level_current(level_streaming)`, `set_level_visibility(level, bool, False)`.

## Limits
- Building HLODs / minimap / navigation for WP is a commandlet run outside the editor, e.g. `UnrealEditor-Cmd.exe <Project>.uproject <MapPath> -run=WorldPartitionBuilderCommandlet -Builder=WorldPartitionHLODsBuilder -AllowCommandletRendering`. Tell the user to run it; it needs the level saved and the editor that has it open closed.
- Converting a classic level to WP is the `WorldPartitionConvertCommandlet` / the editor's Convert Level tool; no Python call.
- Runtime grids themselves are defined in World Settings → World Partition Setup (not scriptable reliably); actors only reference a grid by name.
