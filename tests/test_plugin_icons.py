# -*- coding: utf-8 -*-
"""插件图标：打包的官方 logo、Registry 长尾的候选地址、运行时缓存（plugins/icon_cache.py）。"""

from houdini_agent.plugins import icon_cache, registry, views

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_brand_icons_are_bundled_and_small():
    files = sorted(icon_cache.ICONS.glob("*.webp"))
    assert len(files) >= 29
    assert all(f.stat().st_size <= 32 * 1024 for f in files)
    uri = icon_cache.uri("brand:github")
    assert uri.startswith("file:///") and uri.endswith("/icons/github.webp")
    assert icon_cache.uri("brand:nope") == "" and icon_cache.uri("brand:../catalog") == ""
    assert icon_cache.uri("lucide:Box") == "lucide:Box" and icon_cache.uri("") == ""


def test_candidates_order_icons_then_owner_avatar_then_favicon():
    icons = [{"src": "https://x.dev/dark.png", "theme": "dark", "sizes": ["512x512"]},
             {"src": "https://x.dev/small.png", "sizes": ["32x32"]},
             {"src": "https://x.dev/big.svg", "sizes": ["any"]},
             {"src": "http://x.dev/insecure.png"}]
    got = icon_cache.candidates(icons, "https://github.com/acme/tool", "https://acme.dev/docs")
    assert got == ["https://x.dev/big.svg", "https://x.dev/small.png", "https://x.dev/dark.png",
                   "https://github.com/acme.png?size=128", "https://acme.dev/favicon.ico"]
    assert icon_cache.candidates(None, "", "https://github.com/acme") == []


def test_registry_entry_fetches_once_caches_and_falls_back(monkeypatch):
    item = {"server": {"name": "io.github.acme/notes", "description": "Notes server for testing icons.", "version": "1",
                       "repository": {"url": "https://github.com/acme/notes"}, "websiteUrl": "https://acme.dev",
                       "remotes": [{"type": "streamable-http", "url": "https://acme.dev/mcp"}]},
            "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}}
    e = registry.convert(item, set())
    assert (e["icon"], e["icon_alts"]) == ("https://github.com/acme.png?size=128", ["https://acme.dev/favicon.ico"])
    assert views._card_entry(e, "zh")["icon"] == ""            # 没缓存：通用图标，不在界面线程联网

    calls = []

    def fetch(url):
        calls.append(url)
        if "github.com" in url:
            raise OSError("offline")
        return ("image/png", PNG)
    monkeypatch.setattr(icon_cache, "_fetch", fetch)
    assert icon_cache.warm([[e["icon"], *e["icon_alts"]]]) is True
    assert calls == ["https://github.com/acme.png?size=128", "https://acme.dev/favicon.ico"]
    uri = views._card_entry(e, "zh")["icon"]
    assert uri.startswith("file:///") and uri.endswith(".png")
    from urllib.request import url2pathname
    from urllib.parse import urlparse
    assert open(url2pathname(urlparse(uri).path), "rb").read() == PNG

    # 缓存落盘：重新读索引也在；失败的地址一周内不再试
    icon_cache._index.clear()
    icon_cache._loaded[0] = False
    assert views._card_entry(e, "zh")["icon"] == uri
    assert icon_cache.warm([[e["icon"], *e["icon_alts"]]]) is False and len(calls) == 2


def test_non_images_and_oversized_are_rejected(monkeypatch):
    class R:
        def __init__(self, b):
            self.b = b
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def geturl(self):
            return "https://bad.dev/x"
        def read(self, n=-1):
            return self.b[:n] if n >= 0 else self.b
    import urllib.request
    for body in (b"<html>nope</html>", PNG + b"\x00" * icon_cache.MAX_BYTES):
        monkeypatch.setattr(urllib.request, "urlopen", lambda *a, _b=body, **k: R(_b))
        assert icon_cache._fetch("https://bad.dev/x") is None
