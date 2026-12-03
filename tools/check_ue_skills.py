# -*- coding: utf-8 -*-
"""核对 UE 插件的 skill（houdini_agent/plugins/unreal/skills/ue-*）：

静态（默认，不需要 UE）：python 代码块里出现的 unreal.X / unreal.X.member 必须在
  tools/ue_api_names.json（UE 5.7 + 常用插件导出的名称表）里存在，且没有被标为 deprecated。
  tests/test_ue_skills.py 要求零错误。

实机（--live）：在无界面的 UE 测试编辑器里逐块执行 python 代码块。约定——
  - ```python 代码块只放可复用的定义（函数、常量），能原样执行；带占位符的示例用 ```text
  - 代码块后紧跟的 <!-- ue-check: ... --> 是这一块的验证调用（可多行），会产生实际效果
  - 再紧跟 <!-- ue-wait: 秒 --> 时，执行完这一块先等这么久再跑下一块（让编辑器跑几帧：编辑层合并、碰撞、异步渲染）
  - 执行第 i 块时，同一文件里前面的块会一起执行（后面的块能用前面定义的函数）
  - 注入 FIXTURES（样例文件目录：cube.obj、height16.png、rgb.png、points.json）
  - 测试内容放 /Game/SkillTest/<skill>/ 下；每个 skill 开始前清空 /Game/SkillTest

用法：
  python tools/check_ue_skills.py
  python tools/check_ue_skills.py --live ue-mesh ue-import [--port 45391] [--workdir D:/x] [--keep]
  python tools/check_ue_skills.py --rebuild-names dump.json   # 用新导出的 API 重建名称表
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "houdini_agent" / "plugins" / "unreal" / "skills"
NAMES = Path(__file__).resolve().parent / "ue_api_names.json"
sys.path.insert(0, str(ROOT))

_FENCE = re.compile(r"```(\w[\w-]*)?\n(.*?)```(\s*<!--\s*ue-check:(.*?)-->)?(\s*<!--\s*ue-wait:\s*([\d.]+)\s*-->)?", re.S)
_REF = re.compile(r"\bunreal\.([A-Za-z_]\w*)(?:\.([a-z_]\w*))?")
PLUGINS = ["PythonScriptPlugin", "PCG", "PCGGeometryScriptInterop", "PCGExternalDataInterop", "GeometryScripting",
           "Water", "Landmass", "ModelingToolsEditorMode", "EditorScriptingUtilities",
           "SequencerScripting", "MovieRenderPipeline", "ClonerEffector"]


def skill_files(names=None) -> List[Path]:
    out = []
    for d in sorted(SKILLS.glob("ue-*")):
        if names and d.name not in names:
            continue
        out += sorted(d.rglob("*.md"))
    return out


def blocks(md: Path) -> List[Tuple[str, str]]:
    """[(python 代码, 验证调用)]"""
    return [(c, chk) for c, chk, _w in blocks_with_wait(md)]


def blocks_with_wait(md: Path) -> List[Tuple[str, str, float]]:
    """[(python 代码, 验证调用, 执行后等待秒数)]"""
    text = md.read_text(encoding="utf-8")
    return [(m.group(2), (m.group(4) or "").strip(), float(m.group(6) or 0)) for m in _FENCE.finditer(text)
            if (m.group(1) or "") == "python"]


# ─────────────────────────── 静态 ───────────────────────────

class Names:
    def __init__(self):
        data = json.loads(NAMES.read_text(encoding="utf-8"))
        self.engine = data["engine"]
        self.types: Dict[str, dict] = data["types"]

    def member(self, t: str, m: str):
        """(存在, 弃用)；沿基类找。"""
        seen = set()
        stack = [t]
        while stack:
            cur = stack.pop(0)
            if cur in seen or cur not in self.types:
                continue
            seen.add(cur)
            rec = self.types[cur]
            if m in rec.get("m", ()):
                return True, m in rec.get("d", ())
            stack += rec.get("b", [])
        # 基类表只记了 5 层；Object 上的通用方法单独兜底
        return m in ("get_editor_property", "set_editor_property", "get_name", "get_path_name", "get_class",
                     "get_outer", "get_world", "modify", "static_class", "cast", "call_method"), False


def check_static(names: Names = None) -> Dict[str, List[str]]:
    names = names or Names()
    out = {}
    for md in skill_files():
        errs = set()
        for code, check in blocks(md):
            for t, m in _REF.findall(code + "\n" + check):
                rec = names.types.get(t)
                if rec is None:
                    errs.add("unreal.%s 不存在" % t)
                    continue
                if m:
                    ok, dep = names.member(t, m)
                    if not ok:
                        errs.add("unreal.%s.%s 不存在" % (t, m))
                    elif dep:
                        errs.add("unreal.%s.%s 已弃用" % (t, m))
        if errs:
            out[str(md.relative_to(SKILLS)).replace("\\", "/")] = sorted(errs)
    return out


def rebuild_names(dump: str):
    src = json.load(open(dump, encoding="utf-8"))
    types = {}
    for i in src["items"]:
        ms = [m[0] for m in i.get("methods") or []] + [p[0] for p in i.get("props") or []]
        rec = {"k": i["kind"]}
        if i["kind"] == "enum" and i.get("values"):
            ms = i["values"]
        if ms:
            rec["m"] = sorted(ms)
        dep = sorted(m[0] for m in i.get("methods") or [] if "deprecat" in (m[1] or "").lower())
        if dep:
            rec["d"] = dep
        if i.get("bases"):
            rec["b"] = i["bases"]
        types[i["name"]] = rec
    data = json.loads(NAMES.read_text(encoding="utf-8"))
    data.update({"engine": src["engine"], "types": types})
    NAMES.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("rebuilt", len(types), "types")


# ─────────────────────────── 样例文件 ───────────────────────────

def _png(path: Path, w: int, h: int, rows, bit16: bool, channels: int):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    color = 0 if channels == 1 else 2
    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack(">IIBBBBB", w, h, 16 if bit16 else 8, color, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def make_fixtures(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    # 1x1x1 m 立方体（厘米，Y-up 的 OBJ），带 UV 与法线
    v = [(x, y, z) for x in (-50, 50) for y in (0, 100) for z in (-50, 50)]
    faces = [(1, 2, 4, 3), (5, 7, 8, 6), (1, 5, 6, 2), (3, 4, 8, 7), (1, 3, 7, 5), (2, 6, 8, 4)]
    lines = ["v %d %d %d" % p for p in v] + ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1"]
    lines += ["f " + " ".join("%d/%d" % (i, k + 1) for k, i in enumerate(f)) for f in faces]
    (d / "cube.obj").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # 16 位灰度高度图 253x253（UE 地形推荐尺寸之一），中间一座山
    n = 253
    rows = []
    for y in range(n):
        r = bytearray()
        for x in range(n):
            dx, dy = (x - n / 2) / (n / 2), (y - n / 2) / (n / 2)
            val = int(32768 + 20000 * max(0.0, 1 - (dx * dx + dy * dy)))
            r += struct.pack(">H", min(65535, val))
        rows.append(bytes(r))
    _png(d / "height16.png", n, n, rows, True, 1)
    rows = [b"".join(bytes([(x * 4) % 256, (y * 4) % 256, 128]) for x in range(64)) for y in range(64)]
    _png(d / "rgb.png", 64, 64, rows, False, 3)          # 64x64 RGB 渐变贴图
    pts = [{"p": [i * 200.0, j * 200.0, 0.0], "yaw": (i * 37 + j * 11) % 360, "s": 1.0 + 0.1 * ((i + j) % 3)}
           for i in range(5) for j in range(5)]
    (d / "points.json").write_text(json.dumps(pts), encoding="utf-8")
    return d


# ─────────────────────────── 实机 ───────────────────────────

def _client(port):
    from houdini_agent.bridge.client import BridgeClient
    return BridgeClient(port=port)


def free_commit_gb() -> float:
    """系统还能提交的内存（物理内存 + 页面文件余量），GB；非 Windows 返回很大的数。"""
    if sys.platform != "win32":
        return 1e9
    import ctypes

    class MemStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MemStatus()
    m.dwLength = ctypes.sizeof(MemStatus)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPageFile / 2 ** 30


MIN_FREE_COMMIT_GB = 24      # 测试编辑器 + 着色器编译约 10~20 GB；提交内存耗尽时用户正开着的 UE 会以「显存不足」崩溃


def ensure_editor(engine: Path, workdir: Path, port: int, gpu: bool = False, helper: Optional[str] = None) -> None:
    from houdini_agent.plugins.unreal import setup
    proj = workdir / "proj" / "UESkillTest.uproject"
    proj.parent.mkdir(parents=True, exist_ok=True)
    if not proj.exists():
        proj.write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "", "Plugins": [
            {"Name": n, "Enabled": True} for n in PLUGINS]}, indent="\t"), encoding="utf-8")
    if _client(port).ping(timeout=1.5):
        return
    free = free_commit_gb()
    if free < MIN_FREE_COMMIT_GB:
        raise SystemExit("系统可提交内存只剩 %.1f GB（< %d GB），不启动测试编辑器，免得把别的 UE / Houdini 挤崩"
                         % (free, MIN_FREE_COMMIT_GB))
    env = dict(os.environ)
    env.update({"UE_PYTHONPATH": str(setup.boot_dir()), "HAGENT_STATE_DIR": str(workdir / "state"),
                "HAGENT_UE_BRIDGE_PORT": str(port), "HAGENT_REPO": str(ROOT)})
    exe = engine / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe"
    rhi = "-RenderOffscreen" if gpu else "-nullrhi"
    args = [str(exe), str(proj), rhi, "-unattended", "-nosplash", "-nop4"]
    eng = next((e for e in setup.find_engines() if Path(e["path"]).resolve() == engine.resolve()), None)
    helper = helper or (setup.helper_plugin(eng) if eng else None)
    if helper is not None:
        args.append("-PLUGIN=%s" % helper)      # 与 Agent 启动 UE 时一样带上辅助插件
    subprocess.Popen(args, env=env)
    deadline = time.time() + 600
    while time.time() < deadline:
        p = _client(port).ping(timeout=1.5)
        if p and not p.get("unresponsive") and (p.get("main_lag") is None or p["main_lag"] < 5):
            r = _client(port).request("execute_tool", {"name": "get_editor_state", "args": {}}, timeout=60)
            if r.get("success"):
                return
        time.sleep(3)
    raise SystemExit("UE 测试编辑器 10 分钟内没有就绪")


def quit_editor(port: int) -> None:
    try:
        _client(port).request("execute_tool", {"name": "run_console_command", "args": {"command": "QUIT_EDITOR"}}, timeout=30)
    except Exception:
        pass
    deadline = time.time() + 120
    while time.time() < deadline and _client(port).ping(timeout=1.5):
        time.sleep(2)
    time.sleep(5)    # 进程退出、端口释放


def run_live(skill_names, engine: Path, workdir: Path, port: int, keep: bool, gpu: bool = False,
             helper: Optional[str] = None) -> int:
    """每个 skill 用一个新编辑器跑，互不影响（例如合并网格后同一会话里新建的 PCG 组件不再生成）。"""
    fixtures = make_fixtures(workdir / "fixtures")
    header = "import unreal\nFIXTURES = r'%s'\n" % str(fixtures).replace("\\", "/")
    failed = 0
    mds = skill_files(skill_names)
    for n, md in enumerate(mds):
        if n:
            quit_editor(port)
        ensure_editor(engine, workdir, port, gpu, helper)
        c = _client(port)
        c.request("execute_tool", {"name": "execute_python", "args": {"code": header + (
            "unreal.EditorLoadingAndSavingUtils.new_blank_map(False)\n"
            "if unreal.EditorAssetLibrary.does_directory_exist('/Game/SkillTest'):\n"
            "    unreal.EditorAssetLibrary.delete_directory('/Game/SkillTest')\n"
            "unreal.SystemLibrary.collect_garbage()\n")}}, timeout=120)   # 复用的编辑器里别留着同路径的旧资产
        bl = blocks(md)
        print("\n## %s (%d 块)" % (md.relative_to(SKILLS), len(bl)))
        waits = [w for _c, _k, w in blocks_with_wait(md)]
        for i, (code, check) in enumerate(bl):
            prev = "\n".join(b for b, _ in bl[:i])
            full = header + prev + "\n" + code + ("\n" + check if check else "")
            t0 = time.time()
            r = c.request("execute_tool", {"name": "execute_python", "args": {"code": full, "timeout": 300}}, timeout=400)
            ok = bool(r.get("success"))
            failed += 0 if ok else 1
            first = code.strip().splitlines()[0][:70] if code.strip() else ""
            print("  [%s] 块 %d %s%s (%.1fs)" % ("OK " if ok else "ERR", i + 1, first, "  + check" if check else "", time.time() - t0))
            if not ok:
                err = str(r.get("error") or "")
                print("      " + "\n      ".join(err.strip().splitlines()[-6:]))
            elif check and (r.get("result") or {}).get("output"):
                print("      → " + r["result"]["output"].strip().replace("\n", "\n        ")[:600])
            if waits[i]:
                time.sleep(waits[i])          # 让编辑器跑几帧再执行下一块
    if not keep:
        quit_editor(port)
    print("\n失败 %d 块" % failed)
    return failed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("skills", nargs="*")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--engine", default=r"D:\UE5.7\UE_5.7")
    ap.add_argument("--port", type=int, default=45391)
    ap.add_argument("--workdir", default=str(Path(os.environ.get("TEMP", ".")) / "hagent_ue_skilltest"))
    ap.add_argument("--keep", action="store_true", help="跑完不关测试编辑器（下次复用）")
    ap.add_argument("--gpu", action="store_true", help="用 -RenderOffscreen（真实 GPU 渲染、无窗口）代替 -nullrhi")
    ap.add_argument("--helper", help="辅助插件 .uplugin 路径（默认 ue_plugin_bin 里对应版本的；那份被别的编辑器占用时用 build_ue_plugin --dest 编到别处）")
    ap.add_argument("--rebuild-names")
    a = ap.parse_args()
    if a.rebuild_names:
        rebuild_names(a.rebuild_names)
        return
    if a.live:
        sys.exit(1 if run_live(a.skills or None, Path(a.engine), Path(a.workdir), a.port, a.keep, a.gpu, a.helper) else 0)
    res = check_static()
    for k, errs in res.items():
        print("\n## " + k)
        for e in errs:
            print("  " + e)
    print("\n错误 %d 处，涉及 %d 个文件" % (sum(len(v) for v in res.values()), len(res)))
    sys.exit(1 if res else 0)


if __name__ == "__main__":
    main()
