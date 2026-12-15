# -*- coding: utf-8 -*-
"""
全局测试夹具（pytest fixtures）。

目标：让所有测试 **完全离线、与真实环境隔离**——
  - 不读写真实的 <repo>/config、<repo>/cache（重定向到临时目录）
  - 不依赖 Houdini 的 hou 模块（提供桩）
  - 不发任何真实网络请求
"""
import sys
import types
from pathlib import Path

import pytest

# 让 `import houdini_agent` / `import shared` 在 pytest 下可用（仓库根加入 sys.path）
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# QSettings("HoudiniAI", "Assistant") 在 Windows 上默认写注册表，测试会读写到用户真实在用的
# 偏好（供应商、自定义供应商、一次性迁移标记……）。在任何被测模块 import QSettings 之前，
# 把双字符串构造统一改成 IniFormat；路径由下面的 isolated_qsettings 夹具按用例指到临时目录。
try:
    from PySide6 import QtCore as _QtCore
except ImportError:          # 无 PySide6 的环境只跑纯 Python 测试
    _QtCore = None
else:
    _OrigQSettings = _QtCore.QSettings

    class _IniQSettings(_OrigQSettings):
        def __init__(self, *args, **kwargs):
            if len(args) >= 2 and isinstance(args[0], str) and isinstance(args[1], str):
                super().__init__(_OrigQSettings.Format.IniFormat, _OrigQSettings.Scope.UserScope, *args, **kwargs)
            else:
                super().__init__(*args, **kwargs)

    _QtCore.QSettings = _IniQSettings


@pytest.fixture(autouse=True)
def isolated_qsettings(tmp_path):
    """每个用例的 QSettings 都落在自己的临时目录（见上方 IniFormat 重定向）。"""
    if _QtCore is not None:
        d = tmp_path / "qsettings"
        d.mkdir(exist_ok=True)
        _OrigQSettings.setPath(_OrigQSettings.Format.IniFormat, _OrigQSettings.Scope.UserScope, str(d))
    return tmp_path / "qsettings"


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    """把 shared.common_utils 的仓库根重定向到临时目录，
    从而 config/cache 的所有读写都落在 tmp_path，绝不碰真实文件。

    因为 get_config_dir() / get_cache_dir() 在调用时都经由 get_repo_root()，
    只需打这一个点即可覆盖 load_config/save_config/get_cache_dir 全链路。"""
    import shared.common_utils as cu
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "cache").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cu, "get_repo_root", lambda *a, **k: str(root))
    # 用户数据目录（chat.log、会话、更新状态、检查点…）同样落到临时目录
    for var in ("LOCALAPPDATA", "APPDATA"):
        d = tmp_path / var.lower()
        d.mkdir(exist_ok=True)
        monkeypatch.setenv(var, str(d))
    return root


@pytest.fixture(autouse=True)
def clean_meshy_env(monkeypatch):
    """清掉可能影响 Meshy/埋点 行为的环境变量，保证每个测试从干净状态开始。"""
    for var in ("MESHY_API_KEY", "DCC_AI_MESHY_API_KEY",
                "HAGENT_TELEMETRY_OFF", "DCC_AI_TELEMETRY_OFF",
                "HAGENT_TELEMETRY_URL", "DCC_AI_TELEMETRY_URL"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture(autouse=True)
def no_vault_sync(monkeypatch):
    """社区登录 / 退出会在后台同步连接器凭据（community/vault_sync.py）；别的测试里不发这些请求。
    test_vault_sync 自己把 run_bg 换成同步执行。"""
    from houdini_agent.community import vault_sync
    monkeypatch.setattr(vault_sync, "run_bg", lambda fn, name="": None)
    vault_sync._state.update(listing=None, time=0.0, error="", busy=False)


@pytest.fixture(autouse=True)
def no_icon_fetch(monkeypatch):
    """Registry 长尾的图标会在后台联网去取（plugins/icon_cache.py）；测试里不取，缓存索引每个用例重新读。
    test_plugin_icons 自己换掉 _fetch 再调 warm。"""
    from houdini_agent.plugins import icon_cache
    monkeypatch.setattr(icon_cache, "warm_bg", lambda entries: None)
    icon_cache._index.clear()
    icon_cache._loaded[0] = False
    icon_cache._pending.clear()


@pytest.fixture(autouse=True)
def _hou_stub():
    """提供一个最小 hou 桩，避免任何意外 `import hou` 在收集阶段失败。
    （被测的离线模块本身不需要 hou，这只是兜底。）"""
    if "hou" not in sys.modules:
        stub = types.ModuleType("hou")
        sys.modules["hou"] = stub
        created = True
    else:
        created = False
    yield
    if created:
        sys.modules.pop("hou", None)


@pytest.fixture
def telemetry_mod(monkeypatch, tmp_path):
    """返回隔离好的 telemetry 模块：
    - requests 设为真值哨兵（让 is_enabled 不因测试环境缺 requests 而误判为关闭）
    - _post 打桩为捕获器，绝不发真实请求
    - 重置进程级状态（_seen_tasks / install id / account_hash / version 缓存 / 上传线程）
    - install_id 的用户级目录重定向到临时目录（不碰真实 %APPDATA%/~/.config）
    - 阻止后台上传线程启动
    """
    from houdini_agent.meshy import telemetry as t

    monkeypatch.setattr(t, "requests", object())     # 真值即可，_post 已被打桩
    monkeypatch.setattr(t, "_user_state_dir", lambda: str(tmp_path / "userstate"))
    t._seen_tasks.clear()
    t._seen_order.clear()
    t._write_threads.clear()
    t._install_id_cache[0] = None
    t._account_hash_cache[0] = None
    t._app_version_cache[0] = None
    t._uploader[0] = None
    monkeypatch.setattr(t, "_ensure_uploader", lambda: None)

    posted = []
    monkeypatch.setattr(t, "_post", lambda url, events: (posted.append((url, list(events))) or True))
    t.posted = posted        # 方便测试断言
    return t


@pytest.fixture(autouse=True)
def no_blender_deploy(monkeypatch):
    """Blender 插件启停时会在后台线程往 Blender 配置目录部署 / 删除 Bridge：测试里不碰用户真实的 Blender。"""
    from houdini_agent.plugins.blender import setup as blender_setup
    monkeypatch.setattr(blender_setup, "sync_async", lambda on=None: None)


@pytest.fixture(autouse=True)
def no_title_request(monkeypatch):
    """第一条消息会在后台请求模型起对话标题：测试里不发真实请求（标题保持占位）。"""
    from houdini_agent.core import session_title
    monkeypatch.setattr(session_title, "generate", lambda *a, **k: "")
