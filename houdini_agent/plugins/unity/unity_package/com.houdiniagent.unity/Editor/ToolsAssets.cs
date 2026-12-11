// Asset tools: list, inspect, import external files.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    public static partial class Tools
    {
        static object ListAssets(Dictionary<string, object> a)
        {
            string folder = Str(a, "folder", "Assets").TrimEnd('/');
            string type = Str(a, "type");
            string name = Str(a, "name_filter");
            int limit = Math.Min(Int(a, "limit", 200), 1000);
            if (!AssetDatabase.IsValidFolder(folder)) return Err("不是资产文件夹：" + folder);
            string filter = (name + (type.Length > 0 ? " t:" + type : "")).Trim();
            var guids = AssetDatabase.FindAssets(filter, new[] { folder });
            bool recursive = Bool(a, "recursive", true);
            var rows = new List<object>();
            int total = 0;
            foreach (string g in guids)
            {
                string p = AssetDatabase.GUIDToAssetPath(g);
                if (!recursive && Path.GetDirectoryName(p)?.Replace('\\', '/') != folder) continue;
                total++;
                if (rows.Count >= limit) continue;
                var t = AssetDatabase.GetMainAssetTypeAtPath(p);
                rows.Add(new Dictionary<string, object> { ["path"] = p, ["type"] = t != null ? t.Name : "?" });
            }
            return Ok(new Dictionary<string, object> { ["assets"] = rows, ["total"] = total, ["truncated"] = total > rows.Count });
        }

        static object GetAsset(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            var main = AssetDatabase.LoadMainAssetAtPath(path);
            if (main == null) return Err("资产不存在：" + path);
            var d = new Dictionary<string, object>
            {
                ["path"] = path, ["type"] = main.GetType().Name, ["guid"] = AssetDatabase.AssetPathToGUID(path),
            };
            var importer = AssetImporter.GetAtPath(path);
            if (importer is ModelImporter mi)
            {
                d["model_import"] = new Dictionary<string, object>
                {
                    ["global_scale"] = mi.globalScale, ["use_file_scale"] = mi.useFileScale, ["file_scale"] = mi.fileScale,
                    ["material_import_mode"] = mi.materialImportMode.ToString(), ["material_location"] = mi.materialLocation.ToString(),
                    ["animation_type"] = mi.animationType.ToString(), ["import_animation"] = mi.importAnimation,
                    ["generate_colliders"] = mi.addCollider, ["read_write"] = mi.isReadable, ["mesh_compression"] = mi.meshCompression.ToString(),
                    ["normals"] = mi.importNormals.ToString(), ["tangents"] = mi.importTangents.ToString(), ["bake_axis_conversion"] = mi.bakeAxisConversion,
                };
                var meshes = AssetDatabase.LoadAllAssetsAtPath(path).OfType<Mesh>().Take(50).Select(m => (object)new Dictionary<string, object>
                {
                    ["name"] = m.name, ["vertices"] = m.vertexCount, ["triangles"] = TriangleCount(m), ["submeshes"] = m.subMeshCount,
                    ["bounds"] = Value(m.bounds, 0),
                }).ToList();
                d["meshes"] = meshes;
                d["materials"] = AssetDatabase.LoadAllAssetsAtPath(path).OfType<Material>().Select(m => m.name).ToList();
                d["clips"] = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview__"))
                    .Select(c => (object)new Dictionary<string, object> { ["name"] = c.name, ["length"] = Math.Round(c.length, 3) }).ToList();
            }
            else if (importer is TextureImporter ti && main is Texture tex)
            {
                d["texture"] = new Dictionary<string, object>
                {
                    ["width"] = tex.width, ["height"] = tex.height, ["texture_type"] = ti.textureType.ToString(), ["srgb"] = ti.sRGBTexture,
                    ["max_size"] = ti.maxTextureSize, ["compression"] = ti.textureCompression.ToString(), ["mipmaps"] = ti.mipmapEnabled,
                    ["alpha_is_transparency"] = ti.alphaIsTransparency, ["wrap_mode"] = ti.wrapMode.ToString(), ["filter_mode"] = ti.filterMode.ToString(),
                };
            }
            if (main is Material mat) d["material"] = MaterialInfo(mat);
            else if (main is GameObject prefab)
            {
                d["prefab"] = new Dictionary<string, object>
                {
                    ["root_components"] = prefab.GetComponents<Component>().Where(c => c != null).Select(c => c.GetType().Name).ToList(),
                    ["descendants"] = prefab.GetComponentsInChildren<Transform>(true).Length - 1,
                    ["prefab_type"] = PrefabUtility.GetPrefabAssetType(prefab).ToString(),
                };
            }
            else if (main is Mesh mesh)
                d["mesh"] = new Dictionary<string, object> { ["vertices"] = mesh.vertexCount, ["triangles"] = TriangleCount(mesh), ["submeshes"] = mesh.subMeshCount };
            else if (!(main is Texture) && !(main is SceneAsset) && !(main is DefaultAsset) && importer is not ModelImporter)
                d["properties"] = ReadProps(main, Int(a, "depth", 1));
            if (Bool(a, "dependencies"))
                d["dependencies"] = AssetDatabase.GetDependencies(path, false).Where(p => p != path).Take(200).ToList();
            return Ok(d);
        }

        static long TriangleCount(Mesh m)
        {
            long n = 0;
            for (int i = 0; i < m.subMeshCount; i++) n += m.GetIndexCount(i) / 3;
            return n;
        }

        public static Dictionary<string, object> MaterialInfo(Material mat)
        {
            var props = new Dictionary<string, object>();
            var shader = mat.shader;
            for (int i = 0; i < shader.GetPropertyCount(); i++)
            {
                if ((shader.GetPropertyFlags(i) & UnityEngine.Rendering.ShaderPropertyFlags.HideInInspector) != 0) continue;
                string n = shader.GetPropertyName(i);
                switch (shader.GetPropertyType(i))
                {
                    case UnityEngine.Rendering.ShaderPropertyType.Color: props[n] = Value(mat.GetColor(n), 0); break;
                    case UnityEngine.Rendering.ShaderPropertyType.Vector: props[n] = Value(mat.GetVector(n), 0); break;
                    case UnityEngine.Rendering.ShaderPropertyType.Float:
                    case UnityEngine.Rendering.ShaderPropertyType.Range: props[n] = Math.Round(mat.GetFloat(n), 4); break;
                    case UnityEngine.Rendering.ShaderPropertyType.Texture: props[n] = Ref(mat.GetTexture(n)); break;
                    default: props[n] = mat.GetInt(n); break;
                }
            }
            return new Dictionary<string, object>
            {
                ["shader"] = shader.name, ["render_queue"] = mat.renderQueue, ["keywords"] = mat.shaderKeywords.ToList(), ["properties"] = props,
            };
        }

        static object ImportFiles(Dictionary<string, object> a)
        {
            var files = StrList(a, "files");
            string dest = Str(a, "destination", "Assets/Imported").TrimEnd('/');
            if (!dest.StartsWith("Assets")) return Err("destination 要在 Assets 下");
            bool overwrite = Bool(a, "overwrite");
            string projectRoot = Path.GetDirectoryName(Application.dataPath);
            Directory.CreateDirectory(Path.Combine(projectRoot, dest));
            var copied = new List<string>();
            var skipped = new Dictionary<string, object>();
            foreach (string f in files)
            {
                if (!File.Exists(f) && !Directory.Exists(f))
                {
                    skipped[f] = "文件不存在";
                    continue;
                }
                string target = dest + "/" + Path.GetFileName(f.TrimEnd('/', '\\'));
                string abs = Path.Combine(projectRoot, target);
                if ((File.Exists(abs) || Directory.Exists(abs)) && !overwrite)
                {
                    skipped[f] = "目标已存在（overwrite=true 覆盖）：" + target;
                    continue;
                }
                if (Directory.Exists(f)) CopyDir(f, abs);
                else File.Copy(f, abs, true);
                copied.Add(target);
            }
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            var model = Dict(a, "model_settings");
            var reimported = new List<string>();
            var errors = new Dictionary<string, object>();
            if (model != null)
            {
                foreach (string p in copied)
                {
                    if (!(AssetImporter.GetAtPath(p) is ModelImporter mi)) continue;
                    foreach (var kv in model)
                    {
                        try
                        {
                            switch (kv.Key)
                            {
                                case "global_scale": mi.globalScale = F(kv.Value); break;
                                case "use_file_scale": mi.useFileScale = System.Convert.ToBoolean(kv.Value); break;
                                case "bake_axis_conversion": mi.bakeAxisConversion = System.Convert.ToBoolean(kv.Value); break;
                                case "import_materials":
                                    mi.materialImportMode = System.Convert.ToBoolean(kv.Value) ? ModelImporterMaterialImportMode.ImportViaMaterialDescription : ModelImporterMaterialImportMode.None;
                                    break;
                                case "extract_materials_to":
                                    break;
                                case "generate_colliders": mi.addCollider = System.Convert.ToBoolean(kv.Value); break;
                                case "read_write": mi.isReadable = System.Convert.ToBoolean(kv.Value); break;
                                case "import_animation": mi.importAnimation = System.Convert.ToBoolean(kv.Value); break;
                                case "animation_type": mi.animationType = (ModelImporterAnimationType)Enum.Parse(typeof(ModelImporterAnimationType), (string)kv.Value, true); break;
                                default: errors[p + ":" + kv.Key] = "不认识的模型导入设置"; break;
                            }
                        }
                        catch (Exception e)
                        {
                            errors[p + ":" + kv.Key] = e.Message;
                        }
                    }
                    mi.SaveAndReimport();
                    if (model.ContainsKey("extract_materials_to")) ExtractMaterials(p, Str(model, "extract_materials_to"), errors);
                    reimported.Add(p);
                }
            }
            var imported = copied.Select(p => (object)new Dictionary<string, object>
            {
                ["path"] = p, ["type"] = AssetDatabase.GetMainAssetTypeAtPath(p)?.Name ?? (AssetDatabase.IsValidFolder(p) ? "Folder" : "?"),
            }).ToList();
            var d = new Dictionary<string, object> { ["imported"] = imported };
            if (skipped.Count > 0) d["skipped"] = skipped;
            if (errors.Count > 0) d["errors"] = errors;
            return Ok(d);
        }

        static void ExtractMaterials(string modelPath, string folder, Dictionary<string, object> errors)
        {
            folder = string.IsNullOrEmpty(folder) ? Path.GetDirectoryName(modelPath)?.Replace('\\', '/') + "/Materials" : folder.TrimEnd('/');
            Directory.CreateDirectory(Path.Combine(Path.GetDirectoryName(Application.dataPath), folder));
            AssetDatabase.Refresh();
            foreach (var m in AssetDatabase.LoadAllAssetsAtPath(modelPath).OfType<Material>())
            {
                string target = AssetDatabase.GenerateUniqueAssetPath(folder + "/" + m.name + ".mat");
                string err = AssetDatabase.ExtractAsset(m, target);
                if (!string.IsNullOrEmpty(err)) errors[modelPath + ":extract " + m.name] = err;
            }
            AssetDatabase.WriteImportSettingsIfDirty(modelPath);
            AssetDatabase.ImportAsset(modelPath, ImportAssetOptions.ForceUpdate);
        }

        static void CopyDir(string src, string dst)
        {
            Directory.CreateDirectory(dst);
            foreach (string f in Directory.GetFiles(src)) File.Copy(f, Path.Combine(dst, Path.GetFileName(f)), true);
            foreach (string d in Directory.GetDirectories(src)) CopyDir(d, Path.Combine(dst, Path.GetFileName(d)));
        }
    }
}
