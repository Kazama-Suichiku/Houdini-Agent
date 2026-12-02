# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


block_cipher = None
ROOT = Path(SPECPATH).resolve()


def datas_for(path, dest=None):
    src = ROOT / path
    if not src.exists():
        return []
    return [(str(src), dest or path.replace("\\", "/"))]


datas = []
datas += datas_for("lib", "lib")
# 只打包仓库里跟踪的配置文件。config/houdini_ai.ini（API key、遥测 ID）和 templates.json
# 是开发机本地文件、已被 .gitignore；以前整目录打包，会把开发者的 key 和遥测 ID
# 发给所有用户，并在每次覆盖安装时冲掉用户自己保存的配置。
datas += datas_for("config/plugins.json", "config")
datas += datas_for("config/user_rules.json", "config")
datas += datas_for("rules", "rules")
datas += datas_for("plugins", "plugins")
datas += datas_for("trainData", "trainData")
datas += datas_for("VERSION", ".")
# Houdini 侧从 bridge_payload 加载代码；没有这份 VERSION，那里的更新检查会读到 0.0.0，
# 永远提示"发现新版本"。
datas += datas_for("VERSION", "bridge_payload")
datas += datas_for("assets/houdini-agent.ico", "assets")
datas += datas_for("houdini_agent", "bridge_payload/houdini_agent")
# bridge_payload 是 Houdini 侧 bridge server 的加载根（HAGENT_REPO 指向它）。
# meshy 依赖顶层 shared 包，必须一并放进去，否则 Houdini 里 import meshy 会 No module named 'shared'。
datas += datas_for("shared", "bridge_payload/shared")
# 界面：Web 前端的单文件构建（QtWebEngine 加载；源码与 node_modules 不进安装包，见下方过滤）
datas += datas_for("houdini_agent/ui_web/dist", "houdini_agent/ui_web/dist")
datas += datas_for("houdini_agent/houdini_package", "houdini_agent/houdini_package")
# skills 的 19 个 SKILL.md 文件夹是运行时按 __file__ 读的纯数据（Agent Skills 标准）。
# 模块代码进 PYZ，Markdown 不会自动跟进去——缺了这行，打包后 skill 静默消失
# （Houdini 侧那份由上面 bridge_payload 整目录拷贝覆盖，无需重复）。
datas += datas_for("houdini_agent/skills", "houdini_agent/skills")
datas += datas_for("houdini_agent/utils/mcp/node_inputs.json", "houdini_agent/utils/mcp")
# meshy 动作库目录：app 侧由冻结模块按 __file__ 相对路径加载，必须放到顶层 meshy 包路径下
# （bridge_payload 那份只供 Houdini 侧；此处与 node_inputs.json 同理）。
datas += datas_for("houdini_agent/meshy/animation_library.json", "houdini_agent/meshy")
datas += collect_data_files("PySide6", includes=["Qt/plugins/**", "Qt/translations/**", "Qt/resources/**"])

hiddenimports = []
hiddenimports += collect_submodules("PySide6")
hiddenimports += collect_submodules("houdini_agent")
hiddenimports += [
    "houdini_agent.ui.external_app",
    "houdini_agent.ui.bridge_session",
    "houdini_agent.bridge.client",
    "houdini_agent.bridge.server",
    "houdini_agent.launcher.houdini_discovery",
    "houdini_agent.utils.mcp",
]

# 界面是 QtWebEngine + QWebChannel（WebEngineCore/Widgets/WebChannel 必须保留）；
# 其余 Qt 模块（Multimedia/FFmpeg、Pdf、Quick3D、Designer 等）运行时用不到，排除给安装包瘦身。
qt_excludes = [
    "PySide6.QtWebView", "PySide6.QtWebSockets",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtSpatialAudio",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtQuick3D", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtDesigner", "PySide6.QtUiTools", "PySide6.QtTest", "PySide6.QtQuickTest",
    "PySide6.QtSensors", "PySide6.QtNfc", "PySide6.QtBluetooth",
    "PySide6.QtSerialPort", "PySide6.QtSerialBus", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtTextToSpeech", "PySide6.QtHelp",
]
hiddenimports = [h for h in hiddenimports if h not in qt_excludes]


a = Analysis(
    ["launcher.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide2", "hou", "hdefereval"] + qt_excludes,
    noarchive=False,
    optimize=0,
)

# 二次兜底：从最终产物里物理剔除未用 Qt 模块的 DLL / 资源 / qml / 语言包。
# （collect_data_files 的 Qt/qml|plugins|translations 通配会把所有模块拉进来，这里按名字过滤掉。）
_strip_substr = (
    # 前端源码与依赖只在开发机构建用（bridge_payload 整目录拷贝 houdini_agent 时会带上）
    "/ui_web/node_modules/", "/ui_web/src/", "/ui_web/package", "/ui_web/tsconfig", "/ui_web/vite.config",
    "/ui_web/index.html", "/ui_web/.gitignore", "/ui_web/protocol.md",
    "qt6multimedia", "multimediawidgets", "spatialaudio",
    "avcodec-", "avformat-", "avutil-", "swscale-", "swresample-",   # FFmpeg
    "qt6pdf", "pdfquick", "pdfwidgets",
    "quick3d", "qt63d", "qt3d",
    "qt6charts", "chartsqml", "datavisualization", "qt6graphs",
    "qt6designer", "qt6quicktest", "qt6test",
    "qt6sensors", "qt6nfc", "qt6bluetooth",
    "qt6serialport", "qt6serialbus", "qt6webview",
    "qt6websockets", "qt6remoteobjects", "qt6scxml", "qt6texttospeech",
    "virtualkeyboard", "qt6help",
)


def _keep(dest):
    d = str(dest).lower().replace("\\", "/")
    return not any(s in d for s in _strip_substr)


a.binaries = [b for b in a.binaries if _keep(b[0])]
a.datas = [d for d in a.datas if _keep(d[0])]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Houdini Agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "houdini-agent.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    # UPX 压缩会损坏 Chromium 二进制
    upx_exclude=["Qt6WebEngineCore.dll", "QtWebEngineProcess.exe", "Qt6WebEngineWidgets.dll"],
    name="Houdini Agent",
)
