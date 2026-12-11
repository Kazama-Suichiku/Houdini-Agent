/* 全站共用：主题 / 语言切换、移动端菜单、顶栏阴影、帮助链接按语言改写、视频进入视口才播放。 */
// 安装包下载地址：全站只改这一处
window.HA_DOWNLOAD_URL = "/download/HoudiniAgent-Setup.exe";

(function () {
  var d = document.documentElement;
  document.querySelectorAll("a[data-download]").forEach(function (a) { a.href = window.HA_DOWNLOAD_URL; });
  function save(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  // 帮助中心链接：data-help="chat/modes/" → /help/chat/modes/ 或 /help/en/chat/modes/
  function helpLinks() {
    var base = d.dataset.lang === "en" ? "/help/en/" : "/help/";
    document.querySelectorAll("a[data-help]").forEach(function (a) { a.href = base + (a.dataset.help || ""); });
  }
  function applyLang(l) {
    d.dataset.lang = l;
    d.lang = l === "zh" ? "zh-CN" : "en";
    var t = d.dataset["title" + (l === "en" ? "En" : "Zh")];
    if (t) document.title = t;
    // 页面描述：content 写中文，data-en 写英文
    var md = document.querySelector('meta[name="description"][data-en]');
    if (md) {
      if (!md.dataset.zh) md.dataset.zh = md.content;
      md.content = l === "en" ? md.dataset.en : md.dataset.zh;
    }
    helpLinks();
    // 无文字的按钮：aria-label 写中文，data-aria-en 写英文
    document.querySelectorAll("[data-aria-en]").forEach(function (e) {
      if (!e.dataset.ariaZh) e.dataset.ariaZh = e.getAttribute("aria-label") || "";
      e.setAttribute("aria-label", l === "en" ? e.dataset.ariaEn : e.dataset.ariaZh);
    });
  }
  if (!d.dataset.titleZh) d.dataset.titleZh = document.title;
  applyLang(d.dataset.lang || "zh");

  function themeColor() {
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.content = getComputedStyle(d).getPropertyValue("--bg").trim();
  }
  themeColor();

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-toggle-theme],[data-toggle-lang],[data-toggle-menu],[data-play]");
    var nav = document.getElementById("nav");
    if (nav && nav.classList.contains("is-open") && !e.target.closest("#nav,[data-toggle-menu]")) nav.classList.remove("is-open");
    if (!b) return;
    if (b.hasAttribute("data-toggle-theme")) {
      var t = d.dataset.theme === "dark" ? "light" : "dark";
      d.dataset.theme = t; save("ha_theme", t); themeColor();
    } else if (b.hasAttribute("data-toggle-lang")) {
      var l = d.dataset.lang === "en" ? "zh" : "en";
      save("ha_lang", l); applyLang(l);
    } else if (b.hasAttribute("data-toggle-menu")) {
      var n = document.getElementById("nav"); if (n) n.classList.toggle("is-open");
    } else {
      var v = b.parentElement.querySelector("video");
      if (!v) return;
      v.dataset.user = v.paused ? "" : "paused";
      if (v.paused) v.play().catch(function () {}); else v.pause();
    }
  });
  document.querySelectorAll(".nav a").forEach(function (a) {
    a.addEventListener("click", function () { document.getElementById("nav").classList.remove("is-open"); });
  });

  var top = document.querySelector(".top");
  function onScroll() { if (top) top.classList.toggle("is-scrolled", scrollY > 8); }
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // 视频：在视口里、所在面板可见、用户没手动暂停时才播放
  var PLAY = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg>';
  var PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6.5" y="5" width="4" height="14" rx="1"/><rect x="13.5" y="5" width="4" height="14" rx="1"/></svg>';
  var still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  function icon(v) {
    var b = v.parentElement.querySelector("[data-play]");
    if (b) b.innerHTML = v.paused ? PLAY : PAUSE;
  }
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (en) {
      var v = en.target;
      v._in = en.isIntersecting;
      window.HA_syncVideo(v);
    });
  }, { threshold: 0.35 });
  window.HA_syncVideo = function (v) {
    var visible = v._in && v.offsetParent !== null;
    if (visible && !still && v.dataset.user !== "paused") {
      if (v.preload === "none") v.preload = "auto";
      v.play().catch(function () {});
    } else if (!visible && !v.paused) v.pause();
  };
  // 播放/暂停键的图标跟着视频状态走（自动播放的视频和首屏切换的视频都算）
  document.querySelectorAll("[data-play]").forEach(function (b) {
    var v = b.parentElement.querySelector("video");
    if (!v) return;
    ["play", "pause"].forEach(function (ev) { v.addEventListener(ev, function () { icon(v); }); });
    icon(v);
  });
  document.querySelectorAll("video[data-autoplay]").forEach(function (v) { io.observe(v); });
})();
