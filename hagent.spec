# -*- mode: python ; coding: utf-8 -*-
# 独立命令行包（不含桌面界面和浏览器内核）：dist\hagent\hagent.exe → HoudiniAgent-CLI-<版本>-win64.zip

import os
import sys

sys.path.insert(0, SPECPATH + "/installer")
from spec_common import EXCLUDES, QT_EXCLUDES_CLI, ROOT, app_datas, compile_own_code, drop_own_code, hidden_imports, keep  # noqa: E402

block_cipher = None

a = Analysis(
    ["hagent.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=app_datas(),
    hiddenimports=hidden_imports(QT_EXCLUDES_CLI),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES + QT_EXCLUDES_CLI,
    noarchive=False,
    optimize=0,
)
a.binaries = [b for b in a.binaries if keep(b[0], cli=True)]
a.datas = [d for d in a.datas if keep(d[0], cli=True)]
drop_own_code(a)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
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

coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=True, name="hagent")
compile_own_code(os.path.join(DISTPATH, "hagent"))
