# -*- coding: utf-8 -*-
"""App 侧 Shell 执行 + 后台任务（对齐 Claude Code Bash 的 run_in_background）。

为什么接管 execute_shell：
- 旧实现在 bridge 模式下跑在 Houdini 进程【主线程】里——一条 120s 的命令
  会把 Houdini UI 卡死 120s；且上限 120s 跑不了 hython 渲染/烘缓存/PDG。
- 现在一律在 App 进程的 worker 线程里跑子进程：前台最长 600s；
  run_in_background=true 时立即返回 job_id，输出流式写入日志文件，
  完成后自动作为【后台任务完成】消息投递给 Agent（复用 Meshy 后台通道）。

公共 API（供其它 app_tools 模块使用，例如 houdini_extra.run_rop）：
    manager().start(command, cwd=None, env=None, label="", notify_ctx=None,
                    timeout=None, on_done=None) -> Job
    manager().get(job_id) / list() / stop(job_id)
    job.tail(max_chars) / job.read(offset, limit)
    hython_env(version_hint="") -> (env_dict, hython_path or "")
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from houdini_agent.utils import sysmem
from houdini_agent.utils.app_dirs import data_path
from typing import Callable, Dict, List, Optional

FOREGROUND_MAX = 600
FOREGROUND_DEFAULT = 120
OUTPUT_HEAD = 6000
OUTPUT_TAIL = 14000

# ── 内存保护：后台 hython 烘焙 / 重网格化一次能吃掉近百 GB，把系统可提交内存耗尽后，
#    桌面窗口管理器崩溃、整台电脑卡死只能强制重启（2026-12-03 实际发生过）。所以：
MIN_FREE_GB_TO_START = 8.0       # 系统可提交内存低于它：不启动新的后台任务
MIN_FREE_GB_WHILE_RUNNING = 5.0  # 运行中低于它：终止占内存最多的那个任务（整棵进程树）
JOB_LIMIT_OF_RAM = 0.75          # 每个任务（含子进程）最多提交物理内存的这个比例，超了分配失败
WATCH_INTERVAL = 0.5


def _log_dir() -> Path:
    d = data_path("bg_jobs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            # shell=True 启动、且自成进程组（start_new_session）：整组杀掉，子进程不残留
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def hython_env(version_hint: str = ""):
    """返回 (env, hython_path)。把匹配版本的 $HFS/bin 放到 PATH 最前，
    设置 HFS——让 `hython ...` / `husk ...` / `hbatch` 直接可用。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    hython = ""
    try:
        from houdini_agent.launcher.houdini_discovery import find_houdini_installs
        installs = find_houdini_installs()
    except Exception:
        installs = []
    pick = None
    if version_hint:
        for it in installs:
            if str(it.get("version", "")).startswith(str(version_hint)[:4]):
                pick = it
                break
    if pick is None and installs:
        pick = installs[0]
    if pick:
        hfs = Path(pick["path"])
        bin_dir = hfs / "bin"
        env["HFS"] = str(hfs)
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
        for name in ("hython.exe", "hython"):
            if (bin_dir / name).exists():
                hython = str(bin_dir / name)
                break
    return env, hython


class Job:
    def __init__(self, command: str, cwd: str, label: str, log_path: Path):
        self.id = uuid.uuid4().hex[:8]
        self.command = command
        self.cwd = cwd
        self.label = label or command[:60]
        self.log_path = log_path
        self.started = time.time()
        self.ended: Optional[float] = None
        self.returncode: Optional[int] = None
        self.stopped = False
        self.timed_out = False
        self.proc: Optional[subprocess.Popen] = None
        self.mem: Optional[sysmem.ProcessJob] = None   # 进程树的作业对象：记账、上限、整树终止
        self.oom_note = ""                               # 被内存保护终止时的说明
        self._done = threading.Event()
        self.on_done: List[Callable[["Job"], None]] = []

    @property
    def running(self) -> bool:
        return not self._done.is_set()

    def wait(self, timeout=None) -> bool:
        return self._done.wait(timeout)

    def status(self) -> str:
        if self.running:
            return "running"
        if self.oom_note:
            return "oom"
        if self.stopped:
            return "stopped"
        if self.timed_out:
            return "timeout"
        return "ok" if self.returncode == 0 else "failed"

    def read_all(self) -> str:
        try:
            raw = self.log_path.read_bytes()
        except Exception:
            return ""
        return _decode(raw)

    def tail(self, max_chars: int = OUTPUT_TAIL) -> str:
        text = self.read_all()
        return text if len(text) <= max_chars else "…(前 %d 字符省略)\n" % (len(text) - max_chars) + text[-max_chars:]

    def summary(self) -> Dict:
        return {
            "job_id": self.id, "label": self.label, "status": self.status(),
            "returncode": self.returncode, "command": self.command[:300],
            "elapsed_s": round((self.ended or time.time()) - self.started, 1),
            "log": str(self.log_path), "note": self.oom_note,
        }

    def memory_gb(self) -> Optional[float]:
        b = self.mem.memory() if self.mem else None
        return b / sysmem.GB if b is not None else None

    def kill(self) -> None:
        """整棵进程树终止：先用作业对象，再兜底 taskkill（作业对象建立前就派生的子进程）。"""
        if self.mem is not None:
            self.mem.terminate()
        if self.proc is not None:
            _kill_tree(self.proc)


def memory_refusal() -> Optional[str]:
    """系统内存快用光时拒绝启动后台任务的说明；够用时返回 None。"""
    free = sysmem.free_commit_gb()
    if free is not None and free < MIN_FREE_GB_TO_START:
        return ("系统内存快用光了（可提交内存只剩 %.1f GB），没有启动后台任务，免得把电脑卡死。"
                "先请用户关掉不用的程序（或等别的后台任务结束），再把任务拆小（分块、降分辨率、少帧数）重试。" % free)
    return None


class JobManager:
    def __init__(self):
        self._jobs: Dict[str, Job] = {}
        self._lock = threading.Lock()
        self._listeners: List[Callable[[], None]] = []
        self._watch: Optional[threading.Thread] = None

    def subscribe(self, fn: Callable[[], None]) -> None:
        """任务开始 / 结束 / 被停止时回调（界面的任务列表据此刷新）。"""
        self._listeners.append(fn)

    def _changed(self) -> None:
        for fn in list(self._listeners):
            try:
                fn()
            except Exception as e:
                print("[bg_jobs] listener 失败:", e)

    def start(self, command: str, cwd: Optional[str] = None, env: Optional[dict] = None,
              label: str = "", timeout: Optional[float] = None,
              on_done: Optional[Callable[[Job], None]] = None) -> Job:
        cwd = cwd or str(Path.home())
        log_path = _log_dir() / ("%s_%s.log" % (time.strftime("%Y%m%d_%H%M%S"), uuid.uuid4().hex[:6]))
        job = Job(command, cwd, label, log_path)
        if on_done:
            job.on_done.append(on_done)
        kw = dict(shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd,
                  env=env or {**os.environ, "PYTHONIOENCODING": "utf-8"},
                  stdin=subprocess.DEVNULL)
        if sys.platform == "win32":
            kw["creationflags"] = (subprocess.CREATE_NO_WINDOW
                                   | subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            kw["start_new_session"] = True
        job.proc = subprocess.Popen(command, **kw)
        ram = sysmem.total_phys_gb()
        job.mem = sysmem.ProcessJob(limit_gb=ram * JOB_LIMIT_OF_RAM if ram else None)
        job.mem.assign(job.proc)
        with self._lock:
            self._jobs[job.id] = job
            # 只保留最近 50 个已结束任务
            done = [j for j in self._jobs.values() if not j.running]
            for j in sorted(done, key=lambda j: j.started)[:-50]:
                self._jobs.pop(j.id, None)
        threading.Thread(target=self._pump, args=(job, timeout), daemon=True).start()
        self._ensure_watch()
        self._changed()
        return job

    def _ensure_watch(self) -> None:
        with self._lock:
            if self._watch is not None and self._watch.is_alive():
                return
            self._watch = threading.Thread(target=self._watch_memory, daemon=True)
            self._watch.start()

    def _watch_memory(self) -> None:
        """有任务在跑时盯着系统可提交内存；见底就终止占得最多的任务，让出内存给系统和交互程序。"""
        while True:
            running = [j for j in self.list() if j.running]
            if not running:
                return
            free = sysmem.free_commit_gb()
            if free is not None and free < MIN_FREE_GB_WHILE_RUNNING:
                self.check_memory(free, running)
                time.sleep(2.0)       # 等被终止的进程把内存还回来
            time.sleep(WATCH_INTERVAL)

    def check_memory(self, free_gb: float, running: List[Job]) -> Optional[Job]:
        sized = [(j.memory_gb() or 0.0, j) for j in running if not j.oom_note]
        if not sized:
            return None
        used, victim = max(sized, key=lambda x: x[0])
        victim.oom_note = ("[内存保护] 系统可提交内存只剩 %.1f GB，这个任务占了 %.1f GB，已终止整棵进程树，免得电脑卡死。"
                           "把任务拆小（分块、降分辨率、少帧数）或关掉别的大程序后再跑。" % (free_gb, used))
        victim.stopped = True
        victim.kill()
        return victim

    def _pump(self, job: Job, timeout: Optional[float]):
        deadline = (time.time() + timeout) if timeout else None
        proc = job.proc

        def _watchdog():
            while proc.poll() is None:
                if deadline and time.time() > deadline:
                    job.timed_out = True
                    job.kill()
                    return
                if job.stopped:
                    job.kill()
                    return
                time.sleep(0.3)
        threading.Thread(target=_watchdog, daemon=True).start()
        try:
            with open(job.log_path, "wb") as f:
                for chunk in iter(lambda: proc.stdout.read1(4096) if hasattr(proc.stdout, "read1")
                                  else proc.stdout.read(4096), b""):
                    f.write(chunk)
                    f.flush()
        except Exception as e:
            try:
                with open(job.log_path, "ab") as f:
                    f.write(("\n[读取输出失败: %s]\n" % e).encode("utf-8"))
            except Exception:
                pass
        try:
            job.returncode = proc.wait(timeout=10)
        except Exception:
            job.returncode = proc.poll()
        if job.oom_note:
            try:
                with open(job.log_path, "ab") as f:
                    f.write(("\n%s\n" % job.oom_note).encode("utf-8"))
            except Exception:
                pass
        if job.mem is not None:
            job.mem.close()
        job.ended = time.time()
        job._done.set()
        for cb in list(job.on_done):
            try:
                cb(job)
            except Exception as e:
                print("[bg_jobs] on_done 回调失败:", e)
        self._changed()

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(str(job_id or "").strip())

    def list(self) -> List[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.started, reverse=True)

    def stop(self, job_id: str) -> bool:
        job = self.get(job_id)
        if job is None or not job.running:
            return False
        job.stopped = True
        job.kill()
        return True


_MANAGER: Optional[JobManager] = None


def manager() -> JobManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = JobManager()
    return _MANAGER


def _decode(raw: bytes) -> str:
    """子进程输出解码：优先 UTF-8；失败回退系统代码页（cmd 内建命令输出 GBK）。"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        enc = "mbcs" if sys.platform == "win32" else "latin-1"
        try:
            return raw.decode(enc, errors="replace")
        except Exception:
            return raw.decode("utf-8", errors="replace")


def _clip_output(text: str, log_path: Path) -> str:
    if len(text) <= OUTPUT_HEAD + OUTPUT_TAIL:
        return text
    return (text[:OUTPUT_HEAD] + "\n\n…(中间省略 %d 字符；完整输出见日志 %s，可用 read_file / grep_files 查看)…\n\n"
            % (len(text) - OUTPUT_HEAD - OUTPUT_TAIL, log_path) + text[-OUTPUT_TAIL:])


def notify_on_done(ctx, job: Job, hint: str = "") -> None:
    """任务结束 → 【后台任务完成】消息投递给 Agent。"""
    def _cb(j: Job):
        st = j.status()
        text = ("【后台任务完成】%s（job_id=%s）状态: %s，退出码 %s，耗时 %.0fs\n日志: %s\n--- 输出尾部 ---\n%s"
                % (j.label, j.id, st, j.returncode, (j.ended or time.time()) - j.started,
                   j.log_path, j.tail(4000)))
        if j.oom_note:
            text += "\n" + j.oom_note
        elif hint:
            text += "\n" + hint
        fn = getattr(ctx, "app_enqueue_feedback", None)
        if fn is not None:
            fn(text, j.label)
    job.on_done.append(_cb)
    if not job.running:   # 极快结束的竞态：回调已错过
        _cb(job)


# ─────────────────────────── 工具层 ───────────────────────────

TOOLS = [
    {"type": "function", "function": {
        "name": "get_background_job",
        "description": "查看后台任务（execute_shell run_in_background / run_rop 启动的）的状态与输出。"
                       "不传 job_id 列出全部任务。任务完成时系统会自动通知你，不要轮询——"
                       "只在需要中途查看进度时调用。",
        "parameters": {"type": "object", "properties": {
            "job_id": {"type": "string", "description": "任务 ID；省略则列出全部"},
            "tail_chars": {"type": "integer", "description": "返回输出尾部字符数，默认 6000"},
        }, "required": []}}},
    {"type": "function", "function": {
        "name": "stop_background_job",
        "description": "终止一个正在运行的后台任务（连同子进程树）。",
        "parameters": {"type": "object", "properties": {
            "job_id": {"type": "string", "description": "任务 ID"},
        }, "required": ["job_id"]}}},
]
READONLY = {"get_background_job"}
CONFIRM = {"stop_background_job"}
DEFERRED: set = set()


def _default_cwd(ctx) -> str:
    hip = ""
    fn = getattr(ctx, "app_active_hip", None)
    if fn is not None:
        try:
            hip = fn() or ""
        except Exception:
            hip = ""
    if hip and os.path.isdir(os.path.dirname(hip)):
        return os.path.dirname(hip)
    return str(Path.home())


def _shell_env(ctx):
    ver = ""
    fn = getattr(ctx, "app_active_instance", None)
    if fn is not None:
        try:
            ver = str((fn() or {}).get("houdini") or "")
        except Exception:
            ver = ""
    env, _ = hython_env(ver)
    hip = ""
    try:
        hip = ctx.app_active_hip() or ""
    except Exception:
        pass
    if hip:
        env["HIP"] = os.path.dirname(hip)
        env["HIPFILE"] = hip
        env["HIPNAME"] = os.path.splitext(os.path.basename(hip))[0]
    return env


def _execute_shell(ctx, kw: dict) -> dict:
    command = str(kw.get("command") or "").strip()
    if not command:
        return {"success": False, "error": "缺少 command 参数"}
    try:
        from houdini_agent.core.permissions import classify_shell
        deny = classify_shell(command)
    except Exception:
        deny = None
    if deny:
        return {"success": False, "error": deny}
    cwd = str(kw.get("cwd") or "").strip() or _default_cwd(ctx)
    if not os.path.isdir(cwd):
        return {"success": False, "error": "工作目录不存在: %s" % cwd}
    env = _shell_env(ctx)
    background = bool(kw.get("run_in_background"))
    label = str(kw.get("description") or "").strip() or command[:60]

    if background:
        refusal = memory_refusal()
        if refusal:
            return {"success": False, "error": refusal}
        job = manager().start(command, cwd=cwd, env=env, label=label)
        notify_on_done(ctx, job)
        return {"success": True, "result":
                "已在后台启动 job_id=%s（%s）。完成后系统会自动把结果发给你，期间可以继续做别的事；"
                "需要中途看进度用 get_background_job(job_id=\"%s\")。日志: %s"
                % (job.id, label, job.id, job.log_path), "job_id": job.id}

    try:
        timeout = int(kw.get("timeout") or FOREGROUND_DEFAULT)
    except Exception:
        timeout = FOREGROUND_DEFAULT
    timeout = max(1, min(timeout, FOREGROUND_MAX))
    # 对齐 Claude Code：前台最多等 timeout 秒；还没跑完就转为后台任务继续跑（不杀进程），
    # 完成后自动通知 Agent。长任务是常态，不该被当成失败。
    job = manager().start(command, cwd=cwd, env=env, label=label)
    deadline = time.time() + timeout
    while not job.wait(0.3):
        stop = getattr(ctx, "app_stop_requested", None)
        if stop is not None and stop():
            manager().stop(job.id)
            job.wait(5)
            return {"success": False, "error": "用户停止了命令（已终止进程树）"}
        if time.time() >= deadline:
            notify_on_done(ctx, job)
            so_far = _clip_output(job.read_all().rstrip(), job.log_path)
            return {"success": True, "job_id": job.id, "result":
                    "命令运行超过 %ds，已转为后台任务继续执行 job_id=%s（%s）。完成后系统会自动把结果发给你，"
                    "期间可以继续做别的事，不要轮询；需要中途看进度用 get_background_job(job_id=\"%s\")。日志: %s"
                    "\n--- 目前的输出 ---\n%s" % (timeout, job.id, label, job.id, job.log_path, so_far[-3000:])}
    out = _clip_output(job.read_all().rstrip(), job.log_path)
    elapsed = (job.ended or time.time()) - job.started
    footer = "\n[退出码: %s, 耗时: %.2fs]" % (job.returncode, elapsed)
    if job.returncode == 1 and not out.strip() and _NO_MATCH_CMD.search(command):
        # grep / findstr / Select-String 等没找到时退出码是 1：这是正常结果，不是失败
        return {"success": True, "result": ("（没有匹配的内容）" + footer).strip()}
    res = {"success": job.returncode == 0, "result": (out + footer).strip()}
    if job.returncode != 0:
        res["error"] = (out[-4000:] + footer).strip()
    return res


_NO_MATCH_CMD = re.compile(r"\b(findstr|grep|egrep|fgrep|rg|select-string|sls)\b", re.I)


def handle(ctx, name: str, kw: dict):
    if name == "execute_shell":
        return _execute_shell(ctx, kw)
    if name == "get_background_job":
        jid = str(kw.get("job_id") or "").strip()
        if not jid:
            jobs = manager().list()
            if not jobs:
                return {"success": True, "result": "没有后台任务。"}
            lines = ["%s  %-8s %6.0fs  %s" % (j.id, j.status(),
                                              (j.ended or time.time()) - j.started, j.label)
                     for j in jobs]
            return {"success": True, "result": "\n".join(lines)}
        job = manager().get(jid)
        if job is None:
            return {"success": False, "error": "找不到任务 %s" % jid}
        n = int(kw.get("tail_chars") or 6000)
        s = job.summary()
        head = "job %s · %s · 退出码 %s · %.0fs\n日志: %s\n--- 输出尾部 ---\n" % (
            s["job_id"], s["status"], s["returncode"], s["elapsed_s"], s["log"])
        return {"success": True, "result": head + job.tail(max(500, min(n, 30000)))}
    if name == "stop_background_job":
        jid = str(kw.get("job_id") or "")
        ok = manager().stop(jid)
        return ({"success": True, "result": "已终止任务 %s" % jid} if ok else
                {"success": False, "error": "任务 %s 不存在或已结束" % jid})
    return None
