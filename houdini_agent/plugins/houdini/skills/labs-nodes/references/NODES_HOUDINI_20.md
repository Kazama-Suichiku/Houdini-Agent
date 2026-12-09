# SideFX Labs nodes — Houdini 20.0 (official index)

Total: 176 nodes. Source: https://www.sidefx.com/docs/houdini20.0/labs/index.html

| Internal name | Label | Description |
|---|---|---|
| labs::2d_wavefunctioncollapse | Labs 2D Wave Function Collapse | The main WFC node: The solver. |
| labs::3d_facebook_image | Labs 3D Facebook Image | Quickly render a 3D scene to a 2.5D image that can be uploaded to Facebook. |
| labs::align_and_distribute | Labs Align and Distribute | Spread a collection of shapes along an axis or grid. |
| labs::attribute_import::1.0 | Labs Attribute Import | Imports geometry attributes as imageplanes using a uv attribute |
| labs::attribute_value_replace | Labs Attribute Value Replace | Allows you to replace attribute values with others. |
| labs::automatic_trim_texture | Labs Automatic Trim Texture | Automatic Trim Texturing node. |
| labs::autouv | Labs Auto UV | Automatically Generates UV Attributes |
| labs::av_analyze_images::5.0 | Labs AV Analyze Images | Match all features between candidate image pairs using Alicevision. |
| labs::av_depth_map::5.0 | Labs AV Depth Map | Retrieves the depth value of each pixel from the cameras using Alicevision. |
| labs::av_initialize::5.0 | Labs AV Initialize | Configure which images to process using Alicevision. |
| labs::av_meshing::5.0 | Labs AV Meshing | Creates a dense geometric surface representation of the scene using Alicevision. |
| labs::av_photogrammetry::5.0 | Labs AV Photogrammetry | The complete Alicevision photogrammetry pipeline. |
| labs::av_structure_from_motion::5.0 | Labs AV Structure from Motion | Detects 3D points with position and orientation and calibrate the cameras accordingly using Alicevision. |
| labs::av_texturing::5.0 | Labs AV Texturing | Texture the generated mesh using Alicevision. |
| labs::boolean_curve::1.0 | Labs Boolean Curve | Does a boolean on a polycurve. |
| labs::box_clip | Labs Box Clip | Clip geometry to a resizable box region. |
| labs::boxcutter | Labs Boxcutter | Viewport interactive boolean for hardsurface modeling. |
| labs::building_generator::4.0 | Labs Building Generator | Converts low-resolution blockout geometry into detailed buildings using a library of user defined modules. |
| labs::building_generator_utility | Labs Building Generator Utility | Create base modules to use with the building generator, as well as override base module behavior. |
| labs::cable_generator::2.0 | Labs Cable Generator | Creates and simulates cables based on curve or geometry input. |
| labs::calculate_slope | Labs Calculate Slope | Calculate the slope of a surface by comparing to a direction, and optionally blur and remap the result. |
| labs::calculate_thickness::1.0 | Labs Calculate Thickness | Vertex Based Thickness Calculation |
| labs::calculate_uv_distortion::1.0 | Labs Calculate UV Distortion | Calculate UV distortion of a piece of geometry |
| labs::color_blend | Labs Color Blend | Blends Color data on 2 separate meshes based on common algorithms |
| labs::concatenate_text::1.0 | Labs Concatenate Text | Merges one or more text files into a single file. |
| labs::coord_swizzle_quaternion::1.0 | Labs Coord Swizzle Quaternion | Swizzles Quaternions in order to change rotation spaces |
| labs::coord_swizzle_vector::1.0 | Labs Coord Swizzle Vector | Reorders Vector Components |
| labs::csv_exporter | Labs CSV Exporter | Export geometry attibutes to a CSV file. |
| labs::curve_branches | Labs Curve Branches | Scatters curves over curves, with many intuitive controls to go from clean geometric branches to organic vines. Duplicates of this sop can be chained together for recursive growth, approximating the look of L-Systems but much more controllable. |
| labs::cut_geometry_to_partitions | Labs Cut Geometry to Partitions | Cuts up incoming geometry |
| labs::data_diff | Labs Data Diff | Diffs a variety of geometry, text and image files. |
| labs::dds_file | Labs DDS File | Reads in DDS (DirectDraw Surface) Files |
| labs::decal_projector::1.1 | Labs Decal Projector | Project a decal (localised piece of geometry and a texture) onto geometry. |
| labs::delete_small_parts | Labs Delete Small Parts | Removes pieces based on connectivity and size |
| labs::delight | Labs Delight | Remove light and shadow variation from photogrammetry textures. |
| labs::demosaic | Labs Demosaic | Converts a single mosaic (flipbook/subuv) image into a sequence of sub images based on the frame |
| labs::destruction_cleanup::2.0 | Labs Destruction Cleanup | Prepare rigid body simulation results for export, reducing redundant geometry, cleaning normals, cleaing attributes. |
| labs::detail_mesh | Labs Detail Mesh | The Detail Mesh SOP allows you to project a so called detail mesh onto template geometry. |
| labs::dirtskirt | Labs Dirt Skirt | Create a geometry 'skirt' where an object and ground plane intersect, to be used as a soft blend in a game engine. |
| labs::dissolve_flat_edges::1.0 | Labs Dissolve Flat Edges | Remove edges on flat surfaces. |
| labs::distance_from_border | Labs Distance From Border | Calculates the distance for each point from the nearest unshared edge |
| labs::edge_color | Labs Edge Color | Color sharp edges on geometry |
| labs::edge_damage::2.0 | Labs Edge Damage | Adding procedural damage on inputs |
| labs::edge_smooth::1.0 | Labs Edge Smooth | Smooth an edge-group found in input geometry. |
| labs::edgegroup_to_curve::1.0 | Labs Edge Group To Curve | Converts an Edge Group to a Poly Curve |
| labs::export_uv_wireframe | Labs Export UV Wireframe | Allows you to export the UV wireframe for texturing |
| labs::extract_borders | Labs Extract Borders | Extract curves from Meshes |
| labs::extract_filename | Labs Extract Filename | Utility SOP to store the filename of a file SOP as its detail attributes to be then used in other SOPs. |
| labs::extract_silhouette::1.0 | Labs Extract Silhouette | Create an outline of an object projected from either an axis, or from a camera. |
| labs::fbx_archive_import | Labs FBX Archive Import | Import an FBX as an archive similar to how the Alembic Archive sop works. |
| labs::filter_by_value::1.1 | Labs Filter by Value | Filters one or multiple workitems by specific attribute values. |
| labs::flowmap::2.0 | Labs Flowmap | This utility tool sets up a flowmap template on your input geometry. |
| labs::flowmap_distort::1.0 | Labs Flowmap Distort | The flowmap distortion applied on a texture usable for renders |
| labs::flowmap_guide | Labs Guide Flowmap | The Guide Flowmap modifies a flowmap based on a guide curve. |
| labs::flowmap_obstacle::3.0 | Labs Flowmap Obstacle | The flowmap obstacle SOP allows for easy modifications on the flowmap based on geometry. |
| labs::flowmap_shader | Labs Flowmap Shader | The flowmap SHOP is a glsl based viewport shader to preview flowmap shaders. |
| labs::flowmap_to_color | Labs Flowmap to Color | The flowmap to color SOP converts the flowmap data to vertex colors |
| labs::flowmap_visualize | Labs Flowmap Visualize | A high quality realtime preview of a flowmap texture in the Houdini viewport. |
| labs::gaea_tor_processor | Labs Gaea Tor Processor | Runs Gaea .TOR files from inside Houdini. |
| labs::gameres::3.0 | Labs GameRes | Full Pipeline Node to Take High Res Models to Low Res |
| labs::games_baker::2.0 | Labs Games Baker | Generate Textures based on a High Poly to Low Poly match |
| labs::generate_from_imageplanes::1.0 | Labs Generate from Imageplanes | Generates work-items based on imageplanes found in an image |
| labs::goz_export | Labs GoZ Export | Sends Houdini Mesh data automatically to Zbrush |
| labs::goz_import | Labs GoZ Import | Contains GoZ data sent from Zbrush |
| labs::grid_texture | Labs Grid Texture | Generates a texture that can be used as a simple resolution checkerboard |
| labs::group_by_attribute | Labs Group by Attribute | Converts Attributes to Groups |
| labs::group_by_measure | Labs Group by Measure | Allows for grouping geometry based on properties that can be measured |
| labs::group_curve_corners | Labs Group Curve Corners | Creates Groups for Inside and Outside corner points |
| labs::hf_combine_masks | Labs HF Combine Masks | Simplifies the process of blending masks together in Heightfields |
| labs::hf_insert_mask | Labs HF Insert Mask | Allows you to insert a layer from another heightfield. |
| labs::houdini_icon | Labs Houdini Icon | Geometric representation for Houdini icon |
| labs::impostor_camera_rig | Labs Impostor Camera Rig | This OBJ sets up a camera rig to be used with the Impostor Texture ROP |
| labs::impostor_texture | Labs Impostor Texture | The impostor tool creates texture sheets to fake 3D objects in your game engine. |
| labs::impostor_turntable_lens | Labs Turntable Lens | This is a CVEX based Lens Shader used to generate Impostors. |
| labs::inside_face_uvs::1.0 | Labs Inside Face UVs | Create UV’s for inside faces of voronoi fractured geometry. |
| labs::instant_meshes::2.0 | Labs Instant Meshes | This tool allows you to run geometry through InstantMeshes and generate a quad mesh. |
| labs::labs_shader | Labs PBR Shader | Physically Based Viewport Shader |
| labs::lightning | Labs Lightning | Generate lightning effect around meshes |
| labs::lod_create::2.0 | Labs LOD Create | The LOD Create SOP allows for easy LOD generation. |
| labs::lod_hierarchy | Labs LOD Hierarchy | Create and export an LOD Hierarchy as FBX |
| labs::lot_subdivision | Labs Lot Subdivision | Divide polygons into panels |
| labs::make_loop::2.1 | Labs Make Loop | Takes a mesh or volume that is animated and loops them. |
| labs::maps_baker::5.0 | Labs Maps Baker | Generates textures bakes from a high resolution to low resolution model at near interactive speeds. |
| labs::marmoset_export::1.0 | Labs Marmoset Export | The Marmoset Export ROP allows you to quickly generate an mview inside Houdini |
| labs::material_to_override::1.0 | Labs Material to Override | Generates material_override attributes per primitive based on the assigned material. |
| labs::merge_small_islands | Labs Merge Small Islands | Consolidates Small UV Islands into Larger Neighbors |
| labs::mesh_slice | Labs Mesh Slice | Clips the geometry into multiple submeshes based on a 3d grid pattern |
| labs::mesh_tiler::1.0 | Labs Mesh Tiler | Makes packed geometry lying on a plane tileable. |
| labs::motionvector_shader | Labs Motionvector Shader | Viewport shader for motion vector textures |
| labs::multi_bounding_box | Labs Multi Bounding Box | Generate Several Bounding Boxes For the Input Mesh |
| labs::name_from_capture_weight::1.0 | Labs Name from Capture Weight | Detects what the bone name of the highest skinning weight influence is. |
| labs::niagara | Labs Niagara ROP | Export point caches to be used with Unreal’s Niagara particle system. |
| labs::niagara_rop | Labs Niagara ROP | Export point caches to be used with Unreal’s Niagara particle system. |
| labs::normal_color | Labs Normal Color | Simple Helper Node to generate the default Normal Color |
| labs::normal_combine | Labs Normal Combine | A Simple Node That Overlays 2 Normal Maps together |
| labs::normal_invert | Labs Normal Invert | Invert individual channels on an image |
| labs::normal_levels | Labs Normal Levels | Adjusts black point, white point, and midrange to increase, balance, or decrease contrast on a Normal Map. |
| labs::normal_map | Labs Normal From Grayscale | Convert a Grayscale Image Into a Normal Map |
| labs::normal_normalize | Labs Normalize Normal | Ensures the normal map is balanced in a unit vector |
| labs::normal_rotate | Labs Normal Rotate | Rotates a Normal Map while correcting recalculating it’s internal vectors |
| labs::obj_importer | Labs OBJ Importer | Import an OBJ File including its materials and textures. |
| labs::octahedron_impostor_lens | Labs Octahedron Lens | This is a CVEX based Lens Shader used to generate Impostors. |
| labs::osm_buildings | Labs OSM Buildings | Generate Buildings from OSM Data |
| labs::osm_filter | Labs OSM Filter | Isolates Specific OSM Data Layers |
| labs::osm_import | Labs OSM Import | Imports Open Street Map Data |
| labs::path_deform | Labs Path Deform | Deform geometry along a curve. |
| labs::physics_painter | Labs Physics Painter | Physics Painter is a SOP that allows users to paint physics objects onto any other object. |
| labs::pick_and_place | Labs Pick and Place | Allows you to interactively place individual objects in a scene. |
| labs::polydeform | Labs PolyDeform | Warps a source mesh to match the shape of a target |
| labs::polyslice::1.1 | Labs PolySlice | Slice polygons into polygons or polylines |
| labs::procedural_smoke | Labs Procedural Smoke | The procedural smoke SOP will generate an animated volume to represent smoke. |
| labs::progressive_resample | Labs Progressive Resample | Resamples a curve progressively based on an attribute |
| labs::progressive_resample::1.0 | Labs Progressive Resample | Resamples a curve progressively based on an attribute |
| labs::quadrangulate::2.0 | Labs Quadrangulate | Simple Node to take a triangulated mesh and attempt to collapse the diagonal edges to return the mesh to a quad dominant state |
| labs::quick_basic_tree | Labs Quick Basic Tree | Creates a quick basic tree |
| labs::rbd_edge_strip | Labs RBD Edge Strip | Generate polystrips on fractured geometry for extra destruction detail in game engines. |
| labs::rbd_to_fbx::3.0 | Labs RBD to FBX | This tool allows for fast export of an RBD Sim to bone based FBX |
| labs::remove_inside_faces | Labs Remove Inside Faces | This tool removes inside faces for objects that are intersecting. |
| labs::remove_uv_distortion::1.0 | Labs Remove UV Distortion | Remove UV Distortion tries to reduce UV distortion by inserting new seams |
| labs::repair | Labs Repair | Quickly Spot Heal a Mesh |
| labs::road_generator | Labs Road Generator | Generate roads from curves or OSM data |
| labs::sbs_archive | Labs Substance Archive | Load Substance Archive (SBSAR) Files into COPs |
| labs::scifi_panels | Labs SciFi Panels | Example HDA from the Rebirth Project to generate Sci Fi Panneling |
| labs::simple_baker::2.0 | Labs Simple Baker | SOP Based Baking of Texture Maps |
| labs::simple_retime | Labs Simple Retime | Simple Interface to Change the Timing of an animation |
| labs::simple_rope_wrap::1.0 | Labs Simple Rope Wrap | Generate a rubber band like rope around an object based on inputs. |
| labs::sine_wave | Labs Sine Wave | Deforms a mesh based on a sine wave curve |
| labs::sketchfab | Labs Sketchfab | Uploads geometry to Sketchfab |
| labs::sketchfab_output | Labs Sketchfab | Uploads geometry to Sketchfab |
| labs::skinning_converter::3.0 | Labs Skinning Converter | Skinning Converter is a SOP that can convert any non-changing topology deforming mesh sequence into a bone based animation. |
| labs::soften_normals | Labs Soften Normals | Soften Normals is a convenience SOP that is frequently used to prepare geometry for baking. |
| labs::sphere_generator | Labs Sphere Generator | The sphere generator creates a sphere from a cube with uv’s and normals. |
| labs::splatter | Labs Splatter | Creates a POP Fluid simulation setup for splattering. |
| labs::split_prim_by_normal | Labs Split Primitives by Normal | Split primitives into separate outputs based on normals |
| labs::star | Labs Star | Create a simple star primitive. |
| labs::static_fracture_export | Labs Static Fracture Export | The Static Fracture SOP takes static geometry data from sop level, and separates them into newly generated geometry containers on object level |
| labs::straight_skeleton_2D | Labs Straight Skeleton 2D | Generate the central curve (straight skeleton) for 2D input shapes. |
| labs::straight_skeleton_3d | Labs Straight Skeleton 3D | Generates a curve based on the internal structure of a mesh |
| labs::straighten | Labs Straighten | Orients a mesh based on UP and FRONT groups |
| labs::substance_material | Labs Substance Material | Loads a Substance Archive and assigns it as a material |
| labs::superformula_shapes::1.0 | Labs Superformula Shapes | This tool creates 2D shapes using the superformula equation. |
| labs::sweep_geometry | Labs Sweep Geometry | Sweeps geometry along a curve. |
| labs::symmetrize | Labs Symmetrize | Clips and mirrors geometry along an axis. |
| labs::terrain_layer_export | Labs Terrain Layer Export | The terrain layer export SOP exports a heightfield with the correct settings for Unreal. |
| labs::terrain_layer_import | Labs Terrain Layer Import | The terrain layer import SOP exports a heightfield with the correct settings from Unreal. |
| labs::terrain_segment::1.0 | Labs Terrain Mesh ROP | The Terrain Mesh Output allows you to convert the plugged in heightfield into (tiled) geometry. |
| labs::terrain_texture::1.0 | Labs Terrain Texture ROP | The Terrain Texture Output renders image data from a heightfield. |
| labs::testgeometry_luiz | Labs Test Geometry: Luiz | A scan of Luiz Kruel |
| labs::testgeometry_paul | Labs Test Geometry: Paul | A scan of Paul Ambrosiussen |
| labs::texel_density | Labs Texel Density | Calculates and corrects texel density of an asset. |
| labs::thicken::1.0 | Labs Thicken | Extrudes a mesh along it’s averaged normals |
| labs::toon_glsl_shader | Labs Toon Shader | A glsl toon shader based on the Guilty Gears GDC 2015 talk |
| labs::trace_psd_file::2.0 | Labs Trace PSD File | Generates Curves from Photoshop File Layers |
| labs::tree_branch_generator | Labs Tree Branch Generator | Generates tree branches |
| labs::tree_branch_placer | Labs Tree Branch Placer | Manually place tree branches |
| labs::tree_controller | Labs Tree Controller | Controls other tree nodes |
| labs::tree_leaf_generator | Labs Tree Leaf Generator | Generates leaves on branches |
| labs::tree_simple_leaf | Labs Tree Simple Leaf | Simple leaf generator for visualization purposes |
| labs::tree_trunk_generator | Labs Tree Trunk Generator | Generates a tree trunk |
| labs::trim_texture | Labs Trim Texture | Interactive version of the Trim Texture node. |
| labs::trim_texture_utility | Labs Trim Texture Utility | Helps preparing trim texture geometry for a Trim Texture workflow |
| labs::triplanar_displace | Labs Triplanar Displace | Displacing geometry based on a triplanar projection |
| labs::turntable | Labs Turntable | Rotates the input geometry around itself based on the timeline |
| labs::unreal_pivotpainter::1.1 | Labs Unreal Pivot Painter | Pivot Painter stores model pivot and rotation information for geometry used in a shader. |
| labs::unreal_worldcomposition_prepare | Labs Unreal Worldcomposition Prepare | Prepare heightfield and actor instances for use with World Composition in Unreal |
| labs::uv_transfer::1.1 | Labs UV Transfer | Transfer uv’s between a source and target geometry. |
| labs::uv_unitize | Labs UV Unitize | Converts every primitive to 0-1 UVs |
| labs::vector_field | Labs Vector Field Export | Export a vector field, compatible with Unreal Engine. |
| labs::visualize_uvs | Labs UV Visualize | Different methods of visualizing UV Data |
| labs::volume_texture::1.0 | Labs VolumeTexture Export | Take a volume as an input and export a texture of the density field. |
| labs::wang_tiles_decoder | Labs Wang Tiles Decoder | A decoder that decodes color information into Wang Tilesets. |
| labs::wang_tiles_sample | Labs Wang Tiles Sample | Sample tiles that can be used as Wang Tilesets. |
| labs::wfc_initialize | Labs WFC Initialize Grid | A utility tool to initialize a WFC grid to be used with the WFC Solver |
| labs::wfc_sample_paint | Labs WFC Sample Paint | A utility tool to paint attribute values on a grid used by the WFC Solver |
| labs::workitem_import | Labs PDG Work-Item Import | Import input and output files attached to a work-item in PDG |
| labs::xyz_pointcloud_exporter | Labs XYZ Pointcloud Exporter | Export a pointcloud to XYZ file. |
