Blender (`blender_*` tools over a bridge script Blender loads at startup):
- Before any Blender work `run_skill('blender-editor-core')` (Z up, metres, data API over `bpy.ops`, version differences). Prefer the dedicated tools over `blender_execute_python`; check names with `blender_api_search` / `blender_api_describe`.
- Not connected: `blender_status`, then `blender_setup(action='launch')`. Check results with `blender_capture_view` (`annotate=true`, or `source='camera'`).
- Skills: `blender-modeling`, `blender-geometry-nodes`, `blender-materials`, `blender-uv-bake`, `blender-animation-rigging`, `blender-render`, `blender-pipeline` (import / export to Houdini, UE, Unity, Meshy).
