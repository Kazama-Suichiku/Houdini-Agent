# -*- coding: utf-8 -*-
"""图片格式按内容标注：扩展名骗人的图（.jpg 里是 WebP）不能让请求 400，更不能把整个对话卡死。"""

import base64

import pytest

from houdini_agent.ui.mixins.file_tools_mixin import ControllerFileToolsMixin
from houdini_agent.utils.ai_client import AIClient
from houdini_agent.utils.image_type import fix_message_images, sniff

WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 40
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
ERR = ("HTTP 400: messages.20.content.6.image.source.base64: The image was specified using the image/jpeg media type, "
       "but the image appears to be a image/webp image")


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def anth(raw, mt):
    return {"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64(raw)}}


def oai(raw, mt):
    return {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mt, b64(raw))}}


def test_sniff():
    assert [sniff(x) for x in (WEBP, PNG, JPEG, b"GIF89a..", b"BM....", b"<html>", b"")] == [
        "image/webp", "image/png", "image/jpeg", "image/gif", "image/bmp", "", ""]


def test_fix_message_images_corrects_only_wrong_ones_without_touching_history():
    good = {"role": "user", "content": [{"type": "text", "text": "a"}, anth(PNG, "image/png")]}
    bad = {"role": "user", "content": [anth(WEBP, "image/jpeg"), oai(WEBP, "image/jpeg"),
                                       {"type": "image_url", "image_url": {"url": "https://x/a.jpg"}}]}
    out = fix_message_images([{"role": "system", "content": "s"}, good, bad])
    assert out[1] is good
    assert out[2]["content"][0]["source"]["media_type"] == "image/webp"
    assert out[2]["content"][1]["image_url"]["url"].startswith("data:image/webp;base64,")
    assert out[2]["content"][2]["image_url"]["url"] == "https://x/a.jpg"
    assert bad["content"][0]["source"]["media_type"] == "image/jpeg"


@pytest.mark.parametrize("anthropic", [True, False])
@pytest.mark.parametrize("part", [anth, oai])
def test_request_payload_carries_real_type(monkeypatch, anthropic, part):
    """历史里已经标错的图：发出去的请求体里是对的（卡住的旧对话能继续）。"""
    if part is anth and not anthropic:
        pytest.skip("OpenAI 协议的历史里没有 Anthropic 图片块")
    c = AIClient()
    c._max_retries = 1
    sent = []

    def post(*_a, **k):
        sent.append(str(k["json"]["messages"]))
        raise RuntimeError("stop")
    monkeypatch.setattr(c, "_http_session", type("S", (), {"post": staticmethod(post)})())
    monkeypatch.setattr(c, "_get_api_url", lambda *_a, **_k: "http://x")
    monkeypatch.setattr(c, "_is_anthropic_protocol", lambda *_a, **_k: anthropic)
    list(c.chat_stream(messages=[{"role": "user", "content": [part(WEBP, "image/jpeg")]}], model="m", provider="custom"))
    assert "image/webp" in sent[0] and "image/jpeg" not in sent[0]


class _Reader(ControllerFileToolsMixin):
    def _probe_image_size(self, path):
        return 1, 1


def test_read_image_uses_content_not_extension(tmp_path):
    p = tmp_path / "sb6.jpg"
    p.write_bytes(WEBP)
    r = _Reader()._tool_read_image({"path": str(p)})
    assert r["success"] and r["_image_media_type"] == "image/webp" and "image/webp" in r["result"]


def test_read_image_rejects_web_page_saved_as_jpg(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(b"<!DOCTYPE html><html>404</html>")
    r = _Reader()._tool_read_image({"path": str(p)})
    assert not r["success"] and "不是图片" in r["error"]


def test_read_image_converts_bmp(tmp_path):
    from PySide6.QtGui import QImage
    img = QImage(4, 4, QImage.Format_RGB32)
    img.fill(0)
    p = tmp_path / "a.bmp"
    assert img.save(str(p), "BMP")
    r = _Reader()._tool_read_image({"path": str(p)})
    assert r["success"] and r["_image_media_type"] == "image/png"
    assert sniff(base64.b64decode(r["_viewport_image"])) == "image/png"


@pytest.mark.parametrize("msg", [
    ERR, "HTTP 400: messages.1.content.1.image.source.base64: image exceeds 5 MB maximum",
    "HTTP 400: Could not process image"])
def test_bad_image_error_classified(msg):
    ec = AIClient._classify_stream_error(msg, 1)
    assert ec["bad_image"] and ec["recoverable"] and not ec["format_error"] and not ec["image_schema"]


@pytest.mark.parametrize("loop", ["agent_loop_stream", "agent_loop_json_mode"])
def test_rejected_image_is_dropped_and_turn_continues(monkeypatch, loop):
    c = AIClient()
    c._tool_executor = lambda *_a, **_k: {"success": True, "result": ""}
    reqs, notices = [], []

    def chat_stream(messages=None, **_k):
        has_img = any(c._image_parts(m) for m in messages)
        reqs.append(has_img)
        if has_img:
            yield {"type": "error", "error": ERR}
        else:
            yield {"type": "content", "content": "继续完成了任务。"}
            yield {"type": "done", "finish_reason": "stop", "usage": {}}
    monkeypatch.setattr(c, "chat_stream", chat_stream)
    monkeypatch.setattr(c, "_record_request_error", lambda *_a, **_k: None)
    r = getattr(c, loop)(
        messages=[{"role": "system", "content": "s"},
                  {"role": "user", "content": [{"type": "text", "text": "看图"}, anth(WEBP, "image/jpeg")]}],
        model="m", provider="custom", max_iterations=3, enable_thinking=False, tools_override=[],
        on_notice=notices.append)
    assert r["ok"], r
    assert reqs[:2] == [True, False] and any("图片" in n for n in notices)
    assert not any(c._image_parts(m) for m in r.get("compressed_history") or [])
    assert r.get("compressed_history")          # 写回历史，下一轮不再带上被拒收的图
