---
name: ue-blueprint
description: Unreal Blueprints — read and edit node graphs with the ue_blueprint_graph / ue_blueprint_edit / ue_blueprint_restore / ue_blueprint_node_types tools (batches, rollback, compile errors on nodes, checkpoints); from editor Python, create Blueprint classes (Actor / Pawn / child of a Blueprint), add and configure components (SubobjectDataSubsystem), member variables and their defaults, and build graph logic (events, function calls, variable get/set, pin wiring and defaults, function graphs) through the Houdini Agent helper plugin; inspect existing graphs and run custom events in the editor to test them. Load before any Blueprint work through ue_execute_python. Verified on UE 5.7 and 5.5.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Blueprints from Python

## When to use / prerequisites
- Make or edit Blueprint classes: prefabs with components, variables, simple gameplay logic. Load `ue-editor-core` first.
- **Node graphs: use the tools, not Python.** `ue_blueprint_graph` reads a Blueprint (overview with graphs, variables,
  components and an exec-flow outline per event; `graph=` a path like `EventGraph`, `MyFunction`,
  `EventGraph/Collapsed Graph`; `node=`, `search=`, `selected=true` for the user's selection in the open editor).
  `ue_blueprint_edit` applies a batch of ops (add_var, event, call, get / set, branch, sequence, cast, macro, switch,
  make_struct, connect, default, delete, comment, collapse …) atomically, compiles and returns compiler errors with the
  node they belong to; the first edit of a turn leaves a checkpoint for `ue_blueprint_restore`.
  `ue_blueprint_node_types` searches the context-menu node types (English or editor-language titles) for `add_type`.
  The Python recipes below are for components, class defaults and quick scripted checks.
- Blueprint vs C++: Blueprint for level / prefab logic, tuning, prototypes and anything designers touch; C++
  (`ue-cpp`) for heavy per-frame math, new base classes, systems used by many Blueprints, or engine APIs Blueprint
  does not expose. A common split: C++ base class with BlueprintCallable / BlueprintImplementableEvent functions,
  Blueprint child for content and wiring.
- **UE Python can create Blueprints, components, variables and empty function graphs, but cannot add graph nodes or
  wire pins.** The Houdini Agent helper plugin does (`unreal.HoudiniAgentBlueprintLibrary`); it is loaded when the
  agent opens UE (`ue_status` says when it is missing).
- Compile (`BlueprintEditorLibrary.compile_blueprint`) after adding variables / components and before using them in
  nodes or reading the generated class.
- Graph logic can be tested in the editor without Play: a custom event or a function of a placed instance runs with
  `actor.call_method('Name')`.

## Entry points
| Need | API |
|---|---|
| Create / reparent | `BlueprintEditorLibrary.create_blueprint_asset_with_parent(path, parent_class)`, `reparent_blueprint`, `generated_class(bp)` / `bp.generated_class()` |
| Components | `unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)`: `k2_gather_subobject_data_for_blueprint`, `add_new_subobject(AddNewSubobjectParams)`, `rename_subobject`, `attach_subobject`, `delete_subobject`; `SubobjectDataBlueprintFunctionLibrary.get_data / get_object / get_variable_name` |
| Variables | `BlueprintEditorLibrary.add_member_variable(bp, name, get_basic_type_by_name('real' / 'int' / 'bool' / 'string' / 'name'))`, `get_object_reference_type(cls)`, `get_struct_type(struct)`, `get_array_type(t)`, `set_blueprint_variable_instance_editable / _expose_on_spawn` |
| Defaults | `unreal.get_default_object(bp.generated_class())` (after compile) `.set_editor_property(...)` |
| Graphs | `BlueprintEditorLibrary.find_event_graph(bp)`, `find_graph(bp, name)`, `add_function_graph(bp, name)`, `remove_function_graph`, `remove_unused_nodes` |
| Nodes (helper) | `HoudiniAgentBlueprintLibrary.add_event_node / add_function_call_node / add_variable_node / connect_pins / break_pin_links / set_pin_default / get_node_pins / get_graph_nodes / get_node_title / remove_node / set_node_property / get_node_property / compile_blueprint` (False + compiler errors in `get_last_error()`) |

## Recipes

### 1. Create a Blueprint class with components
```python
BEL = unreal.BlueprintEditorLibrary
SDS = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
SOD = unreal.SubobjectDataBlueprintFunctionLibrary


def bp_create(path, parent=unreal.Actor, replace=False):
    """New Blueprint class at /Game/... path (parent: a class or another Blueprint's generated class)."""
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        if not replace:
            return unreal.load_asset(path)
        unreal.EditorAssetLibrary.delete_asset(path)
    return BEL.create_blueprint_asset_with_parent(path, parent)


def bp_components(bp):
    """{variable name: component template} of the Blueprint's own components."""
    out = {}
    for h in SDS.k2_gather_subobject_data_for_blueprint(bp):
        d = SOD.get_data(h)
        o = SOD.get_object(d)
        if isinstance(o, unreal.ActorComponent):
            out[str(SOD.get_variable_name(d))] = o
    return out


def bp_add_component(bp, cls, name, parent=None, **props):
    """Add a component (attached under `parent` — a component variable name — or the root) and set properties.
    Returns the component template (edit it like a component; changes are the Blueprint's defaults)."""
    handles = SDS.k2_gather_subobject_data_for_blueprint(bp)
    parent_h = handles[0]
    if parent:
        parent_h = next(h for h in handles if str(SOD.get_variable_name(SOD.get_data(h))) == parent)
    params = unreal.AddNewSubobjectParams(parent_handle=parent_h, new_class=cls, blueprint_context=bp)
    h, fail = SDS.add_new_subobject(params)
    if not SOD.is_handle_valid(h):
        raise RuntimeError('add_new_subobject %s: %s' % (name, fail))
    SDS.rename_subobject(h, unreal.Text(name))
    comp = SOD.get_object(SOD.get_data(h))
    for k, v in props.items():
        comp.set_editor_property(k, v)
    return comp
```
<!-- ue-check:
bp = bp_create('/Game/SkillTest/ue-blueprint/BP_Lamp', replace=True)
mesh = bp_add_component(bp, unreal.StaticMeshComponent, 'Body', static_mesh=unreal.load_asset('/Engine/BasicShapes/Cylinder.Cylinder'))
light = bp_add_component(bp, unreal.PointLightComponent, 'Bulb', parent='Body', intensity=2000.0)
light.set_editor_property('relative_location', unreal.Vector(0, 0, 120))
BEL.compile_blueprint(bp)
comps = bp_components(bp)
print(sorted(comps), comps['Bulb'].get_editor_property('intensity'))
assert {'Body', 'Bulb'} <= set(comps)
a = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(bp.generated_class(), unreal.Vector(0, 0, 0))
pl = a.get_components_by_class(unreal.PointLightComponent)[0]
print('instance light', pl.intensity, pl.get_attach_parent().get_name())
assert abs(pl.intensity - 2000) < 1e-3 and pl.get_attach_parent().get_name().startswith('Body')
unreal.EditorAssetLibrary.save_loaded_asset(bp)
-->

### 2. Variables and class defaults
```python
def bp_add_variable(bp, name, type_name='real', default=None, instance_editable=True):
    """type_name: 'real' (float/double), 'int', 'bool', 'string', 'name', 'text', or a pin type object
    (BEL.get_object_reference_type(unreal.StaticMesh), BEL.get_struct_type(unreal.Vector), BEL.get_array_type(t)).
    Compiles, then sets the class default when given."""
    t = BEL.get_basic_type_by_name(type_name) if isinstance(type_name, str) else type_name
    if not BEL.add_member_variable(bp, name, t):
        raise RuntimeError('add_member_variable %s failed (name taken?)' % name)
    BEL.set_blueprint_variable_instance_editable(bp, name, instance_editable)
    BEL.compile_blueprint(bp)
    if default is not None:
        bp_set_default(bp, name, default)


def bp_set_default(bp, prop, value):
    """Class default of a variable / inherited property (snake_case or the variable's own name)."""
    cdo = unreal.get_default_object(bp.generated_class())
    cdo.set_editor_property(prop, value)
    return cdo.get_editor_property(prop)
```
<!-- ue-check:
bp = unreal.load_asset('/Game/SkillTest/ue-blueprint/BP_Lamp')
bp_add_variable(bp, 'Speed', 'real', 45.0)
bp_add_variable(bp, 'Label', 'string', 'lamp')
bp_add_variable(bp, 'Meshes', BEL.get_array_type(BEL.get_object_reference_type(unreal.StaticMesh)))
cdo = unreal.get_default_object(bp.generated_class())
print(cdo.get_editor_property('Speed'), cdo.get_editor_property('Label'), cdo.get_editor_property('Meshes'))
assert abs(cdo.get_editor_property('Speed') - 45) < 1e-6 and cdo.get_editor_property('Label') == 'lamp'
-->

### 3. Graph logic: events, calls, variables, wires (helper)
Nodes are placed with the helper; pin names are the internal names `get_node_pins(node)` prints
(`name: in/out type [= default] [-> linked]`). Exec pins are `execute` (in) and `then` (out); a call's result is
`ReturnValue`; the target object is `self`. Function names are the C++ ones (`PrintString`, `K2_SetActorLocation`,
`K2_AddActorLocalRotation`, `MakeRotator`) — find them with `ue_api_search` (snake_case there) or the node's
tooltip; `function_owner` is the class that has the function (`unreal.SystemLibrary` = KismetSystemLibrary,
`unreal.MathLibrary` = KismetMathLibrary, `None` = the Blueprint's own / inherited functions).
Events: `ReceiveBeginPlay`, `ReceiveTick`, `ReceiveActorBeginOverlap` … (C++ names of "Event BeginPlay" etc.); any
other name makes a Custom Event. A new Blueprint already has greyed-out BeginPlay / Tick / Overlap nodes —
`add_event_node` returns and enables those.

```python
def bp_helper():
    lib = getattr(unreal, 'HoudiniAgentBlueprintLibrary', None)
    if lib is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch") '
                           'or install it with ue_setup(action="install_helper") (ask the user first)')
    return lib


def _bp_check(result, what):
    if not result:
        raise RuntimeError('%s: %s' % (what, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))
    return result


def bp_event(bp, name, pos=(0, 0), graph=None):
    graph = graph or BEL.find_event_graph(bp)
    return _bp_check(bp_helper().add_event_node(bp, graph, name, unreal.Vector2D(*pos)), 'event ' + name)


def bp_call(graph, owner, function, pos=(300, 0), **defaults):
    """Function call node; keyword args set input pin defaults (text form: 'Hello', 1.5, '(X=1,Y=2,Z=3)')."""
    node = _bp_check(bp_helper().add_function_call_node(graph, owner, function, unreal.Vector2D(*pos)), 'call ' + function)
    for pin, value in defaults.items():
        bp_default(node, pin, value)
    return node


def bp_var(graph, name, set_=False, pos=(0, 200)):
    return _bp_check(bp_helper().add_variable_node(graph, name, set_, unreal.Vector2D(*pos)), 'variable ' + name)


def bp_link(a, a_pin, b, b_pin):
    return _bp_check(bp_helper().connect_pins(a, a_pin, b, b_pin), 'link %s -> %s' % (a_pin, b_pin))


def bp_default(node, pin, value):
    if isinstance(value, bool):
        value = 'true' if value else 'false'
    return _bp_check(bp_helper().set_pin_default(node, pin, str(value)), 'default ' + pin)


def bp_chain(*nodes):
    """Wire exec pins in order: then → execute."""
    for a, b in zip(nodes, nodes[1:]):
        bp_link(a, 'then', b, 'execute')
```
<!-- ue-check:
bp = unreal.load_asset('/Game/SkillTest/ue-blueprint/BP_Lamp')
g = BEL.find_event_graph(bp)
begin = bp_event(bp, 'ReceiveBeginPlay')
bp_chain(begin, bp_call(g, unreal.SystemLibrary, 'PrintString', InString='lamp ready', Duration=5.0))
# Custom event "Spin": rotate by Speed degrees (variable → MakeRotator.Yaw → AddActorLocalRotation.DeltaRotation)
spin = bp_event(bp, 'Spin', (0, 400))
rot = bp_call(g, unreal.MathLibrary, 'MakeRotator', (250, 550))
bp_link(bp_var(g, 'Speed', pos=(0, 600)), 'Speed', rot, 'Yaw')
add = bp_call(g, None, 'K2_AddActorLocalRotation', (500, 400))
bp_link(rot, 'ReturnValue', add, 'DeltaRotation')
bp_chain(spin, add)
# Custom event "Lift": set Z location from a literal
lift = bp_event(bp, 'Lift', (0, 800))
bp_chain(lift, bp_call(g, None, 'K2_SetActorLocation', (300, 800), NewLocation='(X=0,Y=0,Z=500)'))
for bad in (lambda: bp_link(begin, 'nope', add, 'execute'), lambda: bp_call(g, None, 'NoSuchFunction')):
    try:
        bad()
        raise AssertionError('accepted')
    except RuntimeError as e:
        print('error ->', str(e)[:90])
BEL.compile_blueprint(bp)
a = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(bp.generated_class(), unreal.Vector(0, 0, 0))
a.call_method('Spin')
a.call_method('Spin')
a.call_method('Lift')
print('yaw', round(a.get_actor_rotation().yaw, 3), 'z', a.get_actor_location().z)
assert abs(a.get_actor_rotation().yaw - 90) < 1e-3 and abs(a.get_actor_location().z - 500) < 1e-3
unreal.EditorAssetLibrary.save_loaded_asset(bp)
-->

### 4. Function graphs
`add_function_graph(bp, name)` makes an empty function; its entry node (title = the function name) has a `then`
pin. Add a `FunctionResult` by wiring nothing — a function without outputs needs none. Call it like any function:
from other graphs with `bp_call(graph, None, name)` (after compile) or on an instance with `call_method`.

```python
def bp_function(bp, name):
    """(graph, entry node) of a new function graph."""
    g = BEL.add_function_graph(bp, name)
    entry = [n for n in bp_helper().get_graph_nodes(g) if isinstance(n, unreal.K2Node)][0]
    return g, entry
```
<!-- ue-check:
bp = unreal.load_asset('/Game/SkillTest/ue-blueprint/BP_Lamp')
fg, entry = bp_function(bp, 'ResetPose')
bp_chain(entry, bp_call(fg, None, 'K2_SetActorRotation', (300, 0), NewRotation='(Pitch=0,Yaw=0,Roll=0)'))
BEL.compile_blueprint(bp)
eg = BEL.find_event_graph(bp)
reset = bp_event(bp, 'Reset', (0, 1100))
bp_chain(reset, bp_call(eg, None, 'ResetPose', (300, 1100)))
BEL.compile_blueprint(bp)
a = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(bp.generated_class(), unreal.Vector(0, 0, 0))
a.call_method('Spin')
a.call_method('Reset')
print('entry pins', bp_helper().get_node_pins(entry), 'yaw after reset', a.get_actor_rotation().yaw)
assert abs(a.get_actor_rotation().yaw) < 1e-3
-->

### 5. Inspect an existing Blueprint
```python
def bp_describe(bp, graph_name=None):
    """Text dump of a graph: one line per node with its wired / non-default pins."""
    g = BEL.find_graph(bp, graph_name) if graph_name else BEL.find_event_graph(bp)
    lib = bp_helper()
    lines = []
    for n in lib.get_graph_nodes(g):
        pins = [p for p in lib.get_node_pins(n) if '->' in p or '=' in p]
        lines.append('%s [%s] %s' % (lib.get_node_title(n), n.get_name(), '; '.join(pins)))
    return '\n'.join(lines)
```
<!-- ue-check:
bp = unreal.load_asset('/Game/SkillTest/ue-blueprint/BP_Lamp')
txt = bp_describe(bp)
print(txt[:600])
assert 'K2Node_CustomEvent' in txt and '->' in txt
print(bp_describe(bp, 'ResetPose')[:300])
-->

## Pitfalls & limits
- Compile after adding variables / components, else `add_variable_node` and the generated class don't see them.
- Node titles are localized in a non-English editor (`get_node_title`); wire by pin **names** from `get_node_pins`.
- Float variables are type `real` (double); math nodes use the double names (`Multiply_DoubleDouble`, `Add_DoubleDouble`).
- `set_pin_default` takes Blueprint text form; structs as `(X=1,Y=2,Z=3)` / `(Pitch=0,Yaw=90,Roll=0)`; object pins an
  asset path. It fails on connected or output pins.
- Component templates from `bp_add_component` are class defaults: placed instances that overrode a value keep it.
- `call_method` runs the graph in the editor world (no Play); events that need gameplay (overlaps, input, Tick)
  only run in PIE / game.
- Animation Blueprint AnimGraphs (state machines, states, transitions, anim nodes) are built with the helper's
  `HoudiniAgentAnimGraphLibrary` — see **ue-animation** recipe 5b.
- Not possible (even with the helper): Widget Blueprint designer layout and timelines. Macros (ForEachLoop, DoOnce, Gate …) are placed with `ue_blueprint_edit` op `macro`.
  Delete nodes with `remove_node`; `BEL.remove_unused_nodes(bp)` cleans orphans.
