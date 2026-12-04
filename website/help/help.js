// houdini-agent.com/help 站内搜索：首次输入时加载 search-<lang>.json，标题命中优先，结果带上下文片段。
(function () {
  var input = document.getElementById("hc-q");
  var box = document.getElementById("hc-results");
  if (!input || !box) return;
  var lang = document.body.dataset.lang === "en" ? "en" : "zh";
  var browse = document.getElementById("hc-browse");
  var index = null, loading = null;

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
    var st = Math.max(0, i - 40);
    return (st > 0 ? "…" : "") + a.x.slice(st, i + 100) + "…";
  }
  function run() {
    var q = input.value.trim().toLowerCase();
    var words = q.split(/\s+/).filter(Boolean);
    if (!words.length) { box.hidden = true; if (browse) browse.hidden = false; return; }
    load().then(function (idx) {
      if (input.value.trim().toLowerCase() !== q) return;
      var res = [];
      idx.forEach(function (a) {
        var t = a.t.toLowerCase(), x = a.x.toLowerCase(), c = a.c.toLowerCase();
        if (!words.every(function (w) { return t.indexOf(w) >= 0 || x.indexOf(w) >= 0 || c.indexOf(w) >= 0; })) return;
        var score = words.reduce(function (s, w) { return s + (t.indexOf(w) >= 0 ? 20 : 0) + Math.min(10, x.split(w).length - 1); }, 0);
        res.push({ a: a, score: score });
      });
      res.sort(function (p, q2) { return q2.score - p.score; });
      var html = '<div class="hc-count">' + res.length + " " + esc(box.dataset.unit) + "</div>";
      html += res.length ? '<div class="hc-list">' + res.slice(0, 30).map(function (r) {
        return '<a class="hc-row" href="' + r.a.u + '"><span class="hc-row-title">' + mark(r.a.t, words) +
          '</span><span class="hc-row-sub"><b>' + esc(r.a.c) + "</b> · " + mark(snippet(r.a, words[0]), words) + "</span></a>";
      }).join("") + "</div>" : '<p class="hc-lead">' + esc(box.dataset.none) + "</p>";
      box.innerHTML = html;
      box.hidden = false;
      if (browse) browse.hidden = true;
    });
  }
  input.addEventListener("input", run);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") { var first = box.querySelector("a"); if (first) location.href = first.getAttribute("href"); }
    if (e.key === "Escape") { input.value = ""; run(); }
  });
  var q = new URLSearchParams(location.search).get("q");
  if (q) { input.value = q; run(); }
})();
