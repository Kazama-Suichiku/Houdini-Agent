# -*- coding: utf-8 -*-
"""
Skill 注册表 & 加载器

Skill 是预定义的 Python 代码片段，在 Houdini 环境中执行。
每个 skill 文件放在 skills/ 目录下，包含:
  - SKILL_INFO: dict  (name, description, parameters)
  - run(**kwargs) -> dict  入口函数

★ v1.3.5+：Skill 自动注册到 ToolRegistry，可作为独立工具暴露给 AI。
★ 支持用户自定义 Skill 目录（config/houdini_ai.ini → [skills] user_skill_dir）
"""

import os
import importlib
import traceback
from typing import Dict, Any, Optional, List
from pathlib import Path


# 全局注册表：skill_name -> module 或 SKILLMD 记录
# - .py skills: module（有 SKILL_INFO + run）
# - SKILL.md skills: {"frontmatter": {...}, "body": str, "dir": Path}（Agent Skills
#   开放标准格式，agentskills.io；文件夹 + SKILL.md + scripts/ + references/）
_registry: Dict[str, Any] = {}
_loaded = False


# ---------------- Agent Skills 开放标准（SKILL.md 文件夹）支持 ----------------
# 规范: https://agentskills.io/specification
#   - 文件夹内 SKILL.md：YAML frontmatter（name/description 必填；license/
#     compatibility/metadata/allowed-tools 可选）+ Markdown 指令正文
#   - 可选 scripts/、references/、assets/
#   - 渐进披露：启动只看 name+description，激活才读正文，资源按需
_SKILLMD_FRONTMATTER_FIELDS = {"name", "description", "license",
                               "compatibility", "metadata", "allowed-tools"}


def _parse_skill_md(path: Path):
    """解析 SKILL.md：返回 (frontmatter dict, body str)；无效返回 (None, 原因)。"""
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as e:
        return None, "读取失败: %s" % e
    if not text.startswith("---"):
        return None, "缺少 YAML frontmatter"
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, "frontmatter 未闭合"
    fm_text = parts[1]
    body = parts[2].strip()
    fm = {}
    try:
        import yaml
        fm = yaml.safe_load(fm_text) or {}
    except ImportError:
        # 无 pyyaml：极简 fallback 解析（key: value / 缩进两格的子键）
        cur = None
        for line in fm_text.splitlines():
            if not line.strip() or line.strip().startswith("#"):
                continue
            if line[:2] == "  " and cur is not None and ":" in line:
                k, _, v = line.strip().partition(":")
                fm.setdefault(cur, {})[k.strip()] = v.strip().strip('"').strip("'")
            elif ":" in line:
                k, _, v = line.partition(":")
                cur = k.strip()
                fm[cur] = v.strip().strip('"').strip("'")
    except Exception as e:
        return None, "frontmatter YAML 解析失败: %s" % e
    if not isinstance(fm, dict):
        return None, "frontmatter 不是映射"
    return {"frontmatter": fm, "body": body}, None


def _validate_skill_md(name, fm):
    """按规范校验；返回错误字符串列表（空=通过）。"""
    errs = []
    fm_name = str(fm.get("name") or "")
    if not fm_name:
        errs.append("缺少 name")
    elif (len(fm_name) > 64 or fm_name != fm_name.lower()
          or fm_name != fm_name.replace("_", "-")
          or fm_name.startswith("-") or fm_name.endswith("-")
          or "--" in fm_name):
        errs.append("name 违规（≤64、小写字母/数字/连字符、不以-开头结尾、无--）: %r" % fm_name)
    if fm_name and fm_name != name:
        errs.append("name (%r) 必须与目录名 (%r) 一致" % (fm_name, name))
    desc = str(fm.get("description") or "")
    if not desc:
        errs.append("缺少 description")
    elif len(desc) > 1024:
        errs.append("description 超过 1024 字符")
    comp = fm.get("compatibility")
    if comp is not None and len(str(comp)) > 500:
        errs.append("compatibility 超过 500 字符")
    for k in fm:
        if k not in _SKILLMD_FRONTMATTER_FIELDS:
            # 规范外字段：规范说客户端可经 metadata 扩展——直接塞 frontmatter
            # 的外来字段在 Claude Code 之外的实现里会破坏兼容性，提示但不拒绝
            errs.append("非规范字段 %r（应放进 metadata）" % k)
    return errs


# ---------------- Houdini 版本感知（skill 按版本拆分） ----------------
# skill 名可以带 -houdini-<ver> 后缀（如 labs-nodes-houdini-21-5 → H21.5；
# SKILL.md name 规范只许小写字母/数字/连字符，小数点写作连字符）。
# 只注册与当前 Houdini 大版本匹配的 skill；无版本后缀的 skill 恒注册。
# frontmatter metadata.version_houdini 是可读的规范写法（如 "21.5"），
# 名字后缀是兼容写法——两者都识别，metadata 优先。

def detect_houdini_version():
    """当前 Houdini 版本 (major, minor)；无 hou 环境返回 None。"""
    try:
        import hou  # type: ignore
        ver = hou.applicationVersion()   # (major, minor, build)
        return (int(ver[0]), int(ver[1]))
    except Exception:
        pass
    # 应用侧（非 Houdini 进程）：1) 环境变量  2) 已知 Houdini 实例的版本字符串
    import os
    v = os.environ.get("HOUDINI_AGENT_HOU_VERSION", "")
    if not v:
        try:
            from houdini_agent.ui_qml.controller_shared import _KNOWN_HOU_VERSION
            v = str(_KNOWN_HOU_VERSION or "")
        except Exception:
            v = ""
    try:
        parts = v.split(".")
        if len(parts) >= 2:
            return (int(parts[0]), int(parts[1]))
    except (ValueError, TypeError):
        pass
    return None


def _skill_version_tag(fm, name):
    """返回该 skill 声明的 Houdini 版本 (major, minor)，无版本声明返回 None。"""
    md = fm.get("metadata") or {}
    if isinstance(md, dict):
        v = str(md.get("version_houdini") or "").strip().rstrip("+")
        if v:
            try:
                p = v.split(".")
                return (int(p[0]), int(p[1]) if len(p) > 1 else 0)
            except (ValueError, IndexError):
                pass
    # 兼容：name 后缀 -houdini-21-5 / -houdini-22 / -houdini-20-plus
    marker = "-houdini-"
    if marker in name:
        tail = name.rsplit(marker, 1)[-1]
        tail = tail[:-5] if tail.endswith("-plus") else tail
        parts = tail.split("-")
        try:
            if len(parts) >= 2:
                return (int(parts[0]), int(parts[1]))
            if len(parts) == 1:
                return (int(parts[0]), 0)
        except (ValueError, IndexError):
            pass
    return None


def _skill_matches_version(fm, name):
    """版本过滤：无版本声明 → True。
    声明规则（metadata.version_houdini 或 -houdini-<ver> 名字后缀）：
    - "21"   → 只匹配 major 21（任意 minor）——文档向下兼容
    - "21.5" → 只匹配 21.5 精确版本
    - "20+"  → major ≥ 20（跨版本稳定的主题用这个）
    检测不到当前版本（如纯 app 侧测试）→ 不过滤。"""
    want = _skill_version_tag(fm, name)
    if want is None:
        return True
    have = detect_houdini_version()
    if have is None:
        return True
    if _skill_version_open_ended(fm, name):
        return have[0] >= want[0]
    if _skill_version_exact_minor(fm, name):
        return want == have
    return want[0] == have[0]


def _skill_version_open_ended(fm, name):
    """声明是否为开区间（"20+"）——名字后缀形式 -houdini-20-plus；metadata
    形式 version_houdini: "20+"。"""
    md = fm.get("metadata") or {}
    if isinstance(md, dict):
        if str(md.get("version_houdini") or "").strip().endswith("+"):
            return True
    marker = "-houdini-"
    if marker in name:
        tail = name.rsplit(marker, 1)[-1]
        if tail.endswith("-plus"):
            return True
    return False


def _skill_version_exact_minor(fm, name):
    """声明是否为精确 minor（如 21.5）——两段且 minor 非 0。"""
    md = fm.get("metadata") or {}
    if isinstance(md, dict):
        v = str(md.get("version_houdini") or "").strip()
        if v and "." in v:
            parts = v.split(".")
            try:
                if len(parts) == 2 and int(parts[1]) != 0:
                    return True
            except ValueError:
                pass
    marker = "-houdini-"
    if marker in name:
        tail = name.rsplit(marker, 1)[-1]
        parts = tail.split("-")
        if len(parts) == 2:
            try:
                return int(parts[1]) != 0
            except ValueError:
                pass
    return False


def _load_skillmd_from_dir(skill_dir: Path, prefix: str = "", source: str = "builtin",
                           skip_existing: bool = False):
    """扫描目录下的一级子文件夹，加载其中符合开放标准的 SKILL.md。
    skip_existing=True：同名 skill 已注册（内置优先）时跳过并告警。"""
    if not skill_dir.is_dir():
        return
    for d in sorted(skill_dir.iterdir()):
        if not d.is_dir() or d.name.startswith(("_", ".")):
            continue
        md = d / "SKILL.md"
        if not md.is_file():
            continue
        rec, err = _parse_skill_md(md)
        if rec is None:
            print(f"[Skills] 跳过 {d.name}: {err}")
            continue
        name = d.name
        fm = rec["frontmatter"]
        errs = _validate_skill_md(name, fm)
        if errs:
            print(f"[Skills] SKILL.md 校验失败 {d.name}: " + "; ".join(errs[:3]))
            continue
        # Houdini 版本过滤：版本化 skill（metadata.version_houdini 或
        # -houdini-<ver> 名字后缀）只在匹配的 Houdini 大版本注册
        if not _skill_matches_version(fm, name):
            print(f"[Skills] 跳过 {d.name}: 目标 Houdini 版本 "
                  f"{_skill_version_tag(fm, name)} 与当前环境不符")
            continue
        reg_name = f"{prefix}{name}" if prefix else name
        if skip_existing and reg_name in _registry:
            print(f"[Skills] 警告: 用户 skill {reg_name!r} 与已注册（内置）skill 同名，"
                  f"已跳过: {d}")
            continue
        rec["dir"] = d
        rec["name"] = reg_name
        rec["source"] = source
        _registry[reg_name] = rec


def _skillmd_to_schema(name, fm):
    """SKILL.md skill 注册为单参数加载工具（渐进披露）：
    agent 先从系统提示的 name+description 索引里知道它存在，
    调用本工具才把指令正文/参考文件清单拿进上下文。"""
    return {
        "type": "function",
        "function": {
            "name": f"skill:{name}",
            "description": str(fm.get("description") or name)[:1024],
            "parameters": {
                "type": "object",
                "properties": {
                    "resource": {
                        "type": "string",
                        "description": (
                            "留空 = 返回 SKILL.md 指令正文；或给相对路径读取"
                            " references/ 或 scripts/ 下的具体文件内容"
                        ),
                    },
                },
                "required": [],
            },
        },
    }


def _run_skillmd(name, rec, resource=""):
    """执行 SKILL.md skill：返回指令正文或指定资源文件内容（渐进披露）。"""
    import os
    base = rec.get("dir")
    if base is None:
        return {"error": "skill 目录丢失"}
    resource = str(resource or "").strip()
    if not resource:
        body = rec.get("body") or ""
        listing = []
        for sub in ("references", "scripts", "assets"):
            sd = base / sub
            if sd.is_dir():
                for f in sorted(sd.rglob("*")):
                    if f.is_file():
                        listing.append("%s/%s" % (sub, f.relative_to(sd).as_posix()))
        out = body
        if listing:
            out += ("\n\n## 可用资源（用 resource 参数按需读取）\n"
                    + "\n".join("- %s" % x for x in listing))
        return {"success": True, "result": out[:20000]}
    # 安全读取：只允许 skill 目录内、一层相对路径；
    # 跨 skill 共享资源用 "@<skill-name>/..." 显式语法（如版本索引集中在
    # labs-nodes，各 labs 功能 skill 共享它的 references，不物理复制 5 份）。
    if resource.startswith("@"):
        ref_skill = resource[1:].split("/", 1)[0]
        ref_rec = _registry.get(ref_skill)
        if ref_rec is None or ref_rec.get("dir") is None:
            return {"success": False, "error": "引用的 skill 不存在: %s" % ref_skill}
        base = ref_rec["dir"]
        resource = resource[1:].split("/", 1)[1] if "/" in resource[1:] else ""
    target = (base / resource).resolve()
    try:
        target.relative_to(base.resolve())
    except Exception:
        return {"success": False, "error": "resource 必须是 skill 目录内的相对路径"}
    if not target.is_file():
        return {"success": False, "error": "资源不存在: %s" % resource}
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        return {"success": True, "result": text[:20000]}
    except Exception as e:
        return {"success": False, "error": "读取失败: %s" % e}



def _get_user_skill_dir() -> Optional[Path]:
    """从 config/houdini_ai.ini 读取用户自定义 Skill 目录"""
    try:
        import configparser
        config_dir = Path(__file__).resolve().parent.parent.parent / "config"
        ini_path = config_dir / "houdini_ai.ini"
        if not ini_path.exists():
            return None
        cfg = configparser.ConfigParser()
        cfg.read(str(ini_path), encoding='utf-8')
        user_dir = cfg.get("skills", "user_skill_dir", fallback="").strip()
        if user_dir:
            p = Path(user_dir)
            if p.is_dir():
                return p
            else:
                print(f"[Skills] 用户 Skill 目录不存在: {user_dir}")
    except Exception:
        pass
    return None



def get_user_skill_root(create: bool = False) -> Path:
    """标准用户 skill 根目录：%LOCALAPPDATA%/HoudiniAgent/skills
    （无 LOCALAPPDATA 时 ~/.houdini_agent/skills）。create_skill 写到这里。
    环境变量 HOUDINI_AGENT_USER_SKILLS 可覆盖（测试/便携部署用）。"""
    override = os.environ.get("HOUDINI_AGENT_USER_SKILLS", "").strip()
    if override:
        root = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA", "").strip()
        root = (Path(base) / "HoudiniAgent" / "skills") if base             else (Path.home() / ".houdini_agent" / "skills")
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def _load_all():
    """扫描 skills/ 目录（内置 + 用户），加载所有 SKILL.md 文件夹
    （Agent Skills 开放标准：frontmatter + Markdown 指令 + scripts/references）。"""

    global _registry, _loaded
    if _loaded:
        return

    # 1. 内置 skill 目录（SKILL.md 文件夹，Agent Skills 开放标准）
    builtin_dir = Path(__file__).parent
    _load_skillmd_from_dir(builtin_dir)

    # 2. 标准用户 skill 根目录（create_skill 写入处）——同名时内置优先
    try:
        _load_skillmd_from_dir(get_user_skill_root(), source="user", skip_existing=True)
    except Exception as e:
        print(f"[Skills] 用户 skill 根目录加载失败: {e}")

    # 3. 配置文件指定的用户自定义 skill 目录
    user_dir = _get_user_skill_dir()
    if user_dir:
        _load_skillmd_from_dir(user_dir, prefix="user_", source="user_config")
        print(f"[Skills] 用户 Skill 目录: {user_dir}")

    _loaded = True
    if _registry:
        print(f"[Skills] 已加载 {len(_registry)} 个 skill: {', '.join(_registry.keys())}")

    # ★ 自动注册到 ToolRegistry
    _register_skills_to_registry()



def _make_skillmd_handler(n, rec):
    """SKILL.md 渐进披露 handler：正文/资源文件按需进上下文。"""
    def handler(args: dict) -> dict:
        return _run_skillmd(n, rec, (args or {}).get("resource", ""))
    return handler


def _register_skills_to_registry():
    """将所有 SKILL.md skill 注册为渐进披露工具（skill:<name>）"""
    try:
        from ..utils.tool_registry import get_tool_registry
        reg = get_tool_registry()
        for name, entry in _registry.items():
            if isinstance(entry, dict) and "frontmatter" in entry:
                # ---- Agent Skills 开放标准：渐进披露加载工具 ----
                rec = entry
                reg.register(
                    name=f"skill:{name}",
                    schema=_skillmd_to_schema(name, rec["frontmatter"]),
                    handler=_make_skillmd_handler(name, rec),
                    source="skill",
                    tags={"skill", "instructions"},
                    modes={"agent", "ask", "plan_executing"},
                )
                continue
        if _registry:
            print(f"[Skills] 已注册 {len(_registry)} 个 Skill 到 ToolRegistry")
    except Exception as e:
        print(f"[Skills] ToolRegistry 注册失败 (非致命): {e}")


def list_skills() -> List[Dict[str, Any]]:
    """返回所有 SKILL.md skill 的元数据"""
    _load_all()
    result = []
    for name, entry in _registry.items():
        if isinstance(entry, dict) and "frontmatter" in entry:
            fm = entry["frontmatter"]
            result.append({
                "name": name,
                "description": fm.get("description", ""),
                "resources": _skillmd_resources(entry),
            })
    return result


def _skillmd_resources(rec):
    """列出 SKILL.md skill 的可选资源相对路径。"""
    base = rec.get("dir")
    out = []
    if base is None:
        return out
    for sub in ("references", "scripts", "assets"):
        sd = base / sub
        if sd.is_dir():
            for f in sorted(sd.rglob("*")):
                if f.is_file():
                    out.append("%s/%s" % (sub, f.relative_to(sd).as_posix()))
    return out


def run_skill(skill_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """执行指定 skill

    Args:
        skill_name: skill 名称
        params: 传给 run() 的参数

    Returns:
        skill 返回的字典，或包含 error 的字典
    """
    _load_all()

    entry = _registry.get(skill_name)
    if entry is None:
        available = ", ".join(_registry.keys()) or "(无)"
        return {"error": f"Skill 不存在: {skill_name}\n可用 skill: {available}"}

    # 所有 skill 都是 SKILL.md（开放标准）——渐进披露读取
    return _run_skillmd(skill_name, entry, str(params.get("resource") or ""))


def reload_skills():
    """重新加载所有 skill（开发调试用）"""
    global _registry, _loaded
    # 先从 ToolRegistry 注销旧的 skill 工具
    try:
        from ..utils.tool_registry import get_tool_registry
        get_tool_registry().unregister_by_source("skill")
    except Exception:
        pass
    _registry.clear()
    _loaded = False
    _load_all()
