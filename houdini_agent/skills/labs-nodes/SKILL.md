---
name: labs-nodes
description: "SideFX Labs HDA reference: naming and versioning scheme, curated node catalog by category (game-dev, UV, texturing, props, terrain, photogrammetry, utilities), installation. Use when a task could reuse an existing Labs tool instead of rebuilding it, or when a labs node errors or needs version disambiguation."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
compatibility: Labs ships with Houdini installs / Houdini Launcher / GitHub (sidefx-labs repo). Version-specific node catalogs in references/ (NODES_HOUDINI_20.md, NODES_HOUDINI_20-5.md, NODES_HOUDINI_21.md, NODES_HOUDINI_22.md) — read the one matching the user's Houdini version.
---

# SideFX Labs Node Reference (official)

Free, open-source, artist-friendly HDAs from SideFX — released OUTSIDE the
regular Houdini dev cycle (daily/production builds on GitHub; also in the
Houdini Launcher). Hundreds of HDAs + Python modules + UE/Unity plugins +
custom VEX include files.

## Version-specific node catalogs (IMPORTANT)

Labs ships independently of Houdini — node sets differ per release. The
`references/` folder holds the FULL official node index per Houdini version:

| File | Target |
|---|---|
| `references/NODES_HOUDINI_22.md` | Houdini 22.0 |
| `references/NODES_HOUDINI_21.md` | Houdini 21.0 / 21.5 (21.5 has no separate Labs doc — 21.0 applies) |
| `references/NODES_HOUDINI_20-5.md` | Houdini 20.5 |
| `references/NODES_HOUDINI_20.md` | Houdini 20.0 |

Read the file matching the user's Houdini version (via
`resource="references/NODES_HOUDINI_<ver>.md"` on this skill) and verify the
exact internal name/version there before `createNode`.

## Naming & versioning (critical for createNode calls)

- Internal type names look like `labs::measure_curvature::3.2` — namespace
  `labs::`, core name, `::major.minor` version.
- URL pattern mirrors it: `nodes/sop/labs--measure_curvature-3.2.html`.
- Bare `labs::measure_curvature` may resolve by preference order, but if
  multiple versions are installed the safe form is the FULL versioned name.
  `search_node_types("labs::")` lists what's actually installed in-session —
  call it before createNode instead of guessing names/versions from memory.
- Multiple definitions of the same type: Houdini resolves by definition rules
  (creation date etc.); force one with
  `definition.setIsPreferred(True)` (see skill:hda-authoring).

## Curated catalog (verified in the H22 official index — always re-verify per version in references/)

### UV / texturing / baking
- `labs::autouv` — automatic UVs via multiple algorithmic methods.
- `labs::remove_uv_distortion` — inserts seams to reduce UV distortion.
- `labs::calculate_uv_distortion` — measure UV distortion.
- `labs::export_uv_wireframe` — UV wireframe images for external texturing.
- `labs::merge_small_islands` — consolidate small UV islands into neighbors.
- `labs::inside_face_uvs` — UVs for inside faces of Voronoi fractures.
- `labs::simple_baker` / `labs::maps_baker` — SOP texture-map baking
  (curvature/AO/position; hi→lo near-interactive).
- `labs::impostor_baker` — impostor texture atlases.
- `labs::attribute_import` — geometry attributes → image planes via UV.
- `labs::color_blend` — blend color attrs between meshes.
- `labs::delight` — remove baked light/shadow from photogrammetry textures
  (also `labs::delight_gsplats` for Gaussian Splats).
- Normal-map family (COP2): `labs::normal_map` (grayscale→normal),
  `normal_combine`, `normal_invert`, `normal_rotate`, `normal_levels`,
  `normal_normalize`.

### Geometry / mesh processing
- `labs::connectivity_and_segmentation` — segment by connectivity / UV
  islands / proximity clustering / custom attrs (compile-block friendly).
- `labs::cluster_refine` — propagate cluster influence across neighbors.
- `labs::fast_remesh` — native remesh partitioned & parallel.
- `labs::quadrangulate` — tri → quad-dominant topology.
- `labs::repair` — quick mesh repair.
- `labs::delete_small_parts` — remove small disconnected parts by size.
- `labs::align_and_distribute` — linear/grid layouts by bbox/name/connectivity.
- `labs::dissolve_flat_edges`, `labs::edge_smooth`, `labs::mesh_sharpen`,
  `labs::edge_damage` (procedural wear), `labs::polyslice`, `labs::cut_hole`,
  `labs::boxcutter` (viewport booleans), `labs::polyscalpel` — slices new
  polygonal edges or points into the primary input from the secondary input.
  `labs::box_clip`, `labs::mesh_tiler` (make plane geometry tileable),
  `labs::multi_bounding_box`, `labs::calculate_thickness` (inward ray casts),
  `labs::fast_gaussian_curvature`, `labs::measure_curvature`,
  `labs::physical_ambient_occlusion` (AO + dirt masks + peaks/valleys),
  `labs::extract_silhouette`, `labs::radial_sort`, `labs::random_selection`,
  `labs::group_by_attribute` / `group_by_measure`,
  `labs::min_max_average` (multi-analysis in one node).
- Mesh generators: `labs::cylinder_generator` (curve tube w/ UVs),
  `labs::disc_generator`, `labs::capsule`, `labs::quad_sphere_generator`,
  `labs::hexagon_grid`, `labs::points_grid`, `labs::simple_shapes`,
  `labs::chaotic_shapes`, `labs::mandelbulb_generator`,
  `labs::scifi_panels`, `labs::building_generator` (+ `_utility`,
  `building_from_patterns`), `labs::lot_subdivision`, `labs::osm_buildings`,
  `labs::lightning`, `labs::quick_basic_tree`, `labs::curve_branches`
  (chainable recursive growth).

### Curves
- `labs::boolean_curve` (polycurve vs polygon booleans),
  `labs::curve_resample_by_density`, `labs::edgegroup_to_curve`,
  `labs::extract_borders`, `labs::merge_splines`, `labs::group_curve_corners`,
  `labs::loops_from_selection`, `labs::polywire_uv`, `labs::progressive_resample`.

### Terrain / environment (pairs with skill:terrain-heightfield)
- `labs::biome_define` / `biome_attributes_to_terrain` /
  `biome_attributes_evolve` / `biome_region_assign` / `biome_curve_label` /
  `biome_plant_define` / `biome_plant_scatter` / `biome_plant_definitions_file`
  / `biome_definitions_file` / `biome_configure(_multibiomes)` — the Biome
  toolset (HF-driven plant scattering by environmental conditions).
- `labs::road_generator` — roads from curves or OpenStreetMap data.
- `labs::osm_import` / `osm_filter` — OpenStreetMap ingestion.
- `labs::settlement_connections` — connect points-of-interest by
  angle/distance.
- `labs::pathfinding_global` — paths across terrain via cost/avoidance attrs.
- `labs::map_tiles` — real-world elevation + satellite imagery → terrain.
- `labs::hf_combine_masks` / `labs::hf_insert_mask` — HF mask helpers.
- `labs::calculate_slope`, `labs::dirtskirt` (ground-blend skirts for
  engine import).

### Photogrammetry / reality capture
- `labs::av_photogrammetry` — full Alicevision pipeline wrapper.
- `labs::av_initialize` / `av_structure_from_motion` / `av_analyze_images` /
  `av_depth_map` / `av_meshing` / `av_texturing` — stage-by-stage steps.

### FX / animation
- `labs::simple_retime` — ramp-driven retime of animated geometry.
- `labs::simple_rope_wrap` — rubber-band rope around objects.
- `labs::2d_wavefunctioncollapse` (solver) — pattern-learning layout
  generation.
- `labs::destruction_cleanup` — RBD results → export-ready.
- `labs::rbd_edge_strip` — polystrips on fracture seams for engines.
- `labs::rbd_to_fbx` — RBD sim → bone-based FBX.
- `labs::make_loop` / `labs::loop_volume` — seamless loops (mesh/volume).
- `labs::procedural_smoke` — animated smoke volume without a sim.
- `labs::cook_with_timeout` — cook with time limit (guard-rail).
- `labs::physics_painter` / `labs::pick_and_place` — interactive placement.
- `labs::niagara` — point caches for Unreal Niagara.
- `labs::skinning_converter` — deforming mesh sequence → bone skinning.
- `labs::vertex_animation_textures` — VAT export.
- `labs::post_anim_deform` — model edits on deforming geo.
- `labs::path_deform`, `labs::sine_wave`, `labs::polydeform` (source→target
  warp), `labs::decal_projector`, `labs::detail_mesh`, `labs::instance_attributes`,
  `labs::name_from_capture_weight`.

### Rendering / engine interop
- `labs::karma` (LOP) — Karma with caching/wedging/TOPs;
  `labs::ropkarma` (TOP); `labs::karma_aovs_for_prman_denoiser`.
- `labs::rendergeo` (OBJ) — cached/merged geo render helper.
- `labs::pyro_preview` — Mantra wrapper for pyro previews.
- `labs::pcg_export` — point clouds → Unreal PCG CSVs.
- `labs::sketchfab` / `sketchfab_output` — upload to Sketchfab.
- `labs::marmoset_export` — mview files.
- `labs::goz_import` / `goz_export` — ZBrush round-trip.
- `labs::fbx_archive_import` — FBX as archive (like Alembic Archive).
- `labs::material_to_override`, `labs::quickmaterial` (fast PBR setup),
  `labs::labs_shader` (PBR viewport shader), `labs::motionvector_shader`,
  `labs::flowmap_shader` + flowmap SOP family (`flowmap`, `flowmap_guide`,
  `flowmap_obstacle`, `flowmap_visualize`, `flowmap_to_color`,
  `flowmap_distort` VOP).
- ML/CV synthetic-data family: `labs::ml_cv_*` (directory import/variants,
  dome camera, keypoint/label metadata, COCO promotion, ROP synthetic data,
  texture mask, vector data, visualize keypoints).

### TOPs
- `labs::filecache` (top), `labs::topfilecache`, `labs::filecachefilter`,
  `labs::filecachepartitioner`, `labs::archive_project`,
  `labs::concatenate_text`, `labs::data_diff`, `labs::cut_geometry_to_partitions`,
  `labs::extract_image_metadata`, `labs::filter_by_value`,
  `labs::generate_from_imageplanes`.
- ZibraVDB family: `labs::zibravdb_filecache` / `zibravdb_import` /
  `zibravdb_decompress` / `zibravdb_compress` / `labs::rop_zibravdb_compress`
  (compressed .cvdb sequences).

## Installing / updating

- Houdini Launcher (per-version install) — easiest.
- GitHub `sidefx-labs` repo: Stable/Development branches, daily builds;
  package-based deployment for studios; Steam installs documented there.
- Verify install in-session: `hou.nodeTypeCategories()` → SOP entries
  starting `labs::`, or simply `search_node_types(keyword="labs::")`.

## Cautions

- Labs tools change fast (outside main dev cycle) — parameter names/defaults
  may differ from any snapshot; read the node's own help
  (`get_houdini_node_doc` with the FULL versioned name) instead of assuming.
- Node names in this file were verified against the H22 official index —
  other versions differ (see references/). STILL call `search_node_types`
  first: installed Labs release ≠ docs version.
- Some nodes require external dependencies (RizomUV license, ZibraVDB,
  Alicevision binaries shipped with Labs).
