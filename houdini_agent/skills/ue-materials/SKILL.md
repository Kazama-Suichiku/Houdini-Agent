---
name: ue-materials
description: UE materials from Python — build a master material node graph (texture / scalar / vector parameters, channel-packed ORM, UV tiling), material instances and their parameters, reading parameters back, assigning materials to actors and mesh slots, batch instances from texture sets (e.g. Houdini / Labs bakes), blend mode / two-sided / usage flags. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE materials from Python

Entry point: `unreal.MaterialEditingLibrary` (graph editing, instance parameters, recompile). Create assets with `AssetToolsHelpers.get_asset_tools().create_asset(...)`. Basics (assets, actors, undo): `ue-editor-core`. Importing textures and their sRGB / compression settings: `ue-import`.

## Rules
- Prefer one master material + many material instances: instances are cheap and need no shader recompile.
- `set_material_instance_*_parameter_value` can return `False` even when the value was set — read the value back with `get_material_instance_*_parameter_value` instead of trusting the return value.
- Parameters are found by name; names must match the parameter expression's `parameter_name` exactly.
- Normal-map samplers need `sampler_type = SAMPLERTYPE_NORMAL` and a normal-map default texture (`/Engine/EngineMaterials/DefaultNormal`); channel-packed masks (ORM) need `SAMPLERTYPE_LINEAR_COLOR` and textures imported with sRGB off. A sampler/texture mismatch only shows up as a compile error when the shader compiles.
- Shaders compile asynchronously; headless (`-nullrhi`) nothing compiles, so statistics read 0 — graph structure and parameters are still correct.
- Output pin names for `connect_material_*`: `""` = default output, texture samples have `"RGB"`, `"R"`, `"G"`, `"B"`, `"A"`, `"RGBA"`. Input names: math nodes `"A"` / `"B"`, texture samples `"UVs"`.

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
    orm = _tex_param(m, "ORMTex", -800, 350, unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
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

Other nodes: `MaterialExpressionConstant` / `Constant3Vector` (`constant`), `ScalarParameter` / `VectorParameter` (`parameter_name`, `default_value`), `LinearInterpolate` (inputs `A`, `B`, `Alpha`), `Add`, `Multiply`, `OneMinus`, `StaticSwitchParameter`, `MaterialFunctionCall` (`material_function`). Look up others with `ue_api_search` (category `material`). Inspect an existing graph: `MEL.get_material_property_input_node(m, prop)`, `MEL.get_inputs_for_material_expression(m, expr)`, `MEL.get_material_expression_input_names(expr)`.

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

## Material settings
- Blend mode / two sided / shading model: `m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)`, `("two_sided", True)`, `("shading_model", unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)` — foliage cards are usually Masked + two sided. Then `MEL.recompile_material(m)`.
- Usage flags (the material must be allowed on that kind of mesh): `MEL.set_material_usage(m, unreal.MaterialUsage.MATUSAGE_INSTANCED_STATIC_MESHES)`; check with `MEL.has_material_usage(...)`. Set it on masters used by instanced meshes / foliage before placing them.

## Limits
- Material functions: create with `MaterialFunctionFactoryNew`, edit with `create_material_expression_in_function`; layer stacks (Material Layers) are only partly scriptable.
- Landscape materials (layer blend nodes) are covered in `ue-landscape`.
- No API returns shader compile errors directly; open the material in the editor or check the Output Log if a material renders as the default checker.
