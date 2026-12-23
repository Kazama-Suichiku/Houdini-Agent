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


# 应用自己的包：以源文件 + .pyc 放在 _internal/ 下，不进 exe 里的 PYZ。这样 exe 只含启动脚本和第三方库，
# 改代码发版时 exe 不变、RUNTIME_HASH 不变，自动更新只下几 MB 的增量补丁（_internal/houdini_agent 等）。
OWN_PACKAGES = ("houdini_agent", "shared")


def own_datas():
    """应用自己的代码和数据，都在 _internal 下、都属于增量补丁（updater.PATCH_LAYER_ITEMS）。
    tools/build_exe.py 复用上次的运行环境时，只重新拷贝这一部分。"""
    datas = datas_for("VERSION", ".")
    # Houdini 侧从 bridge_payload 加载代码；没有这份 VERSION，那里的更新检查会读到 0.0.0。
    datas += datas_for("VERSION", "bridge_payload")
    datas += datas_for("houdini_agent", "bridge_payload/houdini_agent")
    # meshy 依赖顶层 shared 包，Houdini 侧必须一并放进去，否则 import meshy 会 No module named 'shared'。
    datas += datas_for("shared", "bridge_payload/shared")
    # 应用代码与它按 __file__ 读的数据（skills、plugins、网页界面 dist、动作库…）整目录放进 _internal；
    # 前端源码、node_modules、__pycache__ 由 keep() 剔除，命令行版再剔除网页界面。
    for pkg in OWN_PACKAGES:
        datas += datas_for(pkg, pkg)
    # 帮助 › 更新日志读这份；运行时在 _MEIPASS/docs。
    datas += datas_for("docs/release_notes.json", "docs")
    return datas


def app_datas():
    # config/（API key、遥测 ID）和 trainData/（本机导出的对话）都是开发机本地数据，绝不打包。
    datas = datas_for("lib", "lib") + datas_for("assets/houdini-agent.ico", "assets") + own_datas()
    datas += collect_data_files("PySide6", includes=["Qt/plugins/**", "Qt/translations/**", "Qt/resources/**"])
    return datas


def drop_own_code(analysis):
    """PyInstaller 仍分析应用代码（据此收集第三方依赖），但不把它编进 PYZ：运行时从 _internal 下的文件导入。"""
    analysis.pure = [e for e in analysis.pure if e[0].split(".")[0] not in OWN_PACKAGES]


def compile_own_code(dist_dir):
    """给 _internal 下的应用代码预编译 .pyc（checked-hash：按源码哈希校验，补丁只换 .py 也不会用到旧字节码），
    安装目录不可写时也不用每次启动重新编译。"""
    import compileall
    import py_compile
    for pkg in OWN_PACKAGES:
        d = Path(dist_dir) / "_internal" / pkg
        if not compileall.compile_dir(str(d), quiet=1, workers=0,
                                      invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH):
            raise SystemExit("预编译失败：%s" % d)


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
    # PySide6 的 hook 会到 PATH 上找 Qt TLS 插件要的 OpenSSL（例如 Git 自带的 mingw 版）：用不到 Qt 网络，
    # 而且会随构建机的 PATH 变，打进去会让每次构建的运行时指纹不同，增量补丁用不上
    "/libcrypto-3-x64.dll", "/libssl-3-x64.dll",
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
