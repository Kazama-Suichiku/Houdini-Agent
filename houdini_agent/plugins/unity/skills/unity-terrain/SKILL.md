---
name: unity-terrain
description: Unity Terrain from Houdini heightfields — Houdini export settings (2^n+1 resolution, 16-bit RAW / 32-bit float, height range, world size, layer masks), the unity_terrain_edit workflow (create, heightmap, layers, splatmap, trees, details, settings, describe), terrain layer and splatmap rules, trees and grass, performance settings, and pitfalls (orientation / flip, height scale, resolution mismatch, URP / HDRP terrain materials). Load before creating or editing terrains.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity Terrain (Houdini heightfield → Unity)

Tool: `unity_terrain_edit(action=…)`. Every action is Undo-able; `steps=[{action…}, …]` runs several actions in one call and later steps reuse the terrain the earlier ones created. Check results with `action="describe"` (numbers) and `unity_capture_view(source="camera")` from a camera placed above the terrain (`frame=` cannot frame a terrain: it has no Renderer).

## Units and data model
- A Unity terrain is a square heightmap of **2^n+1** samples (33, 65, 129, 257, 513, 1025, 2049, 4097) stretched over `size = [x, height, z]` metres. Heights are stored 0..1 and multiplied by `size.y`; the GameObject's `y` position is the base. The terrain starts at its transform position and extends towards **+X and +Z** (corner pivot, not centred).
- Splat (layer weights): `alphamap_resolution` (power of two, default 512), one weight per layer per texel. Details (grass): `detail_resolution` cells. Trees: instances with normalised positions.
- Unity is left-handed Y-up; a Houdini heightfield (XZ plane, Y up) maps directly: Houdini X → Unity X, Houdini Z → Unity Z. Mirrored results are fixed with `flip_x` / `flip_y`, never by rotating the terrain (terrains cannot be rotated).

## Houdini export settings
| Setting | Value |
|---|---|
| Resolution | **2^n+1** per side (`HeightField` size / grid spacing so that it lands on 513, 1025, 2049…). Other sizes work but are bilinearly resampled. |
| Format | **16-bit RAW**, little-endian, unsigned, no header (`.raw` / `.r16`) — best. **32-bit float RAW** (`.r32`) keeps metres directly. 16-bit greyscale **PNG** also keeps full precision (the tool has its own PNG decoder). 8-bit PNG / JPG only for previews: 256 height steps → visible terracing. EXR / TIFF are not read: convert to RAW / PNG in Houdini COPs. |
| Height range | Normalise heights to 0..1 for 16-bit export, and **write down the min / max height in metres** (Houdini `heightfield` min / max). Pass them as `height_range=[min, max]`. Float RAW needs no range (values are metres). |
| World size | The heightfield's X / Z extent in metres → `size=[x, z]`. Grid spacing × (resolution − 1) = size. |
| Layer masks | One greyscale mask per layer (`mask` layers or `heightfield_layer` outputs), same orientation and extent as the height export, any resolution (resampled to the alphamap). 8-bit PNG is enough. |
| Scatter points | Export tree positions as world coordinates (Houdini X, Z → Unity X, Z) and pass `positions`, or export a density mask and use `scatter.mask`. |

Orientation convention of the tool: **the first row stored in the file → the terrain's −Z (south) edge, each row runs from −X to +X**, for RAW and PNG alike (Unity's own RAW importer uses the same convention). Images therefore appear vertically mirrored when you look at them as top-down maps with +Z up. Houdini's RAW and image exports of a heightfield usually match this; if a known feature lands mirrored, re-import with `flip_y=true` (and use the same flag for the masks).

## Workflow
```json
{"steps": [
 {"action": "create", "name": "Island", "data_path": "Assets/Terrain/Island.asset", "size": [2000, 2000],
  "file": "D:/export/island_height_2049.r16", "height_range": [-35.2, 412.8]},
 {"action": "layers", "layers": [
   {"name": "Grass", "diffuse": "D:/export/tex/grass_albedo.png", "normal": "D:/export/tex/grass_normal.png", "tile_size": [8, 8]},
   {"name": "Rock",  "diffuse": "D:/export/tex/rock_albedo.png",  "normal": "D:/export/tex/rock_normal.png", "mask": "D:/export/tex/rock_mask.png", "tile_size": [15, 15]},
   {"name": "Sand",  "diffuse": "D:/export/tex/sand_albedo.png", "tile_size": [6, 6], "smoothness": 0.1}]},
 {"action": "splatmap", "masks": [{"layer": "Rock", "file": "D:/export/mask_rock.png"}, {"layer": "Sand", "file": "D:/export/mask_sand.png"}],
  "fill_layer": "Grass", "alphamap_resolution": 1024},
 {"action": "trees", "prototypes": ["Assets/Prefabs/Pine.prefab", "Assets/Prefabs/Birch.prefab"],
  "scatter": {"count": 4000, "seed": 3, "mask": "D:/export/mask_forest.png", "max_slope": 30, "min_height": 2, "max_height": 250, "min_distance": 4, "height_scale": [0.8, 1.4]}},
 {"action": "details", "prototypes": [{"texture": "D:/export/tex/grass_blade.png", "width": [0.6, 1.2], "height": [0.4, 0.9]}],
  "density": [{"prototype": 0, "mask": "D:/export/mask_grass.png", "max_slope": 35}]},
 {"action": "settings", "pixel_error": 4, "basemap_distance": 1000, "draw_instanced": true, "tree_distance": 1500, "detail_distance": 100}
]}
```
- `create` makes the TerrainData asset + Terrain / TerrainCollider object; with `file` it imports straight away. If the file is 2^n+1 the terrain takes the file's resolution; otherwise the file is resampled to the current `heightmap_resolution` (or `resolution`).
- `heightmap` re-imports onto an existing terrain (keeps layers, trees, details). `height_range` sets `size.y = max − min` and moves the terrain to `y = min` (`set_base_height=false` keeps the position). `normalize=true` stretches the file's own min..max to 0..1; `input_range=[a, b]` maps only part of the file range.
- Returned `file_value_range`, `world_height_range` and `describe → height_range_world` are the checks: they must match the Houdini min / max.

## Layers and splat rules
- A TerrainLayer asset (`.terrainlayer`) = diffuse (+alpha smoothness in Built-in / URP when no mask map), normal map, optional mask map (R metallic, G AO, B height, A smoothness), `tile_size` in metres. Disk textures are copied into `<data folder>/Layers/Textures`; normal maps get importer type NormalMap, masks linear (sRGB off).
- Layers per pass: Built-in and URP draw **4 layers per pass** (5–8 layers = 2 passes, more cost); HDRP draws up to **8 layers** in one pass. Keep to 4 (or 8 on HDRP) when possible.
- Weights must sum to 1 per texel. `splatmap` samples each mask, the `fill_layer` (default: first layer without a mask) gets `1 − sum(others)`, then all weights are normalised (`normalize=false` to write raw). `coverage` in the result shows the average weight per layer — a layer at ~0 means its mask was black or flipped.
- Masks that overlap heavily give muddy blends; make masks exclusive in Houdini (e.g. rock wins over grass) or lower `strength`.
- Unity 2022.3+ terrain shaders blend by weight only; height-based blending needs URP / HDRP "Enable Height-based Blend" on the terrain material + height in the mask map B channel.

## Trees
- Prototype prefabs need a **LODGroup or a MeshFilter + MeshRenderer on the root** (child renderers alone are ignored — the tool warns). SpeedTree / Tree Creator assets work directly; for custom meshes make a prefab with an LODGroup.
- `positions` (world [x, y, z], y ignored, snapped to the ground) or `scatter` (seeded, reproducible): `mask` is a probability map, `min_height` / `max_height` are world metres, `max_slope` degrees, `min_distance` metres. The result reports placed vs requested and rejection reasons.
- `clear=true` removes existing instances first; `replace_prototypes=true` rebuilds the prototype list (also removes all trees).
- Trees beyond `treeBillboardDistance` render as billboards (only for SpeedTree / Tree Creator trees and LOD-billboard prefabs); mesh trees are culled at `treeDistance`.

## Details (grass, small rocks)
- Texture prototypes (`texture`, default `GrassBillboard`) need a texture with alpha; mesh prototypes (`prefab`, `VertexLit`, instanced) for rocks / 3D grass. URP / HDRP support for billboard grass is limited — prefer mesh details with `use_instancing=true` on SRP.
- `density` per cell: `InstanceCountMode` = instances per cell (default 6); `CoverageMode` (2022.2+ default for new terrains) = 0..255 coverage, scaled by the prototype `density`. `describe → detail_scatter_mode`.
- Detail objects only draw within `detailObjectDistance` (default 80 m). Large `detail_resolution` + dense masks = many instances: keep `detail_resolution` ≈ terrain size / 1 m and `detail_resolution_per_patch` 32–128.

## Performance settings (`action="settings"`)
| Key | Meaning | Typical |
|---|---|---|
| `pixel_error` (`heightmapPixelError`) | LOD aggressiveness, higher = fewer triangles | 3–8 |
| `basemap_distance` | Beyond it the pre-baked basemap replaces layer blending | 500–1500 |
| `draw_instanced` | GPU-instanced terrain rendering | true |
| `tree_distance`, `billboard_distance`, `detail_distance`, `detail_density` | Tree / detail culling | per scene |
| `cast_shadows` (`shadowCastingMode`) | Terrain shadows | `On` / `TwoSided` |
| `material` (`materialTemplate`) | Terrain material | see below |
| `data={…}` | TerrainData properties (`wavingGrassStrength`, `wavingGrassTint`…) | |
Other `Terrain` C# properties go in `properties={…}`.

## Materials per pipeline
- Built-in: leave `materialTemplate` empty (built-in `Default-Terrain-Standard`) or a `Nature/Terrain/Standard` material.
- URP: `Universal Render Pipeline/Terrain/Lit`; HDRP: `HDRP/TerrainLit`. `create` assigns the pipeline's default terrain material automatically. A pink terrain = wrong-pipeline material.

## Pitfalls
- **Mirrored terrain / masks**: use `flip_y` (or `flip_x`) for both heightmap and masks; verify with a known landmark (`describe` + a capture, or sample heights in C# with `terrain.SampleHeight(worldPos)`).
- **Flat or spiky terrain**: wrong height scale — `height_range` missing (file 0..1 mapped onto the default 600 m height) or 8-bit data. Compare `file_value_range` with the expected spread.
- **Resolution mismatch**: 1024² / 2048² exports are resampled (one sample of edge shift) — export 1025 / 2049 instead. Changing `heightmap_resolution` later resamples nothing: re-import the file.
- **Terraced slopes**: 8-bit source. Re-export 16-bit.
- **Seams between tiles**: multi-tile terrains need matching edge samples (2^n+1 overlap) and the same `grouping_id`; this tool edits one terrain at a time.
- **Splat looks blocky**: raise `alphamap_resolution` (1024 / 2048) or blur masks in Houdini.
- Large imports (4097², 2048² splat) take seconds and a lot of memory for Undo; split into steps if the editor stalls.
