"""录制官网宣传视频：用 Playwright 打开前端开发服务器的脚本化演示（src/dev/demo-player.ts），真的打字、点按钮，录屏后转成 MP4。

用法（先在 houdini_agent/ui_web 下 npm run dev，默认端口 5179）：
    python tools/record_promo.py                 # 录全部
    python tools/record_promo.py build meshy   # 只录指定的
每段录中文、英文两版（界面语言和对话都切换）：<名字>.mp4 / <名字>.en.mp4，官网按语言选。
可选环境变量：
    PROMO_URL       开发服务器地址（默认 http://localhost:5179）
    PROMO_CHROME    Chromium 可执行文件（默认用 Playwright 自带的）
    FFMPEG          ffmpeg 路径（默认 PATH 里的 ffmpeg）
输出：website/assets/video/<名字>[.en].mp4 和同名 .jpg 封面。
依赖：pip install playwright；ffmpeg。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "website" / "assets" / "video"
URL = os.environ.get("PROMO_URL", "http://localhost:5179")
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
W, H = 1280, 800


def composer(page):
    return page.locator("textarea").last


def say(page, text, delay=55):
    box = composer(page)
    box.click()
    page.wait_for_timeout(300)
    for ch in text:
        page.keyboard.insert_text(ch) if ord(ch) > 127 else page.keyboard.type(ch)
        page.wait_for_timeout(delay)
    page.wait_for_timeout(500)
    page.keyboard.press("Enter")


def wait_done(page, timeout=90):
    page.wait_for_function("window.__demoDone === true", timeout=timeout * 1000)


def wait_text(page, text, timeout=60):
    page.get_by_text(text, exact=False).first.wait_for(timeout=timeout * 1000)


TEXT = {
    "zh": {
        "build": "沿河谷搭一个森林场景：地形和河网、村落和道路、植被和水系，再摆上建筑、桥、电线和树。每个阶段做成能复用的资产，每个图层都要能单独看",
        "meshy": "画 3 张奇幻宝箱的概念图让我挑，再把选中的做成 3D 模型",
        "meshy_wait": "你想用哪一张",
        "meshy_pick": "第二张，就它了",
        "plan": "把每个输出图层都单独显示检查一遍，再查查有没有报错",
        "approve": "确认执行",
    },
    "en": {
        "build": "Build a forest scene along a river valley: terrain and rivers, villages and roads, vegetation and water, "
                 "then buildings, bridges, power lines and trees. Make every stage a reusable asset and let me view each layer on its own",
        "meshy": "Draw 3 fantasy treasure chest concepts for me to pick from, then turn the one I choose into a 3D model",
        "meshy_wait": "Which one should I turn into 3D",
        "meshy_pick": "The second one",
        "plan": "Show each output layer on its own to check it, then look for errors",
        "approve": "Approve & run",
    },
}


def demo_build(page, T):
    page.wait_for_timeout(1200)
    say(page, T["build"], delay=55 if T is TEXT["zh"] else 22)
    wait_done(page)
    page.wait_for_timeout(3500)


def demo_meshy(page, T):
    page.wait_for_timeout(1200)
    say(page, T["meshy"], delay=55 if T is TEXT["zh"] else 28)
    wait_text(page, T["meshy_wait"])
    page.wait_for_timeout(1500)
    say(page, T["meshy_pick"], delay=70 if T is TEXT["zh"] else 40)
    wait_done(page)
    page.wait_for_timeout(3500)


def demo_plan(page, T):
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Agent").first.click()
    page.wait_for_timeout(700)
    page.get_by_text("Plan", exact=False).last.click()
    page.wait_for_timeout(800)
    say(page, T["plan"], delay=55 if T is TEXT["zh"] else 28)
    wait_text(page, T["approve"])
    page.wait_for_timeout(2500)
    page.get_by_role("button", name=T["approve"]).click()
    page.evaluate("window.__demoCue('approved')")
    wait_done(page)
    page.wait_for_timeout(3000)


DEMOS = {"build": demo_build, "meshy": demo_meshy, "plan": demo_plan}


def chrome_path():
    if os.environ.get("PROMO_CHROME"):
        return os.environ["PROMO_CHROME"]
    return None


def record(name, fn, pw, lang):
    tmp = Path(tempfile.mkdtemp(prefix="promo_", dir=os.environ.get("PROMO_TMP")))
    try:
        browser = pw.chromium.launch(executable_path=chrome_path())
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1,
                                  record_video_dir=str(tmp), record_video_size={"width": W, "height": H})
        page = ctx.new_page()
        t0 = time.time()
        page.goto("%s/?demo=%s&theme=day&lang=%s" % (URL, name, lang))
        page.wait_for_function("window.__demoReady === true", timeout=30000)
        fn(page, TEXT[lang])
        video = page.video.path()
        ctx.close()
        browser.close()
        OUT.mkdir(parents=True, exist_ok=True)
        stem = name if lang == "zh" else name + ".en"
        mp4, jpg = OUT / (stem + ".mp4"), OUT / (stem + ".jpg")
        # 去掉开头页面加载的空白 0.8 秒；H.264 + faststart，网页上直接播
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", "0.8", "-i", video, "-an", "-c:v", "libx264",
                        "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)], check=True)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-sseof", "-1.5", "-i", str(mp4), "-frames:v", "1", "-q:v", "3", str(jpg)], check=True)
        print("%s: %.0fs, %.1f MB" % (stem, time.time() - t0, mp4.stat().st_size / 1e6))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    names = sys.argv[1:] or list(DEMOS)
    with sync_playwright() as pw:
        for n in names:
            for lang in ("zh", "en"):
                record(n, DEMOS[n], pw, lang)


if __name__ == "__main__":
    main()
