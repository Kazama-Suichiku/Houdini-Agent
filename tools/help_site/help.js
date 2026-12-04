// houdini-agent.com/help：站内搜索（顶栏 / 首页 / 窄屏页内）、本页目录高亮、代码复制、"是否有帮助"、窄屏主题抽屉。
(function () {
  var body = document.body;
  var lang = body.dataset.lang === "en" ? "en" : "zh";
  var index = null, loading = null;
  var LOADER = '<svg viewBox="0 0 100 100" fill="#E85D3A" aria-hidden="true"><g><animateTransform attributeName="transform" type="rotate" from="0 50 50" to="360 50 50" dur="4.8s" repeatCount="indefinite"/>' +
    ["M65.64 22.35 A17.00 17.00 0 1 0 49.10 45.98 A14.50 14.50 0 0 1 65.64 22.35Z", "M81.13 56.33 A17.00 17.00 0 1 0 53.55 47.90 A14.50 14.50 0 0 1 81.13 56.33Z",
     "M53.60 81.57 A17.00 17.00 0 1 0 53.09 52.73 A14.50 14.50 0 0 1 53.60 81.57Z", "M21.09 63.18 A17.00 17.00 0 1 0 48.36 53.78 A14.50 14.50 0 0 1 21.09 63.18Z",
     "M28.54 26.58 A17.00 17.00 0 1 0 45.90 49.61 A14.50 14.50 0 0 1 28.54 26.58Z"].map(function (d, i) {
      return '<path d="' + d + '"><animate attributeName="opacity" values="1;0.45;1" dur="1.6s" begin="-' + (1.6 - i * 0.32).toFixed(2) + 's" repeatCount="indefinite"/></path>';
    }).join("") + "</g></svg>";

  function load() {
    if (index) return Promise.resolve(index);
    if (!loading) loading = fetch("/help/search-" + lang + ".json").then(function (r) { return r.json(); }).then(function (d) { index = d; return d; });
    return loading;
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function mark(s, words) {
    var out = esc(s);
    words.forEach(function (w) {
      if (!w) return;
      var re = new RegExp(esc(w).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      out = out.replace(re, function (m) { return "<mark>" + m + "</mark>"; });
    });
    return out;
  }
  function snippet(a, w) {
    var low = a.x.toLowerCase(), i = low.indexOf(w);
    if (i < 0) return a.s;
    var st = Math.max(0, i - 36);
    return (st > 0 ? "…" : "") + a.x.slice(st, i + 110) + "…";
  }
  function score(a, words) {
    var t = a.t.toLowerCase(), h = (a.h || "").toLowerCase(), x = a.x.toLowerCase(), c = a.c.toLowerCase();
    var s = 0;
    for (var k = 0; k < words.length; k++) {
      var w = words[k];
      var inT = t.indexOf(w) >= 0, inH = h.indexOf(w) >= 0, inX = x.indexOf(w) >= 0, inC = c.indexOf(w) >= 0;
      if (!inT && !inH && !inX && !inC) return -1;
      s += (inT ? 30 : 0) + (inH ? 8 : 0) + (inC ? 4 : 0) + Math.min(10, x.split(w).length - 1);
    }
    return s;
  }

  // ---------------- 搜索框 ----------------
  var boxes = [].slice.call(document.querySelectorAll("[data-hc-search]"));
  var browse = document.getElementById("hc-browse");
  boxes.forEach(function (wrap) {
    var input = wrap.querySelector("input"), box = wrap.querySelector(".hc-results");
    var inlineResults = wrap.classList.contains("is-hero");
    var sel = -1;
    function close() { box.hidden = true; sel = -1; if (inlineResults && browse) browse.hidden = false; }
    function select(n) {
      var hits = box.querySelectorAll(".hc-hit");
      if (!hits.length) return;
      sel = (n + hits.length) % hits.length;
      [].forEach.call(hits, function (h, i) { h.classList.toggle("is-sel", i === sel); });
      hits[sel].scrollIntoView({ block: "nearest" });
    }
    function run() {
      var q = input.value.trim().toLowerCase();
      var words = q.split(/\s+/).filter(Boolean);
      if (!words.length) { close(); return; }
      if (!index) { box.innerHTML = '<div class="hc-loading">' + LOADER + esc(box.dataset.searching) + "</div>"; box.hidden = false; }
      load().then(function (idx) {
        if (input.value.trim().toLowerCase() !== q) return;
        var res = [];
        idx.forEach(function (a) { var s = score(a, words); if (s >= 0) res.push({ a: a, s: s }); });
        res.sort(function (p, q2) { return q2.s - p.s; });
        var html = '<div class="hc-count">' + res.length + " " + esc(box.dataset.unit) + "</div>";
        html += res.length ? res.slice(0, 20).map(function (r) {
          return '<a class="hc-hit" href="' + r.a.u + '"><span class="hc-hit-t">' + mark(r.a.t, words) + '</span><span class="hc-hit-c">' +
            esc(r.a.c) + '</span><span class="hc-hit-s">' + mark(snippet(r.a, words[0]), words) + "</span></a>";
        }).join("") : '<div class="hc-empty">' + esc(box.dataset.none) + "</div>";
        box.innerHTML = html;
        box.hidden = false;
        sel = -1;
        if (inlineResults && browse) browse.hidden = true;
      }).catch(function () { box.hidden = true; });
    }
    input.addEventListener("input", run);
    input.addEventListener("focus", function () { if (input.value.trim()) run(); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); select(sel + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); select(sel - 1); }
      else if (e.key === "Enter") {
        var hits = box.querySelectorAll(".hc-hit"), go = hits[sel >= 0 ? sel : 0];
        if (go) location.href = go.getAttribute("href");
      } else if (e.key === "Escape") { input.value = ""; close(); input.blur(); }
    });
    if (!inlineResults) {
      document.addEventListener("click", function (e) { if (!wrap.contains(e.target)) close(); });
    }
  });
  // "/" 或 Ctrl+K 聚焦看得见的那个搜索框
  document.addEventListener("keydown", function (e) {
    var tag = (e.target.tagName || "").toLowerCase();
    var typing = tag === "input" || tag === "textarea" || e.target.isContentEditable;
    if ((e.key === "/" && !typing) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) {
      var vis = boxes.map(function (b) { return b.querySelector("input"); }).filter(function (i) { return i.offsetParent !== null; })[0];
      if (vis) { e.preventDefault(); vis.focus(); vis.select(); }
    }
  });
  var q0 = new URLSearchParams(location.search).get("q");
  if (q0 && boxes[0]) {
    var first = boxes.filter(function (b) { return b.offsetParent !== null; })[0] || boxes[0];
    var inp = first.querySelector("input");
    inp.value = q0;
    inp.dispatchEvent(new Event("input"));
  }

  // ---------------- 本页目录高亮 ----------------
  var tocLinks = [].slice.call(document.querySelectorAll(".hc-toc a"));
  if (tocLinks.length && "IntersectionObserver" in window) {
    var heads = tocLinks.map(function (a) { return document.getElementById(decodeURIComponent(a.getAttribute("href").slice(1))); }).filter(Boolean);
    var current = null;
    function setOn(id) {
      if (id === current) return;
      current = id;
      tocLinks.forEach(function (a) { a.classList.toggle("is-on", decodeURIComponent(a.getAttribute("href").slice(1)) === id); });
    }
    function update() {
      var y = 120, on = heads[0];
      heads.forEach(function (h) { if (h.getBoundingClientRect().top < y) on = h; });
      if (on) setOn(on.id);
    }
    addEventListener("scroll", update, { passive: true });
    update();
  }

  // ---------------- 代码复制 ----------------
  var copyT = lang === "en" ? ["Copy", "Copied"] : ["复制", "已复制"];
  document.querySelectorAll(".hc-md pre").forEach(function (pre) {
    var b = document.createElement("button");
    b.className = "hc-copy";
    b.type = "button";
    b.textContent = copyT[0];
    b.addEventListener("click", function () {
      var code = pre.querySelector("code");
      navigator.clipboard.writeText((code || pre).innerText).then(function () {
        b.textContent = copyT[1];
        setTimeout(function () { b.textContent = copyT[0]; }, 1400);
      });
    });
    pre.appendChild(b);
  });

  // ---------------- 是否有帮助（只记在本机浏览器里） ----------------
  document.querySelectorAll("[data-hc-helpful]").forEach(function (w) {
    var key = "hc_helpful:" + location.pathname, ans = w.querySelector(".hc-helpful-a");
    function show(v) {
      w.querySelectorAll("button").forEach(function (b) { b.classList.toggle("is-on", b.dataset.v === v); });
      ans.textContent = v === "yes" ? ans.dataset.yes : ans.dataset.no;
      ans.hidden = false;
    }
    try { var prev = localStorage.getItem(key); if (prev) show(prev); } catch (e) {}
    w.querySelectorAll("button").forEach(function (b) {
      b.addEventListener("click", function () {
        try { localStorage.setItem(key, b.dataset.v); } catch (e) {}
        show(b.dataset.v);
      });
    });
  });

  // ---------------- 窄屏：主题抽屉 ----------------
  function setNav(open) { body.classList.toggle("hc-nav-open", open); }
  document.querySelectorAll("[data-hc-open]").forEach(function (b) { b.addEventListener("click", function () { setNav(true); }); });
  document.querySelectorAll("[data-hc-close]").forEach(function (b) { b.addEventListener("click", function () { setNav(false); }); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") setNav(false); });
})();
