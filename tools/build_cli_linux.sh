#!/usr/bin/env bash
# 构建 Linux 版命令行包 HoudiniAgent-CLI-<版本>-linux-x64.tar.gz
#
# 结构（解压即用，不依赖系统 Python）：
#   HoudiniAgent-CLI/
#     hagent              启动脚本
#     install.sh          把 hagent 链接到 ~/.local/bin
#     python/             python-build-standalone 3.12（glibc ≥ 2.17）+ PySide6 等依赖（manylinux_2_28）
#     _internal/          hagent.py、houdini_agent、shared、VERSION …（与 Windows 安装目录布局一致，
#                         数据写到 ~/.local/share/HoudiniAgent）
# 兼容：glibc ≥ 2.28 的 x86_64 发行版（Rocky / RHEL 8+、Ubuntu 20.04+、Debian 11+）。
#
# 用法（任意 x86_64 Linux / WSL，需联网）：bash tools/build_cli_linux.sh [输出目录]
# 构建用的临时文件放在 $HA_BUILD_TMP（默认 /tmp 下的新目录），结束后删除；
# uv 和独立 Python 缓存在 $HA_BUILD_CACHE（默认 ~/.cache/houdini-agent-build），第二次起不用再下载。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VER="$(tr -d '[:space:]' < "$ROOT/VERSION")"
OUT="${1:-$ROOT/dist_installer}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
# 临时目录放在 Linux 自己的文件系统上：在 WSL 里往 /mnt/c 装 PySide6、numpy 这几万个小文件要慢好几倍
TMP="${HA_BUILD_TMP:-$(mktemp -d -t hagent-cli-XXXXXX)}"
# uv 与下载的独立 Python 跨次构建复用（uv 自己的包缓存默认也在 ~/.cache/uv）
CACHE="${HA_BUILD_CACHE:-$HOME/.cache/houdini-agent-build}"
PKG="$TMP/HoudiniAgent-CLI"
PYVER="3.12"
DEPS=(PySide6-Essentials requests trafilatura PyYAML Pillow numpy beautifulsoup4 cryptography prompt_toolkit wcwidth)

rm -rf "$TMP"; mkdir -p "$PKG"
trap 'rm -rf "$TMP"' EXIT

echo "==> [1/5] 准备独立 Python $PYVER（python-build-standalone，经 uv 下载）"
mkdir -p "$CACHE"
UV="$CACHE/uvpkg/bin/uv"
[ -x "$UV" ] || python3 -m pip install -q --target "$CACHE/uvpkg" --break-system-packages uv
UV_PYTHON_INSTALL_DIR="$CACHE/pythons" "$UV" python install "$PYVER" >/dev/null
SRC_PY="$(find "$CACHE/pythons" -maxdepth 1 -type d -name "cpython-$PYVER*-linux-x86_64-gnu" | sort -V | tail -1)"
[ -n "$SRC_PY" ] || { echo "没有找到下载的 Python" >&2; exit 1; }
cp -a "$SRC_PY" "$PKG/python"
PY="$PKG/python/bin/python3"
rm -f "$PKG"/python/lib/python$PYVER/EXTERNALLY-MANAGED

echo "==> [2/5] 安装依赖：${DEPS[*]}"
"$UV" pip install -q --python "$PY" --only-binary=:all: "${DEPS[@]}"

echo "==> [3/5] 瘦身（测试、头文件、用不到的 Qt 模块）"
SP="$PKG/python/lib/python$PYVER/site-packages"
rm -rf "$PKG/python/include" "$PKG/python/share" "$PKG/python/lib/python$PYVER/test" \
       "$PKG/python/lib/python$PYVER/idlelib" "$PKG/python/lib/python$PYVER/tkinter" \
       "$PKG"/python/lib/libtcl* "$PKG"/python/lib/libtk* "$PKG"/python/lib/tcl* "$PKG"/python/lib/tk*
QT="$SP/PySide6"
# 命令行版只用 QtCore / QtGui / QtWidgets（无窗口）：QML / Quick / 设计器 / 翻译等全部删掉
rm -rf "$QT/Qt/qml" "$QT/Qt/translations" "$QT/Qt/libexec" "$QT/include" "$QT/typesystems" "$QT/glue" \
       "$QT/scripts" "$QT/assistant" "$QT/designer" "$QT/linguist" "$QT/lrelease" "$QT/lupdate" "$QT/uic" "$QT/rcc" \
       "$QT/qmlformat" "$QT/qmllint" "$QT/qmlls"
for m in Qml Quick QuickControls2 QuickWidgets QuickTest Designer UiTools Test Sql Pdf PdfWidgets OpenGL \
         OpenGLWidgets Svg SvgWidgets PrintSupport Concurrent StateMachine Help Multimedia MultimediaWidgets \
         Network Xml Charts DataVisualization 3DCore 3DRender Positioning Location WebChannel WebSockets \
         SerialPort SpatialAudio TextToSpeech RemoteObjects Scxml Sensors Nfc Bluetooth HttpServer Graphs \
         QuickDialogs2 QuickDialogs2Utils QuickDialogs2QuickImpl QuickTemplates2 QuickControls2Impl QuickLayouts \
         QuickParticles QuickShapes QmlModels QmlWorkerScript QmlMeta QmlCore QmlNetwork LabsAnimation; do
  rm -f "$QT/Qt$m".*.so "$QT/Qt$m".pyi "$QT"/Qt/lib/libQt6"$m".so*
done
find "$PKG/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$SP" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
# 依赖自带的命令行脚本第一行写着构建时的临时路径：解压后用不了，还让每次构建的运行时指纹不同、增量更新永远用不上
grep -lIF "$TMP/" "$PKG/python/bin"/* | xargs -r rm -f
sed -i '\#^\.\./\.\./\.\./bin/#d' "$SP"/*.dist-info/RECORD    # 安装清单里也去掉它们（记着脚本的哈希）
if grep -rlIF "$TMP/" "$PKG"; then echo "包里还有构建时的临时路径（见上），增量更新会失效" >&2; exit 1; fi

echo "==> [4/5] 复制程序"
APP="$PKG/_internal"
mkdir -p "$APP"
cp "$ROOT/hagent.py" "$ROOT/VERSION" "$ROOT/README.md" "$APP/"
cp -a "$ROOT/shared" "$APP/shared"
mkdir -p "$APP/docs"; cp "$ROOT/docs/release_notes.json" "$APP/docs/" 2>/dev/null || true
# houdini_agent 整包（Houdini 侧的 Bridge 也从这里加载）；前端源码 / node_modules / 构建产物不要
tar -C "$ROOT" --exclude="houdini_agent/ui_web" --exclude="__pycache__" --exclude="*.pyc" -cf - houdini_agent \
  | tar -C "$APP" -xf -
find "$APP" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$PKG/hagent" <<'SH'
#!/bin/sh
# Houdini Agent 命令行版
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
# -E：不受外部 PYTHONPATH 等影响（Houdini 的环境里常有）；-s：不读用户 site-packages
exec "$HERE/python/bin/python3" -E -s "$HERE/_internal/hagent.py" "$@"
SH
cat > "$PKG/install.sh" <<'SH'
#!/bin/sh
# 把 hagent 链接到 ~/.local/bin（多数发行版默认在 PATH 里）
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
mkdir -p "$HOME/.local/bin"
ln -sf "$HERE/hagent" "$HOME/.local/bin/hagent"
echo "已安装：$HOME/.local/bin/hagent"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "提示：把 ~/.local/bin 加进 PATH 后即可在任意目录输入 hagent";; esac
SH
chmod +x "$PKG/hagent" "$PKG/install.sh"

echo "==> [5/5] 自检并打包"
"$PKG/hagent" --version
QT_QPA_PLATFORM=offscreen "$PKG/hagent" --self-test
# 增量更新：运行时指纹写进 _internal/RUNTIME_HASH，生成补丁包（整个 _internal）和说明 json（见 houdini_agent/utils/cli_patch.py）
find "$PKG" -name "__pycache__" -type d -prune -exec rm -rf {} +
"$PY" -I -B "$ROOT/houdini_agent/utils/cli_patch.py" build "$PKG" linux-x64 "$VER" "$OUT"
TGZ="$OUT/HoudiniAgent-CLI-$VER-linux-x64.tar.gz"
# 文件时间、顺序、属主固定，--rsyncable 让改动只影响附近的压缩数据：上传时只传和上一版不同的部分
"$PY" -I -B "$ROOT/tools/repro_archive.py" stamp "$PKG"
tar -C "$TMP" --sort=name --owner=0 --group=0 --numeric-owner -cf - HoudiniAgent-CLI | gzip -n --rsyncable > "$TGZ"
echo "完成：$TGZ ($(du -h "$TGZ" | cut -f1))"
