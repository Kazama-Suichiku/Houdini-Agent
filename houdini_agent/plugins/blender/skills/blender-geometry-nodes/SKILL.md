---
name: blender-geometry-nodes
description: Geometry Nodes from Python — creating a GN node group and modifier, the 4.x group interface (interface.new_socket / new_panel), adding and linking nodes, setting modifier inputs by socket identifier, fields, recipes (scatter + instance, noise displacement, mesh to points, curve to mesh, store named attribute), repeat / simulation / for-each zones, reading graphs with blender_get_data and checking node ids and sockets with blender_api_describe. Load before building or editing Geometry Nodes.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_blender: "4.2"
---

# Blender — Geometry Nodes

Read before you change: `blender_node_graph(object="Ground")` (the object's GN modifier; or `node_group=`) returns the interface, nodes (name, type, non-default settings, unlinked input values), links and problems (output not linked, unused nodes, invalid links); `node="…"` gives one node's every setting with enum options and every socket with identifier; `path="Group Node/…"` enters nested groups. `blender_get_object` shows the modifier's input values, its `warnings` (node errors) and `evaluated` — what the modifier stack actually produced: mesh counts and attributes, point cloud, curves, instance count and references; `attribute="mask"` returns that evaluated attribute's count, min / max / mean and first `values`. Check results with it instead of reading the graph. `blender_node_edit` on a geometry node group re-evaluates and returns `node_errors` from every modifier using it — fix those before moving on.

Edit with `blender_node_edit(object=…, ops=[…])`: one call per logical change, all ops atomic (tried on a copy first; any failure leaves the graph untouched and names the step). Typical:
```json
[{"op": "interface", "action": "add", "name": "Density", "socket_type": "FLOAT", "default": 5, "min": 0},
 {"op": "add", "type": "DistributePointsOnFaces", "id": "d", "props": {"distribute_method": "POISSON"}},
 {"op": "add", "type": "InstanceOnPoints", "id": "inst"}, {"op": "add", "type": "JoinGeometry", "id": "join"},
 {"op": "connect", "from": "Group Input.Geometry", "to": "d.Mesh"},
 {"op": "connect", "from": "Group Input.Density", "to": "d.Density Max"},
 {"op": "connect", "from": "d.Points", "to": "inst.Points"},
 {"op": "connect", "from": "inst", "to": "join"}, {"op": "connect", "from": "Group Input.Geometry", "to": "join"},
 {"op": "connect", "from": "join", "to": "Group Output.Geometry"}, {"op": "layout"}]
```
Type names drop the prefix (`SetPosition`, `MeshIcoSphere`); sockets by display name, identifier or index — repeated names (Mix, Switch, Random Value) resolve to the enabled one matching the link type; a socket hidden by the node's mode needs `set` of `data_type` / `mode` first. Node type ids and sockets: `blender_api_describe(name="GeometryNodeDistributePointsOnFaces")`. Zones (repeat / simulation / foreach) and anything else the ops cannot express: `blender_execute_python` (Python below).

## Group + modifier

```python
ng = D.node_groups.new("Scatter", 'GeometryNodeTree')
ng.is_modifier = True                                   # show in the modifier "Add" list
io = ng.interface
s_geo  = io.new_socket("Geometry", in_out='INPUT',  socket_type='NodeSocketGeometry')   # first geometry in/out = modifier's mesh
s_dens = io.new_socket("Density",  in_out='INPUT',  socket_type='NodeSocketFloat')
s_dens.default_value = 10.0; s_dens.min_value = 0.0
s_inst = io.new_socket("Instance", in_out='INPUT',  socket_type='NodeSocketObject')
s_seed = io.new_socket("Seed",     in_out='INPUT',  socket_type='NodeSocketInt')
io.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
# panels: p = io.new_panel("Advanced"); io.new_socket("X", in_out='INPUT', socket_type='NodeSocketFloat', parent=p)
md = ob.modifiers.new("Scatter", 'NODES'); md.node_group = ng
```
- 4.x only: `ng.interface.new_socket(name, description="", in_out=, socket_type=, parent=None)`; `ng.inputs.new` / `ng.outputs.new` no longer exist. Also `interface.remove(item)`, `move(item, to_position)`, `clear()`.
- Socket types: `NodeSocketGeometry`, `NodeSocketFloat`, `NodeSocketInt`, `NodeSocketBool`, `NodeSocketVector`, `NodeSocketColor`, `NodeSocketRotation`, `NodeSocketMatrix`, `NodeSocketString`, `NodeSocketMenu`, `NodeSocketObject`, `NodeSocketCollection`, `NodeSocketMaterial`, `NodeSocketImage`, `NodeSocketTexture`.
- Interface socket props: `default_value`, `min_value`, `max_value`, `subtype` (e.g. `'DISTANCE'`, `'FACTOR'`), `hide_value`, `hide_in_modifier`, `force_non_field`, `default_input` (`'VALUE'`, `'POSITION'`, `'NORMAL'`, `'INDEX'`, `'ID_OR_INDEX'`: implicit field when unlinked), `attribute_domain`, `description`.
- `ob.modifiers.new(..., 'NODES')` gives an empty modifier (no group); the UI "New" button's default group is not created.

## Modifier inputs: identifiers, not names
Modifier values are ID properties keyed by the socket **identifier** (`Socket_1`, `Socket_2` …; assets made in older versions use `Input_1`):

```python
ids = {i.name: i.identifier for i in ng.interface.items_tree
       if i.item_type == 'SOCKET' and i.in_out == 'INPUT'}
md[ids["Density"]] = 2.0
md[ids["Instance"]] = D.objects["Rock"]                  # object / collection / material inputs take the datablock
md[ids["Seed"]] = 7
ob.update_tag()                                          # make sure the modifier re-evaluates
```
- Per input also `"<id>_use_attribute"` (bool) and `"<id>_attribute_name"` (str) — drive the input from a mesh attribute instead of a value (field-capable inputs only).
- Geometry inputs have no modifier value. Names are not unique; identifiers are stable while the socket exists.
- Tools: `add_modifiers=[{"type": "NODES", "node_group": "Scatter", "inputs": {"Density": 2.0, "Instance": "Rock"}}]` maps names for you; `properties` takes `"modifiers['Scatter']['Socket_1']"`.
- Outputs to attributes: non-geometry group outputs become `"<id>_attribute_name"` on the modifier (name of the attribute to write).

## Nodes and links

```python
N, L = ng.nodes, ng.links
gin = N.new('NodeGroupInput');  gin.location = (-600, 0)
gout = N.new('NodeGroupOutput'); gout.location = (600, 0)
dist = N.new('GeometryNodeDistributePointsOnFaces'); dist.distribute_method = 'RANDOM'    # or 'POISSON'
L.new(gin.outputs["Geometry"], dist.inputs["Mesh"])      # links.new(from_socket, to_socket)
dist.inputs["Seed"].default_value = 3                    # unlinked input value
```
Group Input/Output sockets carry the interface names (`gin.outputs["Density"]`). Node settings (enums) are node properties: `data_type`, `domain`, `operation`, `mode`. Set enum properties **before** linking: they change which sockets are available, and name lookup of an unavailable socket can raise `KeyError` (e.g. `Density` in `POISSON` mode, which uses `Distance Min`, `Density Max`, `Density Factor`). Check `[s.name for s in node.inputs if s.enabled]`. Layout: `node.location` (x right, y up); does not affect results.

## Fields
Fields are per-element functions (Position, Normal, Index, Random Value, Noise …) evaluated in the context of the geometry node they plug into (diamond sockets). A field only gets values where it is consumed: `Set Position.Offset`, a `Selection`, `Store Named Attribute.Value`. To keep a field value across a topology change, capture it (`GeometryNodeCaptureAttribute`) or store it as a named attribute. Single values (circle sockets) cannot take fields; `force_non_field` on interface sockets enforces that.

## Recipes

### Scatter instances on a surface
```python
dist = N.new('GeometryNodeDistributePointsOnFaces')   # in: Mesh, Selection, Distance Min, Density Max, Density, Density Factor, Seed; out: Points, Normal, Rotation
oi   = N.new('GeometryNodeObjectInfo')                # in: Object, As Instance; out: Transform, Location, Rotation, Scale, Geometry
iop  = N.new('GeometryNodeInstanceOnPoints')          # in: Points, Selection, Instance, Pick Instance, Instance Index, Rotation, Scale; out: Instances
rnd  = N.new('FunctionNodeRandomValue'); rnd.data_type = 'FLOAT'
rnd.inputs[2].default_value = 0.7; rnd.inputs[3].default_value = 1.3     # Min/Max of the FLOAT variant (identifiers Min_001/Max_001)
real = N.new('GeometryNodeRealizeInstances')          # only when real geometry is needed (export, booleans)
L.new(gin.outputs["Geometry"], dist.inputs["Mesh"])
L.new(gin.outputs["Density"], dist.inputs["Density"]); L.new(gin.outputs["Seed"], dist.inputs["Seed"])
L.new(gin.outputs["Instance"], oi.inputs["Object"])
L.new(dist.outputs["Points"], iop.inputs["Points"]);  L.new(oi.outputs["Geometry"], iop.inputs["Instance"])
L.new(dist.outputs["Rotation"], iop.inputs["Rotation"]); L.new(rnd.outputs[1], iop.inputs["Scale"])   # FLOAT result is outputs[1] (Value_001); [0] is the vector one
L.new(iop.outputs["Instances"], real.inputs["Geometry"]); L.new(real.outputs["Geometry"], gout.inputs["Geometry"])
```
Keep the source surface: `GeometryNodeJoinGeometry` (one multi-input `Geometry` socket — link several times). Collection of variants: `GeometryNodeCollectionInfo` (`Separate Children`=True, `Reset Children`=True) → `Instance` + `Pick Instance`=True. Instances stay cheap; realize only for export/apply.

### Noise displacement along normals
```python
noise = N.new('ShaderNodeTexNoise')          # GN shows Vector, Scale, Detail, Roughness, Lacunarity, Distortion (3D); out: Fac, Color
nrm   = N.new('GeometryNodeInputNormal')
sub   = N.new('ShaderNodeMath');       sub.operation = 'SUBTRACT'; sub.inputs[1].default_value = 0.5
scale = N.new('ShaderNodeVectorMath'); scale.operation = 'SCALE'       # inputs: Vector, (Vector), Scale
setp  = N.new('GeometryNodeSetPosition')     # in: Geometry, Selection, Position, Offset
L.new(noise.outputs["Fac"], sub.inputs[0])
L.new(nrm.outputs["Normal"], scale.inputs[0]); L.new(sub.outputs[0], scale.inputs["Scale"])
L.new(scale.outputs["Vector"], setp.inputs["Offset"])
```
Noise samples Position by default (unlinked Vector). Displacement needs density: `GeometryNodeSubdivisionSurface` / `GeometryNodeSubdivideMesh` first.

### Other building blocks
| Goal | Nodes (type ids) |
|---|---|
| Mesh → points | `GeometryNodeMeshToPoints` (`mode` `'VERTICES'`/`'EDGES'`/`'FACES'`/`'CORNERS'`; in: Mesh, Selection, Position, Radius) |
| Tube / cable along curve | `GeometryNodeCurveToMesh` (Curve, Profile Curve, Scale, Fill Caps) + `GeometryNodeCurvePrimitiveCircle` (Resolution, Radius) as profile; `GeometryNodeSetCurveRadius`; `GeometryNodeResampleCurve` (Count) |
| Mesh edges → curve | `GeometryNodeMeshToCurve` |
| Write attribute | `GeometryNodeStoreNamedAttribute` (`data_type` `'FLOAT'`/`'FLOAT_VECTOR'`/`'FLOAT_COLOR'`/`'BOOLEAN'`/`'INT'`/`'FLOAT2'`…, `domain` `'POINT'`/`'EDGE'`/`'FACE'`/`'CORNER'`/`'CURVE'`/`'INSTANCE'`; in: Geometry, Selection, Name, Value) |
| Read attribute | `GeometryNodeInputNamedAttribute` (`data_type`; in: Name; out: Attribute, Exists) |
| Primitives | `GeometryNodeMeshCube`, `GeometryNodeMeshGrid`, `GeometryNodeMeshUVSphere`, `GeometryNodeMeshIcoSphere`, `GeometryNodeMeshCylinder`, `GeometryNodeMeshCircle`, `GeometryNodeMeshLine`, `GeometryNodeCurvePrimitiveLine` |
| Transform / merge | `GeometryNodeTransform`, `GeometryNodeJoinGeometry`, `GeometryNodeMergeByDistance`, `GeometryNodeDeleteGeometry` (`domain`, `mode`), `GeometryNodeSeparateGeometry` |
| Materials / shading | `GeometryNodeSetMaterial` (Material input), `GeometryNodeSetShadeSmooth` |
| Math | `ShaderNodeMath`, `ShaderNodeVectorMath` (`operation`), `ShaderNodeMapRange`, `FunctionNodeCompare`, `ShaderNodeCombineXYZ` / `ShaderNodeSeparateXYZ`, `GeometryNodeSwitch` (`input_type`) |
| Inputs | `GeometryNodeInputPosition`, `GeometryNodeInputNormal`, `GeometryNodeInputIndex`, `GeometryNodeInputSceneTime`, `GeometryNodeSelfObject` |
| Rotation | `FunctionNodeAlignRotationToVector`, `FunctionNodeRotateRotation`, `GeometryNodeRotateInstances`, `GeometryNodeTranslateInstances` |
| Sampling | `GeometryNodeRaycast`, `GeometryNodeProximity`, `GeometryNodeSampleNearestSurface`, `GeometryNodeSampleIndex`, `GeometryNodeBoundBox` |

## Zones
Zones are an input/output node pair; pair them, then add items on the **output** node.

```python
# Repeat zone: run the body N times
ri = N.new('GeometryNodeRepeatInput'); ro = N.new('GeometryNodeRepeatOutput')
ri.pair_with_output(ro)                    # default item "Geometry"
ro.repeat_items.new('FLOAT', "Value")      # (socket_type, name): 'FLOAT' 'INT' 'BOOLEAN' 'VECTOR' 'RGBA' 'ROTATION' 'GEOMETRY' ...
ri.inputs["Iterations"].default_value = 5  # ri outputs: Iteration, Geometry, Value
# body: ri.outputs["Geometry"] → ... → ro.inputs["Geometry"];  result: ro.outputs["Geometry"]

# Simulation zone: state carried frame to frame (needs playback / bake)
si = N.new('GeometryNodeSimulationInput'); so = N.new('GeometryNodeSimulationOutput')
si.pair_with_output(so)                    # si outputs: Delta Time, Geometry; so inputs: Skip, Geometry
so.state_items.new('VECTOR', "Velocity")

# For Each Element zone (4.3+): body runs per element of the input geometry's domain
fi = N.new('GeometryNodeForeachGeometryElementInput'); fo = N.new('GeometryNodeForeachGeometryElementOutput')
fi.pair_with_output(fo); fo.domain = 'FACE'  # fi in: Geometry, Selection; out: Index, Element
# fo.input_items / main_items / generation_items hold the zone's sockets
```
Simulation results are cached per frame from the start frame; after editing the graph, go to the start frame (`C.scene.frame_set(C.scene.frame_start)`) or bake (Bake node `GeometryNodeBake` / modifier `bakes`).

## Verify
- Evaluated result: `ev = ob.evaluated_get(C.evaluated_depsgraph_get()); len(ev.data.vertices)`. Unrealized instances are not in `ev.data`; count them with `sum(1 for i in dg.object_instances if i.is_instance and i.parent and i.parent.original == ob)`.
- Errors and warnings: `md.node_warnings` (4.5) and `blender_get_object` modifier info; a red node usually means a field linked into a single-value socket or a missing input.
- Look: `blender_capture_view(frame=[ob.name])`.
