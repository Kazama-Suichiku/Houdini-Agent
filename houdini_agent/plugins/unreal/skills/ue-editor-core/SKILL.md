---
name: ue-editor-core
description: Unreal Editor Python basics for the ue_* tools — current subsystems vs deprecated libraries, units and axes, actors (find / spawn / transform), components and properties, assets (registry queries, folders, duplicate / rename / save, metadata), levels, and progress for long jobs. Load before writing ue_execute_python code. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE Editor Python — core conventions

Use the dedicated `ue_*` tools first (list/get/spawn/modify/delete actors, assets, import, save, screenshot). Use `ue_execute_python` for anything else, with these recipes. Unsure whether a class or method exists in this engine? `ue_api_search` / `ue_api_describe` query the running editor. Domain skills: `ue-import`, `ue-mesh`, `ue-geometry-script`, `ue-materials`, `ue-landscape`, `ue-pcg`, `ue-world`, `ue-lighting-render`, `ue-sequencer`.

## Rules
- UE's bundled Python has only the standard library and `unreal` — no numpy, PIL or other third-party packages (5.7). Do array / image work in Houdini (it has numpy), write files, and import or read them in UE (`struct` / `array` for binary data).
- Code runs on UE's game thread: the editor freezes while it runs. Split very long work into several calls, and show progress (`ScopedSlowTask`, below).
- Agent tools do not open editor transactions, so their changes are not on the UE undo stack (transactions copy every modified object and kept UE at tens of GB). Do not open `ScopedEditorTransaction` yourself. Call `obj.modify()` before changing an actor or component so the level is marked dirty; transform setters (`set_actor_location` / `_rotation` / `_scale3d`) do not mark it otherwise.
- Units: centimetres, Z up, left-handed. `unreal.Rotator(pitch=, yaw=, roll=)` — always use keywords (positional order is roll, pitch, yaw). Houdini is Y-up metres: position (x, y, z) m → UE (x*100, z*100, y*100) cm for direct transfers (FBX/glTF importers do the conversion themselves — see `ue-import`).
- Asset paths: package path `/Game/Folder/Asset`, object path `/Game/Folder/Asset.Asset`. `/Game` = the project's Content folder; `/Engine` = engine content.
- Saving a never-saved ("Untitled", `/Temp/...`) level opens a Save As dialog and blocks. Create levels with an explicit path (`new_level`) or ask the user to save.

## Current entry points (do not use deprecated ones)

| Task | Use | Deprecated — avoid |
|---|---|---|
| Actors: list / spawn / select / destroy / duplicate | `EditorActorSubsystem` | `EditorLevelLibrary.get_all_level_actors`, `spawn_actor_from_*`, `destroy_actor`… |
| Levels: new / load / save, current level | `LevelEditorSubsystem` | `EditorLevelLibrary.new_level`, `load_level`, `save_current_level`… |
| Editor world, viewport camera | `UnrealEditorSubsystem` | `EditorLevelLibrary.get_editor_world`, `get_level_viewport_camera_info` |
| Assets: load / save / duplicate / rename / delete / folders / metadata | `EditorAssetSubsystem` (or `EditorAssetLibrary`, not deprecated) | — |
| Find assets by class / path | `AssetRegistryHelpers.get_asset_registry()` + `ARFilter` | — |
| Static mesh settings (LOD, Nanite, collision, UV) | `StaticMeshEditorSubsystem` (see `ue-mesh`) | `EditorStaticMeshLibrary` (all deprecated) |
| Create / import assets | `AssetToolsHelpers.get_asset_tools()` (see `ue-import`) | — |
| Layers, data layers | `LayersSubsystem`, `DataLayerEditorSubsystem` (see `ue-world`) | — |

```python
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
LEVELS = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EDITOR = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
ASSETS = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def editor_world():
    """The level currently open in the editor."""
    return EDITOR.get_editor_world()
```
<!-- ue-check:
print(editor_world().get_name(), len(ACTORS.get_all_level_actors()))
-->

## Actors

```python
def wp_load(label=None, cls_name=None):
    """World Partition: load the unloaded actors with this label / class name first — get_all_level_actors() only
    sees actors in loaded cells, so a lookup would miss them (and a get-or-spawn would duplicate them)."""
    try:
        descs = unreal.WorldPartitionBlueprintLibrary.get_actor_descs() or []
    except Exception:
        return
    guids = []
    for d in descs:
        cls = d.get_editor_property("native_class")
        if (label is None or str(d.get_editor_property("label")) == label) and \
                (cls_name is None or (cls is not None and cls.get_name() == cls_name)):
            guids.append(d.get_editor_property("guid"))
    if guids:
        unreal.WorldPartitionBlueprintLibrary.load_actors(guids)


def find_actors(label=None, cls=None, folder=None):
    """Actors in the current level filtered by exact label, class (unreal class or name) and outliner folder prefix.
    In World Partition levels matching actors in unloaded cells are loaded first (wp_load)."""
    if label is not None or cls is not None:
        wp_load(label, cls if isinstance(cls, str) or cls is None else cls.__name__)
    out = []
    for a in ACTORS.get_all_level_actors():
        if label is not None and a.get_actor_label() != label:
            continue
        if cls is not None:
            name = cls if isinstance(cls, str) else cls.__name__
            if a.get_class().get_name() != name and not (not isinstance(cls, str) and isinstance(a, cls)):
                continue
        if folder is not None and not str(a.get_folder_path()).startswith(folder):
            continue
        out.append(a)
    return out


def spawn_mesh_actor(mesh_path, location=(0, 0, 0), yaw=0.0, scale=1.0, label=None, folder=None):
    """Place a static mesh asset in the level. Returns the StaticMeshActor."""
    mesh = ASSETS.load_asset(mesh_path)
    actor = ACTORS.spawn_actor_from_object(mesh, unreal.Vector(*location), unreal.Rotator(pitch=0, yaw=yaw, roll=0))
    actor.set_actor_scale3d(unreal.Vector(scale, scale, scale))
    if label:
        actor.set_actor_label(label)
    if folder:
        actor.set_folder_path(folder)
    return actor


def move_actor(actor, location=None, rotation=None, scale=None):
    """Transform change that marks the level dirty (modify() first)."""
    actor.modify()
    if actor.root_component:
        actor.root_component.modify()
    if location is not None:
        actor.set_actor_location(unreal.Vector(*location), False, True)
    if rotation is not None:
        p, y, r = rotation
        actor.set_actor_rotation(unreal.Rotator(pitch=p, yaw=y, roll=r), True)
    if scale is not None:
        actor.set_actor_scale3d(unreal.Vector(*scale))
```
<!-- ue-check:
a = spawn_mesh_actor("/Engine/BasicShapes/Cube.Cube", (100, 0, 50), yaw=30, label="SK_Cube", folder="SkillTest")
move_actor(a, location=(300, 0, 50), rotation=(0, 90, 0))
hits = find_actors(label="SK_Cube", cls=unreal.StaticMeshActor, folder="SkillTest")
print(len(hits), hits[0].get_actor_location(), hits[0].get_actor_rotation().yaw)
ACTORS.destroy_actors(hits)
-->

### Components and properties
- `actor.get_components_by_class(unreal.StaticMeshComponent)`; `actor.root_component`.
- `obj.get_editor_property("name")` / `obj.set_editor_property("name", value)` — snake_case property names. `set_editor_properties({...})` sets several at once.
- Many "actor" settings live on the root component: `mobility`, `cast_shadow`, light `intensity`, `static_mesh`. If `set_editor_property` says the property is not found on the actor, try `actor.root_component`.
- Enums: `unreal.ComponentMobility.MOVABLE`; structs: construct then set fields (`unreal.Vector(1, 2, 3)`, `unreal.LinearColor(1, 0, 0, 1)`).

```python
def set_mesh_component(actor, **props):
    """Set properties on the actor's first StaticMeshComponent."""
    comp = actor.get_components_by_class(unreal.StaticMeshComponent)[0]
    comp.modify()
    comp.set_editor_properties(props)
    return comp
```
<!-- ue-check:
a = spawn_mesh_actor("/Engine/BasicShapes/Sphere.Sphere", label="SK_Sphere")
c = set_mesh_component(a, mobility=unreal.ComponentMobility.MOVABLE, cast_shadow=False)
print(c.get_editor_property("mobility"), c.get_editor_property("cast_shadow"))
ACTORS.destroy_actor(a)
-->

## Assets

```python
def find_assets(path="/Game", cls=None, recursive=True):
    """Asset data under a path, optionally of one class (an unreal class, e.g. unreal.StaticMesh, unreal.PCGGraph).
    ARFilter fields must be passed to the constructor — they cannot be set afterwards."""
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    kw = {"package_paths": [path], "recursive_paths": recursive}
    if cls is not None:
        module, name = cls.static_class().get_path_name().split(".")    # '/Script/Engine', 'StaticMesh'
        kw["class_paths"] = [unreal.TopLevelAssetPath(module, name)]
    return list(reg.get_assets(unreal.ARFilter(**kw)) or [])


def asset_path(asset_data):
    """'/Game/Folder/Name.Name' from an AssetData."""
    return "%s.%s" % (asset_data.package_name, asset_data.asset_name)


def copy_asset(src, dst_folder, new_name=None, save=True):
    """Duplicate an asset into a folder (created if needed). Returns the new asset."""
    ASSETS.make_directory(dst_folder)
    name = new_name or src.split("/")[-1].split(".")[0]
    obj = ASSETS.duplicate_asset(src, "%s/%s" % (dst_folder, name))
    if save and obj:
        ASSETS.save_loaded_asset(obj)
    return obj
```
<!-- ue-check:
cube = copy_asset("/Engine/BasicShapes/Cube.Cube", "/Game/SkillTest/ue-editor-core", "SM_SkillCube")
ASSETS.set_metadata_tag(cube, "Source", "houdini")
ASSETS.save_loaded_asset(cube)
found = find_assets("/Game/SkillTest", unreal.StaticMesh)
print([asset_path(a) for a in found], ASSETS.get_metadata_tag(cube, "Source"))
ASSETS.rename_asset("/Game/SkillTest/ue-editor-core/SM_SkillCube", "/Game/SkillTest/ue-editor-core/SM_SkillCube2")
print(ASSETS.does_asset_exist("/Game/SkillTest/ue-editor-core/SM_SkillCube2"))
-->

Other asset calls: `ASSETS.list_assets(path, recursive=True)` (paths only), `delete_asset`, `delete_directory`, `rename_directory`, `find_package_referencers_for_asset(path)` (who uses it), `save_directory(path)`. Creating assets of a type: `unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())`.

## Levels

```python
def new_level(path):
    """Create and open an empty level at a package path (no Save As dialog later)."""
    if not LEVELS.new_level(path):
        raise RuntimeError("new_level failed: " + path)
    return editor_world()


def save_level():
    """Save the current level (fails for never-saved Untitled levels — they need new_level or a user Save As)."""
    return LEVELS.save_current_level()
```
<!-- ue-check:
w = new_level("/Game/SkillTest/ue-editor-core/L_SkillTest")
spawn_mesh_actor("/Engine/BasicShapes/Cone.Cone", label="SK_Cone")
print(w.get_path_name(), save_level(), ASSETS.does_asset_exist("/Game/SkillTest/ue-editor-core/L_SkillTest"))
-->

`LEVELS.load_level("/Game/Maps/Forest")` opens another level (unsaved changes in the current one prompt the user). `LEVELS.save_all_dirty_levels()`; to save everything (levels and assets): `unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)`.

## Long jobs: progress and cancel

```python
def for_each_with_progress(items, fn, title="Working"):
    """Run fn(item) over items with an editor progress bar; stops early if the user presses Cancel."""
    done = 0
    with unreal.ScopedSlowTask(len(items), title) as task:
        task.make_dialog(True)
        for it in items:
            if task.should_cancel():
                break
            task.enter_progress_frame(1, "%s %d/%d" % (title, done + 1, len(items)))
            fn(it)
            done += 1
    return done
```
<!-- ue-check:
acc = []
print(for_each_with_progress(list(range(5)), acc.append, "Test"), acc)
-->

## Pitfalls
- `unreal.EditorLevelLibrary` and `unreal.EditorStaticMeshLibrary` still exist but are deprecated; old examples online use them. Prefer the subsystems above.
- **Memory: split heavy work across calls.** UE frees nothing during one `ue_execute_python` call (no garbage collection while Python runs), so importing many meshes (Nanite builds), editing master materials (every change recompiles shaders and re-registers every mesh / foliage instance using them) or rebuilding landscapes in one call piles up memory until UE crashes or the whole machine freezes. Do a few items per call, save between batches, and change a master material once (all edits, then one recompile) instead of edit-save-edit-save. The bridge refuses to start a call when the system is nearly out of memory and interrupts one that gets there; if that happens, save and ask the user to restart UE.
- `get_all_level_actors()` returns actors of the persistent level and loaded sublevels / World Partition cells only (see `ue-world`). Look-ups by label or class must load matching unloaded actors first (`wp_load`), or a "get or spawn" helper creates duplicates.
- Never run debug console commands from Python (`unreal.SystemLibrary.execute_console_command`): `FreezeRendering` left the 5.7 editor in a broken state and the next call crashed it; `debug crash` / `assert` / `hang`, `gpucrash` crash it on purpose. `ue_run_console_command` refuses them. Do not quit the editor yourself either.
- Never delete the level that is open (or its folder): UE crashes. Switch first with `unreal.EditorLoadingAndSavingUtils.new_blank_map(False)` or `LEVELS.load_level(...)`.
- Labels are not unique; names (`get_name()`) are. Look up actors by label + class + folder.
- Do not print huge collections — return `_result` with counts or a short sample.
- `unreal.log` / `log_warning` write to the Output Log; `print` output comes back to the agent.
