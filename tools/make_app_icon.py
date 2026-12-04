#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Houdini Agent 品牌图标：五片月牙叶片组成的涡旋（概念图由 Meshy text-to-image 生成，这里按几何重建成矢量）。

每片叶片 = 大圆 A 减去偏移的小圆 B（月牙），绕中心等分 5 份。
一份几何，生成全部产物：
  assets/brand/mark.svg            纯标志（currentColor，可着色）
  assets/brand/mark-color.svg      品牌色标志
  assets/brand/loader.svg          动态加载动画（整体旋转 + 叶片依次呼吸，SMIL，浏览器直接播放）
  assets/houdini-agent.ico         Windows 应用图标（多尺寸）
  assets/houdini-agent-256.png / houdini-agent-512.png   Linux 桌面图标 / 预览
  website/assets/favicon.svg       官网 favicon（页面里带 ?v= 版本号绕过浏览器缓存：换图标时把 tools/build_help_site.py 的 FAVICON_V 和 website/index.html、downloads/index.html 里的 ?v= 一起加一）
  website/favicon.ico / website/assets/apple-touch-icon.png   旧浏览器 / iOS 主屏幕
  website/assets/favicon-192.png / logo-512.png   搜索结果里的站点图标 / 结构化数据 logo
  houdini_agent/ui_web/src/components/ui/brandPaths.ts   界面里的 BrandMark 组件用的叶片路径
用法：python tools/make_app_icon.py
"""
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
CORAL = "#E85D3A"
CREAM = "#FAF7F2"

N = 5
RC, RA, RB, OFF, ANG = 21.0, 17.0, 14.5, 10.5, 125.0   # viewBox 0..100，中心 (50, 50)


def _blade(i):
    """第 i 片叶片：返回 (A 圆心, B 圆心)。"""
    t = math.radians(-90 + i * 360 / N)
    ax, ay = RC * math.cos(t), RC * math.sin(t)
    u = t + math.radians(ANG)
    return (ax, ay), (ax + OFF * math.cos(u), ay + OFF * math.sin(u))


def _intersections(a, ra, b, rb):
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    l = (ra * ra - rb * rb + d * d) / (2 * d)
    h = math.sqrt(max(ra * ra - l * l, 0.0))
    mx, my = a[0] + l * dx / d, a[1] + l * dy / d
    return (mx + h * dy / d, my - h * dx / d), (mx - h * dy / d, my + h * dx / d)


def _arc_flags(c, p, q, through):
    """圆心 c 上从 p 到 q、经过 through 的弧 → (large, sweep)。SVG 坐标 y 向下，sweep=1 为角度递增方向。"""
    ang = lambda pt: math.atan2(pt[1] - c[1], pt[0] - c[0])
    tp, tq, tm = ang(p), ang(q), ang(through)
    span_q = (tq - tp) % (2 * math.pi)
    span_m = (tm - tp) % (2 * math.pi)
    if span_m < span_q:
        sweep, span = 1, span_q
    else:
        sweep, span = 0, 2 * math.pi - span_q
    return int(span > math.pi), sweep


def blade_path(i, cx=50.0, cy=50.0, scale=1.0):
    a, b = _blade(i)
    p, q = _intersections(a, RA, b, RB)
    vx, vy = a[0] - b[0], a[1] - b[1]
    n = math.hypot(vx, vy)
    far_a = (a[0] + RA * vx / n, a[1] + RA * vy / n)      # A 上离 B 最远的点：外弧经过它
    near_b = (b[0] + RB * vx / n, b[1] + RB * vy / n)     # B 上朝向 A 的点：内弧经过它
    la, sa = _arc_flags(a, p, q, far_a)
    lb, sb = _arc_flags(b, q, p, near_b)
    f = lambda pt: "%.2f %.2f" % (cx + pt[0] * scale, cy + pt[1] * scale)
    return "M%s A%.2f %.2f 0 %d %d %s A%.2f %.2f 0 %d %d %sZ" % (
        f(p), RA * scale, RA * scale, la, sa, f(q), RB * scale, RB * scale, lb, sb, f(p))


def mark_svg(fill="currentColor"):
    paths = "".join('<path d="%s"/>' % blade_path(i) for i in range(N))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" fill="%s">%s</svg>\n' % (fill, paths))


def loader_svg(fill=CORAL, dur=1.6):
    """整体慢转一圈的同时，五片叶片依次缩放 + 变淡，像在“搅动”。"""
    parts = []
    for i in range(N):
        a, _ = _blade(i)
        ox, oy = 50 + a[0], 50 + a[1]
        begin = "%.2fs" % (-dur + i * dur / N)
        parts.append(
            '<g transform="translate(%.2f %.2f)"><g>'
            '<animateTransform attributeName="transform" type="scale" values="1;0.72;1" keyTimes="0;0.5;1" '
            'dur="%.2fs" begin="%s" repeatCount="indefinite" calcMode="spline" keySplines=".45 0 .55 1;.45 0 .55 1"/>'
            '<path d="%s" transform="translate(%.2f %.2f)">'
            '<animate attributeName="opacity" values="1;0.45;1" keyTimes="0;0.5;1" dur="%.2fs" begin="%s" repeatCount="indefinite"/>'
            '</path></g></g>' % (ox, oy, dur, begin, blade_path(i), -ox, -oy, dur, begin))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" fill="%s"><g>'
            '<animateTransform attributeName="transform" type="rotate" from="0 50 50" to="360 50 50" dur="%.2fs" '
            'repeatCount="indefinite"/>%s</g></svg>\n' % (fill, dur * 3, "".join(parts)))


def _rgba(hex_, a=255):
    hex_ = hex_.lstrip("#")
    return tuple(int(hex_[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def _render(size, background=True):
    """位图：解析叶片为多边形（采样圆弧）后高分辨率绘制再下采样。"""
    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = 0.0
    if background:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=_rgba(CREAM))
        pad = 0.13
    k = S * (1 - 2 * pad) / 100.0
    off = S * pad
    for i in range(N):
        a, b = _blade(i)
        poly = []
        for j in range(720):
            t = 2 * math.pi * j / 720
            pt = (a[0] + RA * math.cos(t), a[1] + RA * math.sin(t))
            if (pt[0] - b[0]) ** 2 + (pt[1] - b[1]) ** 2 >= RB * RB:
                poly.append(pt)
        # 外弧点按角度连续排列；补上内弧（B 圆在 A 内的部分，反向）
        inner = []
        for j in range(720):
            t = 2 * math.pi * j / 720
            pt = (b[0] + RB * math.cos(t), b[1] + RB * math.sin(t))
            if (pt[0] - a[0]) ** 2 + (pt[1] - a[1]) ** 2 <= RA * RA:
                inner.append(pt)
        # 把两段弧按端点首尾相接
        def _rotate_to_gap(pts, center):
            angs = [math.atan2(p[1] - center[1], p[0] - center[0]) for p in pts]
            gaps = [((angs[(j + 1) % len(pts)] - angs[j]) % (2 * math.pi), j) for j in range(len(pts))]
            j = max(gaps)[1]
            return pts[j + 1:] + pts[:j + 1]
        outer = _rotate_to_gap(poly, a)
        inner = _rotate_to_gap(inner, b)
        if math.dist(outer[-1], inner[0]) > math.dist(outer[-1], inner[-1]):
            inner.reverse()
        shape = [(off + (50 + x) * k, off + (50 + y) * k) for x, y in outer + inner]
        d.polygon(shape, fill=_rgba(CORAL))
    return img.resize((size, size), Image.LANCZOS)


def main():
    brand = ROOT / "assets" / "brand"
    brand.mkdir(parents=True, exist_ok=True)
    (brand / "mark.svg").write_text(mark_svg(), encoding="utf-8")
    (brand / "mark-color.svg").write_text(mark_svg(CORAL), encoding="utf-8")
    (brand / "loader.svg").write_text(loader_svg(), encoding="utf-8")
    (ROOT / "website" / "assets" / "favicon.svg").write_text(mark_svg(CORAL), encoding="utf-8")
    ts = ("// 由 tools/make_app_icon.py 生成，不要手改\n"
          "export const BRAND_BLADES: string[] = [\n%s];\n" % "".join('  "%s",\n' % blade_path(i) for i in range(N)))
    (ROOT / "houdini_agent" / "ui_web" / "src" / "components" / "ui" / "brandPaths.ts").write_text(ts, encoding="utf-8")

    big = _render(1024)
    big.save(ROOT / "assets" / "houdini-agent.ico",
             sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "assets" / "houdini-agent-512.png")
    big.resize((256, 256), Image.LANCZOS).save(ROOT / "assets" / "houdini-agent-256.png")
    # 官网：不认 SVG favicon 的浏览器会请求 /favicon.ico；iOS 主屏幕用 apple-touch-icon
    _render(256, background=False).save(ROOT / "website" / "favicon.ico", sizes=[(48, 48), (32, 32), (16, 16)])
    big.resize((180, 180), Image.LANCZOS).save(ROOT / "website" / "assets" / "apple-touch-icon.png")
    # 搜索引擎：Google 结果里的站点图标要 48 的倍数；结构化数据里的 logo 用 512
    big.resize((192, 192), Image.LANCZOS).save(ROOT / "website" / "assets" / "favicon-192.png")
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "website" / "assets" / "logo-512.png")
    print("wrote assets/brand/{mark,mark-color,loader}.svg, assets/houdini-agent.ico/-256.png/-512.png, "
          "website/assets/favicon.svg, website/favicon.ico, website/assets/{apple-touch-icon,favicon-192,logo-512}.png")


if __name__ == "__main__":
    main()
