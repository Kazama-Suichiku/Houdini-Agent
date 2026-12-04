# -*- coding: utf-8 -*-
"""HoudiniAgent.spec（桌面版 + hagent.exe）与 hagent.spec（独立命令行包）共用的打包配置。"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(__file__).resolve().parents[1]


def datas_for(path, dest=None):
    src = ROOT / path
    if not src.exists():
        return []
    return [(str(src), dest or path.replace("\\", "/"))]


def app_datas(with_web_ui=True):
    datas = []
    datas += datas_for("lib", "lib")
    # config/（API key、遥测 ID）和 trainData/（本机导出的对话）都是开发机本地数据，绝不打包。
    datas += datas_for("VERSION", ".")
    # Houdini 侧从 bridge_payload 加载代码；没有这份 VERSION，那里的更新检查会读到 0.0.0。
    datas += datas_for("VERSION", "bridge_payload")
    datas += datas_for("assets/houdini-agent.ico", "assets")
    datas += datas_for("houdini_agent", "bridge_payload/houdini_agent")
    # meshy 依赖顶层 shared 包，Houdini 侧必须一并放进去，否则 import meshy 会 No module named 'shared'。
    datas += datas_for("shared", "bridge_payload/shared")
    if with_web_ui:
        # 界面：Web 前端的单文件构建（QtWebEngine 加载；源码与 node_modules 不进安装包，见 keep()）
        datas += datas_for("houdini_agent/ui_web/dist", "houdini_agent/ui_web/dist")
    datas += datas_for("houdini_agent/houdini_package", "houdini_agent/houdini_package")
    # skills 的 SKILL.md 是运行时按 __file__ 读的纯数据，不会随模块进 PYZ。
    datas += datas_for("houdini_agent/skills", "houdini_agent/skills")
    # 插件（Unreal 等）：加载器按 __file__ 扫描目录里的 plugin.json，插件自带的 skills、UE 插件源码和
    # 预编译二进制也都按路径读取，整个目录必须以文件形式存在。
    datas += datas_for("houdini_agent/plugins", "houdini_agent/plugins")
    # 帮助 › 更新日志读这份；运行时在 _MEIPASS/docs。
    datas += datas_for("docs/release_notes.json", "docs")
    datas += datas_for("houdini_agent/utils/mcp/node_inputs.json", "houdini_agent/utils/mcp")
    # meshy 动作库目录：冻结模块按 __file__ 相对路径加载，必须放到顶层 meshy 包路径下。
    datas += datas_for("houdini_agent/meshy/animation_library.json", "houdini_agent/meshy")
    datas += collect_data_files("PySide6", includes=["Qt/plugins/**", "Qt/translations/**", "Qt/resources/**"])
    return datas


# 运行时用不到的 Qt 模块（Multimedia/FFmpeg、Pdf、Quick3D、Designer 等），排除给安装包瘦身。
QT_EXCLUDES = [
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
# 命令行版只用 QtCore / QtGui / QtWidgets（无窗口的 QApplication）：浏览器内核和 QML 全部不要
QT_EXCLUDES_CLI = QT_EXCLUDES + [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPositioning", "PySide6.QtLocation",
    "PySide6.QtSvgWidgets", "PySide6.QtPrintSupport", "PySide6.QtSql", "PySide6.QtConcurrent",
    "PySide6.QtStateMachine", "PySide6.QtHttpServer",
]

EXCLUDES = ["PySide2", "hou", "hdefereval"]


def hidden_imports(qt_excludes):
    h = collect_submodules("PySide6") + collect_submodules("houdini_agent") + [
        "houdini_agent.ui.external_app",
        "houdini_agent.ui.bridge_session",
        "houdini_agent.bridge.client",
        "houdini_agent.bridge.server",
        "houdini_agent.launcher.houdini_discovery",
        "houdini_agent.utils.mcp",
        # lib/ 下的 prompt_toolkit / wcwidth 作为数据拷入，PyInstaller 不分析它们的 import，
        # 它们用到的标准库要在这里点名（xml.dom 缺了命令行交互界面直接起不来）
        "xml.dom.minidom", "xml.parsers.expat", "asyncio", "asyncio.windows_events", "concurrent.futures",
        "codeop", "colorsys", "shlex", "dataclasses", "contextvars", "selectors", "queue", "textwrap", "difflib", "unicodedata",
    ]
    return [m for m in h if m not in qt_excludes]


# 从产物里物理剔除未用 Qt 模块的 DLL / 资源 / qml / 语言包
# （collect_data_files 的 Qt 通配会把所有模块拉进来，这里按名字过滤）。
_STRIP = (
    "/__pycache__/",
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
_STRIP_CLI = _STRIP + (
    "webengine", "qt6webchannel", "/qml/", "qt6qml", "qt6quick", "qt6opengl", "opengl32sw",
    "qt6positioning", "qt6location", "qt6svgwidgets", "qt6printsupport", "qt6sql", "qt6concurrent",
    "qt6statemachine", "qt6httpserver", "/translations/qtwebengine", "/resources/qtwebengine",
    "/ui_web/dist/", "/pyside6/translations/", "qt6shadertools",
)


def keep(dest, cli=False):
    d = str(dest).lower().replace("\\", "/")
    return not any(s in d for s in (_STRIP_CLI if cli else _STRIP))
