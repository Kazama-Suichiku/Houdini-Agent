# -*- coding: utf-8 -*-
"""Unity 地形工具：建地形、导入 Houdini 高度场（RAW / PNG）、地形层与 splat 遮罩、树、草 / 细节、地形设置。"""

from houdini_agent.plugins.unity.schema import _VEC, _fn

_STEP = {
    "action": {"type": "string", "enum": ["create", "describe", "heightmap", "layers", "splatmap", "trees", "details", "settings"]},
    "terrain": {"type": "string", "description": "地形 GameObject（路径 / 名字 / #ID）；场景里只有一块地形时可省略"},
    # create / heightmap
    "name": {"type": "string", "description": "create：对象名，默认 Terrain"},
    "data_path": {"type": "string", "description": "create：TerrainData 资产路径，默认 Assets/Terrain/<name>_Data.asset"},
    "overwrite": {"type": "boolean", "description": "create：data_path 已存在时覆盖"},
    "size": {"type": "array", "items": {"type": "number"}, "description": "世界尺寸 [x, z] 或 [x, 高度, z]（米）"},
    "height": {"type": "number", "description": "地形最大高度（米，TerrainData.size.y）"},
    "heightmap_resolution": {"type": "integer", "description": "create：2^n+1（33…4097），默认 513"},
    "alphamap_resolution": {"type": "integer", "description": "create / splatmap：splat 分辨率（2 的幂，默认 512）"},
    "basemap_resolution": {"type": "integer"}, "detail_resolution": {"type": "integer", "description": "create / details：细节网格分辨率，默认 1024"},
    "detail_resolution_per_patch": {"type": "integer"},
    "position": _VEC, "parent": {"type": "string"},
    "material": {"type": "string", "description": "create：地形材质（默认：SRP 用管线默认地形材质，内置管线用内置）"},
    "file": {"type": "string", "description": "create / heightmap：高度图（本机绝对路径或 Assets/…）：.raw/.r16 16 位小端（8 位按大小自动识别），"
                                              ".r32/.f32 32 位浮点（按米），PNG 8/16 位灰度或彩色（16 位保留精度），JPG 8 位"},
    "flip_x": {"type": "boolean"}, "flip_y": {"type": "boolean", "description": "上下翻转（文件第一行默认对应地形 z 最小边）"},
    "byte_order": {"type": "string", "enum": ["little", "big"]}, "raw_width": {"type": "integer", "description": "非正方形 RAW 的宽"},
    "raw_bits": {"type": "integer", "enum": [8, 16, 32]},
    "channel": {"type": "string", "enum": ["r", "g", "b", "a", "luma"], "description": "彩色图读哪个通道，默认 r"},
    "resolution": {"type": "integer", "description": "heightmap：目标高度图分辨率（默认：文件是 2^n+1 就用文件的，否则重采样到当前分辨率）"},
    "height_range": {"type": "array", "items": {"type": "number"},
                     "description": "heightmap：文件值 0 和 1（或 input_range 两端）对应的世界高度 [min, max] 米——Houdini 高度场的最低 / 最高点；"
                                    "地形高度设为 max-min、y 位置设为 min（set_base_height=false 不动位置）"},
    "input_range": {"type": "array", "items": {"type": "number"}, "description": "heightmap：文件里当作 0..1 的取值区间"},
    "normalize": {"type": "boolean", "description": "heightmap：把文件的 最小..最大 拉满到 0..1；splatmap：权重归一化（默认 true）"},
    "set_base_height": {"type": "boolean"},
    # layers
    "layers": {"type": "array", "items": {"type": "object"},
               "description": "layers：[{name, diffuse, normal, mask（贴图路径，本机文件会复制进工程）, tile_size [x,y], tile_offset, metallic, smoothness, "
                              "normal_scale, specular, mask_remap_min/max, path（.terrainlayer 路径）} 或 {layer: 已有 .terrainlayer}]"},
    "replace": {"type": "boolean", "description": "layers：替换全部层（默认追加）"}, "remove": {"type": "array", "items": {"type": "string"}},
    "folder": {"type": "string"}, "texture_folder": {"type": "string"},
    # splatmap
    "masks": {"type": "array", "items": {"type": "object"},
              "description": "splatmap：[{layer: 序号或层名, file: 遮罩图, strength, flip_y, channel}]，按 alphamap 分辨率双线性重采样"},
    "fill_layer": {"description": "splatmap：没给遮罩的这层取 1-其它层之和（默认第一个没遮罩的层；'none' 不填）"},
    # trees
    "prototypes": {"type": "array", "items": {},
                   "description": "trees：[预制体路径 或 {prefab, bend_factor}]（根上要有 LODGroup 或 MeshFilter+MeshRenderer）；"
                                  "details：[{texture（草贴图）或 prefab（网格）, render_mode GrassBillboard/Grass/VertexLit, width [min,max], "
                                  "height [min,max], healthy_color, dry_color, noise_spread, use_instancing, align_to_ground}]"},
    "replace_prototypes": {"type": "boolean"},
    "positions": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}, "description": "trees：世界坐标 [[x,y,z]…]（y 忽略，贴地）"},
    "prototype": {"description": "trees：positions 用的原型序号（或序号列表轮换）"},
    "scatter": {"type": "object", "description": "trees：随机散布 {count, seed, prototype（序号或列表）, mask（图片，值=概率）, min_height, max_height（世界 y）, "
                                                 "min_slope, max_slope（度）, min_distance（米）, height_scale [min,max], width_scale, uniform_scale, "
                                                 "random_rotation, color_variation}"},
    "clear": {"type": "boolean", "description": "trees：先清掉已有树（clear_prototype 只清一种）；details：清空全部细节密度"},
    "clear_prototype": {"type": "integer"},
    "seed": {"type": "integer"},
    "density": {"type": "array", "items": {"type": "object"},
                "description": "details：[{prototype, mask（图片）, density（每格最大数量，InstanceCountMode 默认 6；CoverageMode 0..255）, "
                               "min_height, max_height, max_slope}]"},
    "scatter_mode": {"type": "string", "enum": ["InstanceCountMode", "CoverageMode"]},
    # settings
    "pixel_error": {"type": "number"}, "basemap_distance": {"type": "number"}, "draw_instanced": {"type": "boolean"},
    "tree_distance": {"type": "number"}, "billboard_distance": {"type": "number"}, "detail_distance": {"type": "number"},
    "detail_density": {"type": "number"}, "cast_shadows": {"type": "string"}, "max_lod": {"type": "integer"},
    "properties": {"type": "object", "description": "settings：其它 Terrain C# 属性 {名: 值}"},
    "data": {"type": "object", "description": "settings：TerrainData C# 属性，如 {wavingGrassStrength: 0.3, wavingGrassTint: [..]}"},
}

TOOLS = [
    _fn("unity_terrain_edit",
        "Unity 地形（Terrain）。action：create 建地形（size、height、heightmap_resolution、data_path、position，可同时给 file 导入高度图）；"
        "describe 尺寸 / 分辨率 / 世界高度范围 / 各层及覆盖率 / 树和细节原型与数量 / 材质与设置（省略 terrain 列出全部）；"
        "heightmap 从 RAW（16 位小端、8 位、32 位浮点）或 PNG（8/16 位）导入，height_range 映射到世界高度，分辨率不同自动换成文件的 2^n+1 或重采样；"
        "layers 用贴图建 TerrainLayer（diffuse / normal / mask、tile_size、metallic、smoothness）；splatmap 用每层遮罩图写权重（重采样、归一化、"
        "fill_layer 补满）；trees 加树原型、按坐标种或按种子随机散布（遮罩 / 高度 / 坡度 / 间距限制）；details 草 / 细节原型和按遮罩的密度；"
        "settings 像素误差、basemap 距离、实例化绘制、材质、树 / 细节距离等。steps=[{action…}, …] 一次按顺序做多步（后面的步骤自动用前面建的地形）。"
        "全部走 Unity 撤销。Houdini 高度场 → Unity 先 run_skill('unity-terrain')。",
        dict(_STEP, steps={"type": "array", "items": {"type": "object"}, "description": "多步：每项是一组本工具参数（含 action）"})),
]

READONLY = set()
