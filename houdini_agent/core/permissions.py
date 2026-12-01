# -*- coding: utf-8 -*-
"""统一的工具权限规则表（单一事实源）。

背景：execute_python 硬拦 open(w)/shutil.move/subprocess，而 execute_shell
只拦递归删除/格式化/注册表——同样的"写文件"动作两个执行器语义完全不同
（python 被硬拒、shell 的 `echo x > file` 随便写）。模型无法形成稳定预期。

语义（三层）：
  deny    正则命中即硬拒（错误文本告诉模型改道）
  confirm 记录审计标注（"此操作写文件系统"）并在确认模式下由上层拦截；
          非确认模式放行——模型有据可依地选择 python 还是 shell 完成任务
  allow   其余

两份表合一的原因：模型只需要一套世界观："删除/提权/格式化不能做，
写文件在确认模式下需要批准，其它都能做"。
"""

import re
from typing import Optional

# ─────────────────────────────────────────────
# DENY：跨执行器一致的硬黑名单（含 python/shell 两种形态）
# ─────────────────────────────────────────────
DENY_PATTERNS = [
    # ---- 删除（python 与 shell 形态都在一张表里）----
    (r'\bos\.(remove|rmdir|unlink)\b', "禁止删除文件/目录（os.remove/rmdir/unlink）"),
    (r'\bshutil\.rmtree\b', "禁止递归删除（shutil.rmtree）"),
    (r'\brm\s+.*-[rf]', "禁止递归/强制删除 (rm -r/-f)"),
    (r'\b(Remove-Item|rmdir|rd|del|erase)\s+.*(/s|-Recurse|/q)', "禁止递归/静默删除"),
    # ---- 提权/关机/磁盘/网络/注册表 ----
    (r'\bformat\s+[a-zA-Z]:', "禁止格式化磁盘"),
    (r'\breg\s+(delete|add)\b', "禁止修改注册表"),
    (r'\b(shutdown|reboot)\b', "禁止关机/重启"),
    (r'\b(runas|sudo)\b', "禁止提权"),
    (r'\bnetsh\b', "禁止修改网络配置"),
    (r'\btaskkill\s+/f\b', "禁止强制结束进程"),
    (r'\bdiskpart\b', "禁止 diskpart"),
    (r'%0\|%0', "禁止 fork bomb"),
    (r':\(\)\{.*\}', "禁止 fork bomb"),
    # ---- python 特有：逃逸执行器本身 ----
    (r'\bos\.system\b', "禁止 os.system（用 execute_shell 工具）"),
    (r'\bsubprocess\b', "禁止 subprocess（用 execute_shell 工具）"),
    (r'\b__import__\b', "禁止 __import__ 动态导入"),
    (r'\bhou\.exit\b', "禁止 hou.exit 退出 Houdini"),
    (r'\bhou\.hipFile\.(clear|save|load)\b', "禁止用 hou.hipFile 清空/保存/加载场景"),
    # ---- shell 特有：逃逸执行器本身 ----
    (r'Invoke-Expression', "禁止 Invoke-Expression"),
    (r'\biex\b', "禁止 iex"),
    # ---- python 特有：场景破坏 ----
    (r'\bopen\s*\([^)]*["\'][wWaA+]["\']', "禁止以写入/追加模式打开文件（只允许读取）"),
    (r'\bpathlib\.[A-Za-z]*\.(write_text|write_bytes|unlink)\b', "禁止用 pathlib 写入/删除文件"),
    (r'\.write_text\s*\(|\.write_bytes\s*\(', "禁止用 pathlib 写文件"),
    (r'\bshutil\.(move|copy|copytree)\b', "禁止用 shutil 移动/复制文件"),
]

# ─────────────────────────────────────────────
# CONFIRM：写文件系统（跨执行器一致的"写"语义）
# 命中时返回审计标注文本；确认模式下上层据此拦截。
# ─────────────────────────────────────────────
CONFIRM_PATTERNS = [
    (r'\bopen\s*\([^)]*["\'][wWaA+]["\']', "写文件（python open 写模式）"),
    (r'(>|>>)\s*\S', "写文件（shell 重定向）"),
    (r'\b(mv|move|cp|copy)\s+\S+.*\s+\S+', "移动/复制文件"),
    (r'\b(pip|conda)\s+install\b', "安装包（改动 Python 环境）"),
    (r'\bpathlib\.[A-Za-z]*\.write_(text|bytes)\b', "写文件（pathlib）"),
    (r'(?i)\b(Set-Content|Add-Content|Out-File)\b', "写文件（PowerShell）"),
]


# 被拦截时告诉模型该改用什么（按拦截原因里的关键词匹配）。
# 拦截文本的写法对齐 Claude Code：明确“没有执行”、不要换写法绕过、指出正确的工具、
# 其余不依赖它的工作继续做——否则模型常常在这里停下等用户。
_ALTERNATIVES = (
    (("写入", "写文件", "write_text", "write_bytes", "追加"),
     "写文件请用 write_file（整文件）或 edit_file（局部修改）工具。"),
    (("移动/复制",), "复制/移动文件请用 execute_shell 的 copy / move 命令。"),
    (("删除", "rmtree", "del"), "删除文件不由 Agent 执行：继续其余工作，结束时告诉用户要删除哪些文件、为什么。"),
    (("os.system", "subprocess"), "运行外部命令请用 execute_shell 工具（长任务加 run_in_background=true）。"),
    (("hipFile",), "保存场景用 save_hip；回到之前的场景状态用 list_checkpoints / restore_checkpoint。"),
    (("hou.exit",), "关闭 Houdini 用 close_houdini_instance。"),
    (("__import__",), "直接用普通 import 语句。"),
)


def _denial(msg: str, what: str) -> str:
    alt = ""
    for keys, hint in _ALTERNATIVES:
        if any(k in msg for k in keys):
            alt = hint
            break
    return ("⛔ 安全拦截: %s——%s没有执行。不要换一种写法或换一个工具绕过这条规则。%s"
            "如果还有不依赖这一步的工作，继续做完；确实绕不开时，结束时告诉用户需要他手动做什么。"
            % (msg, what, alt))


def classify_python(code: str) -> Optional[str]:
    """python 代码权限检查：deny 命中返回拦截文本，否则 None。
    execute_python 的定位是“操作 Houdini 场景”：写文件走 write_file/edit_file。"""
    for pattern, msg in DENY_PATTERNS:
        if re.search(pattern, code, re.IGNORECASE):
            return _denial(msg, "这段代码")
    return None


def classify_shell(command: str) -> Optional[str]:
    """shell 命令权限检查：deny 命中返回拦截文本，否则 None（confirm 级
    在非确认模式放行、确认模式下由 CONFIRM_TOOLS 门兜底——execute_shell
    本身在 CONFIRM_TOOLS 里，打开确认模式即覆盖）。"""
    for pattern, msg in DENY_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return _denial(msg, "命令 `%s` " % command[:200])
    return None


def audit_note(kind: str, text: str) -> Optional[str]:
    """confirm 级别的审计标注（写文件/装包等），返回给人看的一句话；
    不拦截，只保证"模型知道、日志里有"。"""
    return "（权限标注: %s — %s）" % (kind, text)


def risk_labels(tool_name: str, args: dict) -> list:
    """给定工具+参数，返回命中的风险标签列表（审计/观测用）。
    execute_python / execute_shell 之外的工具返回空。"""
    labels = []
    text = ""
    if tool_name == "execute_python":
        text = str(args.get("code") or "")
    elif tool_name == "execute_shell":
        text = str(args.get("command") or "")
    else:
        return labels
    for pattern, msg in DENY_PATTERNS + CONFIRM_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            labels.append(msg)
    return labels
