---
name: ue-import
description: Automated Unreal import from Python — FBX / OBJ / glTF / GLB meshes and PNG/TGA/EXR textures via AssetImportTask + Interchange pipeline overrides (combine meshes, Nanite, materials/textures on-off, uniform scale, offsets), post-import texture settings (sRGB / compression for normal, mask, height maps), batch-importing a folder, reimport, and the Houdini Y-up-metres to UE Z-up-centimetres conventions per format; load when bringing files from disk (e.g. Houdini exports) into a UE project. Verified on UE 5.7.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# UE import (Interchange era)

## When to use / prerequisites
- Getting files from disk into `/Game/...` without dialogs: meshes from Houdini, texture sets, whole export folders, reimport after a re-export.
- Houdini side (what to export, ROP parameters): load **game-engine-export**. Mesh settings after import (LOD, collision, Nanite later): **ue-mesh**.
- Plugins: Interchange (+ Interchange Editor) are on by default in 5.7 and handle FBX, OBJ, glTF/GLB and image files (`Interchange.FeatureFlags.Import.FBX` = 1). No extra plugin needed.

## Entry points
| Need | API |
|---|---|
| import any file | `unreal.AssetImportTask` + `unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([...])` |
| per-import mesh/material options | `unreal.InterchangeGenericAssetsPipeline` wrapped in `unreal.InterchangePipelineStackOverride` → `task.options` |
| reimport from the stored source file | `unreal.InterchangeManager.get_interchange_manager_scripted().reimport_asset(obj, unreal.ImportAssetParameters)` |
| texture settings | `Texture2D` editor properties `srgb`, `compression_settings`, `lod_group`, `flip_green_channel` |
| save | `unreal.get_editor_subsystem(unreal.EditorAssetSubsystem).save_loaded_assets(objs, False)` |
| export (round trip / test data) | `unreal.AssetExportTask` + `unreal.Exporter.run_asset_export_task` |

Pipeline sub-objects (edit in place, they are references): `pipe.mesh_pipeline` (InterchangeGenericMeshPipeline: `combine_static_meshes`, `build_nanite`, `collision` + `fallback_collision_type`, `generate_lightmap_u_vs`, `lod_group`, `import_static_meshes`, `import_skeletal_meshes`...), `pipe.common_meshes_properties` (`recompute_normals`, `keep_sections_separate`, `import_lods`, `vertex_color_import_option`...), `pipe.material_pipeline` (`import_materials`, `material_import`, `texture_pipeline.import_textures`), top level `import_offset_translation / _rotation / _uniform_scale`, `asset_type_sub_folders`.

## Recipes

### 1. Import files (any format)
```python
import os

def import_files(paths, dest, options=None, name=None, replace=True, save=False):
    """Import files into content folder `dest`; returns the loaded imported objects (meshes, materials, textures...).
    options: e.g. mesh_import_options(...) (Interchange stack override) or None = project default pipeline.
    name: destination asset name (honoured by Interchange for single-asset files like OBJ / textures)."""
    if isinstance(paths, str):
        paths = [paths]
    tasks = []
    for p in paths:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", os.path.abspath(p))
        t.set_editor_property("destination_path", dest)
        if name:
            t.set_editor_property("destination_name", name)
        t.set_editor_property("automated", True)          # no dialogs
        t.set_editor_property("replace_existing", replace)
        t.set_editor_property("replace_existing_settings", replace)
        t.set_editor_property("save", save)
        if options is not None:
            t.set_editor_property("options", options)
        tasks.append(t)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    out = []
    for t in tasks:
        out += [unreal.load_asset(p) for p in t.get_editor_property("imported_object_paths")]
    return [o for o in out if o]


def only(objs, cls):
    return [o for o in objs if isinstance(o, cls)]
```
<!-- ue-check:
objs = import_files(os.path.join(FIXTURES, "cube.obj"), "/Game/SkillTest/ue-import/obj", name="SM_CubeObj")
sm = only(objs, unreal.StaticMesh)[0]
bb = sm.get_bounding_box()
print(sm.get_path_name(), "min", bb.min, "max", bb.max)
# OBJ: no up-axis/unit conversion, only Y is negated (height 0..100 lands on -Y)
assert sm.get_name() == "SM_CubeObj" and abs(bb.min.y + 100) < 0.01 and abs(bb.max.z - 50) < 0.01
-->

Import runs synchronously in an automated task; `imported_object_paths` lists everything created (a glTF/FBX can also yield materials, textures, a `WorldGridMaterial` instance).

### 2. Interchange options: combine, Nanite, materials, scale
```python
def mesh_import_options(combine=False, nanite=True, materials=True, textures=True, uniform_scale=1.0,
                        rotation=None, translation=None, collision=True, lightmap_uvs=None, lod_group=None,
                        sub_folders=False):
    """Interchange pipeline override for AssetImportTask.options (FBX / OBJ / glTF / GLB).
    uniform_scale / rotation / translation are applied by FBX and glTF, ignored by OBJ."""
    pipe = unreal.InterchangeGenericAssetsPipeline()
    mp = pipe.get_editor_property("mesh_pipeline")
    mp.set_editor_property("combine_static_meshes", combine)
    mp.set_editor_property("build_nanite", nanite)
    mp.set_editor_property("collision", collision)      # import UCX_ or generate fallback (import_collision is deprecated)
    if "import_geometry_caches" in dir(mp):                    # 5.6+; class default True, project default False
        mp.set_editor_property("import_geometry_caches", False)
    if lightmap_uvs is not None:
        mp.set_editor_property("generate_lightmap_u_vs", lightmap_uvs)
    if lod_group:
        mp.set_editor_property("lod_group", lod_group)
    pipe.get_editor_property("common_meshes_properties").set_editor_property("compute_weighted_normals", True)
    mat = pipe.get_editor_property("material_pipeline")
    mat.set_editor_property("import_materials", materials)
    mat.get_editor_property("texture_pipeline").set_editor_property("import_textures", textures)
    pipe.set_editor_property("import_offset_uniform_scale", float(uniform_scale))
    if rotation is not None:
        pipe.set_editor_property("import_offset_rotation", rotation)
    if translation is not None:
        pipe.set_editor_property("import_offset_translation", translation)
    if "asset_type_sub_folders" in dir(pipe):                # 5.6+ (5.5 imports into one folder)
        pipe.set_editor_property("asset_type_sub_folders", sub_folders)
    ov = unreal.InterchangePipelineStackOverride()
    ov.add_pipeline(pipe)
    return ov
```
<!-- ue-check:
sme = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
objs = import_files(os.path.join(FIXTURES, "cube.obj"), "/Game/SkillTest/ue-import/opts", options=mesh_import_options(nanite=False))
sm = only(objs, unreal.StaticMesh)[0]
print("nanite after override:", sme.get_nanite_settings(sm).enabled)
assert sme.get_nanite_settings(sm).enabled is False
default = only(import_files(os.path.join(FIXTURES, "cube.obj"), "/Game/SkillTest/ue-import/dflt"), unreal.StaticMesh)[0]
print("nanite with project default:", sme.get_nanite_settings(default).enabled)
-->

Passing a bare `InterchangeGenericAssetsPipeline` as `task.options` is accepted but its values are **ignored** (5.7: the asset still records the pipeline, with defaults) — always wrap it in `InterchangePipelineStackOverride.add_pipeline`.

### 3. glTF / GLB (minimal writer for smoke tests)
```python
import json, struct

def write_box_glb(path, boxes):
    """Write a GLB with one mesh node per box; boxes = [(ox, sx, sy, sz)] in glTF metres (Y-up)."""
    buf, views, accs, meshes, nodes = b"", [], [], [], []
    for k, (ox, sx, sy, sz) in enumerate(boxes):
        v = [(ox + x, y, z) for x in (0, sx) for y in (0, sy) for z in (0, sz)]
        idx = []
        for a, b, c, d in [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]:
            idx += [a, b, c, a, c, d]
        for data, acc in [(b"".join(struct.pack("<3f", *p) for p in v),
                           {"componentType": 5126, "count": 8, "type": "VEC3",
                            "min": [min(p[i] for p in v) for i in range(3)], "max": [max(p[i] for p in v) for i in range(3)]}),
                          (b"".join(struct.pack("<H", i) for i in idx), {"componentType": 5123, "count": 36, "type": "SCALAR"})]:
            buf += b"\0" * (-len(buf) % 4)
            views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(data)})
            buf += data
            acc["bufferView"] = len(views) - 1
            accs.append(acc)
        meshes.append({"name": "part%d" % k, "primitives": [{"attributes": {"POSITION": 2 * k}, "indices": 2 * k + 1}]})
        nodes.append({"mesh": k, "name": "part%d" % k})
    buf += b"\0" * (-len(buf) % 4)
    js = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
                     "nodes": nodes, "meshes": meshes, "bufferViews": views, "accessors": accs,
                     "buffers": [{"byteLength": len(buf)}]}).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(buf), b"BIN\0") + buf
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
```
<!-- ue-check:
scratch = os.path.join(os.path.dirname(FIXTURES), "scratch_ue_import"); os.makedirs(scratch, exist_ok=True)
glb = os.path.join(scratch, "two.glb")
write_box_glb(glb, [(0, 1, 2, 1), (3, 1, 1, 1)])      # part0 is 2 m tall along glTF +Y
sep = only(import_files(glb, "/Game/SkillTest/ue-import/glb_sep"), unreal.StaticMesh)
print("default:", [m.get_path_name() for m in sep])  # project glTF pipeline: <dest>/<file>/StaticMeshes/partN
tall = [m for m in sep if m.get_name() == "part0"][0].get_bounding_box().max
print("part0 max (cm, Z-up):", tall)
assert len(sep) == 2 and abs(tall.z - 200) < 0.01 and abs(tall.y - 100) < 0.01
one = only(import_files(glb, "/Game/SkillTest/ue-import/glb_comb", options=mesh_import_options(combine=True, uniform_scale=0.5)), unreal.StaticMesh)
print("combined:", [m.get_path_name() for m in one], one[0].get_bounding_box().max)
assert len(one) == 1 and abs(one[0].get_bounding_box().max.x - 200) < 0.01   # 4 m * 100 * 0.5
-->

### 4. FBX
```python
def export_fbx(asset, path):
    """Export a StaticMesh to FBX (UE exporter) — handy for round-trip tests."""
    e = unreal.AssetExportTask()
    e.set_editor_property("object", asset)
    e.set_editor_property("filename", path)
    e.set_editor_property("automated", True)
    e.set_editor_property("prompt", False)
    e.set_editor_property("replace_identical", True)
    return unreal.Exporter.run_asset_export_task(e)
```
<!-- ue-check:
scratch = os.path.join(os.path.dirname(FIXTURES), "scratch_ue_import"); os.makedirs(scratch, exist_ok=True)
src = only(import_files(os.path.join(FIXTURES, "cube.obj"), "/Game/SkillTest/ue-import/fbxsrc"), unreal.StaticMesh)[0]
fbx = os.path.join(scratch, "cube.fbx")
assert export_fbx(src, fbx) and os.path.exists(fbx)
objs = import_files(fbx, "/Game/SkillTest/ue-import/fbx", options=mesh_import_options(uniform_scale=2.0, nanite=False, materials=False))
sm = only(objs, unreal.StaticMesh)[0]
print([o.get_path_name() for o in objs], sm.get_bounding_box().max)
assert abs(sm.get_bounding_box().max.z - 100) < 0.01      # 50 cm * 2
fb = unreal.get_default_object(unreal.InterchangeFbxTranslatorSettings)
print("FBX translator:", {n: fb.get_editor_property(n) for n in ("convert_scene", "convert_scene_unit", "force_front_x_axis")})
-->

FBX translator defaults (5.7): `convert_scene=True` (file axis system → UE Z-up), `convert_scene_unit=True` (file units → cm), `force_front_x_axis=False`. There is no per-task translator override through AssetImportTask; fix axis/units in the export instead.

### 5. Texture settings after import
```python
TEXTURE_KINDS = {
    # kind: (srgb, compression, lod group)
    "color":  (True,  unreal.TextureCompressionSettings.TC_DEFAULT,   unreal.TextureGroup.TEXTUREGROUP_WORLD),
    "normal": (False, unreal.TextureCompressionSettings.TC_NORMALMAP, unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP),
    "mask":   (False, unreal.TextureCompressionSettings.TC_MASKS,     unreal.TextureGroup.TEXTUREGROUP_WORLD),   # ORM / RMA packs
    "gray":   (False, unreal.TextureCompressionSettings.TC_GRAYSCALE, unreal.TextureGroup.TEXTUREGROUP_WORLD),   # single-channel data, height
    "hdr":    (False, unreal.TextureCompressionSettings.TC_HDR,       unreal.TextureGroup.TEXTUREGROUP_WORLD),
}
SUFFIX_KIND = {"_n": "normal", "_normal": "normal", "_orm": "mask", "_rma": "mask", "_mask": "mask", "_r": "gray",
               "_rough": "gray", "_roughness": "gray", "_ao": "gray", "_h": "gray", "_height": "gray",
               "_d": "color", "_bc": "color", "_basecolor": "color", "_albedo": "color"}


def texture_kind_from_name(name):
    low = name.lower()
    for suf in sorted(SUFFIX_KIND, key=len, reverse=True):
        if low.endswith(suf):
            return SUFFIX_KIND[suf]
    return "color"


def configure_texture(tex, kind=None, flip_green=False):
    """Apply sRGB/compression/LOD group for a texture role; kind None = guess from the name suffix."""
    kind = kind or texture_kind_from_name(tex.get_name())
    srgb, comp, group = TEXTURE_KINDS[kind]
    tex.set_editor_property("srgb", srgb)
    tex.set_editor_property("compression_settings", comp)
    tex.set_editor_property("lod_group", group)
    if kind == "normal":
        tex.set_editor_property("flip_green_channel", flip_green)   # True for DirectX-from-OpenGL (Houdini/Substance GL)
    return kind
```
<!-- ue-check:
t = only(import_files(os.path.join(FIXTURES, "rgb.png"), "/Game/SkillTest/ue-import/tex", name="T_Rock_N"), unreal.Texture2D)[0]
print("imported:", t.get_editor_property("srgb"), t.get_editor_property("compression_settings"))
k = configure_texture(t)
print(k, t.get_editor_property("srgb"), t.get_editor_property("compression_settings"), t.get_editor_property("lod_group"))
assert k == "normal" and not t.get_editor_property("srgb") and t.get_editor_property("compression_settings") == unreal.TextureCompressionSettings.TC_NORMALMAP
h = only(import_files(os.path.join(FIXTURES, "height16.png"), "/Game/SkillTest/ue-import/tex", name="T_Terrain_H"), unreal.Texture2D)[0]
print("16-bit png imported as:", h.get_editor_property("compression_settings"), h.blueprint_get_size_x())
configure_texture(h)
assert h.get_editor_property("compression_settings") == unreal.TextureCompressionSettings.TC_GRAYSCALE
-->

Interchange imports every 8-bit PNG as sRGB `TC_DEFAULT`, even names ending `_normal` (normal detection looks at pixel content). 16-bit grayscale PNG comes in uncompressed as `TC_EDITOR_ICON`; switch it to `TC_GRAYSCALE` (or keep uncompressed for terrain/height data). Non-power-of-two sizes import fine but do not stream / mip.

### 6. Batch-import a folder
```python
MESH_EXT = (".fbx", ".obj", ".gltf", ".glb")
TEX_EXT = (".png", ".tga", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".hdr")


def import_folder(src_dir, dest, recursive=True, mesh_options=None, configure_textures=True, save=False):
    """Import all meshes + textures under src_dir, mirroring sub-folders below dest.
    Returns {"meshes": [...], "textures": [...], "other": [...]} of loaded objects."""
    tasks_by_dest = {}
    for root, dirs, files in os.walk(src_dir):
        rel = os.path.relpath(root, src_dir).replace("\\", "/")
        sub = dest if rel == "." else dest + "/" + rel
        for f in sorted(files):
            if f.lower().endswith(MESH_EXT + TEX_EXT):
                tasks_by_dest.setdefault(sub, []).append(os.path.join(root, f))
        if not recursive:
            break
    out = {"meshes": [], "textures": [], "other": []}
    for sub, paths in tasks_by_dest.items():
        meshes = [p for p in paths if p.lower().endswith(MESH_EXT)]
        texs = [p for p in paths if p.lower().endswith(TEX_EXT)]
        objs = (import_files(meshes, sub, options=mesh_options, save=save) if meshes else []) + \
               (import_files(texs, sub, save=save) if texs else [])
        for o in objs:
            if isinstance(o, unreal.StaticMesh) or isinstance(o, unreal.SkeletalMesh):
                out["meshes"].append(o)
            elif isinstance(o, unreal.Texture2D):
                if configure_textures:
                    configure_texture(o)
                out["textures"].append(o)
            else:
                out["other"].append(o)
    return out
```
<!-- ue-check:
import shutil
src = os.path.join(os.path.dirname(FIXTURES), "scratch_ue_import", "batch"); shutil.rmtree(src, ignore_errors=True)
os.makedirs(os.path.join(src, "props")); os.makedirs(os.path.join(src, "tex"))
shutil.copy(os.path.join(FIXTURES, "cube.obj"), os.path.join(src, "props", "crate.obj"))
write_box_glb(os.path.join(src, "props", "pillar.glb"), [(0, 1, 3, 1)])
shutil.copy(os.path.join(FIXTURES, "rgb.png"), os.path.join(src, "tex", "T_Crate_N.png"))
shutil.copy(os.path.join(FIXTURES, "rgb.png"), os.path.join(src, "tex", "T_Crate_D.png"))
r = import_folder(src, "/Game/SkillTest/ue-import/batch", mesh_options=mesh_import_options(materials=False))
print({k: [o.get_path_name() for o in v] for k, v in r.items()})
assert len(r["meshes"]) == 2 and len(r["textures"]) == 2
n = [t for t in r["textures"] if t.get_name() == "T_Crate_N"][0]
assert n.get_editor_property("compression_settings") == unreal.TextureCompressionSettings.TC_NORMALMAP
-->

One `import_asset_tasks` call per destination folder; meshes and textures are separate calls so the mesh override never applies to textures (textures use the project "Textures" stack).

### 7. Reimport
```python
def reimport(asset):
    """Reimport from the stored source file. Returns reimported objects."""
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    if hasattr(mgr, "reimport_asset"):            # 5.6+: same options as last time
        p = unreal.ImportAssetParameters()
        p.set_editor_property("is_automated", True)
        return mgr.reimport_asset(asset, p) or []
    src = source_files(asset)                     # 5.5: import the source file again over the asset
    if not src:
        raise RuntimeError("%s has no stored source file" % asset.get_path_name())
    t = unreal.AssetImportTask()
    t.set_editor_property("filename", src[0])
    t.set_editor_property("destination_path", asset.get_path_name().rsplit("/", 1)[0])
    t.set_editor_property("destination_name", asset.get_name())
    t.set_editor_property("replace_existing", True)
    t.set_editor_property("automated", True)
    t.set_editor_property("save", False)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    return [unreal.load_asset(p) for p in t.get_editor_property("imported_object_paths")]


def source_files(asset):
    aid = asset.get_editor_property("asset_import_data")
    return list(aid.script_extract_filenames()) if aid else []
```
<!-- ue-check:
scratch = os.path.join(os.path.dirname(FIXTURES), "scratch_ue_import"); os.makedirs(scratch, exist_ok=True)
f = os.path.join(scratch, "re.obj")
def wbox(sx):
    pts = [(x, y, z) for x in (0, sx) for y in (0, 100) for z in (0, 100)]
    open(f, "w").write("\n".join(["v %g %g %g" % p for p in pts] + ["f 1 2 4 3", "f 5 7 8 6", "f 1 5 6 2", "f 3 4 8 7", "f 1 3 7 5", "f 2 6 8 4"]) + "\n")
wbox(100)
sm = only(import_files(f, "/Game/SkillTest/ue-import/re", name="SM_Re"), unreal.StaticMesh)[0]
print("source:", source_files(sm), "x =", sm.get_bounding_box().max.x)
wbox(300)
print("reimported:", reimport(sm))
sm = unreal.load_asset("/Game/SkillTest/ue-import/re/SM_Re")
print("x after reimport =", sm.get_bounding_box().max.x)
assert abs(sm.get_bounding_box().max.x - 300) < 0.01
-->

To reimport from a **different** file, run `import_files(new_file, same_dest, name=same_name)` (replace_existing keeps references to the asset intact).

## Houdini → UE conventions (verified per format)
Houdini: right-handed, Y-up, metres. UE: left-handed, Z-up, centimetres (1 Houdini unit = 100 UE units).

| Format | What UE 5.7 Interchange does | Houdini export needs |
|---|---|---|
| **glTF / GLB** (preferred) | converts Y-up m → Z-up cm: glTF (x, y, z) m → UE (x, z, y)·100; honours `import_offset_*` | nothing — export 1:1 (`rop_gltf`); PBR metal-rough materials come along |
| **FBX** | reads file axis system + unit scale and converts (`convert_scene`, `convert_scene_unit` default on); honours `import_offset_*` | `filmboxfbx`/`rop_fbx` with *Convert Units* on (m → cm); keep Y-up axis system (UE converts) |
| **OBJ** | **no** up-axis or unit conversion: OBJ (x, y, z) → UE (x, −y, z) in cm; `import_offset_*` ignored | Transform SOP before export: rotate X +90°, uniform scale 100 → lands upright, same as glTF. Or just use GLB |

Other conventions: pivot = Houdini origin (put the pivot at the base, centre in XZ, before export); one Houdini piece per mesh unless `combine=True`; name primitives `UCX_<mesh>` for custom convex collision (FBX); keep `uv` as channel 0 and a second non-overlapping `uv2` if you need lightmaps; per-prim `shop_materialpath`/material names become material slots.

## Pitfalls & limits
- Headless test editors (`-nullrhi`) only: after an `AssetImportTask` import (or `merge_static_mesh_actors`), PCG components created later in that session never generate. A normal editor (D3D12) is not affected.
- `AssetImportTask.result` is deprecated → use `imported_object_paths` or `task.get_objects()`.
- `task.options = InterchangeGenericAssetsPipeline()` is silently ignored; wrap in `InterchangePipelineStackOverride` (Recipe 2). A fresh pipeline has C++ class defaults, not the project's `/Interchange/Pipelines/DefaultAssetsPipeline` (differs in `import_geometry_caches`, `compute_weighted_normals`) — the helper fixes those two. Never edit the `/Interchange/Pipelines/Default*` assets themselves (project-wide).
- Overriding the glTF stack drops the glTF-specific material pipeline (`DefaultGLTFPipeline`) and the `<file>/StaticMeshes/` sub-folders; pass `materials=False` or accept generic materials.
- Old-style FBX options (`unreal.FbxImportUI`, `FbxStaticMeshImportData`, legacy factories) belong to the pre-Interchange importer; with Interchange FBX on (5.7 default) build options with Recipe 2 instead.
- Nanite is on by default for imported static meshes in 5.7 (`build_nanite=True`); turn it off for small/transparent/WPO-heavy props.
- `mesh_pipeline.build_scale3d` is stored in build settings but did not change the bounds in 5.7 tests — use `import_offset_uniform_scale` (FBX/glTF) or fix scale at export.
- Imports are not saved unless `save=True` or you call `EditorAssetSubsystem.save_loaded_assets`.
- Skeletal meshes / animations use the same pipeline (`import_skeletal_meshes`, `animation_pipeline`, `common_skeletal_meshes_and_animations_properties.skeleton`) — not covered/verified here.
