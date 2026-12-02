"""编译 UE 辅助插件 HoudiniAgentUE（houdini_agent/plugins/unreal/ue_plugin）到 ue_plugin_bin/<版本>/。

每个 UE 版本（5.x）各编一份：只保留 .uplugin 与 Binaries/Win64 下的 DLL / .modules，随 Agent 分发；
launch 启动 UE 时用 -PLUGIN= 指向对应版本，不改引擎和工程。需要 Visual Studio（C++ 工具链）。

  python tools/build_ue_plugin.py            # 本机装的全部 UE 5.x（Epic 启动器版）
  python tools/build_ue_plugin.py 5.7 5.6    # 只编这几个版本
  python tools/build_ue_plugin.py --check    # 只检查能否编译，不替换 ue_plugin_bin（有编辑器正占用着 DLL 时用）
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


def build(engine: dict, install: bool = True) -> bool:
    from houdini_agent.plugins.unreal.setup import plugin_key
    ver = plugin_key(engine["version"])
    build_bat = Path(engine["path"]) / "Engine" / "Build" / "BatchFiles" / "Build.bat"
    # 编译工具退出后有时还占着 DLL 一会儿：清理临时目录失败不算编译失败
    with tempfile.TemporaryDirectory(prefix="hagent_ueplug_", ignore_cleanup_errors=True) as tmp:
        # 像普通工程编自己的插件那样编：临时宿主工程 + Plugins/HoudiniAgentUE，直接调 Build.bat。
        # 不用 RunUAT BuildPlugin：5.6 的 BuildPlugin 把同一个插件既放进宿主工程又用 -plugin= 再传一次，UBT 认成两份后崩溃。
        host = Path(tmp) / "Host"
        out = host / "Plugins" / "HoudiniAgentUE"
        shutil.copytree(SRC, out, ignore=shutil.ignore_patterns("Binaries", "Intermediate"))
        (host / "Host.uproject").write_text(json.dumps({"FileVersion": 3, "EngineAssociation": engine["version"],
                                                        "Plugins": [{"Name": "HoudiniAgentUE", "Enabled": True}]}),
                                            encoding="utf-8")
        log = Path(tmp) / "build.log"
        with open(log, "wb") as f:
            rc = subprocess.call([str(build_bat), "UnrealEditor", "Win64", "Development", "-Project=%s" % (host / "Host.uproject"),
                                  "-WaitMutex", "-NoHotReload"], stdout=f, stderr=subprocess.STDOUT)
        dlls = list((out / "Binaries" / "Win64").glob("*.dll")) if out.is_dir() else []
        if rc != 0 or not dlls:
            text = log.read_text(encoding="mbcs" if sys.platform == "win32" else "utf-8", errors="replace")
            errs = [ln for ln in text.splitlines() if ": error" in ln or "): Error" in ln][:15]
            print("UE %s: 编译失败（退出码 %s）\n  %s" % (engine["version"], rc, "\n  ".join(errs) or text[-2000:]))
            return False
        if not install:
            print("UE %s: 编译通过（--check，没有替换 ue_plugin_bin）" % engine["version"])
            return True
        dest = BIN / ver / "HoudiniAgentUE"
        if dest.exists():
            shutil.rmtree(dest)
        (dest / "Binaries" / "Win64").mkdir(parents=True)
        shutil.copy2(out / "HoudiniAgentUE.uplugin", dest / "HoudiniAgentUE.uplugin")
        for f in (out / "Binaries" / "Win64").iterdir():
            if f.suffix in (".dll", ".modules"):
                shutil.copy2(f, dest / "Binaries" / "Win64" / f.name)
        print("UE %s: 已编译 → %s" % (engine["version"], dest))
        return True


def main():
    from houdini_agent.plugins.unreal.setup import find_engines
    args = sys.argv[1:]
    install = "--check" not in args
    want = {a for a in args if not a.startswith("--")}
    engines = [e for e in find_engines() if e["source"] == "launcher" and e["version"].startswith("5.")
               and (not want or e["version"] in want)]
    if not engines:
        sys.exit("没有找到要编译的 UE 5.x（Epic 启动器版）")
    ok = [build(e, install) for e in engines]
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
