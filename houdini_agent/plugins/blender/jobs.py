# -*- coding: utf-8 -*-
"""Blender 后台渲染 / 烘焙：把当前场景另存一份副本，交给一个后台 Blender 进程（blender -b）处理，
用户的 Blender 照常可用。走 core/app_tools/bg_jobs（流式日志、内存保护、stop_background_job），
完成后把结果作为【后台任务完成】消息投递给 Agent；烘焙完成时在正在用的 Blender 里建好用这些贴图的材质。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict

from houdini_agent.utils.app_dirs import data_path

JOB_SCRIPT = Path(__file__).resolve().parent / "blender_addon" / "houdini_agent_job.py"


def _cmd(exe: str, blend: Path, job: Path) -> str:
    return subprocess.list2cmdline([exe, "-b", str(blend), "--python", str(JOB_SCRIPT), "--", str(job)])


def start(ctx, call: Callable[[str, dict], dict], inst: dict, kind: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from houdini_agent.core.app_tools import bg_jobs
    from houdini_agent.plugins.blender import setup

    refuse = bg_jobs.memory_refusal()
    if refuse:
        return {"success": False, "error": refuse}
    exe = str(inst.get("exe") or "") or str((setup.pick_exe("") or {}).get("exe") or "")
    if not exe or not Path(exe).is_file():
        return {"success": False, "error": "找不到 blender.exe，无法启动后台任务"}
    work = data_path("blender_jobs", time.strftime("%Y%m%d_%H%M%S_") + os.urandom(2).hex())
    work.mkdir(parents=True, exist_ok=True)
    snap = work / "scene.blend"
    r = call("snapshot", {"path": str(snap)})
    if not r.get("success"):
        shutil.rmtree(work, ignore_errors=True)
        return {"success": False, "error": "保存场景副本失败：%s" % r.get("error")}
    blend = str(inst.get("file") or "")
    args = dict(args)
    args.pop("background", None)
    if kind == "render":
        out = args.get("output_dir") or (os.path.dirname(str(args["output"])) if args.get("output") else "")
        if not out:
            out = os.path.join(os.path.dirname(blend), "renders") if blend else str(work / "renders")
        args["output_dir"] = os.path.abspath(out)
        if args.get("output"):
            args.setdefault("name", Path(str(args["output"])).stem)
            args.setdefault("format", Path(str(args["output"])).suffix.lstrip(".") or "png")
        label = "Blender 后台渲染"
    else:
        if not args.get("output_dir"):
            args["output_dir"] = os.path.join(os.path.dirname(blend), "textures") if blend else str(work / "textures")
        args["output_dir"] = os.path.abspath(args["output_dir"])
        label = "Blender 后台烘焙 %s" % args.get("object")
    job_file = work / "job.json"
    job_file.write_text(json.dumps({"kind": kind, "args": args}, ensure_ascii=False), encoding="utf-8")
    want_material = kind == "bake" and args.get("make_material", True)

    def done(j) -> None:
        res_file = Path(str(job_file) + ".result.json")
        try:
            res = json.loads(res_file.read_text(encoding="utf-8"))
        except Exception:
            res = {"success": False, "error": "后台 Blender 没有写出结果（退出码 %s）" % j.returncode}
        lines = ["【后台任务完成】%s（job_id=%s），用时 %.0f 秒。" % (label, j.id, (j.ended or time.time()) - j.started)]
        if res.get("success") and kind == "render":
            outs = res.get("outputs") or []
            lines.append("输出 %d 张：%s" % (len(outs), "\n".join(outs[:20]) + ("\n…" if len(outs) > 20 else "")))
        elif res.get("success"):
            lines.append("贴图：%s" % json.dumps(res.get("textures") or {}, ensure_ascii=False))
            if want_material:
                try:
                    m = call("bake_material", {"object": args["object"], "textures": res.get("textures") or {},
                                               "assign": bool(args.get("assign"))})
                    lines.append(("已在 Blender 里建好材质 %s%s。" % ((m.get("result") or {}).get("material"),
                                                                ("并换到物体上" if args.get("assign") else "")))
                                 if m.get("success") else "建材质失败：%s（贴图已保存，可再用 blender_execute_python 建）"
                                 % m.get("error"))
                except Exception as e:
                    lines.append("建材质失败：%s（Blender 可能已关闭；贴图已保存）" % e)
            for n in res.get("notes") or []:
                lines.append(n)
        else:
            lines.append("失败：%s\n日志尾部：\n%s" % (res.get("error"), j.tail(3000)))
        lines.append("日志：%s" % j.log_path)
        shutil.rmtree(work / "scripts", ignore_errors=True)
        try:
            snap.unlink()
        except OSError:
            pass
        fn = getattr(ctx, "app_enqueue_feedback", None)
        if fn is not None:
            fn("\n".join(lines), label)

    # 用户脚本目录指向空文件夹：不跑用户 startup 里的脚本（别的连接器会在后台进程里开端口）；
    # 偏好设置（GPU 渲染设备等）和 4.2+ 的扩展不受影响，照常加载。
    (work / "scripts").mkdir(exist_ok=True)
    env = dict(os.environ, BLENDER_USER_SCRIPTS=str(work / "scripts"), PYTHONIOENCODING="utf-8")
    job = bg_jobs.manager().start(_cmd(exe, snap, job_file), cwd=str(work), env=env, label=label, on_done=done)
    return {"success": True, "result": {
        "job_id": job.id, "background": True, "output_dir": args["output_dir"],
        "text": "%s 已在后台启动（job_id=%s），用的是当前场景的副本，用户可以继续操作 Blender；之后的改动不影响这次任务。"
                "完成后会自动通知，不用轮询；中途看进度用 get_background_job，停止用 stop_background_job。" % (label, job.id)}}
