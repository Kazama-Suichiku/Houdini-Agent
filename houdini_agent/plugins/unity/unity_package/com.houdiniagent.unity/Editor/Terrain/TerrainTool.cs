// unity_terrain_edit: create / describe terrains, import Houdini heightfields (RAW / PNG), terrain layers and splat masks,
// trees and details, terrain settings. Every change is Undo-able; "steps" runs several actions in one call.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class TerrainTool
    {
        static TerrainTool()
        {
            Tools.Register("terrain_edit", Run);
        }

        static object Run(Dictionary<string, object> a)
        {
            Undo.IncrementCurrentGroup();       // one tool call = one undo step, even when the editor sees no input events between calls
            Undo.SetCurrentGroupName("Houdini Agent terrain " + Tools.Str(a, "action", "steps"));
            if (a.TryGetValue("steps", out var s) && s is IList steps)
            {
                int group = Undo.GetCurrentGroup();
                var results = new List<object>();
                string terrain = Tools.Str(a, "terrain");
                bool ok = true;
                foreach (var st in steps)
                {
                    if (!(st is Dictionary<string, object> step))
                    {
                        results.Add(Tools.Err("每一步要是 {action: …}"));
                        ok = false;
                        break;
                    }
                    if (!Tools.Has(step, "terrain") && terrain.Length > 0) step["terrain"] = terrain;
                    var r = Safe(step);
                    results.Add(r);
                    if (r is Dictionary<string, object> rd)
                    {
                        if (rd.TryGetValue("terrain", out var t) && t is string tp) terrain = tp;
                        if (!(rd.TryGetValue("success", out var sv) && sv is bool b && b))
                        {
                            ok = false;
                            break;
                        }
                    }
                }
                Undo.CollapseUndoOperations(group);
                var d = new Dictionary<string, object> { ["steps"] = results };
                if (!ok)
                {
                    d["success"] = false;
                    d["error"] = "第 " + results.Count + " 步失败，后面的步骤没有执行（前面的已生效，可 Ctrl+Z）";
                    return d;
                }
                return Tools.Ok(d);
            }
            return Safe(a);
        }

        static object Safe(Dictionary<string, object> a)
        {
            try
            {
                return One(a);
            }
            catch (Exception e)
            {
                return Tools.Err(e.Message);
            }
        }

        static object One(Dictionary<string, object> a)
        {
            string action = Tools.Str(a, "action", "describe");
            switch (action)
            {
                case "create": return Create(a);
                case "describe": return Describe(a);
                case "heightmap": return Heightmap(a);
                case "layers": return Layers(a);
                case "splatmap": return Splatmap(a);
                case "trees": return Trees(a);
                case "details": return Details(a);
                case "settings": return Settings(a);
            }
            return Tools.Err("未知 action：" + action + "（create / describe / heightmap / layers / splatmap / trees / details / settings）");
        }

        // ─────────────────────────── helpers ───────────────────────────

        static Terrain GetTerrain(Dictionary<string, object> a)
        {
            string spec = Tools.Str(a, "terrain");
            if (spec.Length > 0)
            {
                var go = Tools.Find(spec);
                if (go == null) throw new Exception("找不到地形对象 " + spec);
                var t = go.GetComponent<Terrain>();
                if (t == null) throw new Exception(spec + " 上没有 Terrain 组件");
                if (t.terrainData == null) throw new Exception(spec + " 没有 TerrainData");
                return t;
            }
            var all = Tools.AllObjects().Select(g => g.GetComponent<Terrain>()).Where(t => t != null && t.terrainData != null).ToList();
            if (all.Count == 1) return all[0];
            if (all.Count == 0) throw new Exception("场景里没有地形：先 action=create");
            throw new Exception("场景里有 " + all.Count + " 块地形，用 terrain 指定（" + string.Join(", ", all.Take(10).Select(t => Tools.PathOf(t.gameObject))) + "）");
        }

        static Dictionary<string, object> Done(Terrain t, Dictionary<string, object> d)
        {
            EditorUtility.SetDirty(t.terrainData);
            EditorSceneManager.MarkSceneDirty(t.gameObject.scene);
            d["terrain"] = Tools.PathOf(t.gameObject);
            return Tools.Ok(d);
        }

        public static void EnsureFolder(string folder)
        {
            folder = folder.TrimEnd('/');
            if (AssetDatabase.IsValidFolder(folder)) return;
            string parent = Path.GetDirectoryName(folder)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(parent)) throw new Exception("文件夹要在 Assets 下：" + folder);
            EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(folder));
        }

        static string DataFolder(Terrain t)
        {
            string p = AssetDatabase.GetAssetPath(t.terrainData);
            return string.IsNullOrEmpty(p) ? "Assets/Terrain" : Path.GetDirectoryName(p).Replace('\\', '/');
        }

        /// Project texture path, or an absolute file that is copied into folder and imported. kind: color / normal / mask / grass.
        static Texture2D Texture(string src, string folder, string kind)
        {
            if (string.IsNullOrEmpty(src)) return null;
            string path = src.Replace('\\', '/');
            if (!path.StartsWith("Assets/") && !path.StartsWith("Packages/"))
            {
                if (!File.Exists(src)) throw new Exception("贴图不存在：" + src);
                EnsureFolder(folder);
                path = folder.TrimEnd('/') + "/" + Path.GetFileName(src);
                File.Copy(src, path, true);
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
            }
            var imp = AssetImporter.GetAtPath(path) as TextureImporter;
            if (imp != null)
            {
                bool change = false;
                if (kind == "normal" && imp.textureType != TextureImporterType.NormalMap)
                {
                    imp.textureType = TextureImporterType.NormalMap;
                    change = true;
                }
                if (kind == "mask" && imp.sRGBTexture)
                {
                    imp.sRGBTexture = false;
                    change = true;
                }
                if (kind == "grass" && !imp.alphaIsTransparency)
                {
                    imp.alphaIsTransparency = true;
                    imp.wrapMode = TextureWrapMode.Clamp;
                    change = true;
                }
                if (change) imp.SaveAndReimport();
            }
            var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(path);
            if (tex == null) throw new Exception("不是贴图：" + path);
            return tex;
        }

        static bool TryVec2(object v, out Vector2 r)
        {
            r = Vector2.zero;
            if (v is IList l && l.Count >= 2)
            {
                r = new Vector2(Tools.F(l[0]), Tools.F(l[1]));
                return true;
            }
            if (v is double || v is long)
            {
                r = new Vector2(Tools.F(v), Tools.F(v));
                return true;
            }
            return false;
        }

        /// RenderPipelineAsset.default*Material read by name: these virtual properties are marked obsolete in newer SRP versions.
        static Object PipelineDefault(string property)
        {
            var rp = GraphicsSettings.currentRenderPipeline;
            if (rp == null) return null;
            try
            {
                return rp.GetType().GetProperty(property)?.GetValue(rp) as Object;
            }
            catch
            {
                return null;
            }
        }

        static bool ValidRes(int r) => r >= 33 && r <= 4097 && Mathf.IsPowerOfTwo(r - 1);

        static GridImage LoadGrid(Dictionary<string, object> a, string key = "file")
        {
            var g = GridImage.Load(Tools.Str(a, key), Tools.Str(a, "channel", "r"), Tools.Str(a, "byte_order", "little"),
                Tools.Int(a, "raw_width"), Tools.Int(a, "raw_bits"));
            g.Flip(Tools.Bool(a, "flip_x"), Tools.Bool(a, "flip_y"));
            return g;
        }

        /// size [x, z] or [x, y, z], height → world size of the terrain (keeps what is not given).
        static void ApplySize(TerrainData td, Dictionary<string, object> a)
        {
            var size = td.size;
            if (Tools.Has(a, "size"))
            {
                if (a["size"] is IList l && l.Count == 3) size = new Vector3(Tools.F(l[0]), Tools.F(l[1]), Tools.F(l[2]));
                else if (TryVec2(a["size"], out var s2)) size = new Vector3(s2.x, size.y, s2.y);
            }
            if (Tools.Has(a, "height")) size.y = (float)Tools.Num(a, "height");
            if (size != td.size) td.size = size;
        }

        static int Layer(TerrainData td, object spec)
        {
            var layers = td.terrainLayers;
            if (spec is string s)
            {
                for (int i = 0; i < layers.Length; i++)
                    if (layers[i] != null && (layers[i].name == s || AssetDatabase.GetAssetPath(layers[i]) == s)) return i;
                if (int.TryParse(s, out int k)) return k;
                throw new Exception("没有地形层 " + s + "（现有：" + string.Join(", ", layers.Select(l => l != null ? l.name : "null")) + "）");
            }
            int idx = Convert.ToInt32(spec);
            if (idx < 0 || idx >= layers.Length) throw new Exception("地形层序号 " + idx + " 超出范围（共 " + layers.Length + " 层）");
            return idx;
        }

        // ─────────────────────────── create ───────────────────────────

        static object Create(Dictionary<string, object> a)
        {
            int res = Tools.Int(a, "heightmap_resolution", 513);
            if (!ValidRes(res)) return Tools.Err("heightmap_resolution 必须是 2^n+1（33、65、129、257、513、1025、2049、4097）");
            string name = Tools.Str(a, "name", "Terrain");
            string path = Tools.Str(a, "data_path", "Assets/Terrain/" + name + "_Data.asset");
            if (!path.StartsWith("Assets/") || !path.EndsWith(".asset")) return Tools.Err("data_path 要是 Assets/…/X.asset");
            if (AssetDatabase.LoadMainAssetAtPath(path) != null)
            {
                if (!Tools.Bool(a, "overwrite")) return Tools.Err("已有资产 " + path + "（换 data_path，或 overwrite=true 覆盖）");
                AssetDatabase.DeleteAsset(path);
            }
            var td = new TerrainData();
            td.heightmapResolution = res;
            td.size = new Vector3(1000, 600, 1000);
            ApplySize(td, a);
            td.alphamapResolution = Tools.Int(a, "alphamap_resolution", 512);
            td.baseMapResolution = Tools.Int(a, "basemap_resolution", 1024);
            td.SetDetailResolution(Tools.Int(a, "detail_resolution", 1024), Tools.Int(a, "detail_resolution_per_patch", 32));
            EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
            AssetDatabase.CreateAsset(td, path);
            var go = Terrain.CreateTerrainGameObject(td);
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent create terrain");
            go.name = name;
            if (Tools.Has(a, "parent"))
            {
                var parent = Tools.Find(Tools.Str(a, "parent"));
                if (parent == null) return Tools.Err("找不到父对象 " + Tools.Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
            }
            if (Tools.Has(a, "position") && Tools.TryVec3(a["position"], out var pos)) go.transform.position = pos;
            var t = go.GetComponent<Terrain>();
            string mat = Tools.Str(a, "material");
            if (mat.Length > 0) t.materialTemplate = (Material)Tools.ResolveObject(mat, typeof(Material));
            else if (PipelineDefault("defaultTerrainMaterial") is Material dm) t.materialTemplate = dm;
            var d = new Dictionary<string, object>
            {
                ["data_asset"] = path, ["size"] = Tools.Value(td.size, 0), ["heightmap_resolution"] = td.heightmapResolution,
                ["alphamap_resolution"] = td.alphamapResolution, ["detail_resolution"] = td.detailResolution,
                ["material"] = t.materialTemplate != null ? t.materialTemplate.name : "(built-in default)",
            };
            if (Tools.Has(a, "file"))
            {
                var r = Heightmap(new Dictionary<string, object>(a) { ["terrain"] = "#" + go.GetInstanceID() }) as Dictionary<string, object>;
                d["heightmap"] = r;
                if (r != null && r.TryGetValue("success", out var ok) && ok is bool b && !b)
                {
                    d["success"] = false;
                    d["error"] = "地形已建好，但导入高度图失败：" + r["error"];
                    d["terrain"] = Tools.PathOf(go);
                    return d;
                }
            }
            return Done(t, d);
        }

        // ─────────────────────────── heightmap ───────────────────────────

        static object Heightmap(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            if (!Tools.Has(a, "file")) return Tools.Err("heightmap 要 file（.raw / .r16 / .r32 / .png 的绝对路径或工程路径）");
            var g = LoadGrid(a);
            Undo.RegisterCompleteObjectUndo(new Object[] { td, t.transform }, "Houdini Agent heightmap");
            string resNote;
            int target = Tools.Int(a, "resolution", 0);
            if (target == 0) target = g.W == g.H && ValidRes(g.W) ? g.W : td.heightmapResolution;
            if (!ValidRes(target)) return Tools.Err("resolution 必须是 2^n+1");
            var size = td.size;
            if (target != td.heightmapResolution)
            {
                td.heightmapResolution = target;
                td.size = size;        // changing the resolution rescales the terrain; restore the world size
            }
            resNote = g.W == target && g.H == target ? "原样 " + target + "×" + target : "从 " + g.W + "×" + g.H + " 双线性重采样到 " + target + "×" + target;
            ApplySize(td, a);

            g.MinMax(out float lo, out float hi);
            float inLo = 0, inHi = 1;
            if (g.Metres || Tools.Bool(a, "normalize")) { inLo = lo; inHi = hi; }
            if (Tools.Has(a, "input_range") && a["input_range"] is IList ir && ir.Count >= 2) { inLo = Tools.F(ir[0]); inHi = Tools.F(ir[1]); }
            if (inHi <= inLo) inHi = inLo + 1e-6f;
            // World heights: file value inLo → hr0, inHi → hr1. Terrain spans hr0..hr1 (y position = hr0, height = hr1 - hr0).
            bool hasRange = Tools.Has(a, "height_range") && a["height_range"] is IList hr && hr.Count >= 2;
            float h0, h1;
            if (hasRange)
            {
                var hrl = (IList)a["height_range"];
                h0 = Tools.F(hrl[0]);
                h1 = Tools.F(hrl[1]);
            }
            else if (g.Metres && !Tools.Has(a, "input_range"))
            {
                h0 = lo;
                h1 = hi;
                hasRange = true;
            }
            else
            {
                h0 = 0;
                h1 = td.size.y;
            }
            if (hasRange)
            {
                if (h1 <= h0) return Tools.Err("height_range 的最大值要大于最小值");
                var s = td.size;
                s.y = h1 - h0;
                td.size = s;
                if (Tools.Bool(a, "set_base_height", true))
                {
                    var p = t.transform.position;
                    p.y = h0;
                    t.transform.position = p;
                }
            }
            int n = td.heightmapResolution;
            var heights = new float[n, n];
            float scale = 1f / (inHi - inLo);
            for (int z = 0; z < n; z++)
            {
                float v = (float)z / (n - 1);
                for (int x = 0; x < n; x++)
                    heights[z, x] = Mathf.Clamp01((g.Sample((float)x / (n - 1), v) - inLo) * scale);
            }
            td.SetHeights(0, 0, heights);
            t.Flush();
            return Done(t, new Dictionary<string, object>
            {
                ["file_format"] = g.Format, ["file_size"] = new[] { g.W, g.H }, ["resolution"] = resNote,
                ["file_value_range"] = new[] { Math.Round(lo, 5), Math.Round(hi, 5) }, ["mapped_input_range"] = new[] { Math.Round(inLo, 5), Math.Round(inHi, 5) },
                ["world_height_range"] = new[] { Math.Round(t.transform.position.y, 3), Math.Round(t.transform.position.y + td.size.y, 3) },
                ["size"] = Tools.Value(td.size, 0), ["position"] = Tools.Value(t.transform.position, 0),
                ["orientation"] = "文件第一行 → 地形 z 最小边（南），每行从 x 最小开始；方向不对用 flip_y / flip_x",
            });
        }

        // ─────────────────────────── layers ───────────────────────────

        static object Layers(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            string folder = Tools.Str(a, "folder", DataFolder(t) + "/Layers");
            var list = Tools.Has(a, "layers") ? (IList)a["layers"] : new List<object>();
            var current = Tools.Bool(a, "replace") ? new List<TerrainLayer>() : td.terrainLayers.Where(l => l != null).ToList();
            var made = new List<object>();
            var errors = new Dictionary<string, object>();
            int i = 0;
            foreach (var item in list)
            {
                i++;
                try
                {
                    TerrainLayer layer;
                    var spec = item as Dictionary<string, object>;
                    if (item is string ps) spec = new Dictionary<string, object> { ["layer"] = ps };
                    if (spec == null) throw new Exception("每层要是 {name, diffuse, …} 或 TerrainLayer 资产路径");
                    if (Tools.Has(spec, "layer"))
                    {
                        layer = AssetDatabase.LoadAssetAtPath<TerrainLayer>(Tools.Str(spec, "layer"));
                        if (layer == null) throw new Exception("不是 TerrainLayer 资产：" + Tools.Str(spec, "layer"));
                        Undo.RecordObject(layer, "Houdini Agent terrain layer");
                    }
                    else
                    {
                        string name = Tools.Str(spec, "name", "Layer" + (current.Count + 1));
                        string path = Tools.Str(spec, "path", folder + "/" + name + ".terrainlayer");
                        layer = AssetDatabase.LoadAssetAtPath<TerrainLayer>(path);
                        if (layer == null)
                        {
                            EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
                            layer = new TerrainLayer { name = name };
                            AssetDatabase.CreateAsset(layer, path);
                        }
                        else Undo.RecordObject(layer, "Houdini Agent terrain layer");
                    }
                    string texFolder = Tools.Str(a, "texture_folder", folder + "/Textures");
                    if (Tools.Has(spec, "diffuse")) layer.diffuseTexture = Texture(Tools.Str(spec, "diffuse"), texFolder, "color");
                    if (Tools.Has(spec, "normal")) layer.normalMapTexture = Texture(Tools.Str(spec, "normal"), texFolder, "normal");
                    if (Tools.Has(spec, "mask")) layer.maskMapTexture = Texture(Tools.Str(spec, "mask"), texFolder, "mask");
                    if (Tools.Has(spec, "tile_size") && TryVec2(spec["tile_size"], out var ts)) layer.tileSize = ts;
                    if (Tools.Has(spec, "tile_offset") && TryVec2(spec["tile_offset"], out var to)) layer.tileOffset = to;
                    if (Tools.Has(spec, "metallic")) layer.metallic = (float)Tools.Num(spec, "metallic");
                    if (Tools.Has(spec, "smoothness")) layer.smoothness = (float)Tools.Num(spec, "smoothness");
                    if (Tools.Has(spec, "normal_scale")) layer.normalScale = (float)Tools.Num(spec, "normal_scale");
                    if (Tools.Has(spec, "specular")) layer.specular = (Color)Tools.ConvertValue(spec["specular"], typeof(Color));
                    if (Tools.Has(spec, "diffuse_remap_max")) layer.diffuseRemapMax = (Vector4)Tools.ConvertValue(spec["diffuse_remap_max"], typeof(Vector4));
                    if (Tools.Has(spec, "mask_remap_min")) layer.maskMapRemapMin = (Vector4)Tools.ConvertValue(spec["mask_remap_min"], typeof(Vector4));
                    if (Tools.Has(spec, "mask_remap_max")) layer.maskMapRemapMax = (Vector4)Tools.ConvertValue(spec["mask_remap_max"], typeof(Vector4));
                    EditorUtility.SetDirty(layer);
                    if (!current.Contains(layer)) current.Add(layer);
                    made.Add(AssetDatabase.GetAssetPath(layer));
                }
                catch (Exception e)
                {
                    errors["layer " + i] = e.Message;
                }
            }
            foreach (var r in Tools.StrList(a, "remove"))
            {
                int idx = current.FindIndex(l => l.name == r || AssetDatabase.GetAssetPath(l) == r);
                if (idx >= 0) current.RemoveAt(idx);
                else errors["remove " + r] = "地形上没有这一层";
            }
            Undo.RegisterCompleteObjectUndo(new Object[] { td }.Concat(td.alphamapTextures).ToArray(), "Houdini Agent terrain layers");
            td.terrainLayers = current.ToArray();
            AssetDatabase.SaveAssets();
            var d = new Dictionary<string, object>
            {
                ["layers"] = td.terrainLayers.Select((l, k) => (object)(k + ": " + l.name + " (" + AssetDatabase.GetAssetPath(l) + ")")).ToList(),
                ["written"] = made,
            };
            if (td.terrainLayers.Length > 4 && GraphicsSettings.currentRenderPipeline == null)
                d["note"] = "超过 4 层：内置管线每 4 层多一个绘制 pass；URP 同样按 4 层分 pass（HDRP 一 pass 最多 8 层）";
            if (errors.Count > 0) d["errors"] = errors;
            return Done(t, d);
        }

        // ─────────────────────────── splatmap ───────────────────────────

        static object Splatmap(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            int L = td.terrainLayers.Length;
            if (L == 0) return Tools.Err("地形还没有层：先 action=layers");
            if (!Tools.Has(a, "masks")) return Tools.Err("缺少 masks：[{layer: 序号或层名, file: 图片}]");
            Undo.RegisterCompleteObjectUndo(new Object[] { td }.Concat(td.alphamapTextures).ToArray(), "Houdini Agent splatmap");
            if (Tools.Has(a, "alphamap_resolution"))
            {
                int ar = Tools.Int(a, "alphamap_resolution");
                if (ar < 16 || ar > 4096 || !Mathf.IsPowerOfTwo(ar)) return Tools.Err("alphamap_resolution 要是 16..4096 的 2 的幂");
                td.alphamapResolution = ar;
                Undo.RegisterCompleteObjectUndo(new Object[] { td }.Concat(td.alphamapTextures).ToArray(), "Houdini Agent splatmap");
            }
            var grids = new GridImage[L];
            var strength = new float[L];
            var info = new List<object>();
            var masks = new List<Dictionary<string, object>>();
            if (a["masks"] is IList ml) masks.AddRange(ml.OfType<Dictionary<string, object>>());
            else if (a["masks"] is Dictionary<string, object> md)
                foreach (var kv in md) masks.Add(new Dictionary<string, object> { ["layer"] = kv.Key, ["file"] = kv.Value });
            foreach (var m in masks)
            {
                int li = Layer(td, m.TryGetValue("layer", out var lv) ? lv : 0);
                var opts = new Dictionary<string, object>(m);
                foreach (var k in new[] { "flip_x", "flip_y", "channel" })
                    if (!opts.ContainsKey(k) && a.ContainsKey(k)) opts[k] = a[k];
                grids[li] = LoadGrid(opts);
                strength[li] = (float)Tools.Num(m, "strength", 1);
                info.Add(td.terrainLayers[li].name + " ← " + Path.GetFileName(Tools.Str(m, "file")) + " (" + grids[li].Format + " " + grids[li].W + "×" + grids[li].H + ")");
            }
            int fill = -1;
            if (Tools.Has(a, "fill_layer")) fill = Tools.Str(a, "fill_layer") == "none" ? -1 : Layer(td, a["fill_layer"]);
            else
                for (int i = 0; i < L; i++)
                    if (grids[i] == null)
                    {
                        fill = i;
                        break;
                    }
            bool normalize = Tools.Bool(a, "normalize", true);
            int R = td.alphamapResolution;
            var maps = new float[R, R, L];
            var cover = new double[L];
            for (int z = 0; z < R; z++)
            {
                float v = (float)z / (R - 1);
                for (int x = 0; x < R; x++)
                {
                    float u = (float)x / (R - 1), sum = 0;
                    for (int l = 0; l < L; l++)
                    {
                        float w = grids[l] != null ? Mathf.Clamp01(grids[l].Sample(u, v) * strength[l]) : 0f;
                        maps[z, x, l] = w;
                        sum += w;
                    }
                    if (fill >= 0 && grids[fill] == null)
                    {
                        float f = Mathf.Max(0, 1 - sum);
                        maps[z, x, fill] = f;
                        sum += f;
                    }
                    if (normalize)
                    {
                        if (sum > 1e-6f)
                            for (int l = 0; l < L; l++) maps[z, x, l] /= sum;
                        else maps[z, x, fill >= 0 ? fill : 0] = 1;
                    }
                    for (int l = 0; l < L; l++) cover[l] += maps[z, x, l];
                }
            }
            td.SetAlphamaps(0, 0, maps);
            return Done(t, new Dictionary<string, object>
            {
                ["alphamap_resolution"] = R, ["masks"] = info, ["fill_layer"] = fill >= 0 ? td.terrainLayers[fill].name : "none",
                ["normalized"] = normalize,
                ["coverage"] = Enumerable.Range(0, L).ToDictionary(l => td.terrainLayers[l].name, l => (object)Math.Round(cover[l] / (R * R), 3)),
            });
        }

        // ─────────────────────────── trees ───────────────────────────

        static object Trees(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            Undo.RegisterCompleteObjectUndo(td, "Houdini Agent trees");
            var warnings = new List<string>();
            var protos = Tools.Bool(a, "replace_prototypes") ? new List<TreePrototype>() : td.treePrototypes.ToList();
            var instances = Tools.Bool(a, "replace_prototypes") ? new List<TreeInstance>() : td.treeInstances.ToList();
            if (Tools.Has(a, "prototypes"))
                foreach (var p in (IList)a["prototypes"])
                {
                    var spec = p as Dictionary<string, object> ?? new Dictionary<string, object> { ["prefab"] = p };
                    var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(Tools.Str(spec, "prefab"));
                    if (prefab == null) return Tools.Err("不是预制体：" + Tools.Str(spec, "prefab"));
                    if (prefab.GetComponent<LODGroup>() == null && (prefab.GetComponent<MeshRenderer>() == null || prefab.GetComponent<MeshFilter>() == null))
                        warnings.Add(prefab.name + "：根上既没有 LODGroup 也没有 MeshFilter+MeshRenderer，地形不会画它（子物体上的网格不算）");
                    var existing = protos.FirstOrDefault(x => x.prefab == prefab);
                    if (existing == null)
                    {
                        existing = new TreePrototype { prefab = prefab };
                        protos.Add(existing);
                    }
                    if (Tools.Has(spec, "bend_factor")) existing.bendFactor = (float)Tools.Num(spec, "bend_factor");
                }
            td.treePrototypes = protos.ToArray();
            if (Tools.Bool(a, "clear"))
            {
                var only = Tools.Has(a, "clear_prototype") ? (int?)Tools.Int(a, "clear_prototype") : null;
                instances = only.HasValue ? instances.Where(x => x.prototypeIndex != only.Value).ToList() : new List<TreeInstance>();
            }
            var rng = new System.Random(Tools.Int(a, "seed", 1));
            float Range(Dictionary<string, object> d, string k, float def0, float def1)
            {
                if (Tools.Has(d, k) && TryVec2(d[k], out var r)) return Mathf.Lerp(r.x, r.y, (float)rng.NextDouble());
                return Mathf.Lerp(def0, def1, (float)rng.NextDouble());
            }
            List<int> ProtoList(Dictionary<string, object> d)
            {
                if (!Tools.Has(d, "prototype")) return Enumerable.Range(0, protos.Count).ToList();
                if (d["prototype"] is IList pl) return pl.Cast<object>().Select(Convert.ToInt32).ToList();
                return new List<int> { Tools.Int(d, "prototype") };
            }
            if (protos.Count == 0 && (Tools.Has(a, "positions") || Tools.Has(a, "scatter"))) return Tools.Err("还没有树原型：先给 prototypes");
            var size = td.size;
            var origin = t.transform.position;
            int added = 0;
            TreeInstance Make(float nx, float nz, int proto, Dictionary<string, object> d)
            {
                float hs = Range(d, "height_scale", 0.85f, 1.15f);
                float ws = Tools.Bool(d, "uniform_scale", true) && !Tools.Has(d, "width_scale") ? hs : Range(d, "width_scale", 0.85f, 1.15f);
                float cv = (float)Tools.Num(d, "color_variation", 0.1);
                float c = 1f - cv * (float)rng.NextDouble();
                return new TreeInstance
                {
                    position = new Vector3(nx, 0, nz), prototypeIndex = proto, heightScale = hs, widthScale = ws,
                    rotation = Tools.Bool(d, "random_rotation", true) ? (float)(rng.NextDouble() * Math.PI * 2) : 0f,
                    color = new Color(c, c, c, 1), lightmapColor = Color.white,
                };
            }
            if (Tools.Has(a, "positions"))
            {
                var pl = ProtoList(a);
                foreach (var p in (IList)a["positions"])
                {
                    if (!Tools.TryVec3(p, out var wp)) continue;
                    float nx = (wp.x - origin.x) / size.x, nz = (wp.z - origin.z) / size.z;
                    if (nx < 0 || nx > 1 || nz < 0 || nz > 1)
                    {
                        warnings.Add("位置 " + wp + " 在地形外，已跳过");
                        continue;
                    }
                    instances.Add(Make(nx, nz, pl[added % pl.Count], a));
                    added++;
                }
            }
            var sc = Tools.Dict(a, "scatter");
            var stats = new Dictionary<string, object>();
            if (sc != null)
            {
                int count = Tools.Int(sc, "count", 100);
                var pl = ProtoList(sc);
                var mask = Tools.Has(sc, "mask") ? LoadGrid(new Dictionary<string, object>(sc) { ["file"] = sc["mask"] }) : null;
                float minH = (float)Tools.Num(sc, "min_height", float.MinValue), maxH = (float)Tools.Num(sc, "max_height", float.MaxValue);
                float minS = (float)Tools.Num(sc, "min_slope", 0), maxS = (float)Tools.Num(sc, "max_slope", 90);
                float minDist = (float)Tools.Num(sc, "min_distance", 0);
                var cells = new Dictionary<long, List<Vector2>>();
                float cell = Mathf.Max(minDist, 0.01f);
                int tries = 0, placed = 0, rejMask = 0, rejHeight = 0, rejSlope = 0, rejDist = 0;
                while (placed < count && tries < count * 40)
                {
                    tries++;
                    float nx = (float)rng.NextDouble(), nz = (float)rng.NextDouble();
                    if (mask != null && rng.NextDouble() >= mask.Sample(nx, nz)) { rejMask++; continue; }
                    float h = td.GetInterpolatedHeight(nx, nz) + origin.y;
                    if (h < minH || h > maxH) { rejHeight++; continue; }
                    float slope = td.GetSteepness(nx, nz);
                    if (slope < minS || slope > maxS) { rejSlope++; continue; }
                    var w = new Vector2(nx * size.x, nz * size.z);
                    if (minDist > 0)
                    {
                        int cx = (int)(w.x / cell), cz = (int)(w.y / cell);
                        bool near = false;
                        for (int dx = -1; dx <= 1 && !near; dx++)
                        for (int dz = -1; dz <= 1 && !near; dz++)
                            if (cells.TryGetValue(((long)(cx + dx) << 32) ^ (uint)(cz + dz), out var lst))
                                near = lst.Any(q => (q - w).sqrMagnitude < minDist * minDist);
                        if (near) { rejDist++; continue; }
                        long key = ((long)cx << 32) ^ (uint)cz;
                        if (!cells.TryGetValue(key, out var l2)) cells[key] = l2 = new List<Vector2>();
                        l2.Add(w);
                    }
                    instances.Add(Make(nx, nz, pl[rng.Next(pl.Count)], sc));
                    placed++;
                }
                added += placed;
                stats["requested"] = count;
                stats["placed"] = placed;
                stats["attempts"] = tries;
                stats["rejected"] = new Dictionary<string, object> { ["mask"] = rejMask, ["height"] = rejHeight, ["slope"] = rejSlope, ["distance"] = rejDist };
                if (placed < count) warnings.Add("只放下 " + placed + "/" + count + " 棵：条件太严（看 rejected）");
            }
            foreach (var inst in instances)
                if (inst.prototypeIndex >= protos.Count) return Tools.Err("树实例引用了不存在的原型 " + inst.prototypeIndex);
            td.SetTreeInstances(instances.ToArray(), true);
            var d2 = new Dictionary<string, object>
            {
                ["prototypes"] = protos.Select((p, k) => (object)(k + ": " + AssetDatabase.GetAssetPath(p.prefab))).ToList(),
                ["added"] = added, ["total_trees"] = td.treeInstanceCount,
            };
            if (stats.Count > 0) d2["scatter"] = stats;
            if (warnings.Count > 0) d2["warnings"] = warnings;
            return Done(t, d2);
        }

        // ─────────────────────────── details ───────────────────────────

        static object Details(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            Undo.RegisterCompleteObjectUndo(td, "Houdini Agent details");
            var warnings = new List<string>();
            if (Tools.Has(a, "detail_resolution"))
                td.SetDetailResolution(Tools.Int(a, "detail_resolution"), Tools.Int(a, "detail_resolution_per_patch", td.detailResolutionPerPatch));
            if (Tools.Has(a, "scatter_mode"))
                td.SetDetailScatterMode((DetailScatterMode)Enum.Parse(typeof(DetailScatterMode), Tools.Str(a, "scatter_mode"), true));
            var protos = Tools.Bool(a, "replace_prototypes") ? new List<DetailPrototype>() : td.detailPrototypes.ToList();
            string texFolder = Tools.Str(a, "texture_folder", DataFolder(t) + "/Details");
            if (Tools.Has(a, "prototypes"))
                foreach (var p in (IList)a["prototypes"])
                {
                    var spec = p as Dictionary<string, object>;
                    if (spec == null) return Tools.Err("细节原型要是 {texture 或 prefab, …}");
                    var dp = new DetailPrototype();
                    if (Tools.Has(spec, "prefab"))
                    {
                        dp.prototype = AssetDatabase.LoadAssetAtPath<GameObject>(Tools.Str(spec, "prefab"));
                        if (dp.prototype == null) return Tools.Err("不是预制体：" + Tools.Str(spec, "prefab"));
                        dp.usePrototypeMesh = true;
                        dp.renderMode = DetailRenderMode.VertexLit;
                        dp.useInstancing = true;
                    }
                    else
                    {
                        dp.prototypeTexture = Texture(Tools.Str(spec, "texture"), texFolder, "grass");
                        if (dp.prototypeTexture == null) return Tools.Err("细节原型要 texture（草的贴图）或 prefab（网格）");
                        dp.usePrototypeMesh = false;
                        dp.renderMode = DetailRenderMode.GrassBillboard;
                    }
                    if (Tools.Has(spec, "render_mode")) dp.renderMode = (DetailRenderMode)Enum.Parse(typeof(DetailRenderMode), Tools.Str(spec, "render_mode"), true);
                    if (Tools.Has(spec, "use_instancing")) dp.useInstancing = Tools.Bool(spec, "use_instancing");
                    if (Tools.Has(spec, "width") && TryVec2(spec["width"], out var wr)) { dp.minWidth = wr.x; dp.maxWidth = wr.y; }
                    if (Tools.Has(spec, "height") && TryVec2(spec["height"], out var hr)) { dp.minHeight = hr.x; dp.maxHeight = hr.y; }
                    if (Tools.Has(spec, "healthy_color")) dp.healthyColor = (Color)Tools.ConvertValue(spec["healthy_color"], typeof(Color));
                    if (Tools.Has(spec, "dry_color")) dp.dryColor = (Color)Tools.ConvertValue(spec["dry_color"], typeof(Color));
                    if (Tools.Has(spec, "noise_spread")) dp.noiseSpread = (float)Tools.Num(spec, "noise_spread");
                    if (Tools.Has(spec, "noise_seed")) dp.noiseSeed = Tools.Int(spec, "noise_seed");
                    if (Tools.Has(spec, "density")) dp.density = (float)Tools.Num(spec, "density");
                    if (Tools.Has(spec, "align_to_ground")) dp.alignToGround = (float)Tools.Num(spec, "align_to_ground");
                    if (!dp.Validate(out string why)) return Tools.Err("细节原型无效：" + why);
                    protos.Add(dp);
                }
            td.detailPrototypes = protos.ToArray();
            int R = td.detailResolution;
            bool coverage = td.detailScatterMode == DetailScatterMode.CoverageMode;
            var filled = new List<object>();
            var rng = new System.Random(Tools.Int(a, "seed", 1));
            var origin = t.transform.position;
            if (Tools.Has(a, "density"))
                foreach (var item in (IList)a["density"])
                {
                    var spec = item as Dictionary<string, object>;
                    if (spec == null) return Tools.Err("density 每项要是 {prototype, mask?, density?, …}");
                    int pi = Tools.Int(spec, "prototype");
                    if (pi < 0 || pi >= protos.Count) return Tools.Err("细节原型序号 " + pi + " 超出范围（共 " + protos.Count + " 个）");
                    var mask = Tools.Has(spec, "mask") ? LoadGrid(new Dictionary<string, object>(spec) { ["file"] = spec["mask"] }) : null;
                    float dens = (float)Tools.Num(spec, "density", coverage ? 255 : 6);
                    float minH = (float)Tools.Num(spec, "min_height", float.MinValue), maxH = (float)Tools.Num(spec, "max_height", float.MaxValue);
                    float maxS = (float)Tools.Num(spec, "max_slope", 90);
                    var layer = new int[R, R];
                    long total = 0;
                    for (int z = 0; z < R; z++)
                    {
                        float nz = (z + 0.5f) / R;
                        for (int x = 0; x < R; x++)
                        {
                            float nx = (x + 0.5f) / R;
                            float m = mask != null ? mask.Sample(nx, nz) : 1f;
                            if (m <= 0) continue;
                            if (minH > float.MinValue || maxH < float.MaxValue)
                            {
                                float h = td.GetInterpolatedHeight(nx, nz) + origin.y;
                                if (h < minH || h > maxH) continue;
                            }
                            if (maxS < 90 && td.GetSteepness(nx, nz) > maxS) continue;
                            float v = m * dens;
                            int iv = (int)v;
                            if (rng.NextDouble() < v - iv) iv++;     // dither fractional densities
                            layer[z, x] = iv;
                            total += iv;
                        }
                    }
                    td.SetDetailLayer(0, 0, pi, layer);
                    filled.Add(new Dictionary<string, object> { ["prototype"] = pi, ["sum"] = total, ["mask"] = mask != null ? mask.Format : "none" });
                }
            if (Tools.Bool(a, "clear"))
                for (int i = 0; i < protos.Count; i++) td.SetDetailLayer(0, 0, i, new int[R, R]);
            var d = new Dictionary<string, object>
            {
                ["prototypes"] = protos.Select((p, k) => (object)(k + ": " + (p.usePrototypeMesh ? AssetDatabase.GetAssetPath(p.prototype) : AssetDatabase.GetAssetPath(p.prototypeTexture)) + " " + p.renderMode)).ToList(),
                ["detail_resolution"] = R, ["scatter_mode"] = td.detailScatterMode.ToString(), ["filled"] = filled,
                ["detail_distance"] = t.detailObjectDistance,
            };
            if (warnings.Count > 0) d["warnings"] = warnings;
            return Done(t, d);
        }

        // ─────────────────────────── settings ───────────────────────────

        static readonly Dictionary<string, string> Alias = new Dictionary<string, string>
        {
            ["pixel_error"] = "heightmapPixelError", ["basemap_distance"] = "basemapDistance", ["draw_instanced"] = "drawInstanced",
            ["material"] = "materialTemplate", ["tree_distance"] = "treeDistance", ["billboard_distance"] = "treeBillboardDistance",
            ["detail_distance"] = "detailObjectDistance", ["detail_density"] = "detailObjectDensity", ["cast_shadows"] = "shadowCastingMode",
            ["draw_trees_and_foliage"] = "drawTreesAndFoliage", ["max_lod"] = "heightmapMaximumLOD", ["grouping_id"] = "groupingID",
            ["allow_auto_connect"] = "allowAutoConnect", ["draw_heightmap"] = "drawHeightmap",
        };

        static object Settings(Dictionary<string, object> a)
        {
            var t = GetTerrain(a);
            var td = t.terrainData;
            var values = new Dictionary<string, object>();
            foreach (var kv in a)
            {
                if (kv.Key == "action" || kv.Key == "terrain" || kv.Key == "data" || kv.Key == "properties") continue;
                values[Alias.TryGetValue(kv.Key, out var n) ? n : kv.Key] = kv.Value;
            }
            if (Tools.Dict(a, "properties") is Dictionary<string, object> extra)
                foreach (var kv in extra) values[kv.Key] = kv.Value;
            Undo.RecordObject(t, "Houdini Agent terrain settings");
            var errors = new Dictionary<string, object>();
            foreach (var kv in values)
            {
                var p = typeof(Terrain).GetProperty(kv.Key);
                if (p == null || !p.CanWrite)
                {
                    errors[kv.Key] = "Terrain 没有可写属性 " + kv.Key;
                    continue;
                }
                try
                {
                    p.SetValue(t, Tools.ConvertValue(kv.Value, p.PropertyType));
                }
                catch (Exception e)
                {
                    errors[kv.Key] = (e.InnerException ?? e).Message;
                }
            }
            if (Tools.Dict(a, "data") is Dictionary<string, object> data)
            {
                Undo.RecordObject(td, "Houdini Agent terrain data settings");
                foreach (var kv in data)
                {
                    var p = typeof(TerrainData).GetProperty(kv.Key);
                    if (p == null || !p.CanWrite)
                    {
                        errors["data." + kv.Key] = "TerrainData 没有可写属性 " + kv.Key;
                        continue;
                    }
                    try
                    {
                        p.SetValue(td, Tools.ConvertValue(kv.Value, p.PropertyType));
                    }
                    catch (Exception e)
                    {
                        errors["data." + kv.Key] = (e.InnerException ?? e).Message;
                    }
                }
            }
            EditorUtility.SetDirty(t);
            var d = new Dictionary<string, object> { ["settings"] = TerrainSettings(t) };
            if (errors.Count > 0) d["errors"] = errors;
            return Done(t, d);
        }

        static Dictionary<string, object> TerrainSettings(Terrain t) => new Dictionary<string, object>
        {
            ["heightmapPixelError"] = Tools.R(t.heightmapPixelError), ["basemapDistance"] = Tools.R(t.basemapDistance),
            ["drawInstanced"] = t.drawInstanced, ["materialTemplate"] = t.materialTemplate != null ? Tools.Ref(t.materialTemplate) : "(built-in default)",
            ["treeDistance"] = Tools.R(t.treeDistance), ["treeBillboardDistance"] = Tools.R(t.treeBillboardDistance),
            ["detailObjectDistance"] = Tools.R(t.detailObjectDistance), ["detailObjectDensity"] = Tools.R(t.detailObjectDensity),
            ["shadowCastingMode"] = t.shadowCastingMode.ToString(), ["drawTreesAndFoliage"] = t.drawTreesAndFoliage,
            ["heightmapMaximumLOD"] = t.heightmapMaximumLOD, ["groupingID"] = t.groupingID,
        };

        // ─────────────────────────── describe ───────────────────────────

        static object Describe(Dictionary<string, object> a)
        {
            var list = Tools.Has(a, "terrain") ? new List<Terrain> { GetTerrain(a) }
                : Tools.AllObjects().Select(g => g.GetComponent<Terrain>()).Where(x => x != null).ToList();
            var rows = list.Select(t => (object)DescribeOne(t)).ToList();
            return Tools.Ok(new Dictionary<string, object> { ["terrains"] = rows, ["count"] = rows.Count });
        }

        static Dictionary<string, object> DescribeOne(Terrain t)
        {
            var td = t.terrainData;
            var d = new Dictionary<string, object> { ["path"] = Tools.PathOf(t.gameObject), ["instance_id"] = t.gameObject.GetInstanceID(), ["position"] = Tools.Value(t.transform.position, 0) };
            if (td == null)
            {
                d["error"] = "没有 TerrainData";
                return d;
            }
            int n = td.heightmapResolution, step = Math.Max(1, (n - 1) / 256);
            float lo = float.MaxValue, hi = float.MinValue;
            for (int z = 0; z < n; z += step)
            for (int x = 0; x < n; x += step)
            {
                float h = td.GetHeight(x, z) / Mathf.Max(td.size.y, 1e-6f);     // GetHeight is in metres
                if (h < lo) lo = h;
                if (h > hi) hi = h;
            }
            var layers = new List<object>();
            var L = td.terrainLayers;
            double[] cover = new double[L.Length];
            if (L.Length > 0)
            {
                int R = td.alphamapResolution, s = Math.Max(1, R / 128);
                int cnt = 0;
                for (int z = 0; z < R; z += s)
                for (int x = 0; x < R; x += s)
                {
                    var m = td.GetAlphamaps(x, z, 1, 1);
                    for (int l = 0; l < L.Length; l++) cover[l] += m[0, 0, l];
                    cnt++;
                }
                for (int l = 0; l < L.Length; l++) cover[l] /= Math.Max(1, cnt);
            }
            for (int l = 0; l < L.Length; l++)
            {
                var ly = L[l];
                if (ly == null)
                {
                    layers.Add("(missing layer)");
                    continue;
                }
                layers.Add(new Dictionary<string, object>
                {
                    ["index"] = l, ["name"] = ly.name, ["asset"] = AssetDatabase.GetAssetPath(ly),
                    ["diffuse"] = ly.diffuseTexture != null ? AssetDatabase.GetAssetPath(ly.diffuseTexture) : null,
                    ["normal"] = ly.normalMapTexture != null ? AssetDatabase.GetAssetPath(ly.normalMapTexture) : null,
                    ["mask"] = ly.maskMapTexture != null ? AssetDatabase.GetAssetPath(ly.maskMapTexture) : null,
                    ["tile_size"] = Tools.Value(ly.tileSize, 0), ["tile_offset"] = Tools.Value(ly.tileOffset, 0),
                    ["metallic"] = Tools.R(ly.metallic), ["smoothness"] = Tools.R(ly.smoothness), ["coverage"] = Math.Round(cover[l], 3),
                });
            }
            var counts = new int[td.treePrototypes.Length];
            foreach (var ti in td.treeInstances)
                if (ti.prototypeIndex >= 0 && ti.prototypeIndex < counts.Length) counts[ti.prototypeIndex]++;
            var trees = td.treePrototypes.Select((p, k) => (object)new Dictionary<string, object>
            {
                ["index"] = k, ["prefab"] = p.prefab != null ? AssetDatabase.GetAssetPath(p.prefab) : null, ["instances"] = counts[k], ["bend_factor"] = Tools.R(p.bendFactor),
            }).ToList();
            var details = new List<object>();
            for (int k = 0; k < td.detailPrototypes.Length; k++)
            {
                var p = td.detailPrototypes[k];
                long sum = 0;
                var layer = td.GetDetailLayer(0, 0, td.detailWidth, td.detailHeight, k);
                foreach (int v in layer) sum += v;
                details.Add(new Dictionary<string, object>
                {
                    ["index"] = k, ["source"] = p.usePrototypeMesh ? (p.prototype != null ? AssetDatabase.GetAssetPath(p.prototype) : null) : (p.prototypeTexture != null ? AssetDatabase.GetAssetPath(p.prototypeTexture) : null),
                    ["render_mode"] = p.renderMode.ToString(), ["width"] = new[] { Tools.R(p.minWidth), Tools.R(p.maxWidth) },
                    ["height"] = new[] { Tools.R(p.minHeight), Tools.R(p.maxHeight) }, ["density_sum"] = sum,
                });
            }
            d["data_asset"] = AssetDatabase.GetAssetPath(td);
            d["size"] = Tools.Value(td.size, 0);
            d["heightmap_resolution"] = n;
            d["height_range_world"] = new[] { Math.Round(t.transform.position.y + lo * td.size.y, 3), Math.Round(t.transform.position.y + hi * td.size.y, 3) };
            d["height_range_normalized"] = new[] { Math.Round(lo, 4), Math.Round(hi, 4) };
            d["alphamap_resolution"] = td.alphamapResolution;
            d["basemap_resolution"] = td.baseMapResolution;
            d["detail_resolution"] = td.detailResolution;
            d["detail_resolution_per_patch"] = td.detailResolutionPerPatch;
            d["detail_scatter_mode"] = td.detailScatterMode.ToString();
            d["layers"] = layers;
            d["tree_prototypes"] = trees;
            d["tree_count"] = td.treeInstanceCount;
            d["detail_prototypes"] = details;
            d["settings"] = TerrainSettings(t);
            var col = t.GetComponent<TerrainCollider>();
            d["collider"] = col == null ? "none" : col.terrainData == td ? "TerrainCollider (same data)" : "TerrainCollider (OTHER data)";
            return d;
        }
    }
}
