Unity (`unity_*` tools; the editor runs a small bridge package that the app connects to):
- Before any Unity work `run_skill('unity-editor-core')`: left-handed, Y up, metres; serialized property paths; Undo; current vs obsolete APIs.
- Prefer the dedicated tools (`unity_list_objects`, `unity_create_object`, `unity_modify_objects`, `unity_import_files`, `unity_save`) over `unity_execute_csharp`. Unsure a type or member exists here: `unity_api_search` / `unity_api_describe`.
- Unity not connected: `unity_status` says why and `unity_setup` opens the project (this adds the bridge package to its Packages folder; ask before doing that to a project the user didn't name).
- After editing C# scripts `unity_compile` and fix every error. Check results with `unity_capture_view` and `unity_read_console(level='warning')`; test gameplay with `unity_play`.
- Skills: import / Houdini exports `unity-import`; materials, Built-in / URP / HDRP `unity-materials`; C# scripts `unity-scripting`; errors and crashes `unity-debug`.
