---
name: unity-editor-core
description: Unity Editor basics for the unity_* tools — which tool to use when, left-handed Y-up metres and Houdini → Unity axis conversion, object specs (path / name / #instanceID), component specs and serialized property paths, Undo and scene-dirty rules for unity_execute_csharp, AssetDatabase essentials, prefabs, domain reloads, and current vs obsolete APIs (Unity 2022.3 and Unity 6). Load before any Unity work.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity Editor — core conventions

Use the dedicated tools first; `unity_execute_csharp` only for what they cannot do. Unsure whether a type or member exists in this editor or is obsolete: `unity_api_search(query=...)` / `unity_api_describe(type=...)` query the running editor's loaded assemblies (engine, packages, project scripts). Domain skills: `unity-import`, `unity-materials`, `unity-scripting`, `unity-debug`.

## Which tool

| Need | Tool |
|---|---|
| Not connected / which editors and projects exist | `unity_status`, then `unity_setup(action="launch", project=...)` |
| Version, project, render pipeline, colour space, open scenes (dirty?), selection, play / compile state, prefab being edited | `unity_get_editor_state` |
| Find objects | `unity_list_objects(name_filter=, component=, tag=, root=, selected_only=)` |
| Transform, bounds, components, all serialized properties of chosen components | `unity_get_object(object=, components=["Light"], depth=)` |
| Create empty / primitive / prefab or model instance, with components and properties | `unity_create_object` |
| Move / rename / reparent / (de)activate / tag / layer / static / add or remove components / set properties | `unity_modify_objects` |
| Delete, select + frame | `unity_delete_objects`, `unity_select_objects` |
| Find / inspect assets (model import settings, textures, materials, prefabs) | `unity_list_assets(folder=, type=, name_filter=)`, `unity_get_asset(path=, dependencies=)` |
| Bring files from disk into the project | `unity_import_files` (see `unity-import`) |
| Open / create scenes, save | `unity_open_scene`, `unity_save` |
| Look at the result | `unity_capture_view(source="scene", frame=[...])` or `source="camera"` |
| Logs, compile, play | `unity_read_console`, `unity_compile`, `unity_play` |
| Anything else (asset creation, batch edits, editor APIs) | `unity_execute_csharp` |

The object tools (`create` / `modify` / `delete`) register Undo and mark the scene dirty themselves. They do not save: call `unity_save` when the user asks or a later step needs the file on disk (builds, reopening, other tools reading the .unity / .prefab).

## Units and axes
- Unity: **left-handed, Y up, +Z forward, metres**. Rotations in tools are Euler degrees `[x, y, z]`; Unity applies them in Z, X, Y order (`Quaternion.Euler`).
- Houdini: **right-handed, Y up, metres**. Same up axis and unit, opposite handedness.
- FBX importer converts handedness itself (it mirrors X). A Houdini FBX exported Y-up in metres lands upright with no extra rotation; check scale in `unity-import`. `bake_axis_conversion` (model_settings) bakes any axis conversion into the vertices instead of a rotation on the root — use it when a model arrives with a -90° X root rotation (Z-up sources).
- Direct transfers (positions / transforms you read from Houdini and write with `unity_modify_objects` or C#) must mirror one axis. Use X, to match the FBX importer:
  - position `(x, y, z)` → `(-x, y, z)`
  - quaternion `(x, y, z, w)` → `(x, -y, -z, w)`; build Euler from that quaternion — never copy Houdini Euler values directly (different rotation order and handedness).
  - scale unchanged; mesh data needs its triangle winding reversed when you mirror vertices yourself.

## Object specs
`objects` / `object` / `parent` / object-reference values accept:
- hierarchy path `Environment/Rocks/Rock_03` (exact, from the scene root; also works without a leading slash),
- a bare name `Rock_03` → the **first** object with that name (ambiguous — prefer paths),
- `#12345` → instance ID (`instance_id` from `unity_get_object` / `unity_create_object`). Instance IDs change after reopening the scene or a domain reload; do not store them.

While a prefab is open in prefab mode, the tools see only the prefab contents (`unity_get_editor_state` → prefab being edited).

## Components and serialized properties
`properties` is `{component: {property: value}}`:
- Component key: type name (`Light`, `MeshRenderer`, `BoxCollider`, `MyScript`) or full name (`UnityEngine.Light`). The second component of the same type is `Light#1`, third `Light#2`. `GameObject` targets the GameObject itself.
- Property key: the **serialized property path** — e.g. `m_Intensity`, `m_Color`, `m_Materials.Array.data[0]`, `m_Size`, `m_Center`. A C# name also works when it maps (`intensity` → `m_Intensity`), or a public writable C# property / field by exact name. Script fields are serialized under their field name without `m_` (`moveSpeed`).
- Discover paths: `unity_get_object(object=..., components=["Light"])` returns every visible serialized property with its current value — copy the keys. `components=["*"]` dumps all components (large).
- Values: numbers, bools, strings; vectors `[x, y, z]`; colours `[r, g, b, a]` or `"#RRGGBB"`; enums by name (`"Directional"`, `"Soft"`) or index; object references by asset path (`"Assets/Materials/Rock.mat"`), sub-asset `"Assets/Models/Rock.fbx:Rock_LOD0"`, or hierarchy path for scene objects/components; whole arrays as JSON lists (sets the size too); nested structs as dicts.
- Failures are per property, in `property_errors` (modify) / `errors` (create); the rest still applies. Read them — a wrong enum name returns the valid names. A struct path (`m_Shadows`) cannot be set as one value: set its fields (`m_Shadows.m_Type`) or pass a dict.
- Avoid `?.` and `??` on Unity objects in C#: destroyed objects compare `== null` but are not C# null.

```json
{"objects": ["Sun"], "rotation": [50, -30, 0],
 "properties": {"Light": {"m_Type": "Directional", "m_Intensity": 1.2, "m_Color": "#FFF4E0", "m_Shadows.m_Type": "Soft"}}}
```

## unity_execute_csharp
- `code` is a method body; it already has `using System; System.Collections.Generic; System.IO; System.Linq; UnityEngine; UnityEditor; UnityEditor.SceneManagement; UnityEngine.SceneManagement;` and `Object = UnityEngine.Object`. Extra `using` lines go at the very top. `return` a value to get it back (Unity objects come back as name + path); `Debug.Log` output is returned in `logs`.
- `full_file=true`: `code` is a whole file with a `public static Run()` method somewhere (needed for helper classes, local types, extension methods).
- It runs on the main thread: the editor is frozen until it returns. Keep each call short; split long batches over several calls. Never `while(true)`, `Thread.Sleep` loops, or waiting for an async operation to finish inside the call.
- Obsolete-API warnings (CS0618) are suppressed here, so obsolete calls compile silently — follow the table below.
- The snippet is compiled in memory and discarded: it is not a project script, is not saved, and cannot define MonoBehaviours to attach. Real scripts: `unity-scripting`.
- Each call loads a new in-memory assembly that stays until the next domain reload. Fine for normal use; do not loop thousands of tiny calls.

### Undo and dirty rules (in C#)
Without these, the user cannot Ctrl+Z and Unity may not save the change.

| Change | Call before / instead |
|---|---|
| Modify a component / GameObject / asset field | `Undo.RecordObject(obj, "label")` before; for assets also `EditorUtility.SetDirty(asset)` after |
| Create a GameObject | `Undo.RegisterCreatedObjectUndo(go, "label")` right after creating |
| Add a component | `Undo.AddComponent<T>(go)` (not `go.AddComponent`) |
| Destroy object / component | `Undo.DestroyObjectImmediate(obj)` (never `Object.Destroy` in edit mode) |
| Reparent | `Undo.SetTransformParent(child, newParent, "label")` |
| Many changes as one step | `Undo.SetCurrentGroupName("label")` first, `Undo.CollapseUndoOperations(Undo.GetCurrentGroup())` at the end |
| Scene changed by code | `EditorSceneManager.MarkSceneDirty(go.scene)` |
| Changes via `SerializedObject` | `so.ApplyModifiedProperties()` (records Undo and dirties by itself) |

```csharp
Undo.SetCurrentGroupName("Scatter rocks");
int group = Undo.GetCurrentGroup();
var prefab = AssetDatabase.LoadAssetAtPath<GameObject>("Assets/Prefabs/Rock.prefab");
var parent = GameObject.Find("Environment");          // returns plain null when missing (Find skips inactive objects)
if (parent == null)
{
    parent = new GameObject("Environment");
    Undo.RegisterCreatedObjectUndo(parent, "Scatter rocks");
}
for (int i = 0; i < 20; i++)
{
    var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab, parent.scene);
    Undo.RegisterCreatedObjectUndo(go, "Scatter rocks");
    Undo.SetTransformParent(go.transform, parent.transform, "Scatter rocks");
    go.transform.SetPositionAndRotation(new Vector3(i * 2f, 0f, 0f), Quaternion.Euler(0f, i * 37f, 0f));
}
Undo.CollapseUndoOperations(group);
EditorSceneManager.MarkSceneDirty(parent.scene);
return parent.transform.childCount;
```

## AssetDatabase essentials
- Asset paths are project-relative with forward slashes and start with `Assets/` (or `Packages/<name>/`, read-only for most packages). Disk path = project root + asset path.
- Load: `AssetDatabase.LoadAssetAtPath<T>(path)`; all sub-assets (meshes, materials, clips in an FBX): `LoadAllAssetsAtPath(path)`. Find: `AssetDatabase.FindAssets("t:Material rock", new[] { "Assets/Art" })` → GUIDs → `GUIDToAssetPath`.
- Create: `AssetDatabase.CreateAsset(obj, "Assets/.../X.asset")` (folder must exist: `AssetDatabase.CreateFolder("Assets", "Art")` returns the GUID; `AssetDatabase.IsValidFolder`). Extension must match the type: `.mat`, `.asset`, `.anim`, `.controller`, `.prefab` (prefabs via `PrefabUtility`, not CreateAsset).
- Modify an existing asset: change it, `EditorUtility.SetDirty(asset)`, then `AssetDatabase.SaveAssets()` (or `unity_save`). Single asset: `AssetDatabase.SaveAssetIfDirty(asset)`.
- Files written with `System.IO` are invisible until `AssetDatabase.Refresh()` / `ImportAsset(path)`. Use `AssetDatabase.MoveAsset` / `CopyAsset` / `RenameAsset` / `DeleteAsset` (or `MoveAssetToTrash`) instead of file operations so `.meta` files move with them.
- Batch many imports or creations: `AssetDatabase.StartAssetEditing()` … `finally { AssetDatabase.StopAssetEditing(); }` — always in try/finally, a missing Stop leaves the AssetDatabase paused.
- GUIDs live in `.meta` files and are how every reference is stored. Never edit, delete or regenerate `.meta` files by hand; never copy an asset together with its `.meta` into the same project twice (duplicate GUIDs).

## Prefabs
- Place in a scene: `PrefabUtility.InstantiatePrefab(prefabAsset)` keeps the prefab link (blue in hierarchy, gets prefab updates). `Object.Instantiate` makes an unlinked copy — only for runtime code.
- Create / overwrite a prefab from a scene object: `PrefabUtility.SaveAsPrefabAsset(go, "Assets/Prefabs/X.prefab")`; `SaveAsPrefabAssetAndConnect(go, path, InteractionMode.AutomatedAction)` also turns `go` into an instance.
- Edit a prefab asset without opening it: `var root = PrefabUtility.LoadPrefabContents(path);` change it → `PrefabUtility.SaveAsPrefabAsset(root, path);` → `PrefabUtility.UnloadPrefabContents(root);` (always unload, in finally).
- Instance overrides: `PrefabUtility.HasPrefabInstanceAnyOverrides(go, false)`, `GetObjectOverrides` / `GetAddedComponents` / `GetAddedGameObjects`; apply with `PrefabUtility.ApplyPrefabInstance(go, InteractionMode.AutomatedAction)`, revert with `RevertPrefabInstance(go, InteractionMode.AutomatedAction)`. Applying changes the asset and every instance — ask when unsure.
- Models (FBX) are "model prefabs": instantiate them with `unity_create_object(asset="Assets/.../X.fbx")`; they cannot be edited in place — make a prefab variant or a regular prefab from the instance.
- Prefab mode (`PrefabStageUtility.GetCurrentPrefabStage()`): `unity_save` saves the open prefab too.

## Domain reloads
- Compiling scripts and entering Play mode reload the C# domain (unless Enter Play Mode Options disable domain reload). All static fields are reset, `[InitializeOnLoad]` code runs again, in-memory snippet assemblies are dropped.
- The bridge survives reloads; the tools wait for compile / reload to finish. If a call returns `busy`, wait and retry once — do not resend a mutating call blindly; check with a read-only tool first.
- Never rely on static state across `unity_execute_csharp` calls. Persist data in assets, `EditorPrefs`, or `SessionState` (survives reloads, not editor restarts).
- Changes made to the scene during Play mode are discarded on exit. Edit in Edit mode.

## Current vs obsolete APIs

| Use | Obsolete / avoid | Notes |
|---|---|---|
| `Object.FindObjectsByType<T>(FindObjectsSortMode.None)` | `Object.FindObjectsOfType<T>()` | Obsolete in Unity 6 (warning); `ByType` exists in 2022.3 too. Inactive: `FindObjectsInactive.Include` |
| `Object.FindFirstObjectByType<T>()` / `FindAnyObjectByType<T>()` | `Object.FindObjectOfType<T>()` | Same |
| `PrefabUtility.SaveAsPrefabAsset` / `SaveAsPrefabAssetAndConnect` | `PrefabUtility.CreatePrefab`, `ReplacePrefab`, `ConnectGameObjectToPrefab` | |
| `PrefabUtility.GetPrefabAssetType` / `GetPrefabInstanceStatus` | `PrefabUtility.GetPrefabType` | |
| `ModelImporter.materialImportMode` | `ModelImporter.importMaterials` | |
| `TextureImporter.textureCompression`, `SetPlatformTextureSettings` | `TextureImporter.textureFormat` | |
| `GraphicsSettings.currentRenderPipeline` (read) / `GraphicsSettings.defaultRenderPipeline` | `GraphicsSettings.renderPipelineAsset` | Obsolete in Unity 6; verify with `unity_api_describe("GraphicsSettings")` |
| `EditorApplication.playModeStateChanged` | `EditorApplication.playmodeStateChanged` | |
| `SceneManager` / `EditorSceneManager` | `Application.LoadLevel`, `EditorApplication.OpenScene` / `SaveScene` | |
| `go.SetActive` / `activeSelf` / `activeInHierarchy` | `go.active`, `SetActiveRecursively` | |
| `PlayerSettings.SetScriptingDefineSymbols(NamedBuildTarget, ...)` | `...ForGroup(BuildTargetGroup, ...)` | |
| `Rigidbody.linearVelocity` / `linearDamping` / `angularDamping` (Unity 6) | `velocity` / `drag` / `angularDrag` (obsolete in 6) | 2022.3 has only the old names |
| `renderer.sharedMaterial(s)` in editor code | `renderer.material(s)` | `.material` in edit mode leaks a material copy into the scene |
| `meshFilter.sharedMesh` in editor code | `meshFilter.mesh` | Same leak |

## Never
- Modal or blocking UI: `EditorUtility.DisplayDialog`, `DisplayDialogComplex`, `SaveFilePanel` / `OpenFilePanel`, `EditorUtility.DisplayProgressBar` left open, `EditorWindow.ShowModal`. Nobody can click them; the editor and bridge hang. If a progress bar is needed, `DisplayProgressBar` in try / `finally { EditorUtility.ClearProgressBar(); }`.
- `EditorApplication.Exit`, killing the editor, or `AssetDatabase.Refresh` loops.
- Saving an untitled scene without a path: `unity_save(path="Assets/Scenes/X.unity")`.
- Deleting the scene that is open, or assets the user did not ask to delete. `AssetDatabase.MoveAssetToTrash` over `DeleteAsset` when you must remove something.
- Printing huge collections — return counts or a short sample.
