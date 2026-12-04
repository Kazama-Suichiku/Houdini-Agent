---
name: ue-materials
description: UE materials — reading and editing material graphs the way Houdini node networks are handled (ue_material_graph / ue_material_edit / ue_material_restore / ue_material_node_types; material functions as the hierarchy, like subnets; collapsing nodes into a material function; checkpoints; compile errors with the failing node), building a master material from Python (texture / scalar / vector parameters, channel-packed ORM, UV tiling), material instances and their parameters, assigning materials to actors and mesh slots, batch instances from texture sets (e.g. Houdini / Labs bakes), blend mode / two-sided / usage flags. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "2.0"
  version_ue: "5.7"
---

# UE materials

Material graphs are node networks: read and change them with the `ue_material_*` tools (helper plugin 1.6, see `ue_status`), the way node networks are read and edited in Houdini. Python (`unreal.MaterialEditingLibrary`) is for creating assets, instances and bulk jobs. Basics (assets, actors): `ue-editor-core`. Importing textures and their sRGB / compression settings: `ue-import`. When the result looks wrong on screen: `ue-render-debug`.

## Graph tools

| tool | Houdini analogue | use |
|---|---|---|
| `ue_material_graph(asset)` | `get_network_structure` | overview: settings, which node feeds each material output, functions used, parameters, comments, orphan nodes, node list (class, caption, non-default props, `in` = `input←node.pin`, `open_inputs`); paged (`offset`) |
| `ue_material_graph(asset, path="CallNode/CallNode")` | entering a subnet | the graph inside a material function called from this material |
| `ue_material_graph(asset, node=…)` | `get_node_parameters` | one node in full: every property with type, value as UE text, enum options |
| `ue_material_graph(asset, search=…)` / `selected=true` | `find_nodes_by_param` / `read_selection` | find nodes; nodes the user selected in the material editor |
| `ue_material_edit(asset, ops, save?)` | node edits + `check_errors` | a batch of edits applied together; one failure rolls the whole batch back; recompiles and returns `compile_errors` (with node names), `orphans`, `unused_parameters`, `stats`, `used_by` (functions) |
| `ue_material_restore(asset, checkpoint?)` | checkpoints | list / roll back; the first edit of each turn leaves one automatically |
| `ue_material_node_types(query)` | `search_node_types` | node classes with their input / output / property names, and ready-made material functions (project + `/Engine/Functions`) |

Nodes are addressed by node name (`MaterialExpressionMultiply_3`); nodes made in the same `ue_material_edit` call by the `id` you gave them.

## Hierarchy: material functions, not one flat graph
- A material function is the subnet of a material graph. Keep the top-level graph short: one function per job (base layer, snow, wetness, detail normal, wind); the main graph only blends their outputs and feeds the material outputs.
- Before building a block, look for an existing function: `ue_material_node_types(query, kind="function")` (engine library: `BlendAngleCorrectedNormals`, `WorldAlignedTexture`, `CheapContrast`, `HeightLerp` …). Reuse it with a `call` op.
- To structure an existing flat graph: read it, pick a block whose nodes only serve one job, then `collapse` it — links coming in become function inputs, links going out (to nodes or material outputs) become function outputs, a call node takes its place. Name functions `MF_<Job>` next to the material (`/Game/…/Functions/MF_Snow`).
- Editing a function changes every material that calls it: `used_by` in the result lists them; check their `compile_errors` too.
- Comment boxes (`comment` op) are only labels inside one graph (like network boxes); they do not replace functions.
- Engine assets (`/Engine/…`) are read-only references: duplicate into the project before changing.

## Editing workflow
1. `ue_material_graph` overview → `path` into functions / `node` details for the part to change.
2. `ue_material_node_types` for class names and pin names you are not sure of.
3. One `ue_material_edit` with all ops for the change (`save` false).
4. `compile_errors` empty, no unintended `orphans` → look at it (`ue_capture_viewport`, `ue_probe_pixel`) → `ue_material_edit(asset, ops=[{"op": "layout"}], save=true)` or `ue_save`. Wrong turn → `ue_material_restore`.

```text
ue_material_edit(asset="/Game/M/M_Rock", ops=[
  {"op": "call", "function": "/Engine/Functions/Engine_MaterialFunctions01/ImageAdjustment/CheapContrast", "id": "cc", "x": -500, "y": 0},
  {"op": "add", "class": "ScalarParameter", "id": "k", "x": -800, "y": 120, "props": {"ParameterName": "Contrast", "DefaultValue": 0.5}},
  {"op": "connect", "from": "MaterialExpressionTextureSampleParameter2D_0", "from_output": "R", "to": "cc", "to_input": "In"},
  {"op": "connect", "from": "k", "to": "cc", "to_input": "Contrast"},
  {"op": "connect", "from": "cc", "to_property": "Roughness"}])
ue_material_edit(asset="/Game/M/M_Rock", ops=[
  {"op": "collapse", "nodes": ["MaterialExpressionWorldPosition_0", "MaterialExpressionDotProduct_1", "…"],
   "function": "/Game/M/Functions/MF_SnowMask", "id": "snow"},
  {"op": "comment", "text": "Snow", "nodes": ["snow"]}])
```

Property values in `props` are UE text, exactly as `node=` details print them: `0.5`, `"(R=1,G=0.5,B=0,A=1)"`, `"SAMPLERTYPE_Normal"`, `"/Game/T/T_Rock.T_Rock"`, `True`. Pin names: `""` = default output, `(default)` (or `""`) = an unnamed input such as a FunctionOutput's; texture samples `RGB` `R` `G` `B` `A` `RGBA`; math nodes `A` / `B`; `LinearInterpolate` `A` `B` `Alpha`; samplers `UVs`; function calls use the function's input / output names (shown in the overview). New function from scratch: create the asset in Python (`MaterialFunctionFactoryNew`), then `ue_material_edit` on it with `FunctionInput` (`InputName`, `InputType`) / `FunctionOutput` (`OutputName`) nodes.

## Rules
- Prefer one master material + many material instances: instances are cheap and need no shader recompile. Material instances have no graph — the graph tools point to the parent; instance values go through `MEL.set_material_instance_*_parameter_value`.
- `set_material_instance_*_parameter_value` can return `False` even when the value was set — read the value back with `get_material_instance_*_parameter_value` instead of trusting the return value.
- Parameters are found by name; names must match the parameter expression's `parameter_name` exactly.
- Normal-map samplers need `sampler_type = SAMPLERTYPE_NORMAL` and a normal-map default texture (`/Engine/EngineMaterials/DefaultNormal`); channel-packed masks (ORM) need `SAMPLERTYPE_LINEAR_COLOR` and a linear (sRGB off) texture — the default texture too (`/Engine/EngineMaterials/BaseFlattenLinearColor`). A sampler / texture mismatch only shows up as a compile error.
- Shaders compile asynchronously; headless (`-nullrhi`) nothing compiles, so statistics read 0 and compile errors stay empty — graph structure and parameters are still correct.

## Master PBR material

```python
MEL = unreal.MaterialEditingLibrary
ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
EAS = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)


def create_asset(name, folder, cls, factory):
    """Create (or replace) an asset of a class with its factory."""
    path = "%s/%s" % (folder, name)
    if EAS.does_asset_exist(path):
        EAS.delete_asset(path)
    return ASSET_TOOLS.create_asset(name, folder, cls, factory)


def _tex_param(mat, name, x, y, sampler=None, default=None):
    e = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, x, y)
    e.set_editor_property("parameter_name", name)
    if sampler is not None:
        e.set_editor_property("sampler_type", sampler)
    if default is not None:
        e.set_editor_property("texture", unreal.load_asset(default))
    return e


def create_pbr_master(name, folder):
    """Master material: BaseColorTex, NormalTex, ORMTex (R=AO, G=roughness, B=metallic), Tiling scalar."""
    m = create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
    bc = _tex_param(m, "BaseColorTex", -800, -250)
    nm = _tex_param(m, "NormalTex", -800, 50, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL,
                    "/Engine/EngineMaterials/DefaultNormal")
    orm = _tex_param(m, "ORMTex", -800, 350, unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR,
                     "/Engine/EngineMaterials/BaseFlattenLinearColor")   # linear default: an sRGB one does not compile
    MEL.connect_material_property(bc, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(nm, "RGB", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(orm, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    MEL.connect_material_property(orm, "G", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(orm, "B", unreal.MaterialProperty.MP_METALLIC)
    # UV tiling: TexCoord * Tiling -> UVs of every sampler
    uv = MEL.create_material_expression(m, unreal.MaterialExpressionTextureCoordinate, -1250, 0)
    tiling = MEL.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -1250, 150)
    tiling.set_editor_property("parameter_name", "Tiling")
    tiling.set_editor_property("default_value", 1.0)
    mul = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, -1050, 50)
    MEL.connect_material_expressions(uv, "", mul, "A")
    MEL.connect_material_expressions(tiling, "", mul, "B")
    for s in (bc, nm, orm):
        MEL.connect_material_expressions(mul, "", s, "UVs")
    MEL.layout_material_expressions(m)
    MEL.recompile_material(m)
    EAS.save_loaded_asset(m)
    return m
```
<!-- ue-check:
m = create_pbr_master("M_SkillPBR", "/Game/SkillTest/ue-materials")
print(MEL.get_texture_parameter_names(m), MEL.get_scalar_parameter_names(m), MEL.get_num_material_expressions(m))
print(MEL.get_material_property_input_node_output_name(m, unreal.MaterialProperty.MP_ROUGHNESS))
-->

Other nodes: `MaterialExpressionConstant` / `Constant3Vector` (`constant`), `ScalarParameter` / `VectorParameter` (`parameter_name`, `default_value`), `LinearInterpolate` (inputs `A`, `B`, `Alpha`), `Add`, `Multiply`, `OneMinus`, `StaticSwitchParameter`, `MaterialFunctionCall` (`material_function`). Look up others with `ue_material_node_types`. Graphs that already exist: the graph tools above.

## Material instances

```python
def create_material_instance(name, folder, parent, scalars=None, vectors=None, textures=None):
    """Instance of a parent material with parameter overrides; returns the instance.
    vectors: {name: (r, g, b, a)}; textures: {name: texture asset path}."""
    mi = create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, unreal.load_asset(parent) if isinstance(parent, str) else parent)
    for k, v in (scalars or {}).items():
        MEL.set_material_instance_scalar_parameter_value(mi, k, float(v))
    for k, v in (vectors or {}).items():
        MEL.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*v))
    for k, v in (textures or {}).items():
        MEL.set_material_instance_texture_parameter_value(mi, k, unreal.load_asset(v))
    MEL.update_material_instance(mi)
    EAS.save_loaded_asset(mi)
    return mi


def material_parameters(mat):
    """Parameter names and current values of a material or material instance."""
    inst = isinstance(mat, unreal.MaterialInstance)
    out = {}
    for n in MEL.get_scalar_parameter_names(mat):
        out[str(n)] = MEL.get_material_instance_scalar_parameter_value(mat, n) if inst else MEL.get_material_default_scalar_parameter_value(mat, n)
    for n in MEL.get_vector_parameter_names(mat):
        v = MEL.get_material_instance_vector_parameter_value(mat, n) if inst else MEL.get_material_default_vector_parameter_value(mat, n)
        out[str(n)] = (v.r, v.g, v.b, v.a)
    for n in MEL.get_texture_parameter_names(mat):
        t = MEL.get_material_instance_texture_parameter_value(mat, n) if inst else MEL.get_material_default_texture_parameter_value(mat, n)
        out[str(n)] = t.get_path_name() if t else None
    return out
```
<!-- ue-check:
m = create_pbr_master("M_SkillPBR", "/Game/SkillTest/ue-materials")
mi = create_material_instance("MI_SkillRock", "/Game/SkillTest/ue-materials", m, scalars={"Tiling": 4},
                              textures={"BaseColorTex": "/Engine/EngineResources/DefaultTexture.DefaultTexture"})
print(material_parameters(mi))
-->

## Assigning materials

```python
def assign_material(actor, material, slot=0):
    """Override a material slot on every static mesh component of a level actor (undoable)."""
    mat = unreal.load_asset(material) if isinstance(material, str) else material
    comps = actor.get_components_by_class(unreal.StaticMeshComponent)
    for c in comps:
        c.modify()
        c.set_material(slot, mat)
    return len(comps)


def set_mesh_default_material(mesh_path, material, slot=0):
    """Change the default material of a static mesh asset slot (affects every placement)."""
    mesh = unreal.load_asset(mesh_path)
    mesh.modify()
    mesh.set_material(slot, unreal.load_asset(material) if isinstance(material, str) else material)
    EAS.save_loaded_asset(mesh)
    return [str(s.material_slot_name) for s in mesh.static_materials]
```
<!-- ue-check:
m = create_pbr_master("M_SkillPBR", "/Game/SkillTest/ue-materials")
mi = create_material_instance("MI_SkillRock", "/Game/SkillTest/ue-materials", m)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
a = actors.spawn_actor_from_object(unreal.load_asset("/Engine/BasicShapes/Cube.Cube"), unreal.Vector(0, 0, 0))
print(assign_material(a, mi), a.get_components_by_class(unreal.StaticMeshComponent)[0].get_material(0).get_name())
actors.destroy_actor(a)
EAS.duplicate_asset("/Engine/BasicShapes/Cube", "/Game/SkillTest/ue-materials/SM_Cube")
print(set_mesh_default_material("/Game/SkillTest/ue-materials/SM_Cube", mi),
      unreal.load_asset("/Game/SkillTest/ue-materials/SM_Cube").get_material(0).get_name())
-->

## Batch instances from texture sets

Texture sets exported from Houdini (Labs Maps Baker, COP bakes) usually follow `T_<Name>_<Suffix>`. Group by name, map suffixes to the master's parameters, make one instance per set.

```python
SUFFIX_TO_PARAM = {"bc": "BaseColorTex", "basecolor": "BaseColorTex", "albedo": "BaseColorTex", "d": "BaseColorTex",
                   "n": "NormalTex", "normal": "NormalTex", "orm": "ORMTex", "mra": "ORMTex"}


def instances_from_texture_sets(texture_folder, parent, out_folder):
    """One material instance per texture set in a folder. Returns {set name: instance path}."""
    sets = {}
    for path in EAS.list_assets(texture_folder, recursive=False):
        asset = unreal.load_asset(path)
        if not isinstance(asset, unreal.Texture2D):
            continue
        base = asset.get_name()
        if base.lower().startswith("t_"):
            base = base[2:]
        stem, _, suffix = base.rpartition("_")
        param = SUFFIX_TO_PARAM.get(suffix.lower())
        if stem and param:
            sets.setdefault(stem, {})[param] = asset.get_path_name()
    out = {}
    for stem, textures in sorted(sets.items()):
        mi = create_material_instance("MI_" + stem, out_folder, parent, textures=textures)
        out[stem] = mi.get_path_name()
    return out
```
<!-- ue-check:
f = "/Game/SkillTest/ue-materials/Tex"
EAS.make_directory(f)
for n in ("T_Rock_BC", "T_Rock_N", "T_Rock_ORM", "T_Bark_BC"):
    EAS.duplicate_asset("/Engine/EngineResources/DefaultTexture", f + "/" + n)
m = create_pbr_master("M_SkillPBR", "/Game/SkillTest/ue-materials")
res = instances_from_texture_sets(f, m, "/Game/SkillTest/ue-materials/MI")
print(res)
print(material_parameters(unreal.load_asset(res["Rock"])))
-->

## Helper calls from Python

`ue_execute_python` scripts can use the same plugin calls as the graph tools (`unreal.HoudiniAgentMaterialLibrary`; on failure they return None / False / "", and `unreal.HoudiniAgentLandscapeLibrary.get_last_error()` says why): `describe_graph(m)` / `describe_node(m, name)` (JSON text), `find_node(m, name)`, `set_node_property(node, prop, ue_text)`, `disconnect_input(node, input)`, `disconnect_property(m, unreal.MaterialProperty.MP_…)`, `set_node_position(node, x, y)`, `add_comment(m, text, x, y, w, h)`, `collapse_to_function(m, [names], "/Game/…/MF_X")`, `snapshot(m)` / `restore(m, snap)`, `get_compile_errors(m)` (after `MEL.recompile_material(m)`).

```python
import json

HML = unreal.HoudiniAgentMaterialLibrary


def describe_material(m):
    """Graph of a material / material function as a dict (settings, outputs, nodes, comments)."""
    text = HML.describe_graph(m)
    if not text:
        raise RuntimeError(unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    return json.loads(text)


def compile_and_check(m):
    """Recompile and return the compile errors ([] = fine)."""
    MEL.recompile_material(m)
    return list(HML.get_compile_errors(m))
```
<!-- ue-check:
m = create_pbr_master("M_SkillPBR", "/Game/SkillTest/ue-materials")
print(compile_and_check(m))
g = describe_material(m)
print(len(g["nodes"]), [o["property"] for o in g["outputs"]])
mul = next(n for n in g["nodes"] if n["class"] == "MaterialExpressionMultiply")
node = HML.find_node(m, mul["name"])
snap = HML.snapshot(m)
assert HML.disconnect_input(node, "B") and HML.set_node_property(node, "ConstB", "3.0")
print(json.loads(HML.describe_node(m, mul["name"]))["props"]["ConstB"])
bad = MEL.create_material_expression(m, unreal.MaterialExpressionAppendVector, -400, 600)
MEL.connect_material_expressions(bad, "", node, "A")
print(compile_and_check(m))
m = HML.restore(m, snap)
print(compile_and_check(m), len(describe_material(m)["nodes"]) == len(g["nodes"]))
import threading
from houdini_agent.plugins.unreal import ue_material
r = ue_material.material_edit({"asset": m.get_path_name(), "_turn": "t1", "ops": [
    {"op": "collapse", "nodes": [mul["name"]] + [i["from"] for i in mul["inputs"] if i.get("from")],
     "function": "/Game/SkillTest/ue-materials/MF_Tiling", "id": "tiling"},
    {"op": "comment", "text": "UV tiling", "nodes": ["tiling"]}]}, threading.Event())
print(r["success"], r.get("error") or (r["result"]["created"], r["result"]["compile_errors"], r["result"].get("checkpoint")))
print(ue_material.material_graph({"asset": m.get_path_name(), "path": r["result"]["created"]["tiling"]}, threading.Event())["result"]["node_count"])
r2 = ue_material.material_edit({"asset": m.get_path_name(), "ops": [{"op": "delete", "node": "Nope"}]}, threading.Event())
print(r2["success"], r2["error"][:80])
print(ue_material.material_restore({"asset": m.get_path_name()}, threading.Event())["result"]["checkpoints"])
-->

## Material settings
- Blend mode / two sided / shading model: `m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)`, `("two_sided", True)`, `("shading_model", unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)` — foliage cards are usually Masked + two sided. Then `MEL.recompile_material(m)`.
- Usage flags (the material must be allowed on that kind of mesh): `MEL.set_material_usage(m, unreal.MaterialUsage.MATUSAGE_INSTANCED_STATIC_MESHES)`; check with `MEL.has_material_usage(...)`. Set it on masters used by instanced meshes / foliage before placing them.

## Limits
- Material Layers (layer stack assets) are only partly scriptable; use material functions for layering.
- Landscape materials (layer blend nodes) are covered in `ue-landscape`.
- Checkpoints live in the editor's memory and are gone after a restart. Without the helper plugin there are no graph tools and no compile errors: check the Output Log when a material renders as the default checker.
