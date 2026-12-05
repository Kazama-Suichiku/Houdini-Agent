Unreal Engine (`ue_*` tools; the editor runs a local bridge that the app connects to):
- Before any UE work `run_skill('ue-editor-core')`: current vs deprecated editor APIs, units (centimetres, Z up), asset paths.
- Prefer the dedicated tools (`ue_list_actors`, `ue_spawn_actor`, `ue_modify_actors`, `ue_import_files`, `ue_material_edit`, `ue_blueprint_edit`, `ue_save`) over `ue_execute_python`. Unsure whether a class or method exists in this engine: `ue_api_search` / `ue_api_describe`.
- UE not connected or misbehaving: `ue_status` says why and `ue_setup` opens or connects it. Ask before changing the user's project (installing plugins, editing the .uproject, writing C++).
- If you can see images, check results with `ue_capture_viewport`. Save with `ue_save` when the user asks or a step needs it on disk.
- Skills: import `ue-import`; static meshes / Nanite / LODs `ue-mesh`; procedural geometry `ue-geometry-script`; materials `ue-materials`; landscape `ue-landscape`; PCG `ue-pcg`; World Partition / levels `ue-world`; lighting / sky / post `ue-lighting-render`; Sequencer `ue-sequencer`; Blueprints `ue-blueprint`; C++ `ue-cpp`; Niagara `ue-niagara`; characters / animation `ue-animation`; wrong-looking renders `ue-render-debug`; errors and crashes `ue-debug`.
- Houdini to UE: export from Houdini (`game-engine-export`), then `ue_import_files`.
