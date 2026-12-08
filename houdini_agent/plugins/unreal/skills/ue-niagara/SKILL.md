---
name: ue-niagara
description: "Niagara VFX and basic audio placement from UE editor Python — find systems in the asset registry, place NiagaraActors (synchronous activation), list a system's user parameters (names, types, current values), set them per actor with type checking (float/int/bool/vectors/color/quat, static mesh and texture data interfaces), what persists in the level, push Houdini point sets into array user parameters, spawn one effect per point, attach to sockets, read simulated particles back through a sim cache, duplicate/create system assets; with the helper plugin: a system's user parameters and typed overrides, and authoring — add / remove emitters, add / remove / disable modules in any stage, set module inputs (constants, links to parameters, dynamic inputs), renderers and their properties, compile with error messages; plus wav import, AmbientSound with attenuation and MetaSound checks. Verified on UE 5.7."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Niagara and audio from Python

## When to use / prerequisites
- Place and configure existing Niagara systems in a level, drive their **user parameters** (`User.*`), feed Houdini
  points into an effect, place ambient sounds. Load `ue-editor-core` first (actors, undo, asset tools).
- Plain Python can **not author** Niagara content (emitters, modules, the stack). The Houdini Agent helper plugin
  (`unreal.HoudiniAgentNiagaraLibrary`) can: build a system from emitter templates, add / remove / disable modules, set
  module inputs, edit renderers and compile (recipe 9b); list the stack's issues and apply their fixes (recipe 9c); and
  list / edit a system's user parameters and typed (enum / object) overrides on placed components (recipe 3b).
- Engine content: `/Niagara/DefaultAssets/Templates/Systems/*` (`SimpleExplosion`, `FountainLightweight`, `RadialBurst`,
  `DirectionalBurst`, ...), `/Niagara/VectorFields/VectorFieldVisualizationSystem` (bool/float/vector/quat user params).
  Plugin **ClonerEffector** (Cloners and Effectors) adds `/ClonerEffector/Systems/NS_Cloner*` with many user params incl.
  array, static-mesh and texture data interfaces (`NS_ClonerFreePlacement` has `User.SpawnPositions`, an array of
  vectors).
- **Headless (`-nullrhi`) editors: spawning a `NiagaraActor` crashes the editor** (integer divide by zero) and
  `spawn_system_at_location` returns None. Asset-side work (find systems, parameter names, duplicate, audio) works.
  `niagara_spawn` refuses to run there (`rendering_available()`).

## Entry points
| Need | API |
|---|---|
| Find systems | `AssetRegistry.get_assets_by_class(TopLevelAssetPath('/Script/Niagara','NiagaraSystem'), True)`; tags `NumEmitters`, `HasGPUEmitter`, `TemplateAssetDescription` |
| Place | `EditorActorSubsystem.spawn_actor_from_class(unreal.NiagaraActor, loc)` → `actor.niagara_component.set_asset(system)` |
| Run state | `comp.activate(True)`, `deactivate()`, `is_active()`, `reset_system()`, `reinitialize_system()`, `set_paused`, `advance_simulation(n, dt)` |
| Value params | `comp.set_variable_float/int/bool/vec2/vec3/vec4/linear_color/quat/position/matrix(name, v)`; getters `get_variable_*` → `(value, is_valid)` |
| Object params | `comp.set_variable_static_mesh / texture / material / object / actor` (write a generic-object override; see Pitfalls) |
| Data-interface params | `unreal.NiagaraFunctionLibrary.override_system_user_variable_static_mesh`, `set_texture_object`; `comp.get_data_interface(name)` |
| Array params | `unreal.NiagaraDataInterfaceArrayFunctionLibrary.set_niagara_array_<float/vector/position/color/quat/int32/bool/...>(comp, name, list)` and `get_niagara_array_*` |
| User parameters on the asset / typed overrides (helper) | `HoudiniAgentNiagaraLibrary.get_user_parameters / set_user_parameter_default / add_user_parameter / remove_user_parameter / set_component_parameter / get_component_parameter` |
| Author emitters / modules / renderers (helper) | `HoudiniAgentNiagaraLibrary.get_emitters / add_emitter / remove_emitter / set_emitter_enabled / rename_emitter / get_modules / add_module / remove_module / set_module_enabled / get_module_inputs / set_module_input / get_renderers / add_renderer / remove_renderer / set_renderer_property / get_renderer_property / compile_system` |
| Stack issues (warnings / errors) and their one-click fixes (helper) | `HoudiniAgentNiagaraLibrary.get_stack_issues / apply_stack_issue_fix` (recipe 9c) |
| Spawn helpers | `NiagaraFunctionLibrary.spawn_system_at_location(world, system, loc, ...)`, `spawn_system_attached(system, comp, socket, ...)` (components NOT saved with the level) |
| Particle readback | `NiagaraSimCacheFunctionLibrary.create_niagara_sim_cache(world)` + `capture_niagara_sim_cache_immediate(...)` → `NiagaraSimCache.read_position_attribute(...)` |
| Audio | `AssetImportTask` (.wav → `SoundWave`), `SoundAttenuationFactory`, `AmbientSound.audio_component.set_sound`, `MetaSoundSourceFactory` |

## Recipes

### 1. Find systems
```python
NIAGARA_SYSTEM_CLASS = unreal.TopLevelAssetPath('/Script/Niagara', 'NiagaraSystem')


def rendering_available():
    """False in a headless (-nullrhi) editor."""
    return '-nullrhi' not in unreal.SystemLibrary.get_command_line().lower()


def niagara_find_systems(contains='', path_prefix=''):
    """[(object_path, num_emitters, has_gpu_emitter, description)] of all NiagaraSystem assets (engine, plugins, project)."""
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    tag = unreal.AssetRegistryHelpers.get_tag_value
    out = []
    for a in ar.get_assets_by_class(NIAGARA_SYSTEM_CLASS, True):
        p = str(a.package_name)
        if p.startswith(path_prefix) and contains.lower() in p.lower():
            out.append(('%s.%s' % (p, a.asset_name), int(tag(a, 'NumEmitters') or 0),
                        tag(a, 'HasGPUEmitter') == 'True', str(tag(a, 'TemplateAssetDescription') or '')))
    return sorted(out)
```
<!-- ue-check:
for s in niagara_find_systems(path_prefix='/Niagara/DefaultAssets/Templates'):
    print(s[0], s[1], s[2], s[3][:50])
print('cloner systems', len(niagara_find_systems(path_prefix='/ClonerEffector')))
assert any(s[0].endswith('SimpleExplosion.SimpleExplosion') and s[1] == 3 for s in niagara_find_systems('explosion'))
-->

### 2. Place an effect and control it
A system loads/compiles asynchronously the first time it is used: `activate()` in the same Python call is silently
dropped (`is_active()` stays False). Setting `wait_for_compilation_on_activate = True` before `set_asset` makes the
activation wait for it, so the effect is active on return.

```python
def niagara_spawn(system, location, label=None, rotation=None, folder='FX', activate=True):
    """NiagaraActor with `system` (asset or path). Returns (actor, NiagaraComponent), active on return."""
    if not rendering_available():
        raise RuntimeError('a NiagaraActor crashes a headless (-nullrhi) editor: restart UE with rendering')
    if isinstance(system, str):
        system = unreal.load_asset(system)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    a = eas.spawn_actor_from_class(unreal.NiagaraActor, location, rotation or unreal.Rotator(0, 0, 0))
    if label:
        a.set_actor_label(label)
    a.set_folder_path(folder)
    c = a.niagara_component
    c.set_editor_property('wait_for_compilation_on_activate', True)
    c.set_editor_property('auto_activate', activate)   # before set_asset (which activates auto-activate components);
    c.set_asset(system)                                # set_auto_activate() is ignored on a registered component
    if activate:
        c.activate(True)
    return a, c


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


def niagara_find(label):
    """NiagaraComponent of the level actor with this label (None if absent; World Partition: loads it if unloaded)."""
    wp_load(label)
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if a.get_actor_label() == label:
            return a.get_component_by_class(unreal.NiagaraComponent)
    return None


def niagara_restart(comp):
    """Restart from t=0 (e.g. replay a burst after changing parameters)."""
    comp.reset_system()
    comp.activate(True)


def niagara_stop(comp, flush_seconds=0.0):
    """deactivate() only stops spawning: is_active() stays True until live particles die. flush_seconds > 0
    simulates that long (30 fps) so the effect finishes now."""
    comp.deactivate()
    if flush_seconds > 0:
        comp.advance_simulation(int(flush_seconds * 30), 1.0 / 30)
    return comp.is_active()
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    a, c = niagara_spawn('/Niagara/DefaultAssets/Templates/Systems/SimpleExplosion', unreal.Vector(0, 0, 100), 'SKT_Explosion')
    print('active', c.is_active(), 'asset', c.get_asset().get_name(), 'folder', a.get_folder_path())
    assert c.is_active() and niagara_find('SKT_Explosion') == c
    print('after deactivate', niagara_stop(c), '| after 3 s flush', niagara_stop(c, 3.0))
    assert not c.is_active()
    niagara_restart(c); print('after restart', c.is_active())
    a2, c2 = niagara_spawn('/Niagara/DefaultAssets/Templates/Systems/RadialBurst', unreal.Vector(500, 0, 100), 'SKT_Idle', activate=False)
    print('idle', c2.is_active(), c2.get_editor_property('auto_activate'))
    assert c.is_active() and not c2.is_active() and not c2.get_editor_property('auto_activate')
-->

### 3. User parameters: list and set
There is no Python API that lists a system's user parameters. With the helper plugin `niagara_user_parameters` asks
it (exact types and values, UE 5.5+). Without it, `niagara_user_parameter_names` reads them from a T3D export of the
asset (0.1–7 MB temp file) and types are probed with the component getters (`get_variable_*`, UE 5.6+). `type_index` is the
session's Niagara type id: parameters with equal indices have the same type (used to recognise `False` bools, see
Pitfalls). Names work with or without the `User.` prefix.

The setters **never fail**: an unknown name or a wrong type silently adds a *new* parameter that nothing reads (setting
`User.MeshNum` (int) with `set_variable_float` creates a second, float `User.MeshNum`). `niagara_set_params` validates
against the listed types first.

```python
import os as _ng_os
import re as _ng_re

NIAGARA_GETTERS = ('float', 'int', 'vec2', 'vec3', 'vec4', 'color', 'quat', 'position', 'matrix')


def _ng_t3d(obj, selected_world=False):
    """T3D export text of an asset, or of the selected actors when obj is a world and selected_world=True."""
    fn = _ng_os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), 'ng_export.t3d')
    t = unreal.AssetExportTask()
    t.object, t.filename, t.automated, t.prompt, t.replace_identical = obj, fn, True, False, True
    t.selected = selected_world
    if not unreal.Exporter.run_asset_export_task(t):
        raise RuntimeError('T3D export failed: %s' % list(t.errors))
    with open(fn, 'rb') as f:
        b = f.read()
    _ng_os.remove(fn)
    return b.decode('utf-16') if b[:2] == b'\xff\xfe' else b.decode('utf-8', 'replace')


def niagara_user_parameter_names(system):
    """{'User.Name': type_index} of a NiagaraSystem asset's user parameters (incl. data interfaces)."""
    m = _ng_re.search(r'^\s*ExposedParameters=(.*)$', _ng_t3d(system), _ng_re.M)    # first match = the system's store
    if not m:
        return {}
    return {n: int(i) for n, i in _ng_re.findall(r'Offset=\d+,Name="([^"]+)",TypeDefHandle=\(RegisteredTypeIndex=(\d+)\)', m.group(1))}


_NG_HELPER_TYPES = {'NiagaraFloat': 'float', 'NiagaraInt32': 'int', 'NiagaraBool': 'bool', 'Vector2f': 'vec2',
                    'Vector3f': 'vec3', 'Vector4f': 'vec4', 'LinearColor': 'color', 'Quat4f': 'quat',
                    'NiagaraPosition': 'position', 'Matrix44f': 'matrix'}


def _ng_params_from_helper(comp, lib):
    out = {}
    for line in lib.get_user_parameters(comp.get_asset()):
        name, rest = line.split(': ', 1)
        t = rest.split(' = ', 1)[0]
        full = 'User.' + name
        if t.startswith('NiagaraDataInterface'):
            out[full] = ('di:' + t, comp.get_data_interface(full), None)
            continue
        kind = _NG_HELPER_TYPES.get(t, 'other')
        v = lib.get_component_parameter(comp, name)
        v = float(v) if kind == 'float' else int(v) if kind == 'int' else (v == 'true') if kind == 'bool' else v
        out[full] = (kind, v, None)
    return out


def niagara_user_parameters(comp):
    """{'User.Name': (type, value, type_index)} for comp's system; values include this component's overrides.
    type: 'float' 'int' 'bool' 'vec2' 'vec3' 'vec4' 'color' 'quat' 'position' 'matrix', 'di:<DataInterfaceClass>'
    (value = the component's data interface object) or 'other' (enum, UObject param such as a mesh/texture).
    With the helper plugin: exact types, values as numbers / bools / UE text, type_index None. Without it (5.6+ only):
    types probed with the component getters."""
    lib = getattr(unreal, 'HoudiniAgentNiagaraLibrary', None)
    if lib is not None:
        return _ng_params_from_helper(comp, lib)
    out = {}
    for n, idx in niagara_user_parameter_names(comp.get_asset()).items():
        if comp.get_variable_bool(n) is not None:             # only True bools are detectable this way
            out[n] = ('bool', True, idx)
            continue
        for g in NIAGARA_GETTERS:
            v, ok = getattr(comp, 'get_variable_' + g)(n)
            if ok:
                out[n] = (g, v, idx)
                break
        else:
            di = comp.get_data_interface(n)
            out[n] = ('di:' + di.get_class().get_name(), di, idx) if di else ('other', None, idx)
    bool_idx = {i for t, _v, i in out.values() if t == 'bool'}
    for n, (t, v, i) in list(out.items()):
        if t == 'other' and i in bool_idx:
            out[n] = ('bool', False, i)
    return out


_NG_ARRAY_SETTERS = {'Float': 'float', 'Float2': 'vector2d', 'Float3': 'vector', 'Float4': 'vector4',
                     'Position': 'position', 'Color': 'color', 'Quat': 'quat', 'Int32': 'int32', 'Bool': 'bool',
                     'Matrix': 'matrix', 'UInt8': 'u_int8'}


def niagara_set_params(comp, values, params=None):
    """Set user parameters on a component, type-checked. values: {'Name' or 'User.Name': value}.
    Value params -> set_variable_*; static mesh / texture data interfaces -> NiagaraFunctionLibrary overrides;
    array data interfaces -> list values; 'other' params accept only a bool (a False bool). Enum and typed object
    params raise TypeError (not settable from Python, see Pitfalls).
    params: result of niagara_user_parameters(comp) to avoid re-reading it."""
    params = params or niagara_user_parameters(comp)
    L = unreal.NiagaraDataInterfaceArrayFunctionLibrary
    for name, v in values.items():
        full = name if name.startswith('User.') else 'User.' + name
        if full not in params:
            raise KeyError('%s has no user parameter %s; has %s' % (comp.get_asset().get_name(), full, sorted(params)))
        t = params[full][0]
        if t == 'color' and isinstance(v, (tuple, list)):
            v = unreal.LinearColor(*v)
        elif t in ('vec3', 'position') and isinstance(v, (tuple, list)):
            v = unreal.Vector(*v)
        if t == 'bool' or (t == 'other' and isinstance(v, bool)):
            comp.set_variable_bool(full, bool(v))
        elif t == 'color':
            comp.set_variable_linear_color(full, v)
        elif t in NIAGARA_GETTERS and not isinstance(v, (bool, unreal.Object)):
            getattr(comp, 'set_variable_' + t)(full, v)
        elif t == 'di:NiagaraDataInterfaceStaticMesh':
            unreal.NiagaraFunctionLibrary.override_system_user_variable_static_mesh(comp, full, v)
        elif t == 'di:NiagaraDataInterfaceTexture':
            unreal.NiagaraFunctionLibrary.set_texture_object(comp, full, v)
        elif t.startswith('di:NiagaraDataInterfaceArray') and t[28:] in _NG_ARRAY_SETTERS:
            getattr(L, 'set_niagara_array_' + _NG_ARRAY_SETTERS[t[28:]])(comp, full, list(v))
        else:
            raise TypeError('%s is %s: not settable from Python with %r' % (full, t, type(v).__name__))
```
<!-- ue-check:
print('user params', sorted(niagara_user_parameter_names(unreal.load_asset('/Niagara/VectorFields/VectorFieldVisualizationSystem'))))
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    a, c = niagara_spawn('/Niagara/VectorFields/VectorFieldVisualizationSystem', unreal.Vector(0, 1000, 100), 'SKT_VField')
    p = niagara_user_parameters(c)
    for n, (t, v, i) in sorted(p.items()):
        print(n, t, i, str(v)[:50])
    assert p['User.FieldIntensity'][0] == 'float' and p['User.FieldApplyFalloff'][0] == 'bool' and p['User.FieldRotation'][0] == 'quat'
    niagara_set_params(c, {'FieldIntensity': 2.5, 'User.FieldLocation': (0, 0, 300), 'FieldApplyFalloff': False}, p)
    p_after = niagara_user_parameters(c)
    print('set ->', {k: p_after[k][1] for k in ('User.FieldIntensity', 'User.FieldLocation', 'User.FieldApplyFalloff')})
    assert p_after['User.FieldIntensity'][1] == 2.5 and p_after['User.FieldApplyFalloff'][:2] == ('bool', False)
    if hasattr(c, 'get_variable_vec3'):                                    # 5.6+
        assert c.get_variable_float('User.FieldIntensity') == (2.5, True) and c.get_variable_vec3('User.FieldLocation')[0].z == 300
    for bad in ({'FieldIntensty': 1.0}, {'VectorField': 1.0}):
        try:
            niagara_set_params(c, bad, p); raise AssertionError('accepted %s' % bad)
        except (KeyError, TypeError) as e:
            print('rejected:', str(e)[:90])
    a2, c2 = niagara_spawn('/ClonerEffector/Systems/NS_ClonerSampleMesh', unreal.Vector(0, 1500, 100), 'SKT_Cloner')
    p2 = niagara_user_parameters(c2)
    print({k: p2[k][0] for k in ('User.MeshNum', 'User.EffectorDefaultColor', 'User.SampleMeshStatic', 'User.SampleMeshAsset', 'User.MeshRenderMode')})
    cube = unreal.load_asset('/Engine/BasicShapes/Cube')
    niagara_set_params(c2, {'MeshNum': 2, 'EffectorDefaultColor': (1, 0, 0, 1), 'SampleMeshStatic': cube}, p2)
    try:
        niagara_set_params(c2, {'SampleMeshAsset': cube}, p2); raise AssertionError('typed object param accepted')
    except TypeError as e:
        print('rejected:', e)
    print('int', niagara_user_parameters(c2)['User.MeshNum'][1], 'color', niagara_user_parameters(c2)['User.EffectorDefaultColor'][1])
    print('di mesh', c2.get_data_interface('User.SampleMeshStatic').get_editor_property('default_mesh').get_name())
    assert niagara_user_parameters(c2)['User.MeshNum'][1] == 2 and c2.get_data_interface('User.SampleMeshStatic').get_editor_property('default_mesh') == cube
-->

### 3b. Edit a system's user parameters, typed overrides (helper)
`get_user_parameters(system)` lists `Name: Type = value` (no `User.` prefix; types like `NiagaraFloat`, `Vector3f`,
`LinearColor`, an enum name, `Object`, a data interface class). `set_user_parameter_default` / `add_user_parameter`
change the **asset** (duplicate engine content first); `set_component_parameter` overrides one placed component with
the parameter's own type — the only way to set **enum** and **typed object** parameters. Values are text: `'2.5'`,
`'7'`, `'true'`, `'(X=1,Y=2,Z=3)'`, `'(R=1,G=0,B=0,A=1)'`, an enum entry (`'World'`), an asset path. Add types: `float`,
`int`, `bool`, `vector2`, `vector`, `vector4`, `color`, `position`, `quat`, `object`, `enum:/Script/Module.EnumName`.
Data-interface parameters are listed but not edited here (recipes 3 / 5). Errors: False + `get_last_error()`.

```python
def niagara_helper():
    lib = getattr(unreal, 'HoudiniAgentNiagaraLibrary', None)
    if lib is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch")')
    return lib


def niagara_asset_params(system):
    """{name: (type, value text)} of the user parameters of a system asset (helper)."""
    out = {}
    for line in niagara_helper().get_user_parameters(system):
        name, rest = line.split(': ', 1)
        t, v = rest.split(' = ', 1)
        out[name] = (t, v)
    return out


def niagara_set_asset_param(system, name, value, add_type=None):
    """Set a user parameter default on the asset; add_type ('float', 'color', 'enum:...') adds it when missing."""
    lib = niagara_helper()
    if add_type and name not in niagara_asset_params(system):
        ok = lib.add_user_parameter(system, name, add_type, str(value))
    else:
        ok = lib.set_user_parameter_default(system, name, str(value))
    if not ok:
        raise RuntimeError('niagara %s: %s' % (name, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))


def niagara_override(comp, name, value):
    """Typed override on a placed component (enum entry names, object paths, numbers, structs)."""
    if not niagara_helper().set_component_parameter(comp, name, str(value)):
        raise RuntimeError('niagara override %s: %s' % (name, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))
    return niagara_helper().get_component_parameter(comp, name)
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentNiagaraLibrary', None):
    s = unreal.EditorAssetLibrary.duplicate_asset('/Niagara/VectorFields/VectorFieldVisualizationSystem', '/Game/SkillTest/ue-niagara/NS_Params')
    print(niagara_asset_params(s)['FieldCoordinates'], niagara_asset_params(s)['FieldIntensity'])
    niagara_set_asset_param(s, 'FieldIntensity', 3.5)
    niagara_set_asset_param(s, 'Tint', '(R=1,G=0,B=0,A=1)', add_type='color')
    niagara_set_asset_param(s, 'Space', 'Local', add_type='enum:/Script/Niagara.ENiagaraCoordinateSpace')
    try:
        niagara_set_asset_param(s, 'FieldIntensity', 'abc')
        raise AssertionError('bad value accepted')
    except RuntimeError as e:
        print('bad ->', e)
    ps = niagara_asset_params(s)
    print({k: ps[k] for k in ('FieldIntensity', 'Tint', 'Space')})
    assert ps['FieldIntensity'] == ('NiagaraFloat', '3.5') and ps['Space'][1] == 'Local' and ps['Tint'][0] == 'LinearColor'
    unreal.EditorAssetLibrary.save_loaded_asset(s)
    if rendering_available():
        a, c = niagara_spawn('/Game/SkillTest/ue-niagara/NS_Params', unreal.Vector(0, -3000, 100), 'SKT_Typed')
        print('override', niagara_override(c, 'FieldCoordinates', 'World'), niagara_override(c, 'Space', 'World'))
        assert niagara_override(c, 'FieldCoordinates', 'World') == 'World'
-->

### 4. What is saved with the level
Overrides set on a placed component are stored in its `instance_parameter_overrides` (saved with the level) for:
value setters (`set_variable_float/int/bool/vec*/linear_color/quat/...`) and the array library
(`set_niagara_array_*`) — verified by save + reload. **Not saved**: data-interface overrides made
through `NiagaraFunctionLibrary` (`override_system_user_variable_static_mesh`, `set_texture_object`); they act on the
running instance only and are gone after reloading the level (re-apply them, or use an object/array parameter).
`niagara_saved_overrides` shows the stored overrides (name, type index, value text) via a T3D export of the actor; a
type index different from the system parameter's means a wrong-typed setter created a dead parameter.

```python
def niagara_saved_overrides(actor):
    """[(name, type_index, value_text)] of the per-instance overrides that are saved with the level."""
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    sel = eas.get_selected_level_actors()
    eas.set_selected_level_actors([actor])
    try:
        txt = _ng_t3d(unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(), True)
    finally:
        eas.set_selected_level_actors(sel)
    m = _ng_re.search(r'^\s*InstanceParameterOverrides=(.*)$', txt, _ng_re.M)
    if not m:
        return []
    return [(n, int(i), v) for n, i, v in _ng_re.findall(
        r'\(\(Name="([^"]+)",TypeDefHandle=\(RegisteredTypeIndex=(\d+)\)\), \((.*?),CurrentMode=\w+\)\)', m.group(1))]
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    c2 = niagara_find('SKT_Cloner')
    ov = niagara_saved_overrides(c2.get_owner())
    for o in ov:
        print(o[0], o[1], o[2][:60])
    names = [o[0] for o in ov]
    assert 'User.MeshNum' in names and 'User.EffectorDefaultColor' in names and 'User.SampleMeshStatic' not in names
    p2 = niagara_user_parameter_names(c2.get_asset())
    c2.set_variable_float('User.MeshNum', 3.0)       # wrong type on purpose
    c2.set_variable_static_mesh('User.SampleMeshAsset', unreal.load_asset('/Engine/BasicShapes/Cube'))   # typed object param
    bad = [(o[0], o[1], p2[o[0]]) for o in niagara_saved_overrides(c2.get_owner()) if o[0] in p2 and o[1] != p2[o[0]]]
    print('type mismatches (name, override type, parameter type)', bad)
    assert sorted(b[0] for b in bad) == ['User.MeshNum', 'User.SampleMeshAsset'], bad
-->

### 5. Houdini points → one system (array user parameter)
The scalable route (thousands of points, one component): the effect reads an **array data interface** user parameter
(Array Float3 / Position / Float / Color ...) — e.g. built with the `/Niagara/Modules/Arrays` / `DynamicInputs/Arrays`
scripts, or `NS_ClonerFreePlacement`'s `User.SpawnPositions` — and Python fills it. The data is saved with the level
(recipe 4). Houdini side: export `P` already in UE cm / Z-up plus per-point attributes as JSON (see
`game-engine-export`). Position arrays (`NiagaraDataInterfaceArrayPosition`) use `set_niagara_array_position`, Float3
arrays `set_niagara_array_vector`.

```python
def niagara_points_json(path):
    """Houdini JSON [{"p":[x,y,z] cm, "yaw": deg, "s": scale}] -> (positions [Vector], yaws [float], scales [float])."""
    import json
    with open(path, encoding='utf-8') as f:
        rows = json.load(f)
    return ([unreal.Vector(*r['p']) for r in rows], [float(r.get('yaw', 0.0)) for r in rows],
            [float(r.get('s', 1.0)) for r in rows])


def niagara_set_points(comp, param, positions, restart=True):
    """Fill an array user parameter with positions (setter chosen from the parameter type) and restart the effect."""
    full = param if param.startswith('User.') else 'User.' + param
    t = niagara_user_parameters(comp)[full][0]
    L = unreal.NiagaraDataInterfaceArrayFunctionLibrary
    if t == 'di:NiagaraDataInterfaceArrayPosition':
        L.set_niagara_array_position(comp, full, positions)
    elif t == 'di:NiagaraDataInterfaceArrayFloat3':
        L.set_niagara_array_vector(comp, full, positions)
    else:
        raise TypeError('%s is %s, expected an array of positions/vectors' % (full, t))
    if restart:
        comp.reinitialize_system()
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    pos, yaws, scales = niagara_points_json(FIXTURES + '/points.json')
    sysp = '/ClonerEffector/Systems/NS_ClonerFreePlacement'
    if not unreal.EditorAssetLibrary.does_asset_exist(sysp):      # 5.5 ships no FreePlacement cloner
        sysp = '/ClonerEffector/Systems/NS_ClonerGrid'
    a, c = niagara_spawn(sysp, unreal.Vector(0, 0, 0), 'SKT_HoudiniPoints')
    L = unreal.NiagaraDataInterfaceArrayFunctionLibrary
    L.set_niagara_array_float(c, 'User.CollisionRadii', scales)
    floats = L.get_niagara_array_float(c, 'User.CollisionRadii')
    print('floats', len(floats), floats[3])
    assert len(floats) == 25 and abs(floats[3] - scales[3]) < 1e-4
    if 'User.SpawnPositions' in niagara_user_parameters(c):     # 5.7 cloner (5.5's has no position array)
        niagara_set_points(c, 'SpawnPositions', pos)
        back = L.get_niagara_array_vector(c, 'User.SpawnPositions')
        print('stored', len(back), back[7])
        assert len(back) == 25 and back[7] == pos[7]
        assert 'User.SpawnPositions' in [o[0] for o in niagara_saved_overrides(a)]
-->

### 6. One effect per point (small counts)
For a few dozen placements (torches, smoke stacks) spawn one NiagaraActor per point; each can be selected/edited.

```python
def niagara_spawn_at_points(system, positions, yaws=None, scales=None, label_prefix='FX', folder='FX/Points'):
    """One NiagaraActor per point. Returns the actors."""
    if isinstance(system, str):
        system = unreal.load_asset(system)
    out = []
    for i, p in enumerate(positions):
        rot = unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaws[i] if yaws else 0.0)
        a, c = niagara_spawn(system, p, '%s_%03d' % (label_prefix, i), rot, folder)
        if scales:
            a.set_actor_scale3d(unreal.Vector(scales[i], scales[i], scales[i]))
        out.append(a)
    return out
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    pos, yaws, scales = niagara_points_json(FIXTURES + '/points.json')
    acts = niagara_spawn_at_points('/Niagara/DefaultAssets/Templates/Systems/FountainLightweight', pos, yaws, scales, 'SKT_Pt')
    print(len(acts), acts[7].get_actor_label(), acts[7].get_actor_location(), acts[7].get_actor_rotation().yaw, acts[7].get_actor_scale3d().x)
    assert len(acts) == 25 and acts[7].get_actor_location() == pos[7] and abs(acts[7].get_actor_rotation().yaw - yaws[7]) < 1e-3
    assert all(a.niagara_component.is_active() for a in acts)
-->

### 7. Attach to an actor / socket
Use a NiagaraActor + `attach_to_actor(parent, socket, ...)`: it follows the parent and is saved with the level.
`NiagaraFunctionLibrary.spawn_system_attached` also works in the editor world but adds a transient component to the
parent that is **not saved** (gone after save + reload).

```python
def niagara_attach(fx_actor, parent_actor, socket='', snap=True):
    """Attach a NiagaraActor to parent_actor (optionally at a mesh socket); snap=True moves it onto the socket."""
    R = unreal.AttachmentRule
    loc = R.SNAP_TO_TARGET if snap else R.KEEP_WORLD
    fx_actor.attach_to_actor(parent_actor, socket, loc, loc, R.KEEP_WORLD, False)
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    sm = unreal.EditorAssetLibrary.duplicate_asset('/Engine/BasicShapes/Cube', '/Game/SkillTest/ue-niagara/SM_Socketed')
    so = unreal.StaticMeshSocket()
    so.set_editor_property('socket_name', 'FX_Top'); so.set_editor_property('relative_location', unreal.Vector(0, 0, 50))
    sm.add_socket(so)
    host = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_object(sm, unreal.Vector(1000, 3000, 0))
    fx, c = niagara_spawn('/Niagara/DefaultAssets/Templates/Systems/FountainLightweight', unreal.Vector(0, 0, 0), 'SKT_Attached')
    niagara_attach(fx, host, 'FX_Top')
    host.set_actor_location(unreal.Vector(2000, 3000, 0), False, False)
    print('parent', fx.get_attach_parent_actor().get_actor_label(), fx.get_attach_parent_socket_name(), 'at', fx.get_actor_location())
    assert fx.get_actor_location() == unreal.Vector(2000, 3000, 50) and str(fx.get_attach_parent_socket_name()) == 'FX_Top'
-->

### 8. Read simulated particles back (CPU emitters)
Advance the simulation in the editor and capture one frame into a `NiagaraSimCache`; read particle attributes per
emitter (`Position`, `Velocity`, `Color`, ...). Emitters of the lightweight (stateless) templates (`*Lightweight`) are
not captured (one emitter with an empty name, 0 particles).

```python
def niagara_capture(comp, seconds=0.5, fps=30.0):
    """Advance comp by `seconds` and capture the current frame. Returns NiagaraSimCache or None (not active)."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    n = max(int(seconds * fps) - 1, 0)
    if n:
        comp.advance_simulation(n, 1.0 / fps)
    cache = unreal.NiagaraSimCacheFunctionLibrary.create_niagara_sim_cache(world)
    return unreal.NiagaraSimCacheFunctionLibrary.capture_niagara_sim_cache_immediate(
        cache, unreal.NiagaraSimCacheCreateParameters(), comp, True, 1.0 / fps)


def niagara_particle_positions(cache):
    """{emitter_name: [Vector world positions]}"""
    return {str(e): list(cache.read_position_attribute('Position', e)) for e in cache.get_emitter_names()}
```
<!-- ue-check:
if not rendering_available():
    print('headless editor: NiagaraActors would crash it, skipped')
else:
    a, c = niagara_spawn('/Niagara/DefaultAssets/Templates/Systems/SimpleExplosion', unreal.Vector(0, 5000, 200), 'SKT_Capture')
    cache = niagara_capture(c, 0.1)
    pp = niagara_particle_positions(cache) if cache else {}
    print({k: len(v) for k, v in pp.items()}, pp.get('SimpleSpriteBurst', [None])[0])
    assert cache and sum(len(v) for v in pp.values()) > 0
-->

### 9. System and emitter assets
Duplicate a template to get an editable copy (`EditorAssetLibrary.duplicate_asset`); create empty assets with
`NiagaraSystemFactoryNew` / `NiagaraEmitterFactoryNew` (no emitters / no modules — only useful as targets for manual
authoring). Python sees only system-level settings (`warmup_time`, `fixed_bounds`, `effect_type`, `determinism`,
scalability, render flags; `warmup_time` is rounded to whole `warmup_tick_delta` steps). Emitter properties live in versioned data: `get/set_editor_property('sim_target' /
'renderer_properties' / 'local_space' ...)` on a `NiagaraEmitter` raises "deprecated".

```python
def niagara_duplicate(src_path, dst_path, **system_props):
    """Duplicate a system asset (e.g. a template) and set system-level editor properties on the copy."""
    s = unreal.EditorAssetLibrary.duplicate_asset(src_path, dst_path)
    for k, v in system_props.items():
        s.set_editor_property(k, v)
    unreal.EditorAssetLibrary.save_loaded_asset(s)
    return s
```
<!-- ue-check:
s = niagara_duplicate('/Niagara/DefaultAssets/Templates/Systems/SimpleExplosion', '/Game/SkillTest/ue-niagara/NS_Explosion', warmup_time=0.5)
print(s.get_path_name(), s.get_editor_property('warmup_time'), niagara_find_systems('NS_Explosion'))
assert niagara_find_systems('NS_Explosion', '/Game/SkillTest/ue-niagara')[0][1] == 3
assert abs(s.get_editor_property('warmup_time') - 7 * s.get_editor_property('warmup_tick_delta')) < 1e-4   # 0.5 -> 7 ticks of 1/15 s
at = unreal.AssetToolsHelpers.get_asset_tools()
e = at.create_asset('NS_Empty', '/Game/SkillTest/ue-niagara', unreal.NiagaraSystem, unreal.NiagaraSystemFactoryNew())
print('empty system', e.get_name(), niagara_user_parameter_names(e))
em = unreal.load_asset('/Niagara/DefaultAssets/Templates/Emitters/SimpleSpriteBurst')
try:
    em.get_editor_property('sim_target'); raise AssertionError('emitter property readable')
except Exception as ex:
    print('emitter:', str(ex)[:80])
    assert 'deprecated' in str(ex)
-->

### 9b. Build and edit effects: emitters, modules, inputs, renderers (helper)
The helper edits a system the way the Niagara editor's stack does (same view model, so module inputs, links and
dynamic inputs behave like clicks in the panel). Address things by name:
- **Emitter**: its name in the system (`get_emitters`); `''` = the system's own stack (System Spawn / Update).
- **Stage**: `SystemSpawn`, `SystemUpdate`, `EmitterSpawn`, `EmitterUpdate`, `ParticleSpawn`, `ParticleUpdate`.
- **Module**: its stack name (`CurlNoiseForce`, `ScaleColor001` — what `add_module` returns) or display name.
- **Input values** (`set_module_input`): a constant in text form (`'2.5'`, `'true'`, `'(X=0,Y=0,Z=-980)'`,
  `'(R=1,G=0.5,B=0,A=1)'`, an enum entry); `'=User.Speed'` / `'=Particles.Age'` links to a parameter of the same type
  (add user parameters with recipe 3b); `'dynamic:/Niagara/.../X.X'` puts a dynamic input script on it; an asset path
  for object inputs; `''` resets to the module default. Data-interface inputs (curves, meshes) stay editor-only.
- **Renderers**: by index; any editable property in Unreal text form (`Material`, `Meshes`, `SortMode`, `bIsEnabled` ...).
- Edits leave the system uncompiled: `niagara_compile` compiles, reports script errors (with the messages), saves.

Emitter templates: `/Niagara/DefaultAssets/Templates/Emitters/` (`Fountain`, `SimpleSpriteBurst`, `Minimal`,
`DirectionalBurst`, `OmnidirectionalBurst`, `HangingParticulates`, `UpwardMeshBurst`, `LocationBasedRibbon`,
`StaticBeam` ...). Modules: `/Niagara/Modules/...` — e.g. `Update/Forces/CurlNoiseForce`, `Update/Forces/Drag`,
`Update/Forces/GravityForce`, `Update/Color/ScaleColor`, `Spawn/Velocity/AddVelocity`, `Spawn/Location/SphereLocation`,
`Emitter/SpawnRate` (search more with the asset registry, class `NiagaraScript`).

```python
def niagara_check(ok, what):
    if not ok:
        raise RuntimeError('%s: %s' % (what, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))
    return ok


def niagara_new_system(path, emitters=()):
    """New system asset at path ('/Game/FX/NS_Sparks') with copies of emitter assets [(emitter_path, name), ...]."""
    folder, name = path.rsplit('/', 1)
    s = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.NiagaraSystem, unreal.NiagaraSystemFactoryNew())
    for emitter_path, emitter_name in emitters:
        niagara_add_emitter(s, emitter_path, emitter_name)
    return s


def niagara_add_emitter(system, emitter_path, name=''):
    """Copy an emitter asset into the system. Returns its name in the system."""
    em = unreal.load_asset(emitter_path)
    return niagara_check(niagara_helper().add_emitter(system, em, name), 'add emitter ' + emitter_path)


def niagara_modules(system, emitter=''):
    """[(stage, module, enabled)] in stack order."""
    out = []
    for line in niagara_helper().get_modules(system, emitter):
        stage, rest = line.split(': ', 1)
        out.append((stage, rest.replace(' (disabled)', ''), not rest.endswith(' (disabled)')))
    return out


def niagara_inputs(system, emitter, module):
    """{input: (type, value text)} of a module."""
    out = {}
    for line in niagara_helper().get_module_inputs(system, emitter, module):
        name, rest = line.split(': ', 1)
        t, v = rest.split(' = ', 1)
        out[name] = (t, v)
    return out


def niagara_set_input(system, emitter, module, name, value):
    niagara_check(niagara_helper().set_module_input(system, emitter, module, name, str(value)), 'set %s.%s' % (module, name))


def niagara_add_module(system, emitter, stage, module_path, index=-1, **inputs):
    """Add a module script to a stage (index -1 = last) and set inputs by name. Returns the module's stack name."""
    script = unreal.load_asset(module_path)
    name = niagara_check(niagara_helper().add_module(system, emitter, stage, script, index), 'add module ' + module_path)
    for k, v in inputs.items():
        niagara_set_input(system, emitter, name, k, v)
    return name


def niagara_renderer(system, emitter, index=0, **props):
    """Set renderer properties (Unreal text form); returns {prop: value read back}."""
    lib = niagara_helper()
    for k, v in props.items():
        niagara_check(lib.set_renderer_property(system, emitter, index, k, str(v)), 'renderer %s' % k)
    return {k: lib.get_renderer_property(system, emitter, index, k) for k in props}


def niagara_compile(system, save=True):
    """Compile (waits); raises with the compile errors. Saves the asset."""
    niagara_check(niagara_helper().compile_system(system), 'compile ' + system.get_name())
    if save:
        unreal.EditorAssetLibrary.save_loaded_asset(system)
    return system
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentNiagaraLibrary', None):
    L = niagara_helper()
    s = niagara_new_system('/Game/SkillTest/ue-niagara/NS_Authored', [('/Niagara/DefaultAssets/Templates/Emitters/Fountain', 'Sparks'),
                                                                     ('/Niagara/DefaultAssets/Templates/Emitters/SimpleSpriteBurst', '')])
    print('emitters', list(L.get_emitters(s)))
    assert list(L.get_emitters(s)) == ['Sparks', 'SimpleSpriteBurst']
    mods = niagara_modules(s, 'Sparks')
    print('modules', mods)
    assert any(st == 'ParticleUpdate' for st, _, _ in mods) and any(st == 'EmitterUpdate' for st, _, _ in mods)
    curl = niagara_add_module(s, 'Sparks', 'ParticleUpdate', '/Niagara/Modules/Update/Forces/CurlNoiseForce')
    ins = niagara_inputs(s, 'Sparks', curl)
    print(curl, ins)
    f = next(k for k, (t, v) in ins.items() if t == 'NiagaraFloat')
    niagara_set_input(s, 'Sparks', curl, f, 123.5)
    assert niagara_inputs(s, 'Sparks', curl)[f][1] == '123.5'
    niagara_set_asset_param(s, 'NoiseAmount', 40.0, add_type='float')
    niagara_set_input(s, 'Sparks', curl, f, '=User.NoiseAmount')
    assert niagara_inputs(s, 'Sparks', curl)[f][1] == '=User.NoiseAmount', niagara_inputs(s, 'Sparks', curl)[f]
    try:
        niagara_set_input(s, 'Sparks', curl, f, 'abc'); raise AssertionError('bad value accepted')
    except RuntimeError as e:
        print('bad ->', e)
    drag = niagara_add_module(s, 'Sparks', 'ParticleUpdate', '/Niagara/Modules/Update/Forces/Drag', 0)
    assert [m for st, m, _ in niagara_modules(s, 'Sparks') if st == 'ParticleUpdate'][0] == drag
    niagara_check(L.set_module_enabled(s, 'Sparks', drag, False), 'disable')
    assert (('ParticleUpdate', drag, False) in niagara_modules(s, 'Sparks'))
    niagara_check(L.remove_module(s, 'Sparks', drag), 'remove')
    assert drag not in [m for _, m, _ in niagara_modules(s, 'Sparks')]
    print('renderers', list(L.get_renderers(s, 'Sparks')))
    print(niagara_renderer(s, 'Sparks', 0, SortMode='ViewDistance'))
    assert L.add_renderer(s, 'Sparks', 'nosuch') == -1
    mi = L.add_renderer(s, 'Sparks', 'mesh')
    rb = niagara_renderer(s, 'Sparks', mi, Meshes='((Mesh="/Engine/BasicShapes/Cube.Cube"))')
    print('mesh renderer', mi, rb)
    assert mi == 1 and 'Cube' in rb['Meshes']
    niagara_check(L.remove_emitter(s, 'SimpleSpriteBurst'), 'remove emitter')
    assert list(L.get_emitters(s)) == ['Sparks']
    niagara_compile(s)
    print('compiled', s.get_path_name())
    if rendering_available():
        a, c = niagara_spawn('/Game/SkillTest/ue-niagara/NS_Authored', unreal.Vector(0, 3000, 100), 'SKT_Authored')
        assert c.get_asset() == s
-->

### 9c. Stack issues and their fixes (helper)
`get_stack_issues` returns what the system editor's stack flags (module dependency not met, missing renderer
attributes, disabled modules something needs, validation rules ...), one line per issue:
`<id> | Error|Warning|Info | <where> | <description> | fixes: 0: <fix>; 1: ...`. `<id>` is `<System or emitter>:<hash>`,
stable while the system is unchanged. `apply_stack_issue_fix(system, id, fix_index)` runs the same one-click fix the
stack offers, then compiles (waits); fixes marked `[link]` only navigate the editor and are refused. Fixing can
change other issues: list again after each fix. Save the asset afterwards.

```python
def niagara_issues(system):
    """[(id, severity, where, description, [fix texts])]."""
    out = []
    for line in niagara_helper().get_stack_issues(system):
        iid, sev, where, desc, fixes = line.split(' | ', 4)
        fixes = fixes[len('fixes: '):]
        out.append((iid, sev, where, desc, [] if fixes == 'none' else [f.split(': ', 1)[1] for f in _ng_re.split(r'; (?=\d+: )', fixes)]))
    return out


def niagara_fix(system, issue_id, fix_index=0):
    niagara_check(niagara_helper().apply_stack_issue_fix(system, issue_id, fix_index), 'fix ' + issue_id)
```
<!-- ue-check:
if getattr(unreal, 'HoudiniAgentNiagaraLibrary', None):
    s = niagara_new_system('/Game/SkillTest/ue-niagara/NS_Issues', [('/Niagara/DefaultAssets/Templates/Emitters/Fountain', 'Sparks')])
    a = niagara_issues(s)
    print('issues', a)
    assert [i[0] for i in a] == [i[0] for i in niagara_issues(s)], 'ids not stable'
    assert not niagara_helper().apply_stack_issue_fix(s, 'Sparks:nosuch', 0)
    print('unknown ->', unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    fixable = [i for i in a if any(not f.endswith('[link]') for f in i[4])]
    if fixable:
        iid = fixable[0][0]
        niagara_fix(s, iid, next(n for n, f in enumerate(fixable[0][4]) if not f.endswith('[link]')))
        print('after fix', niagara_issues(s))
-->

### 10. Audio: import a wav, place an ambient sound
`AmbientSound` plays its `audio_component` automatically (the actor's own `play/stop/fade_*` are deprecated — call them
on the component). Attenuation: a `SoundAttenuation` asset (reusable) or per-component `override_attenuation` +
`attenuation_overrides`. `SoundWave.looping` for loops. MetaSounds (`MetaSoundSource`) are assigned the same way;
building their graphs (`MetaSoundBuilderSubsystem`) is not covered here.

```python
def audio_import_wav(wav_path, folder, name=None):
    """Import a .wav as SoundWave. Returns the asset."""
    t = unreal.AssetImportTask()
    t.filename, t.destination_path, t.automated, t.replace_existing, t.save = wav_path, folder, True, True, False
    if name:
        t.destination_name = name
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    if not t.imported_object_paths:
        raise RuntimeError('import failed: ' + wav_path)
    return unreal.load_asset(t.imported_object_paths[0])


def audio_attenuation(folder, name, inner_radius=400.0, falloff=3600.0):
    """SoundAttenuation asset: sphere of inner_radius (full volume) + falloff distance (cm)."""
    att = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
    s = att.get_editor_property('attenuation')
    s.set_editor_property('attenuation_shape', unreal.AttenuationShape.SPHERE)
    s.set_editor_property('attenuation_shape_extents', unreal.Vector(inner_radius, 0, 0))
    s.set_editor_property('falloff_distance', falloff)
    att.set_editor_property('attenuation', s)
    return att


def audio_place(sound, location, attenuation=None, label=None, volume=1.0):
    """AmbientSound actor playing `sound` (SoundWave / SoundCue / MetaSoundSource)."""
    a = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(unreal.AmbientSound, location)
    if label:
        a.set_actor_label(label)
    ac = a.get_editor_property('audio_component')
    ac.set_sound(sound)
    ac.set_editor_property('volume_multiplier', volume)
    if attenuation:
        ac.set_editor_property('attenuation_settings', attenuation)
    return a


def metasound_available():
    """MetaSound plugin loaded (enabled by default)."""
    return hasattr(unreal, 'MetaSoundSource') and hasattr(unreal, 'MetaSoundSourceFactory')
```
<!-- ue-check:
import wave, struct, math
wav = _ng_os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), 'sine440.wav')
with wave.open(wav, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
    w.writeframes(b''.join(struct.pack('<h', int(12000 * math.sin(2 * math.pi * 440 * i / 44100))) for i in range(44100)))
sw = audio_import_wav(wav, '/Game/SkillTest/ue-niagara/Audio', 'SW_Sine440')
sw.set_editor_property('looping', True)
att = audio_attenuation('/Game/SkillTest/ue-niagara/Audio', 'ATT_Small', 300.0, 1500.0)
a = audio_place(sw, unreal.Vector(0, 0, 100), att, 'SKT_Ambient', 0.5)
ac = a.get_editor_property('audio_component')
print(sw.get_name(), 'duration', sw.get_editor_property('duration'), 'sound', ac.sound.get_name(), 'att', ac.get_editor_property('attenuation_settings').get_name())
assert abs(sw.get_editor_property('duration') - 1.0) < 1e-3 and ac.sound == sw and att.get_editor_property('attenuation').get_editor_property('falloff_distance') == 1500.0
print('metasound', metasound_available())
if metasound_available():
    ms = unreal.AssetToolsHelpers.get_asset_tools().create_asset('MS_Empty', '/Game/SkillTest/ue-niagara/Audio', unreal.MetaSoundSource, unreal.MetaSoundSourceFactory())
    m = audio_place(ms, unreal.Vector(0, 500, 100), att, 'SKT_MetaSound')
    print('metasound asset', ms.get_class().get_name(), m.get_editor_property('audio_component').sound.get_name())
-->

## Pitfalls & limits
- Headless editor: no NiagaraActors (crash), no Niagara components (see prerequisites).
- **First use is async**: without `wait_for_compilation_on_activate = True`, `activate()` in the same call as the first
  `set_asset` of a not-yet-loaded system does nothing; a later call works.
- `deactivate()` is a soft stop (no new particles; `is_active()` True until the rest die); there is no immediate stop in
  Python — advance the simulation (`niagara_stop(comp, seconds)`). `set_auto_activate()` does nothing on a placed
  component; set the `auto_activate` property.
- **Setters never fail**: unknown names and wrong types create dead extra parameters (no error, nothing changes on
  screen). Validate with `niagara_set_params`; audit with `niagara_saved_overrides`.
- `get_variable_bool` returns `True` or `None` — `None` for both *false* and *missing* (UE Python turns a bool return
  value into a success flag). `niagara_user_parameters` resolves false bools through the type index when the system
  has at least one true bool; otherwise they show as `'other'`.
- **Enum user parameters cannot be set** with the Python setters: `set_variable_int` on an enum adds an int parameter
  instead. Use the helper's `niagara_override` (recipe 3b).
- **Typed object user parameters** (e.g. a `StaticMesh` object param such as the cloners' `User.SampleMeshAsset`):
  `set_variable_static_mesh / texture / material / object` write the override with the generic Object type, which
  differs from the parameter's type (recipe 4 shows the mismatch), so it does not target that parameter. Use a static
  mesh / texture **data interface** parameter instead (`niagara_set_params` handles those) — or `niagara_override`
  (helper, recipe 3b) with the asset path.
- Data-interface overrides through `NiagaraFunctionLibrary` are runtime-only (lost on level reload); value and array
  overrides persist.
- No Python access to a system's user-parameter list or defaults (`exposed_parameters` is not a Python property) —
  use the helper (recipe 3b); without it read names from T3D (`niagara_user_parameter_names`).
- Plain Python has no emitter/module authoring (use recipe 9b): `NiagaraEmitter` properties raise "deprecated";
  `NiagaraClipboardEditorScriptingUtilities` only builds clipboard inputs; **never construct `unreal.NiagaraPythonEmitter()`**
  — `get_modules()` on it crashes the editor (the class only exists inside module version-upgrade scripts).
- `NiagaraDataChannelLibrary.read/write_*` are deprecated in 5.7 and need a running game world; not covered.
- `spawn_system_at_location` / `spawn_system_attached` create transient components (on WorldSettings / the parent) that
  are not saved; use NiagaraActors for level content.
- Still Niagara-editor-only: data-interface values (curves, mesh / texture DIs) on the asset and in module inputs,
  event handlers, simulation stages, scratch-pad modules, lightweight (stateless) emitters' settings.
- Linking an input (`'=User.X'`) to a parameter of another type does not convert: the compile fails and
  `niagara_compile` reports it. Module input names come from `niagara_inputs` (they differ from the display names).
