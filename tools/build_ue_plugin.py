"""编译 UE 辅助插件 HoudiniAgentUE（houdini_agent/plugins/unreal/ue_plugin）到 ue_plugin_bin/<版本>/。

每个 UE 版本（5.x）各编一份：只保留 .uplugin 与 Binaries/Win64 下的 DLL / .modules，随 Agent 分发；
launch 启动 UE 时用 -PLUGIN= 指向对应版本，不改引擎和工程。需要 Visual Studio（C++ 工具链）。

  python tools/build_ue_plugin.py            # 本机装的全部 UE 5.x（Epic 启动器版）
  python tools/build_ue_plugin.py 5.7 5.6    # 只编这几个版本
  python tools/build_ue_plugin.py --check    # 只检查能否编译，不替换 ue_plugin_bin（有编辑器正占用着 DLL 时用）
  python tools/build_ue_plugin.py 5.7 --dest=D:/tmp/helper   # 装到别处（<dest>/<版本>/HoudiniAgentUE），配合 check_ue_skills --helper
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SRC = ROOT / "houdini_agent" / "plugins" / "unreal" / "ue_plugin" / "HoudiniAgentUE"
BIN = ROOT / "houdini_agent" / "plugins" / "unreal" / "ue_plugin_bin"


def _locked(folder: Path) -> list:
    """folder 下正被进程占用（编辑器已加载）的 DLL。"""
    locked = []
    for dll in folder.rglob("*.dll") if folder.is_dir() else []:
        try:
            with open(dll, "r+b"):
                pass
        except OSError:
            locked.append(dll)
    return locked


def build(engine: dict, install: bool = True, bin_root: Path = BIN) -> bool:
    from houdini_agent.plugins.unreal.setup import plugin_key
    ver = plugin_key(engine["version"])
    dest = bin_root / ver / "HoudiniAgentUE"
    if install and _locked(dest):
        # 先删旧目录再失败会留下没有 .uplugin 的坏目录：被占用就不动它
        print("UE %s: %s 里的 DLL 正被运行中的编辑器加载，没有替换；关掉那个编辑器再编，"
              "或用 --check / --dest=其他目录" % (engine["version"], dest))
        return False
    build_bat = Path(engine["path"]) / "Engine" / "Build" / "BatchFiles" / "Build.bat"
    # 编译工具退出后有时还占着 DLL 一会儿：清理临时目录失败不算编译失败
    with tempfile.TemporaryDirectory(prefix="hagent_ueplug_", ignore_cleanup_errors=True) as tmp:
        # 像普通工程编自己的插件那样编：临时宿主工程 + Plugins/HoudiniAgentUE，直接调 Build.bat。
        # 不用 RunUAT BuildPlugin：5.6 的 BuildPlugin 把同一个插件既放进宿主工程又用 -plugin= 再传一次，UBT 认成两份后崩溃。
        # -MaxParallelActions=4：全核并行编译每个编译进程占 1~3 GB，和开着的 UE / Houdini 一起会把提交内存顶满，
        #   让正在用的 UE 以「显存不足」崩溃（2026-12-03 实际发生过）；插件只有几个文件，限 4 个并行慢不了多少。
        # -NoHotReloadFromIDE：同版本的编辑器开着 Live Coding 时 UBT 会拒绝编译；这里只编临时宿主工程，不碰引擎二进制。
        host = Path(tmp) / "Host"
        out = host / "Plugins" / "HoudiniAgentUE"
        shutil.copytree(SRC, out, ignore=shutil.ignore_patterns("Binaries", "Intermediate"))
        (host / "Host.uproject").write_text(json.dumps({"FileVersion": 3, "EngineAssociation": engine["version"],
                                                        "Plugins": [{"Name": "HoudiniAgentUE", "Enabled": True}]}),
                                            encoding="utf-8")
        log = Path(tmp) / "build.log"
        rc = _run_guarded([str(build_bat), "UnrealEditor", "Win64", "Development", "-Project=%s" % (host / "Host.uproject"),
                           "-WaitMutex", "-NoHotReload", "-NoHotReloadFromIDE", "-Log=%s" % (Path(tmp) / "ubt.txt")], log)
        if rc is None:
            return False
        dlls = list((out / "Binaries" / "Win64").glob("*.dll")) if out.is_dir() else []
        if rc != 0 or not dlls:
            text = log.read_text(encoding="mbcs" if sys.platform == "win32" else "utf-8", errors="replace")
            errs = [ln for ln in text.splitlines() if ": error" in ln or "): Error" in ln][:15]
            print("UE %s: 编译失败（退出码 %s）\n  %s" % (engine["version"], rc, "\n  ".join(errs) or text[-2000:]))
            return False
        if not install:
            print("UE %s: 编译通过（--check，没有替换 ue_plugin_bin）" % engine["version"])
            return True
        if dest.exists():
            shutil.rmtree(dest)
        (dest / "Binaries" / "Win64").mkdir(parents=True)
        shutil.copy2(out / "HoudiniAgentUE.uplugin", dest / "HoudiniAgentUE.uplugin")
        for f in (out / "Binaries" / "Win64").iterdir():
            if f.suffix in (".dll", ".modules"):
                shutil.copy2(f, dest / "Binaries" / "Win64" / f.name)
        print("UE %s: 已编译 → %s" % (engine["version"], dest))
        return True


def _run_guarded(cmd, log):
    """带内存保护地跑 UBT：并行数按可提交内存定（每个编译进程按 2.5 GB 算、最多 4 个），整棵进程树放进作业对象，
    系统可提交内存低于 5 GB 时终止。内存不够开始时返回 None。"""
    import time
    from houdini_agent.plugins.unreal import cpp
    from houdini_agent.utils import sysmem
    free = sysmem.free_commit_gb()
    if free is not None and free < cpp.MIN_FREE_GB_TO_BUILD:
        print("系统可提交内存只剩 %.1f GB（< %d GB），不编译" % (free, cpp.MIN_FREE_GB_TO_BUILD))
        return None
    n = min(4, cpp.parallel_actions())
    job = sysmem.ProcessJob(limit_gb=max(4.0, (free or 16) - 4))
    with open(log, "wb") as f:
        proc = subprocess.Popen(cmd + ["-MaxParallelActions=%d" % n], stdout=f, stderr=subprocess.STDOUT)
        job.assign(proc)
        while proc.poll() is None:
            time.sleep(0.5)
            free = sysmem.free_commit_gb()
            if free is not None and free < cpp.MIN_FREE_GB_WHILE_BUILDING:
                job.terminate()
                print("系统可提交内存降到 %.1f GB，已终止编译" % free)
                proc.wait()
                job.close()
                return None
    job.close()
    return proc.returncode


def main():
    from houdini_agent.plugins.unreal.setup import find_engines
    args = sys.argv[1:]
    install = "--check" not in args
    dests = [a.split("=", 1)[1] for a in args if a.startswith("--dest=")]
    bin_root = Path(dests[0]) if dests else BIN
    want = {a for a in args if not a.startswith("--")}
    engines = [e for e in find_engines() if e["source"] == "launcher" and e["version"].startswith("5.")
               and (not want or e["version"] in want)]
    if not engines:
        sys.exit("没有找到要编译的 UE 5.x（Epic 启动器版）")
    ok = [build(e, install, bin_root) for e in engines]
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
