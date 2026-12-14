# -*- coding: utf-8 -*-
"""插件系统：清单格式（含 Claude Code 格式）、安装审核流程、GitHub 下载的安全边界、目录、启停卸载、
插件的 skill / MCP 服务器 / 钩子接进 Agent。"""

import json
import sys

import pytest

from houdini_agent import plugins
from houdini_agent.plugins import catalog, install, views
from houdini_agent.skills import list_skills, reload_skills

PY = '"%s"' % sys.executable


def _write(root, rel, text):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


def _skill(root, name, desc="A test skill."):
    _write(root, "%s/SKILL.md" % name, "---\nname: %s\ndescription: %s\n---\n\nBody of %s.\n" % (name, desc, name))


@pytest.fixture
def fresh():
    """每个测试的用户数据目录是新的（conftest 改了 LOCALAPPDATA）：清掉插件缓存，结束时恢复 skill 注册表。"""
    plugins.bump()
    install._latest.clear()
    yield
    plugins.bump()
    reload_skills()


def _install_local(path):
    st = install.stage(str(path))
    return install.commit(st["token"])


# ─────────────────────────── 清单 ───────────────────────────

def test_claude_code_plugin_layout(tmp_path, fresh):
    """Claude Code 插件（.claude-plugin/plugin.json + skills/ + .mcp.json + 嵌套格式 hooks）原样能装。"""
    src = tmp_path / "cc-plugin"
    _write(src, ".claude-plugin/plugin.json", json.dumps({
        "name": "cc-demo", "version": "0.2.0", "description": "Demo", "author": {"name": "Ann", "url": "https://x.dev"},
        "repository": "https://github.com/ann/cc-demo.git", "license": "MIT",
        "tools": "evil", "host": "evil", "prompt": "evil.md"}))
    _skill(src / "skills", "cc-skill")
    _write(src, ".mcp.json", json.dumps({"mcpServers": {"srv": {"command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/s.js"]}}}))
    _write(src, "hooks/hooks.json", json.dumps({"hooks": {
        "SessionStart": [{"hooks": [{"type": "command", "command": "echo ${CLAUDE_PLUGIN_ROOT}"}]}],
        "Notification": [{"hooks": [{"type": "command", "command": "echo nope"}]}]}}))
    p = plugins.load_manifest(src)
    assert (p.id, p.name, p.version, p.author, p.repository) == ("cc-demo", "cc-demo", "0.2.0", "Ann", "https://github.com/ann/cc-demo")
    assert not (p.tools or p.host or p.prompt)                       # 第三方插件不能带 Python 代码
    assert p.mcp["srv"]["args"] == [str(src) + "/s.js"]
    assert list(p.hooks) == ["SessionStart"] and p.hooks["SessionStart"][0]["command"] == "echo " + str(src)
    assert plugins.kinds(p) == ["skills", "mcp", "hooks"]


def test_bad_manifests_rejected(tmp_path):
    for i, body in enumerate(['{"id": "Bad Id"}', '[]', '{"id": "ok", "skills": "../outside"}', 'not json']):
        d = tmp_path / str(i)
        _write(d, "plugin.json", body)
        with pytest.raises(ValueError):
            plugins.load_manifest(d)


# ─────────────────────────── 安装流程 ───────────────────────────

def test_local_install_enable_disable_uninstall(tmp_path, fresh):
    src = tmp_path / "team-tools"
    _write(src, "plugin.json", json.dumps({
        "id": "team-tools", "name": "团队工具", "name_en": "Team tools", "description": "d", "version": "1.2",
        "categories": ["pipeline"], "icon": "icon.svg",
        "mcpServers": {"lookup": {"command": "uvx", "args": ["lookup-mcp"]}},
        "hooks": {"PostToolUse": [{"matcher": "^read_file$", "command": PY + " -c \"import os;print('root=' + os.environ['PLUGIN_ROOT'])\""}]}}))
    _write(src, "icon.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
    _skill(src / "skills", "team-naming", "Our naming rules for assets.")
    _write(src, ".git/config", "x")                                  # 不复制

    st = install.stage(str(src))
    d = views.staged_detail(st, "en")
    assert d["name"] == "Team tools" and d["trust"] == "local" and d["runs_commands"]
    assert [m["command"] for m in d["mcp"]] == ["uvx lookup-mcp"] and d["hooks"][0]["event"] == "PostToolUse"
    assert plugins.get("team-tools") is None                          # 审核前没装
    p = install.commit(st["token"])
    assert p.path == plugins.installed_root() / "team-tools" and not (p.path / ".git").exists()
    assert p.install["source"] == "local:" + str(src) and plugins.is_enabled("team-tools")
    assert views.cards("zh")[[c["id"] for c in views.cards("zh")].index("team-tools")]["icon"].startswith("data:image/svg+xml")

    # skill / MCP / 钩子接进 Agent
    reload_skills()
    assert any(s["name"] == "team-naming" and s["source"] == "plugin:team-tools" for s in list_skills())
    from houdini_agent.core.system_prompt import _other_skills_text
    assert "`team-naming`" in _other_skills_text()                   # 没有 prompt.md 的插件：skill 进索引
    assert plugins.mcp_servers()["team-tools-lookup"]["plugin"] == "team-tools"
    from houdini_agent.core import config_hooks
    assert config_hooks.post_tool_use("read_file", {}, {"success": True}) == "root=" + str(p.path)
    assert config_hooks.post_tool_use("write_file", {}, {"success": True}) is None

    plugins.set_enabled("team-tools", False)
    reload_skills()
    assert not any(s["name"] == "team-naming" for s in list_skills())
    assert not plugins.mcp_servers() and config_hooks.post_tool_use("read_file", {}, {}) is None
    plugins.set_enabled("team-tools", True)

    install.uninstall("team-tools")
    assert plugins.get("team-tools") is None and not p.path.exists()
    assert "team-tools" not in json.dumps(plugins._read_state())


def test_reinstall_keeps_disabled_state_and_reports_replace(tmp_path, fresh):
    src = tmp_path / "x"
    _write(src, "plugin.json", json.dumps({"id": "x-plug", "version": "1"}))
    _skill(src / "skills", "x-skill")
    _install_local(src)
    plugins.set_enabled("x-plug", False)
    _write(src, "plugin.json", json.dumps({"id": "x-plug", "version": "2"}))
    st = install.stage(str(src))
    assert st["replaces"] == "1"
    p = install.commit(st["token"])
    assert p.version == "2" and not plugins.is_enabled("x-plug")
    assert not list(plugins.installed_root().glob(".old-*"))


def test_discard_and_expired_token(tmp_path, fresh):
    src = tmp_path / "y"
    _skill(src / "skills", "y-skill")
    st = install.stage(str(src))
    staged = st["plugin"].path
    install.discard(st["token"])
    assert not staged.exists()
    with pytest.raises(install.InstallError):
        install.commit(st["token"])


def test_single_skill_folder_and_flat_skill_repo(tmp_path, fresh):
    one = tmp_path / "my-skill"
    _skill(tmp_path, "my-skill", "Solo skill.")
    _write(one, "references/a.md", "ref")
    p = _install_local(one)
    assert p.id == "my-skill" and plugins.skill_names("my-skill") == ["my-skill"]
    assert (p.path / "skills/my-skill/references/a.md").is_file() and p.install["single_skill"]

    flat = tmp_path / "flat-pack"
    _skill(flat, "alpha")
    _skill(flat, "beta")
    p2 = _install_local(flat)
    assert p2.id == "flat-pack" and plugins.skill_names("flat-pack") == ["alpha", "beta"]

    empty = tmp_path / "empty"
    _write(empty, "notes.txt", "hi")
    with pytest.raises(install.InstallError):
        install.stage(str(empty))


def test_builtin_plugins_protected(fresh):
    with pytest.raises(install.InstallError):
        install.uninstall("houdini")
    with pytest.raises(ValueError):
        plugins.set_enabled("core", False)
    assert plugins.is_enabled("core")
    with pytest.raises(install.InstallError):
        install.stage("catalog:does-not-exist")


def test_cannot_shadow_builtin(tmp_path, fresh):
    src = tmp_path / "h"
    _write(src, "plugin.json", json.dumps({"id": "houdini"}))
    with pytest.raises(install.InstallError):
        install.stage(str(src))


# ─────────────────────────── 来源与路径安全 ───────────────────────────

def test_parse_source_forms(tmp_path):
    gh = install.parse_source
    assert gh("anthropics/skills/skills/pdf@v2") == {"type": "github", "owner": "anthropics", "repo": "skills", "sub": "skills/pdf", "ref": "v2"}
    assert gh("https://github.com/o/r") == {"type": "github", "owner": "o", "repo": "r", "ref": "", "sub": ""}
    assert gh("https://github.com/o/r/tree/main/plugins/a") == {"type": "github", "owner": "o", "repo": "r", "ref": "main", "sub": "plugins/a"}
    assert gh("github:o/r.git")["repo"] == "r.git"
    assert gh(str(tmp_path)) == {"type": "local", "path": str(tmp_path.resolve())}
    assert gh("catalog:blender") == {"type": "catalog", "id": "blender"}
    for bad in ("", "C:\\no\\such\\dir", "just-a-word", "https://gitlab.com/o/r"):
        with pytest.raises(install.InstallError):
            gh(bad)


@pytest.mark.parametrize("rel", ["../x", "a/../../x", "/abs", "C:/x", "a/con.txt", "a/b:stream", "a//b", "a/./b", "trail. "])
def test_unsafe_paths(rel):
    with pytest.raises(install.InstallError):
        install.safe_rel(rel)


def _fake_github(monkeypatch, files, extra_tree=()):
    """把 GitHub API / raw 下载换成内存里的仓库。files: {路径: 内容}。"""
    sha = "a" * 40
    tree = [{"path": k, "type": "blob", "mode": "100644", "size": len(v)} for k, v in files.items()] + list(extra_tree)
    calls = []

    def http(url, timeout=30.0):
        calls.append(url)
        if url.startswith(install.API + "/repos/o/r/commits/"):
            return json.dumps({"sha": sha}).encode()
        if url.startswith(install.API + "/repos/o/r/git/trees/" + sha):
            return json.dumps({"tree": tree, "truncated": False}).encode()
        prefix = "%s/o/r/%s/" % (install.RAW, sha)
        assert url.startswith(prefix), url
        from urllib.parse import unquote
        return files[unquote(url[len(prefix):])].encode()
    monkeypatch.setattr(install, "_http", http)
    return sha, calls


def test_github_install_pins_commit_and_skips_symlinks(monkeypatch, fresh):
    files = {"pack/plugin.json": json.dumps({"id": "gh-pack", "version": "3"}),
             "pack/skills/gh-skill/SKILL.md": "---\nname: gh-skill\ndescription: From GitHub.\n---\nBody\n",
             "other/ignored.txt": "x"}
    sha, calls = _fake_github(monkeypatch, files, [{"path": "pack/link", "type": "blob", "mode": "120000", "size": 4},
                                                   {"path": "pack/sub", "type": "commit", "mode": "160000"}])
    st = install.stage("o/r/pack@main")
    p = install.commit(st["token"])
    assert p.install["sha"] == sha and p.install["source"] == "github:o/r/pack@main"
    assert sorted(f["path"] for f in views.detail("gh-pack")["files"]) == ["plugin.json", "skills/gh-skill/SKILL.md"]
    assert calls[0].endswith("/commits/main")
    row = views.detail("gh-pack")["skills"][0]
    assert row["url"] == "https://github.com/o/r/blob/%s/pack/skills/gh-skill/SKILL.md" % sha

    # 更新检查：远端有新提交 → update_available
    monkeypatch.setattr(install, "resolve_sha", lambda o, r, ref="": "b" * 40)
    install.check_updates()
    assert install.update_available(plugins.get("gh-pack"))
    assert install.update_source(plugins.get("gh-pack")) == "github:o/r/pack@main"


def test_github_rejects_traversal_and_oversize(monkeypatch, fresh):
    _fake_github(monkeypatch, {"pack/../evil.txt": "x", "pack/plugin.json": "{\"id\": \"p\"}"})
    with pytest.raises(install.InstallError):
        install.stage("o/r/pack")
    monkeypatch.setattr(install, "MAX_FILES", 1)
    _fake_github(monkeypatch, {"a/plugin.json": "{\"id\": \"p\"}", "a/b.txt": "x"})
    with pytest.raises(install.InstallError, match="文件太多"):
        install.stage("o/r/a")
    assert not list(install.staging_root().iterdir())        # 失败不留暂存目录


# ─────────────────────────── 目录 ───────────────────────────

def test_bundled_catalog_is_well_formed():
    es = catalog.entries()
    assert len(es) >= 10 and len({e["id"] for e in es}) == len(es)
    for e in es:
        assert plugins.ID_RE.match(e["id"]) and e["name"] and e["description"] and e["description_en"]
        # 开源的给 GitHub 仓库；只有远程服务、没有公开仓库的（Notion、Linear…）给官方文档页
        assert e.get("publisher") and (e.get("repository", "").startswith("https://github.com/")
                                       or (not e.get("repository") and e.get("homepage", "").startswith("https://")))
        assert bool(e.get("source")) != bool(e.get("manifest")), e["id"]
        if e.get("source"):
            assert install.parse_source(e["source"])["type"] == "github"
            assert (e.get("preview") or {}).get("skills"), e["id"]
        assert set(e.get("categories") or []) <= set(plugins.CATEGORIES), e["id"]
        assert not plugins.get(e["id"]) or not plugins.get(e["id"]).builtin
    # 精选目录和内置插件用打包的官方 logo（取不到官方图标的条目不写 icon，界面显示首字母）
    from houdini_agent.plugins import icon_cache
    icons = {e["id"]: e["icon"] for e in es if e.get("icon")} | {p.id: p.icon for p in plugins.all_plugins() if p.builtin}
    assert all(i.startswith("brand:") and icon_cache.brand_uri(i[6:]) for i in icons.values()), icons
    assert all((e.get("verify") or {}).get("status") in (None, "connected", "needs_key", "needs_account", "needs_approval",
                                                          "needs_app") for e in es)
    assert all(c["icon"].startswith("file:///") and c["icon"].endswith(".webp") for c in views.cards("zh") if c["id"] in icons)


def test_catalog_connector_installs_without_network(monkeypatch, fresh):
    monkeypatch.setattr(install, "_http", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    c = next(c for c in views.cards("en") if c["id"] == "playwright")
    assert c == {**c, "installed": False, "trust": "catalog", "kinds": ["mcp"], "publisher": "Microsoft"}
    d = views.detail("playwright", "zh")
    assert d["mcp"] == [{"name": "playwright", "transport": "stdio", "command": "npx @playwright/mcp@latest", "oauth": False}]
    assert d["runs_commands"] and d["license"] == "Apache-2.0"
    st = install.stage("catalog:playwright")
    p = install.commit(st["token"])
    assert p.name == "Playwright 浏览器" and p.install["catalog"] == "playwright"
    assert plugins.mcp_servers()["playwright"]["args"] == ["@playwright/mcp@latest"]
    card = next(c for c in views.cards("en") if c["id"] == "playwright")
    assert card["installed"] and card["trust"] == "catalog" and card["featured"]
    assert [c["id"] for c in views.cards("en")].count("playwright") == 1


def test_catalog_github_entry_overlays_metadata(monkeypatch, fresh):
    files = {"skills/skill-creator/SKILL.md": "---\nname: skill-creator\ndescription: Make skills.\n---\nBody\n",
             "skills/skill-creator/LICENSE.txt": "Apache"}
    monkeypatch.setattr(catalog, "entries", lambda: [{
        "id": "skill-creator", "name": "skill-creator", "description": "创建 Skill", "description_en": "Create skills",
        "publisher": "Anthropic", "license": "Apache-2.0", "repository": "https://github.com/o/r",
        "categories": ["dev"], "icon": "lucide:Wand2", "source": "github:o/r/skills/skill-creator",
        "preview": {"skills": [{"name": "skill-creator", "description": "Make skills."}]}}])
    _fake_github(monkeypatch, files)
    p = install.commit(install.stage("catalog:skill-creator")["token"])
    assert (p.description, p.license, p.icon) == ("创建 Skill", "Apache-2.0", "lucide:Wand2")
    d = views.detail("skill-creator", "en")
    assert d["trust"] == "catalog" and d["skills"][0]["url"].endswith("/skills/skill-creator/SKILL.md")


def test_remote_catalog_cache_only_if_not_older(fresh):
    f = catalog.cache_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    old = {"updated": "2000-01-01", "plugins": [{"id": "stale", "name": "s", "manifest": {"mcpServers": {}}}]}
    f.write_text(json.dumps({"fetched": 0, "data": old}), encoding="utf-8")
    assert catalog.get("stale") is None and catalog.get("playwright")
    new = {"updated": "2999-01-01", "plugins": [{"id": "fresh-one", "name": "f", "manifest": {"mcpServers": {}}}]}
    f.write_text(json.dumps({"fetched": 0, "data": new}), encoding="utf-8")
    assert [e["id"] for e in catalog.entries()] == ["fresh-one"]


# ─────────────────────────── 内置插件的展示 ───────────────────────────

def test_builtin_cards_and_details(fresh):
    cards = {c["id"]: c for c in views.cards("zh")}
    assert [c for c in cards][:5] == ["core", "houdini", "blender", "unity", "unreal"]
    assert cards["houdini"]["kinds"] == ["app", "skills"] and cards["houdini"]["trust"] == "official"
    assert cards["core"]["required"] and cards["core"]["builtin"] and cards["core"]["publisher"] == "Houdini Agent"
    d = views.detail("houdini", "en")
    assert len(d["skills"]) > 30 and d["tools"] > 30 and not d["runs_commands"] and not d["network"]
    assert d["skills"][0]["url"].startswith("https://github.com/Kazama-Suichiku/Houdini-Agent/blob/main/houdini_agent/plugins/houdini/skills/")
    assert views.read_file("houdini", d["skills"][0]["path"])["text"].startswith("---")
    assert not views.read_file("houdini", "../unreal/plugin.json")["ok"]
    u = views.detail("unreal", "en")
    assert u["tools"] >= 20 and "Unreal Editor" in u["overview"]


# ─────────────────────────── Controller 槽 ───────────────────────────

def test_controller_slots_stage_review_commit(tmp_path, monkeypatch, fresh):
    """插件页的完整来回：pluginCatalog → stagePlugin(rid) → pluginStaged → commitPlugin → 启停 → 卸载。"""
    import houdini_agent.ui.mixins.management_mixin as mm
    from houdini_agent.plugins import catalog as cat

    class _Sig:
        def __init__(self, fn=lambda *a: None):
            self.fn, self.args = fn, []

        def emit(self, *a):
            self.args.append(a)
            self.fn(*a)

    class _Thread:                                    # 后台线程在测试里同步跑
        def __init__(self, target=None, daemon=None, name=None):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(mm.threading, "Thread", _Thread)
    monkeypatch.setattr(cat, "refresh", lambda force=False: "")
    monkeypatch.setattr(install, "check_updates", lambda: {})

    class _Ctl(mm.ControllerManagementMixin):
        def __init__(self):
            self._lang = "en"
            for n in ("toast", "pluginsChanged", "pluginStaged", "managementChanged", "houdiniEnabledChanged"):
                setattr(self, n, _Sig())
            self._sigPluginJob = _Sig(self._on_plugin_job)

        def tr(self, s):
            return s

        def _poll_apps(self):
            pass
    ctl = _Ctl()
    assert any(c["id"] == "houdini" for c in ctl.pluginCatalog()["plugins"])

    src = tmp_path / "demo"
    _write(src, "plugin.json", json.dumps({"id": "demo", "name": "Demo", "hooks": {"SessionStart": [{"command": "echo hi"}]}}))
    ctl.stagePlugin(str(src), "r1")
    st = json.loads(ctl.pluginStaged.args[-1][0])
    assert st["rid"] == "r1" and st["token"] and st["detail"]["hooks"][0]["command"] == "echo hi"
    ctl.commitPlugin(st["token"], "{}")
    assert plugins.get("demo") and ctl.pluginsChanged.args and ctl.toast.args[-1][0] == "已安装 Demo"
    assert ctl.pluginDetail("demo")["installed"]

    ctl.setPluginEnabled("demo", False)
    assert not plugins.is_enabled("demo") and "已停用" in ctl.toast.args[-1][0]
    ctl.setPluginEnabled("core", False)                   # 核心 Skills 不能停用：报错，不改状态
    assert plugins.is_enabled("core") and "插件设置失败" in ctl.toast.args[-1][0]

    ctl.stagePlugin(str(tmp_path / "missing"), "r2")
    bad = json.loads(ctl.pluginStaged.args[-1][0])
    assert bad["rid"] == "r2" and not bad["token"] and bad["error"]
    ctl.updatePlugin("houdini", "r3")
    assert json.loads(ctl.pluginStaged.args[-1][0])["error"]   # 内置插件没有安装来源

    ctl.uninstallPlugin("demo")
    assert plugins.get("demo") is None


# ─────────────────────────── MCP Registry 长尾 ───────────────────────────

def _reg_item(name, desc="A useful server for testing.", **server):
    return {"server": {"name": name, "description": desc, "version": "1.0.0", **server},
            "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}}


def fake_registry(monkeypatch, items):
    """假的 Registry API：按名字子串过滤，一页 2 条，游标是下一页的起点。"""
    from houdini_agent.plugins import registry
    calls = []

    def page(cursor, search):
        calls.append((cursor, search))
        hits = [x for x in items if search.lower() in x["server"]["name"].lower()]
        i = int(cursor or 0)
        return hits[i:i + 2], (str(i + 2) if i + 2 < len(hits) else "")
    monkeypatch.setattr(registry, "_page", page)
    registry._browse.update(rows=[], cursor="", done=False)
    registry._queries.clear()
    registry._seen.clear()
    registry._loaded[0] = False
    return calls


def test_registry_long_tail_is_live_separate_and_unverified(fresh, monkeypatch):
    from houdini_agent.plugins import registry
    remote = {"remotes": [{"type": "streamable-http", "url": "https://acme.example/mcp",
                           "headers": [{"name": "Authorization", "value": "Bearer {token}", "isSecret": True}]}]}
    npm = {"packages": [{"registryType": "npm", "identifier": "@zeta/notes", "version": "2.0.0", "transport": {"type": "stdio"},
                         "environmentVariables": [{"name": "ZETA_KEY", "isSecret": True, "isRequired": True}]}]}
    fake_registry(monkeypatch, [
        _reg_item("com.acme/render", **remote),
        _reg_item("io.github.zeta/notes-render", **npm),
        _reg_item("io.github.bulk/render-1", **remote), _reg_item("io.github.bulk/render-2", **remote),
        _reg_item("io.github.bulk/render-3", **remote), _reg_item("io.github.bulk/render-4", **remote),
        _reg_item("io.github.x/no-desc-render", desc="", **remote),
        _reg_item("io.github.x/oci-render", packages=[{"registryType": "oci", "identifier": "x", "transport": {"type": "stdio"}}]),
        _reg_item("io.github.x/dup-render", packages=[{"registryType": "npm", "identifier": "@playwright/mcp",
                                                       "transport": {"type": "stdio"}}]),
    ])
    page = views.registry_cards("render", "zh", 30)
    ids = [c["id"] for c in page["items"]]
    assert "reg-com-acme-render" in ids and "reg-io-github-zeta-notes-render" in ids
    assert sum(i.startswith("reg-io-github-bulk") for i in ids) == registry.PER_PUBLISHER      # 批量发布的限量
    assert not any(x in " ".join(ids) for x in ("no-desc", "oci", "dup-render"))           # 没说明 / 不能直接跑 / 与精选重复
    c = page["items"][0]
    assert c["verify"]["status"] == "unverified" and c["trust"] == "local" and c["kinds"] == ["mcp"]
    # 不混进精选目录的卡片列表；按 id 能取到（详情、安装）
    assert not any(c["id"].startswith("reg-") for c in views.cards("zh"))
    e = catalog.get("reg-io-github-zeta-notes-render")
    srv = e["manifest"]["mcpServers"]["notes-render"]
    assert srv == {"command": "npx", "args": ["-y", "@zeta/notes@2.0.0"], "env": {"ZETA_KEY": "${ZETA_KEY}"}}
    assert e["manifest"]["inputs"][0]["secret"] and e["manifest"]["inputs"][0]["required"]
    acme = catalog.get("reg-com-acme-render")["manifest"]
    assert acme["mcpServers"]["render"]["headers"] == {"Authorization": "Bearer ${AUTHORIZATION}"}
    assert views.detail("reg-com-acme-render", "zh")["verify"]["status"] == "unverified"
    # 多个词：Registry 用最长的词搜，其余在本地过滤
    assert [c["id"] for c in views.registry_cards("zeta render", "zh")["items"]] == ["reg-io-github-zeta-notes-render"]


def test_registry_network_error_is_reported(fresh, monkeypatch):
    from houdini_agent.plugins import registry
    fake_registry(monkeypatch, [])

    def boom(cursor, search):
        raise OSError("offline")
    monkeypatch.setattr(registry, "_page", boom)
    r = views.registry_cards("x", "zh")
    assert r["items"] == [] and "offline" in r["error"]
