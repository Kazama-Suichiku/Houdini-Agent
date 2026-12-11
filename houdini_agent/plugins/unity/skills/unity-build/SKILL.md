---
name: unity-build
description: Building Unity players with unity_build_info / unity_build — build targets and platform modules (installed by the user via Unity Hub), scenes in build and build index, Player Settings essentials (identity, scripting backend Mono vs IL2CPP, API compatibility, colour space, resolution), development builds, switching target, reading the build report (size, largest files / assets, slow steps) and fixing common build errors. Load before changing build settings or building.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity builds

## Workflow
1. `unity_build_info` — active target, `installed_targets`, scenes in build, Player Settings, last build summary.
2. Save: builds use the scene files on disk, not unsaved editor state → `unity_save`.
3. Scenes: `unity_build(action="set_scenes", scenes=["Assets/Scenes/Menu.unity", "Assets/Scenes/Level1.unity"])`. The **first enabled scene is build index 0** and loads at startup; `SceneManager.LoadScene("Level1")` / `LoadScene(1)` only works for scenes in the list. `add_open_scenes=true` appends the open scenes; `mode="remove"` drops some; `{"path": ..., "enabled": false}` keeps a scene listed but out of the build.
4. Player Settings: `unity_build(action="set_player_settings", settings={...})` (whitelisted keys below).
5. Target: `unity_build(action="switch_target", target="android")` only when the user wants another platform — it reimports assets (minutes to hours on big projects).
6. Build: `unity_build(action="build")` → waits, returns `result`, `duration_s`, `disk_size_mb`, `largest_files`, `largest_assets`, `steps`, `messages.errors / warnings`. Default output `<project>/Builds/<Target>/<Product>[.exe]`; give `output` for another folder (never inside `Assets`). Builds and target switches block the editor for their whole duration; confirm with the user before starting one on a large project.

## Platform modules
- Each platform needs its **Build Support module** for that exact editor version (Windows / Mac / Linux Mono, IL2CPP variants, Android with SDK/NDK/JDK, iOS, WebGL). `installed_targets` lists what this editor can build.
- Installing modules is the **user's job**: Unity Hub → Installs → the editor version → Add modules (then restart the editor). The tools cannot install them. Building macOS / iOS players for distribution requires a Mac (iOS output is an Xcode project).
- Standalone has a **Server** subtarget (headless, `subtarget="server"`, needs the Dedicated Server module).

## Player Settings essentials
| Key | Notes |
|---|---|
| `company_name`, `product_name` | product name = window title, executable name, persistent data path folder (`%USERPROFILE%/AppData/LocalLow/<company>/<product>`) |
| `version` | `bundleVersion` (`Application.version`) |
| `bundle_id` | reverse-DNS application identifier, required for Android / iOS (`com.company.game`), per target |
| `scripting_backend` | `mono` (fast iteration, JIT, desktop) or `il2cpp` (AOT C++; required on iOS, recommended for Android 64-bit / consoles, faster runtime, longer builds; needs the IL2CPP module and on Windows the Visual Studio "Desktop development with C++" workload) |
| `api_compatibility` | `net_standard` (default, smaller) or `net_framework` (full .NET Framework API for libraries that need it) |
| `managed_stripping` | `Disabled` / `Minimal` / `Low` / `Medium` / `High`; higher strips more but can remove reflection-only code → add `link.xml` |
| `scripting_defines` | `;`-separated or a list; triggers a script recompile |
| `color_space` | `linear` for PBR / modern rendering (URP / HDRP require it), `gamma` legacy / some mobile; changing it reimports textures |
| `default_screen_width/height`, `fullscreen_mode` (`FullScreenWindow`, `ExclusiveFullScreen`, `MaximizedWindow`, `Windowed`), `resizable_window`, `run_in_background` | desktop window behaviour |
| `development` | default for `build` when `development` is not passed |
| `default_icon` | texture asset path (square, ≥ 256 px, import as Default / Editor GUI) |
Anything else (splash screen, Android keystore, iOS signing, graphics APIs, quality levels): `unity_execute_csharp` with `PlayerSettings` / `EditorUserBuildSettings` — use `NamedBuildTarget` overloads (`PlayerSettings.SetScriptingBackend(NamedBuildTarget.Android, ...)`), the `BuildTargetGroup` overloads are obsolete in Unity 6. Never type signing passwords for the user.

## Build options
- `development=true`: profiler connection, script debugging (`options=["AllowDebugging"]`), development console overlay with errors; bigger and slower — not for release.
- `compression`: `lz4` (default, fast load), `lz4hc` (smaller, slower build), `none`.
- `clean=true`: rebuild the build cache (after weird incremental build failures).
- `options`: any `BuildOptions` names, e.g. `ConnectWithProfiler`, `AutoRunPlayer`, `ShowBuiltPlayer`, `DetailedBuildReport`.
- Windows output folder holds `<Product>.exe`, `<Product>_Data/`, `UnityPlayer.dll`, `MonoBleedingEdge/` (Mono) or `GameAssembly.dll` (IL2CPP), `UnityCrashHandler64.exe`. Ship the whole folder; `*_BurstDebugInformation_DoNotShip` / `*_BackUpThisFolder_ButDontShipItWithYourGame` stay out.

## Reading the report
- `result`: `Succeeded` / `Failed` / `Cancelled`. `messages.errors` are the build's own errors (top 20, deduplicated); full log: `unity_read_console(level="error")` and the Editor.log.
- `disk_size_mb` is what is on disk; `largest_files` shows where (e.g. `sharedassets0.assets`, `resources.assets`, `.resS` streams); `largest_assets` the source assets that contribute most (textures and audio dominate: lower max size / compression in the importer, or drop unused assets).
- `steps`: slowest build steps (shader compilation dominates first builds; later builds reuse the cache).
- Everything under a `Resources/` folder is always included, used or not; scenes in the list pull in what they reference.

## Common build errors
| Error | Fix |
|---|---|
| `error CS0246` / `The type or namespace name 'UnityEditor' could not be found` | runtime scripts using `UnityEditor` APIs: wrap in `#if UNITY_EDITOR` or move to an `Editor/` folder / editor-only asmdef |
| Scripts compile in the editor but not in the build | platform `#if` blocks, editor-only packages referenced from runtime asmdefs, asmdef `includePlatforms` |
| `Switching to <target> is disabled` / target not installed | install the module in Unity Hub (user) |
| IL2CPP: `Unable to find Visual Studio` / `il2cpp.exe did not run properly` | install VS C++ workload (user); or use Mono |
| IL2CPP / stripping: `MissingMethodException` at runtime | `link.xml` to preserve types, or lower `managed_stripping` |
| Shader errors / pink in build only | shader variants stripped or graphics API without support: check `unity_shader_info(action="errors")`, add materials to a scene or "Always Included Shaders" |
| `Scene '...' couldn't be loaded because it has not been added to the build settings` | `set_scenes` |
| Build output inside `Assets` / path too long | choose `output` outside the project's `Assets`, short path |
| Android: SDK / NDK / JDK not found, Gradle failures | use the Hub-installed Android modules (Preferences > External Tools); minimum API level and `bundle_id` set |

## Verify
`unity_build_info(last_build=true)` for the full report of the last build; check that the executable exists in `output_folder`. Launching the built player is the user's call (it opens a window).
