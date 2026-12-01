# -*- coding: utf-8 -*-
"""统一权限规则表：python/shell 跨执行器一致的 deny 语义。"""

from houdini_agent.core.permissions import (
    DENY_PATTERNS, CONFIRM_PATTERNS, classify_python, classify_shell, risk_labels,
)


def test_python_deny_unchanged():
    # 原有 python 拦截语义全部保留
    for code in [
        "os.remove('x')",
        "shutil.rmtree('dir')",
        "open('f.txt', 'w')",
        "open('f.txt', encoding='utf-8', mode='a')",
        "pathlib.Path('x').write_text('y')",
        "shutil.move('a', 'b')",
        "os.system('dir')",
        "subprocess.run('dir')",
        "__import__('os')",
        "hou.exit()",
        "hou.hipFile.save('x.hip')",
    ]:
        assert classify_python(code), "should deny: %s" % code


def test_shell_deny():
    for cmd in [
        "rm -r /tmp/x",
        "Remove-Item C:\\x -Recurse",
        "del /s C:\\x",
        "format C:",
        "reg add HKLM\\x",
        "shutdown /s",
        "sudo apt install",
        "netsh wlan stop",
        "taskkill /f /IM houdini.exe",
        "diskpart",
        "Invoke-Expression 'x'",
        "iex 'x'",
    ]:
        assert classify_shell(cmd), "should deny: %s" % cmd


def test_python_shell_parity():
    """同一危险动作在两个执行器都被 deny（此前 python 拦、shell 放行的矛盾）。"""
    # 提权 / 关机 / 格式化 —— python 里通过 os.system 已被拦；shell 直接拦
    assert classify_shell("shutdown /s")
    # python open(w) 硬拦不变；shell 重定向属于 confirm 级（不 deny 但有标注）
    assert classify_python("open('x', 'w')")
    assert classify_shell("echo hi > out.txt") is None  # 非确认模式放行
    labels = risk_labels("execute_shell", {"command": "echo hi > out.txt"})
    assert labels and any("写文件" in l for l in labels)


def test_safe_calls_pass():
    assert classify_python("hou.node('/obj/box1').parm('tx').set(1.0)") is None
    assert classify_python("import json, os\nprint(os.getcwd())") is None
    assert classify_shell("pip list") is None
    assert classify_shell("git status") is None
    assert classify_shell("hython scene.hip") is None


def test_risk_labels_both_tools():
    assert risk_labels("get_scene_summary", {}) == []
    assert any("subprocess" in l for l in
               risk_labels("execute_python", {"code": "import subprocess"}))
    assert any("安装包" in l for l in
               risk_labels("execute_shell", {"command": "pip install numpy"}))


def test_no_regression_existing_patterns_covered():
    """旧 client._DANGEROUS_PATTERNS / _SHELL_DANGEROUS_PATTERNS 的每条语义
    都被统一表覆盖（防止统一时静默丢规则）。"""
    import re
    # 旧 python 表的每条 pattern 仍在统一表里能拦到对应样本
    old_py = [
        ("os.remove('x')",), ("os.rmdir('x')",), ("shutil.rmtree('d')",),
        ("os.system('x')",), ("subprocess.run('x')",), ("__import__('x')",),
        ("open('f', 'w')",), ("os.unlink('f')",),
        ("pathlib.Path.write_text(p, 'x')",),
        ("shutil.move('a','b')",), ("hou.exit()",),
        ("hou.hipFile.clear()",), ("hou.hipFile.save('x')",),
        ("hou.hipFile.load('x')",),
    ]
    for (code,) in old_py:
        assert classify_python(code), "regression: %s" % code
    old_sh = [
        "rm -r x", "rm -f x", "rmdir /s x", "del /s x", "del /q x", "rd /s x",
        "format C:", "reg delete x", "reg add x", "shutdown", "reboot",
        "runas x", "sudo x", "netsh x", "taskkill /f x",
        "Remove-Item x -Recurse", "Invoke-Expression x", "iex x",
        "diskpart", "%0|%0",
    ]
    for cmd in old_sh:
        assert classify_shell(cmd), "regression: %s" % cmd
