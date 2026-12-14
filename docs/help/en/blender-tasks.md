# What the agent can do in Blender
<!-- related: blender, blender-safety, skills -->

Once Blender is connected, you can ask in plain language for the agent to build scenes, model, set up Geometry Nodes and shader nodes, unwrap UVs and bake textures, animate and rig, render, and move models between Blender and other apps.

## What it can do

| Area | Examples |
|------|----------|
| Inspecting the scene | List and inspect scenes, objects and data blocks; read the whole node graph of a material, world or node group |
| Creating objects | Primitives (cube, plane, grid, circle, UV sphere, ico sphere, cylinder, cone, torus, monkey), empties, lights, cameras, curves and text |
| Changing objects | Move, rotate, scale, parent, hide and move to collections; assign materials; add and remove modifiers, including Geometry Nodes modifiers with their inputs |
| Nodes & modeling | Build Geometry Nodes and shader node trees and model with Python, following the approaches in the skills |
| UVs & baking | Unwrap UVs and bake procedural materials to textures |
| Animation & rigging | Keyframe animation, armatures and shape keys |
| Cameras & lights | Place and adjust cameras and lights |
| Import & export | Import .glb, .gltf, .fbx, .obj, .usd, .usda, .usdc, .usdz, .abc, .stl and .ply, and export to the same formats; export only the selected objects or the whole scene, with exporter options |
| Files | Open, create and save .blend files |
| Seeing the result | Capture the 3D view or a camera, optionally framing chosen objects first, in solid, material preview or rendered shading; optionally add annotations (see below) |
| Rendering | Render a frame with Cycles, EEVEE or Workbench; previews use low samples for speed |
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

## Bring Houdini results into Blender

1. Export from Houdini, for example ask the agent to "export this node as USD".
2. Then ask the agent to import the file into Blender. Going the other way, from Blender to Houdini, Unreal or Unity, works the same.

> [!NOTE]
> Apps differ in axes and units. You can leave axis and scale handling on import and export to the agent.

## Next steps

Before you start, learn how undo works and which operations write files; see [Undo and safety limits in Blender](help:blender-safety).
