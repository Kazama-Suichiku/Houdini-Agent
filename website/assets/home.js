/* 首页交互：用例页签、流水线阶段、显示标记图层、功能分类、最新版本。 */
(function () {
  function group(root, btnSel, key, onPick) {
    if (!root) return;
    root.addEventListener("click", function (e) {
      var b = e.target.closest(btnSel);
      if (!b || !root.contains(b)) return;
      root.querySelectorAll(btnSel).forEach(function (x) {
        x.classList.toggle("is-on", x === b);
        x.setAttribute("aria-selected", x === b ? "true" : "false");
      });
      onPick(b.getAttribute(key));
    });
  }

  // 用例页签：切换面板，只播当前面板里的视频
  var tabs = document.querySelector("[data-tabs]");
  group(tabs, "[data-tab]", "data-tab", function (id) {
    tabs.querySelectorAll("[data-panel]").forEach(function (p) { p.classList.toggle("is-on", p.dataset.panel === id); });
    tabs.querySelectorAll("video").forEach(function (v) {
      if (v.closest("[data-panel]").dataset.panel === id) v.currentTime = 0;
      window.HA_syncVideo(v);
    });
  });

  // 流水线阶段：换网络编辑器截图和说明
  var img = document.querySelector("[data-stage-img]");
  group(document.querySelector("[data-stages]"), "[data-stage]", "data-stage", function (id) {
    img.src = "/assets/img/net_" + id + ".jpg";
    img.alt = id.toUpperCase() + " 节点网络";
    document.querySelectorAll("[data-stage-text]").forEach(function (t) { t.hidden = t.dataset.stageText !== id; });
  });

  // 显示标记：放到哪个输出节点，视口就显示哪一层
  var lImg = document.querySelector("[data-layer-img]"), flag = document.querySelector("[data-layer-flag]");
  var layers = document.querySelector("[data-layers]");
  group(layers, "[data-layer]", "data-layer", function (id) {
    var name = layers.querySelector('[data-layer="' + id + '"]').textContent.trim();
    lImg.style.opacity = ".35";
    var next = new Image();
    next.onload = function () { lImg.src = next.src; lImg.alt = name + " 视口截图"; lImg.style.opacity = ""; };
    next.src = "/assets/img/layer_" + id + ".jpg";
    flag.textContent = "Display · " + name;
  });
  // 预取图层与阶段图片，切换时不闪
  addEventListener("load", function () {
    ["terrain", "water", "waterfalls", "bridges", "wires", "instances", "all"].forEach(function (n) { new Image().src = "/assets/img/layer_" + n + ".jpg"; });
    ["s1", "s2", "s3", "s4"].forEach(function (n) { new Image().src = "/assets/img/net_" + n + ".jpg"; });
  });

  // 功能分类
  var feat = document.querySelector("[data-feat]");
  group(feat, "[data-feat-tab]", "data-feat-tab", function (id) {
    feat.querySelectorAll("[data-feat-panel]").forEach(function (p) { p.classList.toggle("is-on", p.dataset.featPanel === id); });
  });

  // 最新版本：读帮助中心生成的 /help/releases.json（与软件里「新功能」对话框同源）
  var list = document.querySelector("[data-release-items]");
  if (list) fetch("/help/releases.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (rel) {
    if (!rel) return;
    var r = rel[0];
    var dt = r.date.split("-");
    document.querySelector("[data-release-date]").innerHTML =
      '<span lang="zh">' + (+dt[0]) + "年" + (+dt[1]) + "月" + (+dt[2]) + '日</span><span lang="en">' +
      new Date(r.date + "T00:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" }) + "</span>";
    document.querySelectorAll("[data-version],[data-version-badge]").forEach(function (el) { el.textContent = r.version; });
    var K = { added: ["新增", "New"], improved: ["已改进", "Improved"], fixed: ["已修复", "Fixed"] };
    var html = "";
    ["added", "improved", "fixed"].forEach(function (k) {
      (r[k] || []).forEach(function (it) {
        html += '<li><em class="k-' + k + '"><span lang="zh">' + K[k][0] + '</span><span lang="en">' + K[k][1] + "</span></em><span>" +
          '<span lang="zh">' + esc(it.zh) + '</span><span lang="en">' + esc(it.en || it.zh) + "</span></span></li>";
      });
    });
    list.innerHTML = html;
  }).catch(function () {});
  function esc(s) { return String(s || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
})();
