---
name: unity-vfx
description: Unity visual effects with unity_particles_edit and unity_vfx_graph — Particle System (Shuriken) module reference with key properties, MinMaxCurve / MinMaxGradient forms, bursts and sub-emitters, presets, particle materials and shaders per pipeline, sorting and performance, previewing with simulate; VFX Graph (URP / HDRP + compute) assets, templates, exposed properties, events and preview limits; when to choose which. Load before creating or editing effects.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity effects: Particle System and VFX Graph

## Which system
| | Particle System (`unity_particles_edit`) | VFX Graph (`unity_vfx_graph`) |
|---|---|---|
| Pipelines | Built-in, URP, HDRP | **URP / HDRP only**, GPU with compute shaders (not WebGL, limited on old mobile) |
| Simulation | CPU, thousands of particles | GPU, up to millions |
| Physics | collisions with colliders, triggers, sub-emitters on collision / death | depth-buffer / SDF / primitive collisions only, no colliders, no gameplay callbacks |
| Authoring by the agent | every module property, presets | create from a `.vfx` asset or template, set exposed properties, send events — **no graph editing** (no public API) |
| Use for | gameplay effects, small / medium counts, Built-in projects | dense ambient effects, large counts, artist-built graphs |

## Particle System: workflow
```json
{"action": "create", "preset": "fire", "name": "FX_Torch", "position": [2, 1, 0], "simulate": 1.5,
 "modules": {"main": {"startSize": [0.3, 0.6]}, "emission": {"rateOverTime": 40}}}
```
- Presets: `fire`, `smoke`, `sparks` (stretched, bursts, world collision), `rain` / `snow` (20×20 m box 12 m above the object, prewarmed), `dust` (floating motes in a 6×3×6 box), `magic` (orbiting ring with trails), `explosion` (one burst, no loop), or `empty`. They use the pipeline's default particle material; pass `material` for a textured / additive look.
- Edit: `{"action": "set", "objects": ["FX_Torch"], "modules": {...}}` — any module, any writable C# property of the module wrapper. Unknown names return the list of valid ones.
- Inspect: `describe(objects=[...])` (enabled modules with values, `module_filter` to narrow, `all_modules` for disabled ones too); without `objects` a short list of every system.
- Preview: `simulate(objects, time=1.5)` advances the system deterministically and leaves it paused there → `unity_capture_view`. Edit-mode `play` only runs while the object is selected in the scene view; explosions (non-looping) must be captured at a time inside their lifetime (e.g. 0.3 s).

## Value forms
- **MinMaxCurve**: `2` (constant), `[1, 3]` (random between constants), `{"curve": [[0, 0], [0.5, 1], [1, 0]], "multiplier": 2}` (over the particle's lifetime / system duration, auto-smoothed; `[t, v, inTangent, outTangent]` for explicit tangents), `{"min_curve": …, "max_curve": …, "multiplier": …}`.
- **MinMaxGradient**: `"#FF8800"` / `[1, 0.5, 0, 1]`, `["#FFE080", "#FF4000"]` (random between two colours), `{"gradient": {"colors": [[0, "#FFFFFF"], [1, "#FF4000"]], "alphas": [[0, 0], [0.2, 1], [1, 0]]}}`, `{"random_color": <gradient>}` (random sample per particle), `{"min_gradient": …, "max_gradient": …}`. Max 8 colour and 8 alpha keys.
- Enums by name (`"World"`, `"Cone"`, `"Stretch"`); angles in **radians** for `startRotation`, `rotationOverLifetime`, `rotationBySpeed`; degrees for `shape.angle` / `shape.arc` and `shape.rotation`.
- `velocityOverLifetime` / `forceOverLifetime` / `limitVelocity…` x, y, z must use the **same form** (all constants, or all `[min, max]`, or all curves) — otherwise Unity logs an error and ignores them.

## Module reference (key properties)
| Module | Properties |
|---|---|
| `main` | `duration`, `loop`, `prewarm`, `startDelay`, `startLifetime`, `startSpeed`, `startSize` (`startSize3D` + `startSizeX/Y/Z`), `startRotation`, `startColor`, `gravityModifier`, `simulationSpace` (Local / World / Custom), `simulationSpeed`, `scalingMode`, `playOnAwake`, `maxParticles`, `stopAction`, `cullingMode` |
| `emission` | `rateOverTime`, `rateOverDistance`, `bursts=[{time, count, cycles (0 = infinite), interval, probability}]` |
| `shape` | `shapeType` (Sphere, Hemisphere, Cone, Box, Circle, Edge, Mesh, MeshRenderer, SkinnedMeshRenderer, Sprite, Rectangle, Donut), `radius`, `radiusThickness` (0 = surface), `angle`, `arc`, `length`, `position` / `rotation` / `scale` (shape transform), `randomDirectionAmount`, `alignToDirection`, `mesh` / `meshRenderer` (asset / scene path) |
| `velocityOverLifetime` | `x`, `y`, `z`, `space`, `orbitalX/Y/Z`, `orbitalOffsetX/Y/Z`, `radial`, `speedModifier` |
| `limitVelocityOverLifetime` | `limit`, `dampen`, `drag`, `multiplyDragByParticleSize` |
| `forceOverLifetime` | `x`, `y`, `z`, `space`, `randomized` |
| `colorOverLifetime` / `colorBySpeed` | `color`, (`range`) |
| `sizeOverLifetime` / `sizeBySpeed` | `size` (curve 0..1 × multiplier), `separateAxes` + `x/y/z` |
| `rotationOverLifetime` | `z` (radians/s), `separateAxes` + `x/y` |
| `noise` | `strength`, `frequency`, `scrollSpeed`, `damping`, `octaveCount`, `quality`, `positionAmount`, `sizeAmount` |
| `collision` | `type` (Planes / World), `mode` (Collision3D / 2D), `bounce`, `dampen`, `lifetimeLoss`, `radiusScale`, `quality`, `collidesWith` (layer names list), `sendCollisionMessages` |
| `subEmitters` | `emitters=[{system: child object, type: Birth / Collision / Death / Trigger / Manual, inherit: ["Color", "Size", …], probability}]` — sub-systems should be children with `emission.rateOverTime` 0 and a burst |
| `textureSheetAnimation` | `mode`, `numTilesX`, `numTilesY`, `animation`, `frameOverTime`, `startFrame`, `cycleCount`, `sprites` (Sprite mode) |
| `trails` | `mode`, `ratio`, `lifetime`, `minVertexDistance`, `widthOverTrail`, `colorOverTrail`, `dieWithParticles`, `inheritParticleColor` (needs `renderer.trailMaterial`; set automatically) |
| `lights` | `light` (prefab Light), `ratio`, `maxLights`, `useParticleColor`, `rangeMultiplier`, `intensityMultiplier` |
| `renderer` | `renderMode` (Billboard, Stretch, HorizontalBillboard, VerticalBillboard, Mesh), `material`, `trailMaterial`, `velocityScale` / `lengthScale` (Stretch), `mesh` (Mesh mode), `alignment`, `sortMode`, `sortingFudge`, `sortingOrder`, `minParticleSize` / `maxParticleSize`, `shadowCastingMode` |

## Materials and shaders
| Pipeline | Shader | Default material |
|---|---|---|
| Built-in | `Particles/Standard Unlit` / `Particles/Standard Surface` (legacy `Legacy Shaders/Particles/Additive` etc.) | `Default-ParticleSystem` |
| URP | `Universal Render Pipeline/Particles/Unlit` / `…/Lit` / `…/Simple Lit` | `ParticlesUnlit` |
| HDRP | Shader Graph particle shaders (HDRP has no built-in particle shader; use an Unlit Shader Graph with vertex colour) | — |
- Fire / sparks / magic look best **additive**: Built-in `Particles/Standard Unlit` with `_Mode` 4 (Additive) or the legacy Additive shader; URP Particles Unlit `_Surface` 1 + `_Blend` 2 (Additive). Smoke / dust: alpha blend. Create the material with C# (`unity-materials`), then `set(material=…)`.
- Soft particles (fade near geometry) need a depth texture: URP asset "Depth Texture" on, material `_SoftParticlesEnabled`.
- Flipbooks: texture sheet + `textureSheetAnimation` with matching tiles.

## Sorting and performance
- Transparent particles sort per system by distance; tune with `renderer.sortingFudge` (lower = drawn later / on top) or `sortingOrder`; within a system `sortMode` (`Distance`, `OldestInFront`, `YoungestInFront`).
- Keep `maxParticles` realistic; prefer fewer bigger particles with good textures. `World` collision and `noise` with high `quality` are the expensive modules. Use `cullingMode` `Automatic` and non-prewarmed systems for many instances; `Stop Action` `Destroy` for one-shots spawned at runtime.
- Overdraw (large transparent particles filling the screen) costs more than particle count.

## VFX Graph
- Requires URP or HDRP **and** the `com.unity.visualeffectgraph` package; the `.vfx` asset must have been compiled while the SRP was active (projects switched from Built-in: reimport the `.vfx` files).
- `list` → project assets, package templates (`SimpleParticleSystem`, `SimpleHeadsAndSparks`, `SimpleHeadsAndTrails`, `SimpleRibbon`, `SimpleSwarmParticleSystem`, `SimpleMeshOutput`, `EmptyParticleSystem` in VFX 14), scene components.
- `create(template="SimpleHeadsAndSparks", asset_path="Assets/VFX/Sparks.vfx", properties={...})` copies the template into the project and spawns a VisualEffect; `create(asset="Assets/VFX/X.vfx")` uses an existing graph.
- Exposed properties (Blackboard properties marked Exposed) are the agent's handle: `describe(object=…)` lists name, type, current value and whether overridden; `set_properties(objects, properties={"SpawnRate": 80, "Color Over Life": [[0, "#33CCFF"], [1, "#FF33CC00"]], "Size Over Life": [[0, 0.1], [1, 0.5]], "Texture": "Assets/FX/spark.png"})` writes overrides into the component (saved with the scene, Undo-able); `null` removes an override; `clear_overrides`.
- Events: `send_event(event="OnPlay" / "OnStop" / custom)`; `play`, `stop`, `pause`, `resume`, `reinit`, `simulate(time, step)`.
- Preview limit: VFX Graph advances with Unity's frame loop. In edit mode that only happens while a Scene / Game view repaints (Unity window in front); with Unity in the background a capture shows nothing. Reliable check: `unity_play(action="enter")` → wait a second → `unity_capture_view(source="camera")` → `unity_play(action="exit")` (overrides set before entering Play persist; changes made during Play are discarded).
- Graph structure (contexts, blocks, operators) cannot be created or edited by tools: ask the user to edit in the VFX Graph window, or start from a template / existing graph whose exposed properties cover what must change. Expose the parameters you need in the graph once, then drive them from the tool.

## Houdini → Unity effects
- Houdini particle caches do not import as particle systems. Options: bake to a flipbook texture (Houdini Labs Flipbook / Sprite Sheet) for `textureSheetAnimation`; export point positions to a texture (Houdini Labs VAT / point cache textures) and read them in a VFX Graph (`Set Position from Map`) or a vertex-animation shader; or recreate the look with Unity modules using the Houdini sim's timings (lifetime, speed, spawn rate) as starting values.
- Scale: Houdini metres = Unity metres; Houdini Y-up matches, X is mirrored (see `unity-editor-core`).
