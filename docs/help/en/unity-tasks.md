# What the agent can do in Unity
<!-- related: unity, unity-safety, skills -->

Once Unity Editor is connected, you can ask in plain language for the agent to build scenes, add components, import models, set up lighting and post-processing, build terrain from Houdini heightfields, make particles and UI, and even write C# scripts, test in Play mode and make player builds.

## What it can do

| Area | Examples |
|------|----------|
| Scenes & components | List, inspect, create (empty objects, primitives, prefab instances), modify and delete GameObjects; add and remove components and set any serialized property; open, create and save scenes |
| Import | Copy FBX, OBJ, textures, audio and more into the project and set import options (scale, axis conversion, material extraction, colliders, animation type); glTF and USD need their packages in the project |
| Materials & shaders | Read a material's shader and every property, create and edit materials with the right shader for Built-in / URP / HDRP; inspect a shader's properties, keywords and compile errors, and find out why an object renders pink |
| Lighting & baking | Skybox, ambient light, fog and reflections; LightingSettings; static flags and lightmap baking with progress; reflection probes and light probes |
| Post-processing | Create Volumes in URP / HDRP and add or change overrides such as Bloom, Tonemapping, Color Adjustments, Depth of Field and Vignette |
| Terrain | Create terrain, import heightmaps exported from Houdini (RAW, R32, PNG), paint terrain layers from mask images, place trees and grass |
| Particles & VFX | Create particle systems from presets (fire, smoke, sparks, rain, snow, explosion and more), change any module setting, simulate to a point in time before a screenshot; VFX Graph: create effects from templates or existing .vfx assets, set exposed properties, send events |
| Animation | Build Animator state machines (layers, parameters, states, blend trees, transitions); set up model animation import and clip splitting; pose objects with a clip in edit mode to preview |
| Timeline | Create and edit Timeline tracks, clips and bindings, and preview a moment in time |
| UI | uGUI: Canvas, buttons, text, images, sliders, input fields and other controls, layout and anchors, button clicks wired to script methods; UI Toolkit: UIDocument and PanelSettings setup |
| Scripts & Play testing | Write C# scripts, compile and fix every error; enter and leave Play mode, read the console, capture the game view; check whether a class or method exists in this Unity version or is obsolete; run a snippet of C# in the editor |
| Builds | Set the scenes in the build and Player Settings, switch the target platform, build a player and report time, size and errors |
| Seeing the result | Capture the Scene view or a camera (optionally with the UI drawn in); optionally draw a metre grid and number the objects, so you can say "move number 3 to x = 5 m" |

## How to ask

- "Place a ring of 12 pillars with an 8 m radius and take a screenshot"
- "Import this FBX, extract its materials and generate colliders"
- "Why is this object pink?"
- "Bake the lighting at preview quality"
- "Give the character an Animator with Idle, Walk and Run, switched by a Speed parameter"
- "Make a main menu with a title and Start and Quit buttons"
- "Write a WASD movement script, put it on Player, and enter Play mode to check for errors"
- "Make a Windows development build"

## Bundled skills

Before Unity work, the agent reads the plugin's bundled skills and follows the approaches verified there:

| Skill | Covers |
|-------|--------|
| `unity-editor-core` | Editor basics: which tool to use, coordinates and units, Houdini → Unity axis conversion, undo |
| `unity-import` | Importing models and textures, including Houdini exports |
| `unity-materials` | Materials for each render pipeline |
| `unity-shaders` | Writing and debugging shaders, Shader Graph |
| `unity-lighting` | Lighting, baking and post-processing |
| `unity-terrain` | Terrain from Houdini heightfields |
| `unity-vfx` | Particle systems and VFX Graph |
| `unity-animation` | Animator and animation clips |
| `unity-timeline` | Timeline |
| `unity-ui` | uGUI and UI Toolkit |
| `unity-scripting` | C# scripts |
| `unity-build` | Player builds |
| `unity-debug` | Errors, Safe Mode, licenses and crashes |

## Bring Houdini results into Unity

1. Export from Houdini, for example ask the agent to "export this node as FBX", or export a heightfield as a RAW heightmap and mask images.
2. Then ask the agent to import the files into Unity, or build terrain from the heightmap.

> [!NOTE]
> Unity is left-handed, Y up, in metres; Houdini is right-handed and Y up. You can leave axis and scale handling on import to the agent.

## What it can't do

- **Shader Graph and VFX Graph node graphs can't be edited by the agent**: Unity has no public API for it. The agent can read a Shader Graph's properties, set a VFX Graph's exposed properties, or copy a template and adjust it; changing the node structure is up to you in the Graph window.
- **Features that need a package**: Timeline, uGUI, URP / HDRP Volume post-processing and VFX Graph need those packages in the project. If one is missing, the tool says which, and the agent adds packages only with your consent. Post Processing Stack v2 for the built-in pipeline isn't supported.
- VFX Graph needs URP or HDRP; with the built-in pipeline, use particle systems instead.

## Next steps

Before you start, learn how undo works and what the agent writes into your project; see [Undo and safety limits in Unity](help:unity-safety).
