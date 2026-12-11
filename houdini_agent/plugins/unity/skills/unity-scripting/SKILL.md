---
name: unity-scripting
description: Writing C# scripts into a Unity project — folder and naming rules (file name = class name), runtime vs editor code, asmdef basics, compiling with unity_compile and fixing errors, attaching MonoBehaviours and setting serialized fields with the unity_* tools, lifecycle, ScriptableObject, Input System vs legacy Input, coroutines vs async, play-mode testing, and the difference between project scripts and unity_execute_csharp snippets. Load before creating or editing any .cs file in a Unity project.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity C# scripts

## Snippet or script?
| | `unity_execute_csharp` | Script file in `Assets/` |
|---|---|---|
| Lives | in memory for one call, never saved | in the project, compiled by Unity, versioned |
| Runs | once, now, in the editor | in Play mode / builds (runtime) or as editor tools |
| Can define | static helpers only | MonoBehaviours, ScriptableObjects, editor windows, menu items |
| Use for | inspecting and editing the scene / assets, one-off automation | gameplay, components to attach, reusable editor tools |

A component you want to attach must be a real script file that compiled.

## Where files go
- Write files with `write_file` / `edit_file` at `<project>/Assets/...` (project path: `unity_get_editor_state` → `project`).
- Runtime: `Assets/Scripts/...` (or the project's existing layout — look first with `unity_list_assets(type="Script")`).
- Editor-only code (`using UnityEditor`): any folder named `Editor` (`Assets/Scripts/Editor/`), or an asmdef with `"includePlatforms": ["Editor"]`. `UnityEditor` in a runtime script compiles in the editor but breaks player builds — move it to an Editor folder or wrap in `#if UNITY_EDITOR`.
- **File name must equal the MonoBehaviour / ScriptableObject class name** (`PlayerController.cs` → `class PlayerController`), one such class per file. Otherwise the component cannot be added ("script class cannot be found").
- Use a namespace (`namespace MyGame { ... }`, or the project's existing one). Class names must be unique within an assembly.
- C# 9 in Unity 2022.3 and Unity 6 (no file-scoped namespaces, no `required`, no raw string literals). .NET Standard 2.1 / .NET Framework API surface.

## Compile loop
1. Write / edit the files.
2. `unity_compile` — refreshes, waits for compilation and the domain reload, returns `errors` / `warnings` (file, line, message).
3. Errors: fix all of them and call `unity_compile` again. **Any compile error in an assembly blocks every new or changed script in it** — Unity keeps running the last good assemblies, so new components "don't exist" and old behaviour stays.
4. Clean: attach / test. Also look at `warnings` for obsolete APIs (CS0618) and fix them.

Fix the first error first; later ones are often follow-ups.

| Error | Usual cause / fix |
|---|---|
| CS0246 type or namespace not found | missing `using`; package not installed; asmdef missing a reference (`Unity.InputSystem`, `Unity.TextMeshPro`, `Unity.RenderPipelines.Universal.Runtime`…) |
| CS0103 name does not exist | typo, wrong scope, missing `using static` |
| CS1061 no definition for member | wrong type / API renamed — check `unity_api_describe(type=...)` |
| CS0117 / CS0619 | member removed / obsolete-as-error in this version — `unity_api_search` for the replacement |
| CS0101 duplicate type | same class name twice in the assembly (often a leftover copy) |
| CS0122 inaccessible | internal / private API; find a public one |
| CS0029 / CS0266 conversion | explicit cast; `float` literals need `f` |
| "UnityEditor" in player build | move to `Editor` folder / editor asmdef / `#if UNITY_EDITOR` |
| Warning: no MonoBehaviour scripts in the file, or names do not match | file name ≠ class name, or class is abstract / generic |

## Assembly definitions (.asmdef)
- Without asmdefs, scripts go into `Assembly-CSharp` (runtime) and `Assembly-CSharp-Editor` (Editor folders), which reference all packages automatically.
- An `.asmdef` makes its folder (and subfolders) a separate assembly: faster recompiles, explicit dependencies. Then it must **list every assembly it uses**; scripts outside asmdefs can use it only if `"autoReferenced": true`. An asmdef can never reference `Assembly-CSharp`.
- If the project already uses asmdefs, put new files inside the right one and add references there, rather than creating new assemblies.

```json
{
    "name": "MyGame.Runtime",
    "rootNamespace": "MyGame",
    "references": ["Unity.InputSystem"],
    "includePlatforms": [],
    "excludePlatforms": [],
    "allowUnsafeCode": false,
    "autoReferenced": true
}
```
Editor assembly next to it: `"name": "MyGame.Editor"`, `"references": ["MyGame.Runtime"]`, `"includePlatforms": ["Editor"]`. References may also be written `"GUID:<guid>"` (from the referenced asmdef's `.meta`).

## MonoBehaviour template
```csharp
using UnityEngine;

namespace MyGame
{
    [DisallowMultipleComponent]
    public class Rotator : MonoBehaviour
    {
        [SerializeField] private float degreesPerSecond = 45f;
        [SerializeField] private Vector3 axis = Vector3.up;
        [Tooltip("Optional target to look at")] public Transform target;

        private void Update()
        {
            transform.Rotate(axis, degreesPerSecond * Time.deltaTime, Space.World);
        }
    }
}
```
- Serialized (shown in Inspector, saved in scenes / prefabs): `public` fields and `[SerializeField] private` fields of serializable types (primitives, string, enums, Unity structs, `UnityEngine.Object` references, `[System.Serializable]` classes / structs, arrays and `List<T>` of those). Not serialized: properties, static, `readonly`, dictionaries, interfaces (use `[SerializeReference]` for polymorphic plain classes).
- Renaming a serialized field loses saved values unless you add `[UnityEngine.Serialization.FormerlySerializedAs("oldName")]`.

## Attach and configure
- New object: `unity_create_object(name="Turntable", primitive="cube", components=["Rotator"], properties={"Rotator": {"degreesPerSecond": 90, "axis": [0,1,0]}})`.
- Existing: `unity_modify_objects(objects=["Turntable"], add_components=["MyGame.Rotator"], properties={"Rotator": {"target": "Player/Head"}})`. Use the full name when the short name is ambiguous.
- Field property keys are the field names (`degreesPerSecond`, `_speed`); references take hierarchy paths or asset paths. Verify with `unity_get_object(object="Turntable", components=["Rotator"])`.
- "Component type not found" → the script did not compile, the file name ≠ class name, or it is abstract / editor-only.

## Lifecycle (runtime)
`Awake` (once, even if disabled) → `OnEnable` → `Start` (before first Update, only if enabled) → `FixedUpdate` (physics step, `Time.fixedDeltaTime`) → `Update` → `LateUpdate` (cameras, follow) → `OnDisable` → `OnDestroy`. Physics callbacks: `OnCollisionEnter`, `OnTriggerEnter` (need a Collider; at least one Rigidbody). Editor-time: `Reset` (component added), `OnValidate` (Inspector change — keep it light, no object creation), `[ExecuteAlways]` to run Update in Edit mode (use sparingly).
- Cache `GetComponent` results in `Awake`; avoid `GameObject.Find` / `FindObjectsByType` in `Update`.
- Move rigidbodies with forces / `MovePosition` in `FixedUpdate`, not by setting `transform.position`. Unity 6 renamed `Rigidbody.velocity` → `linearVelocity` (`drag` → `linearDamping`); 2022.3 only has the old names.

## ScriptableObject (data assets)
```csharp
using UnityEngine;

namespace MyGame
{
    [CreateAssetMenu(menuName = "MyGame/Weapon Data", fileName = "WeaponData")]
    public class WeaponData : ScriptableObject
    {
        public float damage = 10f;
        public float fireRate = 4f;
        public GameObject projectilePrefab;
    }
}
```
Create an instance after compiling: `unity_execute_csharp` → `var d = ScriptableObject.CreateInstance<MyGame.WeaponData>(); AssetDatabase.CreateAsset(d, "Assets/Data/Rifle.asset"); AssetDatabase.SaveAssets(); return d;` Edit values later through `SerializedObject` or by field + `EditorUtility.SetDirty`. Changes to ScriptableObjects in Play mode persist (unlike scene changes).

## Input
- Two systems: legacy Input Manager (`Input.GetAxis`, `Input.GetKey`) and the Input System package (`UnityEngine.InputSystem`: `Keyboard.current`, `Mouse.current`, `InputAction`). Using the disabled one throws `InvalidOperationException` at runtime.
- Check which is active (0 = legacy, 1 = Input System, 2 = both) with `unity_execute_csharp`:
  `var ps = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset")[0]; return new SerializedObject(ps).FindProperty("activeInputHandler").intValue;`
  and whether the package exists: `unity_api_search("UnityEngine.InputSystem.Keyboard")`.
- Follow the project's setting; changing it needs an editor restart — ask the user. Input System code needs the `Unity.InputSystem` asmdef reference when inside an asmdef. Guard dual code with `#if ENABLE_INPUT_SYSTEM` / `#if ENABLE_LEGACY_INPUT_MANAGER`.
```csharp
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif
// inside Update():
#if ENABLE_INPUT_SYSTEM
Vector2 move = Keyboard.current == null ? Vector2.zero : new Vector2(
    (Keyboard.current.dKey.isPressed ? 1 : 0) - (Keyboard.current.aKey.isPressed ? 1 : 0),
    (Keyboard.current.wKey.isPressed ? 1 : 0) - (Keyboard.current.sKey.isPressed ? 1 : 0));
#else
Vector2 move = new Vector2(Input.GetAxis("Horizontal"), Input.GetAxis("Vertical"));
#endif
```

## Coroutines vs async
- Coroutines (`IEnumerator` + `StartCoroutine`, `yield return new WaitForSeconds(1f)`, `yield return null`): tied to the MonoBehaviour — stop when it is disabled / destroyed. Default choice for timed gameplay sequences.
- `async` / `await`: continues on the main thread (Unity synchronization context) but does **not** stop when the object is destroyed or Play mode ends — check `this != null` / use a `CancellationToken` (`destroyCancellationToken` exists in 2022.2+). Unity 6 adds `Awaitable` (`await Awaitable.WaitForSecondsAsync(1f)`, `Awaitable.NextFrameAsync()`); not in 2022.3. Never touch Unity objects from `Task.Run` threads.

## Test in Play mode
1. `unity_compile` clean; `unity_save` if the scene must keep the setup (Play mode discards scene edits made during play).
2. `last = unity_read_console(level="all")["last_seq"]`, then `unity_play(action="enter")`.
3. `unity_read_console(after_seq=last, level="warning")` — exceptions and your `Debug.Log` output.
4. `unity_capture_view(source="camera")` to see the game view; `unity_play(action="pause"|"step")` for frame-by-frame.
5. `unity_play(action="exit")`. Input cannot be simulated from the tools; for automated checks add a temporary debug flag / auto-move in the script, or call methods from `unity_execute_csharp` while playing.

## Pitfalls
- Editing a script while in Play mode triggers recompile behaviour per preferences — exit Play first.
- Static fields reset on every domain reload; do not use them to keep editor state.
- `Debug.Log` in `Update` floods the console; log once or throttle.
- Don't leave test scripts or debug components in the project; remove them (`unity_modify_objects(remove_components=[...])`, delete files) when done unless the user wants them.
