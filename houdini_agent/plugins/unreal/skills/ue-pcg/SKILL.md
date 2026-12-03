---
name: ue-pcg
description: Unreal PCG (Procedural Content Generation) from editor Python —create PCGGraph assets, add nodes by settings class, real pin labels and add_edge, node settings (incl. static mesh spawner meshes), graph user parameters (adding them needs the helper plugin) and per-component overrides, PCGVolume/PCGComponent generate/cleanup, reading generated points and spawned instances, feeding external points (Houdini JSON) and inspecting existing graphs; load before any PCG work through ue_execute_python. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE PCG from Python

## When to use / prerequisites
- Build or edit PCG graphs, run them on volumes/actors, read results, push Houdini point sets into PCG.
- Plugin **PCG** enabled (without it `unreal.PCGGraph` doesn't exist). Load `ue-editor-core` first.
- Works headless (-nullrhi) for CPU nodes. GPU-executed nodes (`execute_on_gpu`) / runtime virtual texture
  sampling need a real RHI.
- **Generation is asynchronous**: `PCGComponent.generate(True)` only schedules; results appear a few frames later.
  Call `generate` in one `ue_execute_python` call and read the output in a **later** call (you cannot wait inside
  one call —it runs on the game thread inside a transaction).

## Entry points
| Need | API |
|---|---|
| Graph asset | `AssetTools.create_asset(name, folder, unreal.PCGGraph, unreal.PCGGraphFactory())` |
| Nodes | `graph.add_node_of_type(SettingsClass)` →`(PCGNode, settings)`; `remove_node`, `get_input_node()`, `get_output_node()`, `graph.nodes` (excludes Input/Output) |
| Edges | `graph.add_edge(from_node, 'OutLabel', to_node, 'InLabel')`, `remove_edge(...)`; `node.add_edge_to(...)` |
| Pins | `node.input_pins / output_pins` →`pin.properties.label`, `pin.edges` |
| Settings | the returned settings object: `set_editor_property(...)` (snake_case of the C++ name) |
| Params | `unreal.PCGGraphParametersHelpers.get_/set_<type>_parameter(graph_or_instance, name, value)` |
| Run | `PCGVolume` actor (has a `PCGComponent`) or any actor with a PCGComponent: `set_graph`, `generate(force)`, `cleanup(remove_components)` |
| Output | `comp.get_generated_graph_output()` →`PCGDataCollection`; `unreal.PCGDataFunctionLibrary.get_typed_inputs(_by_pin_label)(collection, ..., unreal.PCGBasePointData)` |
| Point data | `PCGBasePointData.get_num_points()`, `get_transform(i)`, `get_density(i)`, `get_*_values_from_range` (5.7 produces `PCGPointArrayData`) |

## Pin labels (5.7, verified)
Graph Input node: output `In`; Output node: input `Out`. Most nodes: input `In`, output `Out`. Others:
```text
SurfaceSampler: in 'Surface', 'Bounding Shape'      VolumeSampler: in 'Volume', 'Bounding Shape'
SplineSampler:  in 'Spline', 'Bounding Shape'       Projection: in 'In', 'Projection Target'
Difference:     in 'Source', 'Differences'          CopyPoints: in 'Source', 'Target'
PointFilter:    in 'In', 'Filter'; out 'InsideFilter', 'OutsideFilter'
No data input (sources): CreatePoints, CreatePointsGrid, GetLandscapeData (PCGGetLandscapeSettings),
  GetSplineData (PCGGetSplineSettings), GetActorData (PCGDataFromActorSettings), GetVolumeData, LoadDataAsset
Every node also lists 'Execution Dependency', 'Overrides' and one pin per overridable property (e.g.
'PointsPerSquaredMeter', 'Seed') —those are parameter-override pins, not data pins.
```
Settings classes are `unreal.PCG<Name>Settings` (238 in 5.7): `PCGSurfaceSamplerSettings`, `PCGStaticMeshSpawnerSettings`,
`PCGTransformPointsSettings`, `PCGDensityFilterSettings`, `PCGSelfPruningSettings`, `PCGSpatialNoiseSettings`,
`PCGGetLandscapeSettings`, `PCGSplineSamplerSettings`, `PCGSpawnActorSettings`, `PCGSubgraphSettings`, … List them: `sorted(n for n in dir(unreal) if n.startswith('PCG') and n.endswith('Settings'))`.

## Recipes

### 1. Build a graph: nodes, settings, edges
```python
def pcg_new_graph(folder, name):
    """Create a PCGGraph asset (or return the existing one emptied of nodes)."""
    path = folder + '/' + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        g = unreal.load_asset(path)
        for n in list(g.get_editor_property('nodes')):
            g.remove_node(n)
        return g
    return unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.PCGGraph, unreal.PCGGraphFactory())


def pcg_add(graph, settings_class, pos=(0, 0), **props):
    """Add a node of settings_class, set settings properties (snake_case), place it. Returns (node, settings)."""
    node, settings = graph.add_node_of_type(settings_class)
    for k, v in props.items():
        settings.set_editor_property(k, v)
    node.set_node_position(int(pos[0]), int(pos[1]))
    return node, settings


def pcg_pins(node):
    """([input labels], [output labels]) as str."""
    lab = lambda pins: [str(p.get_editor_property('properties').get_editor_property('label')) for p in pins]
    return lab(node.get_editor_property('input_pins')), lab(node.get_editor_property('output_pins'))


def pcg_connect(graph, from_node, from_pin, to_node, to_pin):
    """add_edge with label validation (add_edge silently does nothing on a wrong label)."""
    if from_pin not in pcg_pins(from_node)[1]:
        raise ValueError('%s has no output pin %r: %s' % (from_node.get_name(), from_pin, pcg_pins(from_node)[1]))
    if to_pin not in pcg_pins(to_node)[0]:
        raise ValueError('%s has no input pin %r: %s' % (to_node.get_name(), to_pin, pcg_pins(to_node)[0]))
    graph.add_edge(from_node, from_pin, to_node, to_pin)


def pcg_set_meshes(spawner_settings, meshes):
    """Static Mesh Spawner: meshes = [StaticMesh, ...] or [(StaticMesh, weight), ...] (weighted selector)."""
    entries = []
    for m in meshes:
        mesh, w = m if isinstance(m, tuple) else (m, 1)
        e = unreal.PCGMeshSelectorWeightedEntry()
        d = e.get_editor_property('descriptor')
        d.set_editor_property('static_mesh', mesh)
        e.set_editor_property('descriptor', d)
        e.set_editor_property('weight', int(w))
        entries.append(e)
    spawner_settings.get_editor_property('mesh_selector_parameters').set_editor_property('mesh_entries', entries)
    spawner_settings.set_editor_property('synchronous_load', True)
```
<!-- ue-check:
g = pcg_new_graph('/Game/SkillTest/ue-pcg', 'PCG_Scatter')
grid, gs = pcg_add(g, unreal.PCGCreatePointsGridSettings, (0, 0), grid_extents=unreal.Vector(1000, 1000, 0), cell_size=unreal.Vector(200, 200, 100))
xf, ts = pcg_add(g, unreal.PCGTransformPointsSettings, (300, 0), rotation_max=unreal.Rotator(0, 0, 360), scale_min=unreal.Vector(0.5, 0.5, 0.5), scale_max=unreal.Vector(1.5, 1.5, 1.5))
df, _ = pcg_add(g, unreal.PCGDensityFilterSettings, (600, 0), lower_bound=0.0, upper_bound=1.0)
sm, ss = pcg_add(g, unreal.PCGStaticMeshSpawnerSettings, (900, 0))
pcg_set_meshes(ss, [unreal.load_asset('/Engine/BasicShapes/Cube')])
pcg_connect(g, grid, 'Out', xf, 'In'); pcg_connect(g, xf, 'Out', df, 'In')
pcg_connect(g, df, 'Out', sm, 'In'); pcg_connect(g, sm, 'Out', g.get_output_node(), 'Out')
print('nodes', len(g.get_editor_property('nodes')), 'spawner pins', pcg_pins(sm)[0][:2], pcg_pins(sm)[1])
print('mesh', ss.get_editor_property('mesh_selector_parameters').get_editor_property('mesh_entries')[0].get_editor_property('descriptor').get_editor_property('static_mesh').get_name())
try:
    pcg_connect(g, grid, 'Output', xf, 'In'); raise AssertionError('bad label accepted')
except ValueError as e:
    print('bad label rejected:', str(e)[:60])
assert len(g.get_editor_property('nodes')) == 4 and g.get_output_node().get_editor_property('input_pins')[0].is_connected()
-->

Other common settings (snake_case properties): SurfaceSampler `points_per_squared_meter`, `point_extents`,
`looseness`, `unbounded`; VolumeSampler `voxel_size`; TransformPoints `offset_min/max`, `rotation_min/max`,
`scale_min/max`, `uniform_scale`, `absolute_rotation`; DensityFilter `lower_bound`, `upper_bound`, `invert_filter`;
SelfPruning `pruning_type`, `radius_similarity_factor`; every node `seed`, `enabled`.
Typical landscape scatter (pins verified, run needs a landscape in the component's bounds):
```text
land,_ = pcg_add(g, unreal.PCGGetLandscapeSettings)            # or use the graph Input node ('In' carries the owner's data)
samp,_ = pcg_add(g, unreal.PCGSurfaceSamplerSettings, points_per_squared_meter=0.05)
pcg_connect(g, land, 'Out', samp, 'Surface'); pcg_connect(g, g.get_input_node(), 'In', samp, 'Bounding Shape')
spl,_  = pcg_add(g, unreal.PCGGetSplineSettings); ss,_ = pcg_add(g, unreal.PCGSplineSamplerSettings)
pcg_connect(g, spl, 'Out', ss, 'Spline')
```

### 2. Inspect an existing graph (nodes, settings, edges)
`PCGEdge` endpoints are protected; reconstruct edges from the pins (each edge object is shared by its two pins).
Non-default settings = compare with the settings class default object.

```python
import re as _pcg_re


PCG_SKIP_PROPS = ('seed', 'debug_settings', 'determinism_settings')   # seed is randomised per node


def _pcg_txt(v):
    return v.export_text() if hasattr(v, 'export_text') else str(v)   # structs: str() contains an address


def pcg_settings_props(settings, only_changed=True):
    """{prop: value-as-text} for Read-Write editor properties (non-default ones by default)."""
    names = _pcg_re.findall(r"^- ``(\w+)`` \([^)]*\):\s*\[Read-Write\]", settings.__doc__ or '', _pcg_re.M)
    cdo = unreal.get_default_object(settings.get_class())
    out = {}
    for n in names:
        if only_changed and n in PCG_SKIP_PROPS:
            continue
        try:
            v = _pcg_txt(settings.get_editor_property(n))
            if not only_changed or v != _pcg_txt(cdo.get_editor_property(n)):
                out[n] = v[:200]
        except Exception:
            pass
    return out


def pcg_describe(graph):
    """{'nodes': [...], 'edges': [(from_node, from_pin, to_node, to_pin)]} incl. Input/Output nodes."""
    nodes = [graph.get_input_node(), graph.get_output_node()] + list(graph.get_editor_property('nodes'))
    owners = {}
    info = []
    for i, n in enumerate(nodes):
        s = n.get_settings()
        info.append({'name': n.get_name(), 'settings': s.get_class().get_name() if s else None,
                     'pos': tuple(n.get_node_position()), 'pins': pcg_pins(n),
                     'changed': pcg_settings_props(s) if s and i >= 2 else {}})
        for out_side, pins in ((False, n.get_editor_property('input_pins')), (True, n.get_editor_property('output_pins'))):
            for p in pins:
                lbl = str(p.get_editor_property('properties').get_editor_property('label'))
                for e in p.get_editor_property('edges'):
                    owners.setdefault(e.get_path_name(), {})['out' if out_side else 'in'] = (n.get_name(), lbl)
    edges = sorted(v['out'] + v['in'] for v in owners.values() if 'out' in v and 'in' in v)
    return {'nodes': info, 'edges': edges}
```
<!-- ue-check:
g = unreal.load_asset('/Game/SkillTest/ue-pcg/PCG_Scatter')
d = pcg_describe(g)
for e in d['edges']:
    print('edge', e)
for n in d['nodes']:
    print(n['name'], n['settings'], n['changed'] if n['changed'] else '')
assert len(d['edges']) == 4 and any(n['changed'].get('lower_bound') == '0.0' for n in d['nodes'])
-->

### 3. Run a graph on a PCGVolume
`PCGVolume` is a brush volume of 200 cm per unit scale; its bounds limit samplers and `cull_points_outside_volume`.
Same calls work on any actor's `PCGComponent`. Spawned meshes are managed ISM/HISM components on the owner actor.

```python
def pcg_spawn_volume(label, location, size_cm, graph):
    """Spawn a PCGVolume of size_cm (x, y, z) with graph assigned. Returns (actor, PCGComponent)."""
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    v = eas.spawn_actor_from_class(unreal.PCGVolume, location)
    v.set_actor_label(label)
    v.set_actor_scale3d(unreal.Vector(size_cm[0] / 200.0, size_cm[1] / 200.0, size_cm[2] / 200.0))
    comp = v.get_component_by_class(unreal.PCGComponent)
    comp.set_graph(graph)
    return v, comp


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


def pcg_find_component(label):
    wp_load(label)          # World Partition: the actor may be in an unloaded cell
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if a.get_actor_label() == label:
            return a.get_component_by_class(unreal.PCGComponent)
    return None


def pcg_generate(comp, force=True):
    """Schedules generation (async). Read results in a LATER ue_execute_python call."""
    comp.generate(force)
```
<!-- ue-check:
v, comp = pcg_spawn_volume('SKT_PCG_Scatter', unreal.Vector(0, 0, 0), (3000, 3000, 1000), unreal.load_asset('/Game/SkillTest/ue-pcg/PCG_Scatter'))
pcg_generate(comp)
print('scheduled on', v.get_actor_label(), 'graph', comp.get_editor_property('graph_instance').get_editor_property('graph').get_name())
-->

### 4. External points (Houdini JSON/CSV →Create Points node)
Simplest headless-safe route: write the points into a **Create Points** node (`points_to_create`, world space).
Houdini side: export `P` (cm, Z-up already converted), yaw, pscale (see `game-engine-export`).

```python
def pcg_points_from_json(path):
    """[{"p":[x,y,z] cm, "yaw": deg, "s": scale, "d": density?}] -> [PCGPoint]."""
    import json
    with open(path, encoding='utf-8') as f:
        rows = json.load(f)
    pts = []
    for r in rows:
        p = unreal.PCGPoint()
        s = r.get('s', 1.0)
        p.transform = unreal.Transform(unreal.Vector(*r['p']), unreal.Rotator(0.0, 0.0, r.get('yaw', 0.0)), unreal.Vector(s, s, s))
        p.density = r.get('d', 1.0)
        p.seed = unreal.PCGBlueprintHelpers.compute_seed_from_position(p.transform.translation)
        pts.append(p)
    return pts


def pcg_add_points_node(graph, points, pos=(0, 0)):
    """Create Points node holding the given PCGPoints in world space."""
    return pcg_add(graph, unreal.PCGCreatePointsSettings, pos, points_to_create=points,
                   coordinate_space=unreal.PCGCoordinateSpace.WORLD, cull_points_outside_volume=False)
```
<!-- ue-check:
pts = pcg_points_from_json(FIXTURES + '/points.json')
g = pcg_new_graph('/Game/SkillTest/ue-pcg', 'PCG_FromHoudini')
cp, cs = pcg_add_points_node(g, pts)
sm, ss = pcg_add(g, unreal.PCGStaticMeshSpawnerSettings, (300, 0))
pcg_set_meshes(ss, [unreal.load_asset('/Engine/BasicShapes/Cylinder')])
pcg_connect(g, cp, 'Out', sm, 'In'); pcg_connect(g, sm, 'Out', g.get_output_node(), 'Out')
v, comp = pcg_spawn_volume('SKT_PCG_Houdini', unreal.Vector(400, 400, 0), (2000, 2000, 1000), g)
pcg_generate(comp)
print('points stored', len(cs.get_editor_property('points_to_create')), cs.get_editor_property('points_to_create')[7].transform.translation)
assert len(cs.get_editor_property('points_to_create')) == 25
-->

Other routes (not verified here): `PCGLoadDataTableSettings` (CSV →DataTable asset with a row struct; columns become
attributes), `PCGLoadAlembicSettings` (PCGExternalDataInterop plugin; Houdini Alembic points), `PCGLoadDataAssetSettings`
(a `PCGDataAsset`). For huge point sets prefer a data table/alembic over `points_to_create` (stored in the graph).

### 5. Graph user parameters and per-component overrides
The UE Python API has no way to add user parameters (`user_parameters` is an `InstancedPropertyBag`). The Houdini Agent
helper plugin adds them: `unreal.HoudiniAgentEditorLibrary.add_pcg_graph_parameter(graph, name, type, default)` —
type `bool / int32 / int64 / float / double / string / name / text / vector / vector2d / rotator / transform / color /
object / soft_object / class / soft_class`, object types may name a class (`'soft_object:/Script/Engine.StaticMesh'`);
default is UE text form (`'0.5'`, `'(X=1,Y=2,Z=3)'`, `'/Game/M/SM_Rock.SM_Rock'`, `''` = type default). Returns
False on failure (`unreal.HoudiniAgentLandscapeLibrary.get_last_error()` says why, e.g. the name exists).
Without the helper: author them in the graph editor or duplicate a graph/template that has them
(`/PCG/GraphTemplates/TPL_*`, 5.6+). Then get/set by name. Unknown names do NOT raise —getters return 0/None, so check
`pcg_param_names` first.
On a component, `comp.graph_instance` (`PCGGraphInstance`) holds overrides; setting on it leaves the asset alone.

```python
def pcg_add_param(graph, name, type_name, default=''):
    """Add a graph user parameter (helper plugin). type_name e.g. 'float', 'vector', 'soft_object:/Script/Engine.StaticMesh'."""
    E = getattr(unreal, 'HoudiniAgentEditorLibrary', None)
    if E is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch"), '
                           'or use a template graph that already has the parameter')
    if not E.add_pcg_graph_parameter(graph, name, type_name, str(default)):
        raise RuntimeError('add_pcg_graph_parameter %s: %s' % (name, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))



def pcg_param_names(graph):
    """User parameter names of a graph (parsed from the property bag text)."""
    txt = graph.get_editor_property('user_parameters').export_text()
    m = _pcg_re.search(r'PropertyBag_\w+\((.*)\)\)\s*$', txt)
    if not m:
        return []
    names, depth, tok = [], 0, ''
    for ch in m.group(1):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            names.append(tok.split('=')[0]); tok = ''
        else:
            tok += ch
    if tok:
        names.append(tok.split('=')[0])
    return [n.strip() for n in names if n.strip()]


def pcg_graph_from_template(template_path, dest_path):
    """Duplicate a template/graph asset into the project (clears is_template)."""
    g = unreal.EditorAssetLibrary.duplicate_asset(template_path, dest_path)
    g.set_editor_property('is_template', False)
    return g


def pcg_set_param(graph_or_instance, name, value):
    """Set a user parameter on a PCGGraph or a component's PCGGraphInstance (type chosen from value)."""
    H = unreal.PCGGraphParametersHelpers
    if isinstance(value, bool):
        H.set_bool_parameter(graph_or_instance, name, value)
    elif isinstance(value, int):
        H.set_int32_parameter(graph_or_instance, name, value)
    elif isinstance(value, float):
        H.set_double_parameter(graph_or_instance, name, value)
    elif isinstance(value, str):
        H.set_string_parameter(graph_or_instance, name, value)
    elif isinstance(value, unreal.Vector):
        H.set_vector_parameter(graph_or_instance, name, value)
    elif isinstance(value, unreal.Rotator):
        H.set_rotator_parameter(graph_or_instance, name, value)
    elif isinstance(value, unreal.Transform):
        H.set_transform_parameter(graph_or_instance, name, value)
    else:
        H.set_object_parameter(graph_or_instance, name, value)
```
<!-- ue-check:
TPL = '/PCG/GraphTemplates/TPL_AttributeOps_MovePointsAlongAxis'
if unreal.EditorAssetLibrary.does_asset_exist(TPL):
    g = pcg_graph_from_template(TPL, '/Game/SkillTest/ue-pcg/PCG_Params')
else:                                   # 5.5 ships no graph templates
    g = pcg_new_graph('/Game/SkillTest/ue-pcg', 'PCG_Params')
    pcg_add_param(g, 'Distance', 'double', 200)
H = unreal.PCGGraphParametersHelpers
print('params', pcg_param_names(g), 'default', H.get_double_parameter(g, 'Distance'))
pcg_set_param(g, 'Distance', 350.0)
v, comp = pcg_spawn_volume('SKT_PCG_Params', unreal.Vector(0, 8000, 0), (1000, 1000, 1000), g)
inst = comp.get_editor_property('graph_instance')
pcg_set_param(inst, 'Distance', 999.0)
print('asset', H.get_double_parameter(g, 'Distance'), 'component override', H.get_double_parameter(inst, 'Distance'))
assert 'Distance' in pcg_param_names(g) and H.get_double_parameter(g, 'Distance') == 350.0 and H.get_double_parameter(inst, 'Distance') == 999.0
if getattr(unreal, 'HoudiniAgentEditorLibrary', None):
    g2 = pcg_new_graph('/Game/SkillTest/ue-pcg', 'PCG_NewParams')
    pcg_add_param(g2, 'Density', 'float', 0.25)
    pcg_add_param(g2, 'Offset', 'vector', '(X=1,Y=2,Z=3)')
    pcg_add_param(g2, 'Mesh', 'soft_object:/Script/Engine.StaticMesh', '/Engine/BasicShapes/Cube.Cube')
    try:
        pcg_add_param(g2, 'Density', 'float')
        raise AssertionError('duplicate name accepted')
    except RuntimeError as e:
        print('duplicate ->', e)
    print('new params', pcg_param_names(g2), H.get_float_parameter(g2, 'Density'), H.get_vector_parameter(g2, 'Offset'))
    assert pcg_param_names(g2) == ['Density', 'Offset', 'Mesh'] and abs(H.get_float_parameter(g2, 'Density') - 0.25) < 1e-6
    assert H.get_vector_parameter(g2, 'Offset').z == 3
-->

### 6. Read the generated output
```python
PCG_POINT_DATA = getattr(unreal, 'PCGBasePointData', None) or unreal.PCGPointData     # 5.5 has only PCGPointData


def pcg_output_points(comp, pin='Out'):
    """[(Transform, density)] of all point data on an output pin of the last generation."""
    datas, _ = unreal.PCGDataFunctionLibrary.get_typed_inputs_by_pin_label(
        comp.get_generated_graph_output(), pin, PCG_POINT_DATA)
    out = []
    for d in datas:
        if hasattr(d, 'get_transform'):                       # 5.6+: PCGBasePointData getters
            out += [(d.get_transform(i), d.get_density(i)) for i in range(d.get_num_points())]
        else:                                                 # 5.5: PCGPoint structs
            out += [(p.transform, p.density) for p in d.get_points()]
    return out


def pcg_spawned_instances(comp):
    """Instance count of the ISM/HISM components PCG spawned on the owner actor."""
    return sum(c.get_instance_count() for c in comp.get_owner().get_components_by_class(unreal.InstancedStaticMeshComponent))
```
<!-- ue-check:
comp = pcg_find_component('SKT_PCG_Houdini')
pts = pcg_output_points(comp)
print('generated', comp.get_editor_property('generated'), 'points', len(pts), 'instances', pcg_spawned_instances(comp))
print('point 7', pts[7][0].translation if len(pts) > 7 else None)
assert comp.get_editor_property('generated') and len(pts) == 25 and pcg_spawned_instances(comp) == 25
comp2 = pcg_find_component('SKT_PCG_Scatter')
print('scatter points', len(pcg_output_points(comp2)), 'instances', pcg_spawned_instances(comp2))
assert pcg_spawned_instances(comp2) == 100
-->

### 7. Clean up generated content
Cleanup is asynchronous like generation: check the result in a later call (`pcg_state`).

```python
def pcg_cleanup(comp, remove_components=True):
    """Schedule deletion of generated components/actors and the cached output."""
    comp.cleanup(remove_components)


def pcg_state(comp):
    """Snapshot for polling between calls."""
    return {'generated': comp.get_editor_property('generated'),
            'in_progress': comp.get_editor_property('generation_in_progress'),
            'points': len(pcg_output_points(comp)), 'instances': pcg_spawned_instances(comp)}
```
<!-- ue-check:
comp = pcg_find_component('SKT_PCG_Scatter')
print('before cleanup', pcg_state(comp))
assert pcg_state(comp)['instances'] == 100
pcg_cleanup(comp)
-->

### 8. Find node settings classes
```python
def pcg_settings_classes(contains=''):
    """Names of PCG node settings classes available in this editor (filter by substring, case-insensitive)."""
    return sorted(n for n in dir(unreal) if n.startswith('PCG') and n.endswith('Settings')
                  and contains.lower() in n.lower())
```
<!-- ue-check:
print('samplers', pcg_settings_classes('sampler'))
assert 'PCGSurfaceSamplerSettings' in pcg_settings_classes('sampler')
s = pcg_state(pcg_find_component('SKT_PCG_Scatter'))
h = pcg_state(pcg_find_component('SKT_PCG_Houdini'))
print('scatter after cleanup', s, '| untouched', h)
assert s['instances'] == 0 and not s['generated'] and h['instances'] == 25
-->

## Pitfalls & limits
- If `generate` leaves `generated` False and `generation_in_progress` False forever, check whether the editor runs headless. Headless (`-nullrhi`) editors only: after an `AssetImportTask` import or `merge_static_mesh_actors`, PCG components created later in that session never generate (`generated` and `generation_in_progress` stay False; older components keep working). A normal editor (D3D12) is not affected — verified.
- Async generation (see top). `generated` / `generation_in_progress` tell the state; poll from later calls.
- `add_edge` with a wrong label fails silently —validate with `pcg_pins` (`pcg_connect`).
- `graph.nodes` excludes the Input/Output nodes; `remove_nodes()` (no args) removes all nodes.
- `mesh_selector_parameters` is read-only as a property but the returned selector object is editable.
- Output point data is `PCGPointArrayData` in 5.7 (`PCGPointData.get_points()` style access may not apply) —use
  `PCGBasePointData` getters.
- User parameters are added only through the helper plugin (`pcg_add_param`); unknown parameter names are silently
  ignored/return 0.
- `PCGEdge` endpoints are protected —derive edges from pins (recipe 2).
- Deprecated, avoid: `PCGDataFunctionLibrary.get_inputs_by_pin / get_params_by_pin / get_tagged_inputs /
  get_tagged_params` (use `*_by_pin_label`, `*_by_tag`), `PCGBasePointData.copy_points_from / bp_copy_points_from`
  (use `bp_set_points_from`), `PCGBlueprintHelpers.get_random_stream` (use `get_random_stream_from_point`).
