# SPDX-License-Identifier: GPL-3.0-or-later
# Houdini Agent background job for Blender: run as
#   blender -b <scene copy>.blend --python houdini_agent_job.py -- <job.json>
# It reuses the bridge's render / bake code on the scene copy (the user's open Blender keeps working) and writes
# <job.json>.result.json with what it produced. Progress lines go to stdout.

import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import traceback

job_path = sys.argv[sys.argv.index("--") + 1]
with open(job_path, encoding="utf-8") as f:
    JOB = json.load(f)

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("houdini_agent_bridge", os.path.join(here, "houdini_agent_bridge.py"))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def say(msg):
    print("[houdini-agent] %s" % msg, flush=True)


def file_label(cam):
    """相机名能直接当文件名就原样用（含中文）；有字符要替换时补原名的短哈希，不同相机不会写进同一个文件。"""
    name = re.sub(r"[^\w.-]+", "_", cam)
    return name if name == cam else "%s_%s" % (name, hashlib.sha1(cam.encode("utf-8")).hexdigest()[:6])


def render():
    a = JOB["args"]
    import bpy
    sc = bpy.context.scene
    cams = list(dict.fromkeys(a.get("cameras") or [a.get("camera") or (sc.camera.name if sc.camera else None)]))
    if cams == [None]:
        raise RuntimeError("场景没有活动相机，也没给 camera / cameras")
    if a.get("frames"):
        f0, f1 = int(a["frames"][0]), int(a["frames"][1])
        step = max(1, int(a.get("frame_step") or 1))
        frames = list(range(f0, f1 + 1, step))
    else:
        frames = [int(a["frame"]) if a.get("frame") is not None else sc.frame_current]
    ext = str(a.get("format") or "png").lower().lstrip(".")
    folder = a["output_dir"]
    os.makedirs(folder, exist_ok=True)
    outputs = []
    total = len(cams) * len(frames)
    n = 0
    t0 = time.time()
    for cam in cams:
        for fr in frames:
            n += 1
            name = "%s_%04d.%s" % (file_label(cam), fr, ext) if len(cams) > 1 or len(frames) > 1 \
                else "%s.%s" % (a.get("name") or "render", ext)
            args = {k: a[k] for k in ("engine", "samples", "resolution", "resolution_percentage") if a.get(k)}
            args.update(camera=cam, frame=fr, output=os.path.join(folder, name))
            res = bridge.t_render(args)
            outputs.append(res["result"]["path"])
            eta = (time.time() - t0) / n * (total - n)
            say("渲染 %d/%d：%s（剩余约 %.0f 秒）" % (n, total, outputs[-1], eta))
    return {"outputs": outputs, "frames": len(frames), "cameras": cams}


def bake():
    a = dict(JOB["args"], make_material=False)
    say("开始烘焙 %s：%s" % (a.get("object"), ", ".join(a.get("channels") or [])))
    res = bridge.t_bake(a)
    say("烘焙完成")
    return res["result"]


def main():
    out = {"kind": JOB["kind"], "success": True}
    try:
        out.update(render() if JOB["kind"] == "render" else bake())
    except Exception as e:
        out = {"kind": JOB["kind"], "success": False, "error": "%s: %s" % (type(e).__name__, e)}
        traceback.print_exc()
    with open(job_path + ".result.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    say("结果：%s" % json.dumps(out, ensure_ascii=False)[:2000])


main()
