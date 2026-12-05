# -*- mode: python ; coding: utf-8 -*-

import os
import sys

sys.path.insert(0, SPECPATH + "/installer")
from spec_common import EXCLUDES, QT_EXCLUDES, ROOT, app_datas, compile_own_code, drop_own_code, hidden_imports, keep  # noqa: E402

block_cipher = None
datas = app_datas()
# 界面是 QtWebEngine + QWebChannel（WebEngineCore/Widgets/WebChannel 必须保留）
hiddenimports = hidden_imports(QT_EXCLUDES)
qt_excludes = QT_EXCLUDES


a = Analysis(
    ["launcher.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES + qt_excludes,
    noarchive=False,
    optimize=0,
)

a.binaries = [b for b in a.binaries if keep(b[0])]
a.datas = [d for d in a.datas if keep(d[0])]
drop_own_code(a)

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

# 命令行版 hagent.exe：同一安装目录、共用 _internal 里的依赖，只是入口和控制台不同
a_cli = Analysis(
    ["hagent.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES + qt_excludes,
    noarchive=False,
    optimize=0,
)
a_cli.binaries = [b for b in a_cli.binaries if keep(b[0])]
drop_own_code(a_cli)
pyz_cli = PYZ(a_cli.pure, a_cli.zipped_data, cipher=block_cipher)
exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="hagent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "houdini-agent.ico"),
)

coll = COLLECT(
    exe,
    exe_cli,
    a.binaries,
    a_cli.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    # UPX 压缩会损坏 Chromium 二进制
    upx_exclude=["Qt6WebEngineCore.dll", "QtWebEngineProcess.exe", "Qt6WebEngineWidgets.dll"],
    name="Houdini Agent",
)
compile_own_code(os.path.join(DISTPATH, "Houdini Agent"))
