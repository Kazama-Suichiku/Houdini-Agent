# What the agent can do in Blender
<!-- related: blender, blender-safety, skills -->

Once Blender is connected, you can ask in plain language for the agent to build scenes, model, set up Geometry Nodes and shader nodes, unwrap UVs and bake textures, animate and rig, render, and move models between Blender and other apps.

## What it can do

| Area | Examples |
|------|----------|
| Inspecting the scene | List and inspect scenes, objects and data blocks |
| Creating objects | Primitives (cube, plane, grid, circle, UV sphere, ico sphere, cylinder, cone, torus, monkey), empties, lights, cameras, curves and text |
| Changing objects | Move, rotate, scale, parent, hide and move to collections; assign materials; add and remove modifiers, including Geometry Nodes modifiers with their inputs |
| Node graphs | Read and change the node graphs of materials, worlds, Geometry Nodes and the compositor: add and delete nodes, change settings and input values, link and unlink, add or remove node group inputs and outputs, auto-arrange. All steps of one change apply together; if a step fails, nothing changes and you are told which step failed |
| Modeling | Model with Python, following the approaches in the skills |
| UVs & baking | Unwrap UVs; bake materials to textures with Cycles: base color, metallic, roughness, normal, emission, alpha, AO, full lighting and more, including high-poly to low-poly. Textures are saved as files, plus a new material that uses them. Large bakes can run in the background while you keep using Blender |
| Animation & rigging | Keyframe animation, armatures and shape keys |
| Cameras & lights | Place and adjust cameras and lights |
| Import & export | Import .glb, .gltf, .fbx, .obj, .usd, .usda, .usdc, .usdz, .abc, .stl and .ply, and export to the same formats; export only the selected objects or the whole scene, with exporter options |
| Files | Open, create and save .blend files |
| Houdini transfer | With Houdini also connected, move a Houdini node's model into Blender, or Blender objects into Houdini, in one request; axes and units are converted |
| Seeing the result | Capture the 3D view or a camera, optionally framing chosen objects first, in solid, material preview or rendered shading; optionally add annotations (see below) |
| Rendering | Render a frame with Cycles, EEVEE or Workbench; previews use low samples for speed. Final frames, animation sequences and several cameras can render in the background, see below |
| Checkpoints | Before the first change in each turn, the whole scene is saved automatically, so you can go back to an earlier state; see [Undo and safety limits in Blender](help:blender-safety) |
| Python | Run Python in Blender; look up the exact Python API of the installed Blender version |

## Refer to objects by number

When taking a screenshot, the agent can add annotations: a yellow number next to each object, a metre grid on the ground (Z = 0), a red X axis and a green Y axis. Then you can just say "move number 3 to x = 5 m" or "give numbers 2 and 7 the same material".

## How to ask

| Goal | Try saying |
|------|-----------|
| Scattering | "Scatter rocks randomly on this plane with Geometry Nodes and take a screenshot" |
| Baking | "Bake this procedural material to textures for Unreal" |
| Meshy models | "Import this Meshy GLB and set up a turntable render" |
| Export | "Export the selected objects as FBX for Unity" |
| Checking | "Which objects in this scene use this material?" |
| Rendering | "Render a low-sample EEVEE preview" |
| Background rendering | "In the background, render frames 1 to 120 with Cycles, once for each of the two cameras" |

## Bundled skills

Before Blender work, the agent reads the plugin's bundled skills and follows the approaches verified there:

| Skill | Covers |
|-------|--------|
| `blender-editor-core` | Editor basics |
| `blender-modeling` | Modeling |
| `blender-geometry-nodes` | Geometry Nodes |
| `blender-materials` | Materials |
| `blender-uv-bake` | UVs and baking |
| `blender-animation-rigging` | Animation and rigging |
| `blender-render` | Rendering |
| `blender-pipeline` | Import and export: exchanging models with Houdini, Unreal, Unity and Meshy |

## Move models between Houdini and Blender

With both Houdini and Blender connected, just say what to move, for example "put the result of /obj/rock in Houdini into Blender" or "send the selected rocks in Blender to Houdini". The agent exports on one side and imports on the other; you don't need to handle files.

| Direction | Format | Good for |
|-----------|--------|----------|
| Houdini → Blender | GLB (default) | Static models with UVs, normals, materials and textures |
| | FBX | Characters with skeletons and skinning |
| | Alembic | Animated caches, with a frame range |
| | USD | A Solaris (LOP) stage |
| Blender → Houdini | GLB (default), Alembic, USD | Read into a new geometry node under /obj in Houdini as editable polygons |

Houdini is Y-up and Blender is Z-up, and both use metres; positions and sizes come out right on the other side. The intermediate files are kept in Houdini Agent's cache folder, or in a folder you name.

> [!NOTE]
> Exchanging models with Unreal and Unity still goes through exported files; leave the export settings to the agent.

## Next steps

Before you start, learn how undo works and which operations write files; see [Undo and safety limits in Blender](help:blender-safety).

## Background rendering and baking

Final renders, animation sequences, several cameras and large bakes can run in the background: the agent saves a copy of the current scene and hands it to a separate Blender running in the background. The Blender you have open stays usable, and later changes don't affect the job.

- When it finishes, the agent is notified and tells you where the output files are. When a bake finishes, a material using the new textures is created in the Blender you have open.
- Renders go to a `renders` folder next to the .blend by default, and baked textures to a `textures` folder; sequences are named "camera name_frame number".
- To stop partway, just tell the agent.
- The background Blender uses your Blender preferences (such as the GPU render device) but does not load the startup scripts in your `scripts/startup` folder.
