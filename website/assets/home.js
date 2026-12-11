/* 首页交互与动效：首屏滚动驱动、标题逐词显色、区块淡入、Skill 浏览、一天的活、真实工程轮播、能力节点图、显示标记。 */
(function () {
  var d = document.documentElement;
  var still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var narrow = function () { return innerWidth <= 900; };
  var clamp = function (v, a, b) { return Math.max(a, Math.min(b, v)); };
  var ease = function (t) { return 1 - Math.pow(1 - t, 3); };
  var en = function () { return d.dataset.lang === "en"; };
  function L(o) { return en() ? o.en : o.zh; }
  // 演示视频每段有中英两版：<名字>.mp4 / <名字>.en.mp4（tools/record_promo.py 录制）
  function vid(src) { return en() ? src.replace(/(\.en)?\.mp4$/, ".en.mp4") : src.replace(/\.en\.mp4$/, ".mp4"); }
  // 场景截图各有两档 WebP：<名字>.webp（1400 宽）和 <名字>.760.webp；窄屏或省流量时用小图
  var smallPics = innerWidth <= 760 || !!(navigator.connection && navigator.connection.saveData);
  function pic(name) { return "/assets/img/" + name + (smallPics ? ".760.webp" : ".webp"); }
  function setVid(v, src) { var s = vid(src); v.src = s; v.poster = s.replace(".mp4", ".jpg"); }
  function esc(s) { return String(s || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function bi(o) { return '<span lang="zh">' + esc(o.zh) + '</span><span lang="en">' + esc(o.en) + "</span>"; }
  function progress(el) {
    var r = el.getBoundingClientRect();
    return clamp(-r.top / Math.max(1, r.height - innerHeight), 0, 1);
  }

  /* ---------------- 首屏 ---------------- */
  var hero = document.querySelector("[data-hero]");
  var tiles = [].slice.call(document.querySelectorAll(".tile"));
  var copy = document.querySelector("[data-hero-copy]");
  var stage = document.querySelector("[data-hero-stage]");
  var clipV = stage.querySelector("video");
  var clips = clipV.dataset.clips.split("|");
  var clipTabs = [].slice.call(stage.querySelectorAll("[data-clip]"));
  var clipIdx = 0, stageOn = false;
  clipTabs.forEach(function (b) { b.appendChild(document.createElement("i")); });
  tiles.forEach(function (t) {
    t._x = parseFloat(t.style.getPropertyValue("--x"));
    t._y = parseFloat(t.style.getPropertyValue("--y"));
    t._z = parseFloat(t.style.getPropertyValue("--z")) || 1;
  });
  function setClip(i, play) {
    clipIdx = (i + clips.length) % clips.length;
    clipTabs.forEach(function (b, k) { b.classList.toggle("is-on", k === clipIdx); b.querySelector("i").style.width = "0"; });
    setVid(clipV, clips[clipIdx]);
    if (play) clipV.play().catch(function () {});
  }
  clipTabs.forEach(function (b, k) { b.addEventListener("click", function () { clipV.dataset.user = ""; setClip(k, true); }); });
  clipV.addEventListener("ended", function () { setClip(clipIdx + 1, true); });
  clipV.addEventListener("timeupdate", function () {
    var i = clipTabs[clipIdx].querySelector("i");
    if (clipV.duration) i.style.width = (100 * clipV.currentTime / clipV.duration) + "%";
  });
  setVid(clipV, clips[0]);
  function syncClip(visible) {
    if (visible && !still && clipV.dataset.user !== "paused") { if (clipV.paused) clipV.play().catch(function () {}); }
    else if (!visible && !clipV.paused) clipV.pause();
  }
  function heroFrame() {
    if (narrow()) {
      copy.style.cssText = ""; stage.style.cssText = "";
      var r = stage.getBoundingClientRect();
      syncClip(r.top < innerHeight * .8 && r.bottom > innerHeight * .2);
      return;
    }
    var p = progress(hero);
    tiles.forEach(function (t) {
      var k = p * t._z;
      t.style.setProperty("--dx", ((t._x - 50) * 22 * k).toFixed(1) + "px");
      t.style.setProperty("--dy", ((t._y - 50) * 12 * k).toFixed(1) + "px");
      t.style.setProperty("--o", clamp(1 - p * 1.7, 0, 1).toFixed(3));
    });
    copy.style.setProperty("--co", clamp(1 - p * 3.2, 0, 1).toFixed(3));
    copy.style.setProperty("--cy", (-p * 180).toFixed(1) + "px");
    copy.style.pointerEvents = p > .25 ? "none" : "";
    var t = clamp((p - .1) / .5, 0, 1);
    stage.style.setProperty("--ss", (.42 + .58 * ease(t)).toFixed(4));
    stage.style.setProperty("--so", clamp(t * 2.2, 0, 1).toFixed(3));
    stage.style.pointerEvents = t > .5 ? "" : "none";
    var r2 = hero.getBoundingClientRect();
    syncClip(t > .45 && r2.bottom > innerHeight * .35);
    stageOn = t > .45;
  }

  /* ---------------- 标题逐词 / 逐字显色 ---------------- */
  var wordHeads = [].slice.call(document.querySelectorAll("[data-words]"));
  wordHeads.forEach(function (h) {
    h.querySelectorAll("[lang]").forEach(function (s) {
      var zh = s.getAttribute("lang") === "zh";
      var parts = zh ? Array.from(s.textContent) : s.textContent.split(/(\s+)/);
      s.innerHTML = parts.map(function (w) { return /^\s+$/.test(w) ? w : '<span class="w">' + esc(w) + "</span>"; }).join("");
    });
  });
  function wordsFrame() {
    wordHeads.forEach(function (h) {
      var r = h.getBoundingClientRect();
      var t = still ? 1 : clamp((innerHeight * .88 - r.top) / (innerHeight * .38), 0, 1);
      h.querySelectorAll("[lang]").forEach(function (s) {
        var ws = s.querySelectorAll(".w"), n = Math.round(t * ws.length);
        ws.forEach(function (w, i) { w.classList.toggle("is-in", i < n); });
      });
    });
  }

  /* ---------------- 淡入 ---------------- */
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("is-in"); io.unobserve(e.target); } });
  }, { threshold: .2 });
  document.querySelectorAll("[data-reveal]").forEach(function (el) { io.observe(el); });

  /* ---------------- 支持的软件：Unreal / Unity / Blender 切换 ---------------- */
  var apps = document.querySelector("[data-apps]");
  if (apps) {
    var appTabs = [].slice.call(apps.querySelectorAll("[data-app]"));
    var appPanels = [].slice.call(apps.querySelectorAll("[data-app-panel]"));
    var showApp = function (i, focus) {
      appTabs.forEach(function (t, k) { t.classList.toggle("is-on", k === i); t.setAttribute("aria-selected", k === i); t.tabIndex = k === i ? 0 : -1; });
      appPanels.forEach(function (p, k) { p.hidden = k !== i; p.classList.toggle("is-on", k === i); });
      if (focus) appTabs[i].focus();
    };
    appTabs.forEach(function (t, k) {
      t.addEventListener("click", function () { showApp(k); });
      t.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); showApp((k + (e.key === "ArrowRight" ? 1 : appTabs.length - 1)) % appTabs.length, true); }
      });
    });
    showApp(0);
  }

  /* ---------------- Skill 书架：读 /help/skills.json（构建帮助中心时从真实 SKILL.md 生成，只含说明和章节标题） ----------------
     看到这一块时自动轮播几个典型任务：Agent 先载入对应 Skill、逐行读完再动手。用户点了任何一个就停止轮播。 */
  var shelf = document.querySelector("[data-shelf]");
  var skillDoc = shelf.querySelector("[data-skill-doc]");
  var skillPre = skillDoc.querySelector("pre"), skillProg = skillDoc.querySelector("[data-prog]"), skillStatus = skillDoc.querySelector("[data-status]");
  var skillBtns = [].slice.call(shelf.querySelectorAll("[data-skill]"));
  var groupTabs = [].slice.call(shelf.querySelectorAll("[data-group]"));
  var SK = null, skillCur = "sop-modeling", skillAsk = null, skillRun = 0, skillAuto = !still, shelfSeen = false, autoIdx = 0, autoTimer = 0;
  var TASKS = [
    { id: "sop-modeling", zh: "给这个箱子倒角，再挖出把手孔", en: "Bevel this crate and cut out the handle holes" },
    { id: "pyro", zh: "做一团从地面升起的浓烟", en: "Make thick smoke rising from the ground" },
    { id: "terrain-heightfield", zh: "做一片有侵蚀痕迹的山谷", en: "Build a valley with erosion detail" },
    { id: "vellum", zh: "让这块布盖到桌上", en: "Drape this cloth over the table" },
    { id: "kinefx", zh: "把这套动作重定向到新骨架", en: "Retarget this motion to the new skeleton" },
    { id: "ue-pcg", zh: "在 UE 里用 PCG 沿路边撒树", en: "Scatter trees along the road with PCG in UE" },
    { id: "unity-terrain", zh: "把 Houdini 导出的高度场做成 Unity 地形", en: "Turn the Houdini heightfield into a Unity terrain" }
  ];
  function groupOf(id) { var b = shelf.querySelector('[data-skill="' + id + '"]'); return b ? +b.parentNode.dataset.chips : 0; }
  function showGroup(g) {
    groupTabs.forEach(function (t) { var on = +t.dataset.group === g; t.classList.toggle("is-on", on); t.setAttribute("aria-selected", on); });
    shelf.querySelectorAll("[data-chips]").forEach(function (c) { c.classList.toggle("is-on", +c.dataset.chips === g); });
  }
  function docLines(id, s) {
    var L = [{ c: "fm", h: "---" }, { h: '<span class="k">name:</span> ' + esc(id) }];
    if (s) {
      L.push({ h: '<span class="k">description:</span> ' + esc(s.desc) }, { c: "fm", h: "---" });
      s.toc.forEach(function (t) { L.push({ c: /^# /.test(t) ? "h" : "h2", h: esc(t) }); });
    }
    return L;
  }
  function skillFoot(id, s, done, k) {
    if (!s) return "";
    if (!done) return en() ? "Reading… " + k + " / " + s.toc.length : "读取中… " + k + " / " + s.toc.length;
    var checked = id.indexOf("ue-") !== 0 && id.indexOf("unity-") !== 0;
    return '<span class="ok">✓</span> ' + (en() ? "Loaded · " + s.lines + " lines" + (s.refs ? " · " + s.refs + " reference file" + (s.refs > 1 ? "s" : "") : "") + (checked ? " · names checked" : "")
                                              : "已载入 · " + s.lines + " 行" + (s.refs ? " · " + s.refs + " 份参考文档" : "") + (checked ? " · 名称已核对" : ""));
  }
  // animate=false：立即整页显示（切换语言、减少动态效果时）
  function showSkill(id, ask, animate) {
    if (ask !== undefined) skillAsk = ask;
    skillCur = id;
    var run = ++skillRun, s = SK && SK[id];
    skillBtns.forEach(function (b) { b.classList.toggle("is-on", b.dataset.skill === id); });
    showGroup(groupOf(id));
    skillDoc.querySelector("[data-ask]").textContent = skillAsk ? (en() ? skillAsk.en : skillAsk.zh) : "/" + id;
    skillDoc.querySelector(".path").textContent = (id.indexOf("ue-") === 0 ? "plugins/unreal/skills/" : id.indexOf("unity-") === 0 ? "plugins/unity/skills/" : "skills/") + id + "/SKILL.md";
    var L = docLines(id, s);
    skillPre.innerHTML = "";
    if (!animate || still || !s) {
      skillPre.innerHTML = L.map(function (l) { return '<span class="' + (l.c || "") + '">' + l.h + "</span>"; }).join("");
      skillProg.style.width = s ? "100%" : "0";
      skillStatus.innerHTML = skillFoot(id, s, true);
      return Promise.resolve();
    }
    skillProg.style.width = "0";
    return new Promise(function (resolve) {
      var i = 0, prev = null;
      (function step() {
        if (run !== skillRun) return resolve();
        if (prev) prev.classList.remove("is-reading");
        if (i >= L.length) { skillProg.style.width = "100%"; skillStatus.innerHTML = skillFoot(id, s, true); return resolve(); }
        var el = document.createElement("span");
        el.className = (L[i].c || "") + " is-reading";
        el.innerHTML = L[i].h;
        skillPre.appendChild(el); prev = el;
        skillPre.scrollTop = Math.max(0, el.offsetTop - skillPre.offsetTop - skillPre.clientHeight * .55);
        skillProg.style.width = Math.round((i + 1) / L.length * 100) + "%";
        skillStatus.innerHTML = skillFoot(id, s, false, Math.max(0, i - 3));
        i++;
        setTimeout(step, i === 3 ? 520 : 150);
      })();
    });
  }
  function stopAuto() { skillAuto = false; clearTimeout(autoTimer); }
  function autoNext() {
    if (!skillAuto || !shelfSeen) return;
    var t = TASKS[autoIdx++ % TASKS.length];
    showSkill(t.id, t, true).then(function () { if (skillAuto) autoTimer = setTimeout(autoNext, 2600); });
  }
  skillBtns.forEach(function (b) { b.addEventListener("click", function () { stopAuto(); showSkill(b.dataset.skill, null, true); }); });
  groupTabs.forEach(function (t) {
    t.addEventListener("click", function () {
      stopAuto();
      var first = shelf.querySelector('[data-chips="' + t.dataset.group + '"] [data-skill]').dataset.skill;
      showSkill(first, null, true);
    });
  });
  new IntersectionObserver(function (es) {
    var vis = es[0].isIntersecting, was = shelfSeen;
    shelfSeen = vis;
    if (!vis) { clearTimeout(autoTimer); skillRun++; return; }
    if (!was && skillAuto && SK) autoNext();
  }, { threshold: .35 }).observe(shelf);
  showSkill(skillCur, TASKS[0]);
  fetch("/help/skills.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
    SK = j;
    if (shelfSeen && skillAuto) autoNext(); else showSkill(skillCur, skillAsk);
  }).catch(function () {});

  /* ---------------- 同一个要求，两种做法：两边的过程逐行出现，看到时自动切下一项 ---------------- */
  var vs = document.querySelector("[data-vs]");
  var vsTabs = [].slice.call(vs.querySelectorAll("[data-vs]"));
  vs.querySelector("[data-vs-mark]").innerHTML = document.querySelector(".top .brand svg").innerHTML;
  // 每行：[类型, 中文, 英文]；tool 行用 "工具名|说明"
  var VS = [
    { ask: ["给 box1 的边倒角，分 3 段", "Bevel the edges of box1 with 3 segments"],
      gen: [["say", "好的，加一个 PolyBevel 再设分段。", "Sure, adding a PolyBevel and setting segments."],
            ["code", 'bevel.parm("segments").set(3)', 'bevel.parm("segments").set(3)'],
            ["err", "AttributeError: 'NoneType' object has no attribute 'set'", "AttributeError: 'NoneType' object has no attribute 'set'"],
            ["say", "参数名不对，换一个再试……（第 3 次）", "Wrong parameter name, trying another… (attempt 3)"]],
      ha: [["tool", "sop-modeling|先读 Skill 里的 PolyBevel 一节", "sop-modeling|reads the PolyBevel part of the skill"],
           ["tool", "search_node_types|polybevel → polybevel::3.0", "search_node_types|polybevel → polybevel::3.0"],
           ["tool", "get_node_parameters|在你的 Houdini 里核对分段参数", "get_node_parameters|confirms the segments parameter in your Houdini"],
           ["tool", "batch_set_parameters|一次设好", "batch_set_parameters|set in one go"]] },
    { ask: ["沿地面上的曲线摆一排栅栏", "Line a fence along the curve on the ground"],
      gen: [["say", "我写了一段 180 行的 Python，一次跑完。", "I wrote a 180-line Python script and ran it in one go."],
            ["err", "hou.OperationFailed  (line 143)", "hou.OperationFailed  (line 143)"],
            ["say", "场景停在一半：建了 9 个节点，线没接完，不清楚是哪一步出的错。", "The scene is half built: 9 nodes, wiring unfinished, unclear which step failed."]],
      ha: [["tool", "create_nodes_batch|建好 6 个节点", "create_nodes_batch|6 nodes created"],
           ["tool", "connect_nodes|按顺序接好", "connect_nodes|wired in order"],
           ["tool", "create_wrangle_node|让栅栏朝向曲线方向", "create_wrangle_node|orients posts along the curve"],
           ["tool", "set_display_flag|显示在 OUT_fence", "set_display_flag|display on OUT_fence"],
           ["sub", "每一步都有返回结果，出错就停在那一步修。", "Each step reports back; a failure stops right there to be fixed."]] },
    { ask: ["把这套地形流水线收个尾", "Wrap up this terrain pipeline"],
      gen: [["say", "脚本跑完了，没有报错，完成。", "The script ran without errors. Done."],
            ["err", "显示标记还在 noise1 上，merge2 没接进输出", "Display flag still on noise1; merge2 never reaches the output"]],
      ha: [["tool", "check_errors|0 个 cook 错误", "check_errors|0 cook errors"],
           ["tool", "verify_and_summarize|发现孤立节点 merge2", "verify_and_summarize|found orphan node merge2"],
           ["tool", "connect_nodes|把 merge2 接回 OUT", "connect_nodes|merge2 wired back into OUT"],
           ["tool", "set_display_flag|显示标记移到 OUT", "set_display_flag|display flag moved to OUT"],
           ["sub", "复查通过以后才说做完。", "Only calls it done after the check passes."]] },
    { ask: ["河道看起来对吗？", "Does the river look right?"],
      gen: [["say", "我看不到你的视口，麻烦你自己检查一下。", "I can't see your viewport. Please check it yourself."]],
      ha: [["tool", "capture_viewport|截取当前视口", "capture_viewport|captures the viewport"],
           ["shot", pic("layer_all"), pic("layer_all")],
           ["say", "河道是连通的。北边那段水面偏宽，要收窄一些吗？", "The river is continuous. The northern stretch looks wide; narrow it?"]] },
    { ask: ["刚才第 3 步改坏了，退回去", "Step 3 broke things, roll it back"],
      gen: [["say", "没法只撤销那一步，只能一路按撤销。", "There's no way to undo just that step, so it's undo all the way back."],
            ["code", "Ctrl+Z × 40", "Ctrl+Z × 40"],
            ["err", "顺带撤掉了你后来手动改的参数", "Also undid parameters you changed by hand afterwards"]],
      ha: [["tool", "restore_checkpoint|回到第 3 步之前", "restore_checkpoint|back to just before step 3"],
           ["sub", "其它改动都在，.hip 文件没被动过。", "Everything else stays, and your .hip file is untouched."]] }
  ];
  var vsCur = 0, vsRun = 0, vsAuto = !still, vsSeen = false, vsTimer = 0;
  function vsLine(l) {
    var t = en() ? l[2] : l[1];
    if (l[0] === "tool") { var p = t.split("|"); return '<div class="tool">' + esc(p[0]) + (p[1] ? " <small>" + esc(p[1]) + "</small>" : "") + "</div>"; }
    if (l[0] === "shot") return '<div class="shot"><img src="' + esc(t) + '" alt=""></div>';
    return '<div class="' + l[0] + '">' + esc(t) + "</div>";
  }
  function showVs(i, animate) {
    vsCur = i; var run = ++vsRun, v = VS[i];
    clearTimeout(vsTimer);
    vsTabs.forEach(function (t, k) {
      t.classList.toggle("is-on", k === i); t.setAttribute("aria-selected", k === i);
      var bar = t.querySelector("i"); bar.style.transition = "none"; bar.style.width = "0";
    });
    vs.querySelector("[data-vs-ask]").textContent = en() ? v.ask[1] : v.ask[0];
    var gen = vs.querySelector("[data-vs-gen]"), ha = vs.querySelector("[data-vs-ha]");
    gen.innerHTML = v.gen.map(vsLine).join(""); ha.innerHTML = v.ha.map(vsLine).join("");
    var rows = [].slice.call(gen.children).concat([].slice.call(ha.children));
    if (!animate || still) { rows.forEach(function (r) { r.classList.add("is-in"); }); return; }
    // 左右交替出现：先通用 Agent 一行，再 Houdini Agent 一行
    var order = [], g = [].slice.call(gen.children), h = [].slice.call(ha.children);
    for (var k = 0; k < Math.max(g.length, h.length); k++) { if (g[k]) order.push(g[k]); if (h[k]) order.push(h[k]); }
    order.forEach(function (r, k) { setTimeout(function () { if (run === vsRun) r.classList.add("is-in"); }, 180 + k * 260); });
    if (vsAuto && vsSeen) {
      var dur = 180 + order.length * 260 + 3800, bar = vsTabs[i].querySelector("i");
      requestAnimationFrame(function () { requestAnimationFrame(function () {
        if (run !== vsRun) return;
        bar.style.transition = "width " + dur + "ms linear"; bar.style.width = "100%";
      }); });
      vsTimer = setTimeout(function () { if (run === vsRun && vsAuto && vsSeen) showVs((i + 1) % VS.length, true); }, dur);
    }
  }
  vsTabs.forEach(function (t, k) { t.addEventListener("click", function () { vsAuto = false; showVs(k, true); }); });
  new IntersectionObserver(function (es) {
    var was = vsSeen; vsSeen = es[0].isIntersecting;
    if (vsSeen && !was) showVs(vsCur, true);
    if (!vsSeen) { vsRun++; clearTimeout(vsTimer); }
  }, { threshold: .4 }).observe(vs);
  showVs(0, false);

  /* ---------------- 一天的活 ---------------- */
  var DAY = [
    { panel: "#ecd8c8", dock: ["sop", "hda", "skill", "flag", "vp"], img: pic("layer_all"), cap: "PREVIEW_ALL",
      prompt: { zh: "沿河谷搭一个森林场景：地形和河网、村落和道路、植被和水系，再摆上建筑、桥、电线和树。每个阶段做成能复用的资产，每个图层都要能单独看", en: "Build a forest along a river valley: terrain and rivers, villages and roads, vegetation and water, then buildings, bridges, power lines and trees. Make each stage a reusable asset and let me view every layer on its own" },
      steps: [{ zh: "载入地形 Skill，列好五项待办", en: "Loaded the terrain skill, wrote a five-item to-do list" },
              { zh: "地形与河网 → 村落与道路 → 群落与水系 → 建筑、桥、电线与植被", en: "Terrain & rivers → villages & roads → biomes & water → buildings, bridges, wires & trees" },
              { zh: "每段存成数字资产，拆出 6 个输出图层", en: "Saved each stage as a digital asset, split out 6 output layers" },
              { zh: "检查 1244 个节点：0 个错误", en: "Checked 1,244 nodes: 0 errors" }] },
    { panel: "#d6d3e6", dock: ["sop", "flag", "vp"], img: pic("layer_water"), cap: "OUT_WATER",
      prompt: { zh: "把每个输出图层都单独显示检查一遍，再查查有没有报错", en: "Show each output layer on its own, then check for errors" },
      steps: [{ zh: "计划：4 步，只读检查，等你确认", en: "Plan: 4 read-only steps, waiting for approval" },
              { zh: "列出 6 个输出图层", en: "Listed 6 output layers" },
              { zh: "逐层切显示标记并截图", en: "Moved the display flag layer by layer and captured each" },
              { zh: "0 个错误，12 个警告；显示标记回到 PREVIEW_ALL", en: "0 errors, 12 warnings; display flag back on PREVIEW_ALL" }] },
    { panel: "#c9dccf", dock: ["skill", "meshy"], img: "/assets/img/chest_3d.jpg", cap: "/obj/treasure_chest",
      prompt: { zh: "画 3 张奇幻宝箱的概念图让我挑，再把选中的做成 3D 模型", en: "Draw 3 fantasy treasure chest concepts, then turn the one I pick into a 3D model" },
      steps: [{ zh: "载入 Meshy Skill，画了 3 张概念图", en: "Loaded the Meshy skill, drew 3 concepts" },
              { zh: "你选了第二张", en: "You picked the second one" },
              { zh: "生成带 PBR 贴图的模型", en: "Generated a model with PBR textures" },
              { zh: "导入 /obj/treasure_chest", en: "Imported to /obj/treasure_chest" }] },
  ];
  var day = document.querySelector("[data-day]");
  var dayItems = [].slice.call(day.querySelectorAll(".day-item"));
  var rail = [].slice.call(day.querySelectorAll("[data-goto]"));
  var panel = day.querySelector(".day-panel");
  var typed = day.querySelector("[data-typed]"), pbox = day.querySelector(".prompt-box");
  var stepsEl = day.querySelector("[data-steps]"), result = day.querySelector("[data-result]");
  var dockEls = [].slice.call(day.querySelectorAll("[data-dock] [data-t]"));
  var dayIdx = -1, runId = 0, dayVisible = false;
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  async function runDay(i) {
    var id = ++runId, s = DAY[i];
    dayItems.forEach(function (el, k) { el.classList.toggle("is-on", k === i); });
    rail.forEach(function (el, k) { el.classList.toggle("is-on", k === i); });
    dockEls.forEach(function (el) { el.classList.toggle("is-on", s.dock.indexOf(el.dataset.t) >= 0); });
    panel.style.setProperty("--panel", s.panel);
    pbox.classList.remove("is-sent");
    typed.textContent = "";
    stepsEl.innerHTML = "";
    result.classList.remove("is-in");
    result.querySelector("img").src = s.img;
    result.querySelector("figcaption").textContent = s.cap;
    var text = L(s.prompt);
    if (still) typed.textContent = text;
    else for (var c = 0; c < text.length; c++) {
      if (id !== runId) return;
      typed.textContent = text.slice(0, c + 1);
      await wait(en() ? 14 : 34);
    }
    await wait(350);
    if (id !== runId) return;
    pbox.classList.add("is-sent");
    for (var k = 0; k < s.steps.length; k++) {
      var li = document.createElement("li");
      li.innerHTML = bi(s.steps[k]);
      stepsEl.appendChild(li);
      await wait(60);
      li.classList.add("is-in");
      await wait(still ? 0 : 650);
      if (id !== runId) return;
      li.classList.add("is-done");
    }
    await wait(300);
    if (id === runId) result.classList.add("is-in");
  }
  function setDay(i) { if (i !== dayIdx) { dayIdx = i; runDay(i); } }
  rail.forEach(function (el, k) {
    el.addEventListener("click", function () {
      if (narrow()) { dayIdx = -1; setDay(k); return; }
      var top = day.getBoundingClientRect().top + scrollY;
      scrollTo({ top: top + (day.offsetHeight - innerHeight) * (k + .5) / DAY.length, behavior: "smooth" });
    });
  });
  day.querySelector("[data-replay]").addEventListener("click", function () { runDay(Math.max(dayIdx, 0)); });
  function dayFrame() {
    var r = day.getBoundingClientRect();
    var vis = r.top < innerHeight * .6 && r.bottom > innerHeight * .4;
    if (narrow()) { if (vis && dayIdx < 0) setDay(0); return; }
    if (!vis) return;
    setDay(Math.min(DAY.length - 1, Math.floor(progress(day) * DAY.length)));
  }

  /* ---------------- 真实工程轮播 ---------------- */
  var STORY = [
    { img: pic("layer_all"), inset: "/assets/img/net_forest.jpg",
      q: { zh: "这个河谷森林场景，从地形到电线杆，是 Houdini Agent 一段一段搭出来的。", en: "This forest valley, from the terrain to the power poles, was built stage by stage by Houdini Agent." },
      m: { zh: "forest_scene_v2.hip · 4 个阶段 · 1244 个节点 · 0 个错误", en: "forest_scene_v2.hip · 4 stages · 1,244 nodes · 0 errors" } },
    { img: pic("layer_terrain"), inset: "/assets/img/net_s1.jpg",
      q: { zh: "先定河网，再生成地形，沿着河道往下切。", en: "Rivers first, then the terrain, carved along the river beds." },
      m: { zh: "S1_TERRAIN · river_network → terrain_hf → water_carve", en: "S1_TERRAIN · river_network → terrain_hf → water_carve" } },
    { img: pic("cam_village"), inset: "/assets/img/net_s2.jpg",
      q: { zh: "在地形上选村址、修路、排布村落，再把土地利用写回地形。", en: "It picks village sites, lays roads and plots, then writes land use back into the terrain." },
      m: { zh: "S2_PLAN · settlement_sites → road_network → settlement_layout → land_use", en: "S2_PLAN · settlement_sites → road_network → settlement_layout → land_use" } },
    { img: pic("layer_waterfalls"), inset: "/assets/img/net_s3.jpg",
      q: { zh: "按海拔和坡度分出植被群落，再做湖面和瀑布。", en: "Biomes by altitude and slope, then lakes and waterfalls." },
      m: { zh: "S3_ECOLOGY · biomes → water_system → terrain_shade", en: "S3_ECOLOGY · biomes → water_system → terrain_shade" } },
    { img: pic("cam_power"), inset: "/assets/img/net_s4.jpg",
      q: { zh: "最后摆上建筑、桥、电线和树，统一做一次碰撞避让。", en: "Finally buildings, bridges, power lines and trees, with one collision pass at the end." },
      m: { zh: "S4_PLACEMENT · power_lines → buildings → bridges → ecosystem → COLLIDE_*", en: "S4_PLACEMENT · power_lines → buildings → bridges → ecosystem → COLLIDE_*" } },
    { video: true,
      q: { zh: "在 Houdini 21 里打开它，逐个阶段、逐个图层看一遍。", en: "Open it in Houdini 21 and walk through every stage and layer." },
      m: { zh: "Houdini 21 实录 · 视口 + 网络编辑器", en: "Recorded in Houdini 21 · viewport + network editor" } },
  ];
  var story = document.querySelector("[data-story]");
  var sImg = story.querySelector("[data-story-img]"), sInset = story.querySelector("[data-story-inset]");
  var sVid = story.querySelector("[data-story-video]"), sQuote = story.querySelector("[data-story-quote]");
  var sMeta = story.querySelector("[data-story-meta]"), sDots = story.querySelector("[data-story-dots]");
  var sIdx = 0;
  setVid(sVid, sVid.getAttribute("src"));
  sDots.innerHTML = STORY.map(function (_, i) { return '<button aria-label="' + (i + 1) + '"></button>'; }).join("");
  var dots = [].slice.call(sDots.children);
  function showStory(i) {
    sIdx = (i + STORY.length) % STORY.length;
    var s = STORY[sIdx];
    dots.forEach(function (b, k) { b.classList.toggle("is-on", k === sIdx); });
    sQuote.style.opacity = 0;
    setTimeout(function () {
      sQuote.innerHTML = bi(s.q);
      sMeta.innerHTML = bi(s.m);
      sQuote.style.opacity = 1;
    }, 180);
    if (s.video) {
      sImg.hidden = sInset.hidden = true; sVid.hidden = false;
      sVid.currentTime = 0; sVid.play().catch(function () {});
    } else {
      sVid.pause(); sVid.hidden = true; sImg.hidden = sInset.hidden = false;
      sImg.src = s.img; sInset.src = s.inset;
    }
  }
  story.querySelector("[data-story-prev]").addEventListener("click", function () { showStory(sIdx - 1); });
  story.querySelector("[data-story-next]").addEventListener("click", function () { showStory(sIdx + 1); });
  dots.forEach(function (b, k) { b.addEventListener("click", function () { showStory(k); }); });
  showStory(0);

  /* ---------------- 能力节点图 ---------------- */
  var G = [
    { zh: "把事做完", en: "Get it done", a: -150, leaves: [
      ["Agent / Ask / Plan", "Agent / Ask / Plan", "chat/modes/", "直接动手、只读回答，或先出计划等你确认。", "Act, answer read-only, or plan first and wait for approval."],
      ["边做边说", "Talk while it works", "chat/composer/", "它工作时也能继续发消息、排队或插话。", "Keep sending messages while it works — queue them or steer."],
      ["任务面板", "Tasks panel", "tasks/tasks-panel/", "正在运行的对话、后台命令和 Meshy 生成集中在一处。", "Running chats, background commands and Meshy jobs in one place."],
      ["定时与值班", "Scheduled tasks", "tasks/scheduled/", "按间隔巡检场景，或在某个时间点做一件事。", "Check the scene on an interval or run something at a set time."],
      ["推理强度", "Reasoning effort", "models/effort-context/", "按任务难度调推理强度，长对话自动压缩上下文。", "Match effort to the task; long chats compact automatically."]] },
    { zh: "接入工具", en: "Access tools", a: -30, leaves: [
      ["Unreal Engine", "Unreal Engine", "extend/unreal/", "开启插件后，像操作 Houdini 一样操作正在运行的 Unreal 编辑器。", "With the plugin on, it drives a running Unreal Editor like it drives Houdini."],
      ["Meshy 3D", "Meshy 3D", "meshy/meshy-generate/", "出概念图、生成带贴图的模型并导入 Houdini。", "Concept images and textured models, imported into Houdini."],
      ["Meshy 资产库", "Meshy library", "meshy/asset-library/", "账号下生成过的模型和图片，一键导入或交给 Agent 接着做。", "Everything your account generated — import it or hand it back."],
      ["多家模型", "Many models", "models/providers/", "支持多家供应商和任何 OpenAI / Anthropic 兼容接口。", "Many providers plus any OpenAI- or Anthropic-compatible endpoint."],
      ["订阅账号登录", "Subscription sign-in", "models/subscription/", "用 ChatGPT、Claude 或 Google 账号登录，不需要 API Key。", "Sign in with ChatGPT, Claude or Google — no API key."],
      ["MCP 与 hooks", "MCP & hooks", "extend/mcp-hooks/", "接入外部 MCP 服务器，或在关键时刻运行你自己的命令。", "Add external MCP servers or run your own commands at key moments."]] },
    { zh: "按你的方式", en: "Make it yours", a: 25, leaves: [
      ["Skill", "Skills", "extend/skills/", "41 份 Houdini、16 份 Unreal 领域手册，也能放你团队自己的。", "41 Houdini and 16 Unreal playbooks — add your team's own too."],
      ["插件", "Plugins", "extend/plugins/", "接入 Houdini 之外的软件，每个插件单独开关。", "Reach software beyond Houdini; each plugin toggles on its own."],
      ["HOUDINI_AGENT.md", "HOUDINI_AGENT.md", "memory/instructions/", "写下命名规范、单位、渲染器等长期规则。", "Standing rules: naming, units, renderer and more."],
      ["场景面板", "Scene panels", "panels/scene-panels/", "把关键参数整理成滑块和开关，不进节点也能调。", "Key parameters as sliders and toggles — no node diving."]] },
    { zh: "始终可控", en: "Stay in control", a: 150, leaves: [
      ["执行前确认", "Confirm first", "chat/confirm-undo/", "改场景前先征得你同意。", "Asks before it edits the scene."],
      ["逐项撤销", "Undo item by item", "chat/confirm-undo/", "每批改动都能逐项或一次撤销。", "Undo each change or the whole batch."],
      ["检查点", "Checkpoints", "chat/checkpoints/", "自动给场景存快照，随时回滚，不动你的 .hip。", "Automatic scene snapshots to roll back to, without touching your .hip."],
      ["数据留在本机", "Data stays local", "privacy/data-storage/", "对话、记忆和设置保存在你的电脑上。", "Chats, memory and settings live on your computer."]] },
    { zh: "连上 Houdini", en: "Connect Houdini", a: 95, leaves: [
      ["Houdini 19.5+", "Houdini 19.5+", "start/install-launch/", "Windows 10 / 11，Houdini 19.5 及以上。", "Windows 10 / 11 with Houdini 19.5 or newer."],
      ["多个实例", "Several sessions", "start/connect-houdini/", "同时连接多个 Houdini，在它们之间切换。", "Connect several Houdini sessions and switch between them."],
      ["不开 Houdini 也能用", "Works offline from Houdini", "trouble/houdini-offline/", "聊天、模型设置和 Meshy 不依赖 Houdini。", "Chat, model setup and Meshy work without Houdini."],
      ["快捷键", "Shortcuts", "app/keyboard/", "常用操作都有快捷键。", "Keyboard shortcuts for common actions."]] },
    { zh: "不用从头来", en: "Don't start over", a: -95, leaves: [
      ["长期记忆", "Memory", "memory/memory/", "跨会话记住你的偏好和项目信息，可查看和删除。", "Remembers preferences and project facts across chats."],
      ["会话管理", "Sessions", "chat/sessions/", "查找、置顶、分叉、导出会话，重启后都还在。", "Find, pin, fork and export chats; they survive restarts."],
      ["后台更新", "Background updates", "app/updates/", "新版本在后台下载，方便时重启一次就好。", "Updates download in the background; restart when convenient."]] },
  ];
  var graph = document.querySelector("[data-graph]"), hint = document.querySelector("[data-graph-hint]");
  var hintDefault = hint.innerHTML;
  var gEls = [];
  function buildGraph() {
    var helpBase = en() ? "/help/en/" : "/help/";
    var html = '<svg aria-hidden="true"></svg><div class="gnode center"><svg viewBox="0 0 100 100" fill="currentColor"><path d="M65.64 22.35 A17.00 17.00 0 1 0 49.10 45.98 A14.50 14.50 0 0 1 65.64 22.35Z"/><path d="M81.13 56.33 A17.00 17.00 0 1 0 53.55 47.90 A14.50 14.50 0 0 1 81.13 56.33Z"/><path d="M53.60 81.57 A17.00 17.00 0 1 0 53.09 52.73 A14.50 14.50 0 0 1 53.60 81.57Z"/><path d="M21.09 63.18 A17.00 17.00 0 1 0 48.36 53.78 A14.50 14.50 0 0 1 21.09 63.18Z"/><path d="M28.54 26.58 A17.00 17.00 0 1 0 45.90 49.61 A14.50 14.50 0 0 1 28.54 26.58Z"/></svg>Houdini Agent</div>';
    G.forEach(function (c, ci) {
      html += '<div class="gnode cat" data-c="' + ci + '">' + bi(c) + "</div>";
      c.leaves.forEach(function (l, li) {
        html += '<a class="gnode leaf" data-c="' + ci + '" data-l="' + li + '" href="' + helpBase + l[2] + '">' + bi({ zh: l[0], en: l[1] }) + "</a>";
      });
    });
    graph.innerHTML = html;
    layoutGraph();
  }
  function layoutGraph() {
    if (narrow()) return;
    var W = graph.clientWidth, H = graph.clientHeight, cx = W / 2, cy = H / 2;
    var rx = Math.min(W * .26, 300), ry = H * .3;
    var paths = [];
    graph.querySelector(".center").style.cssText = "left:" + cx + "px;top:" + cy + "px";
    G.forEach(function (c, ci) {
      var a = c.a * Math.PI / 180, x = cx + Math.cos(a) * rx, y = cy + Math.sin(a) * ry;
      var cat = graph.querySelector('.cat[data-c="' + ci + '"]');
      cat.style.cssText = "left:" + x + "px;top:" + y + "px";
      paths.push({ c: ci, d: "M" + cx + " " + cy + " Q" + (cx + x) / 2 + " " + cy + " " + x + " " + y });
      var n = c.leaves.length, span = 70;
      c.leaves.forEach(function (_, li) {
        var aa = a + ((li - (n - 1) / 2) * span / Math.max(1, n - 1)) * Math.PI / 180;
        var lx = x + Math.cos(aa) * 150, ly = y + Math.sin(aa) * 95;
        var leaf = graph.querySelector('.leaf[data-c="' + ci + '"][data-l="' + li + '"]');
        leaf.style.cssText = "left:" + lx + "px;top:" + ly + "px";
        paths.push({ c: ci, d: "M" + x + " " + y + " L" + lx + " " + ly });
      });
    });
    var svg = graph.querySelector("svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.innerHTML = paths.map(function (p) { return '<path data-c="' + p.c + '" d="' + p.d + '"/>'; }).join("");
    svg.querySelectorAll("path").forEach(function (p) {
      var len = Math.ceil(p.getTotalLength());
      p.style.setProperty("--len", len);
      p.style.strokeDasharray = len;
      p.style.strokeDashoffset = graph.classList.contains("is-drawn") || still ? 0 : len;
    });
  }
  graph.addEventListener("mouseover", function (e) {
    var n = e.target.closest(".gnode[data-c]");
    graph.classList.toggle("has-hot", !!n);
    graph.querySelectorAll(".is-hot").forEach(function (x) { x.classList.remove("is-hot"); });
    if (!n) { hint.innerHTML = hintDefault; return; }
    graph.querySelectorAll('[data-c="' + n.dataset.c + '"]').forEach(function (x) { x.classList.add("is-hot"); });
    if (n.dataset.l != null) {
      var l = G[n.dataset.c].leaves[n.dataset.l];
      hint.innerHTML = bi({ zh: l[3], en: l[4] });
    }
  });
  graph.addEventListener("mouseleave", function () {
    graph.classList.remove("has-hot");
    graph.querySelectorAll(".is-hot").forEach(function (x) { x.classList.remove("is-hot"); });
    hint.innerHTML = hintDefault;
  });
  new IntersectionObserver(function (es, ob) {
    if (es[0].isIntersecting) {
      graph.classList.add("is-drawn");
      graph.querySelectorAll("path").forEach(function (p) { p.style.strokeDashoffset = ""; });
      ob.disconnect();
    }
  }, { threshold: .3 }).observe(graph);
  buildGraph();
  new MutationObserver(function () {
    // 换语言：两个视频换成对应语言的版本，接着播
    [clipV, sVid].forEach(function (v) {
      var want = vid(v.getAttribute("src"));
      if (v.getAttribute("src") === want) return;
      var playing = !v.paused, t = v.currentTime;
      setVid(v, want);
      if (t) v.addEventListener("loadedmetadata", function () { v.currentTime = Math.min(t, v.duration || t); }, { once: true });
      if (playing) v.play().catch(function () {});
    });
    showSkill(skillCur); showVs(vsCur, false); buildGraph(); if (graph.classList.contains("is-drawn")) graph.querySelectorAll("path").forEach(function (p) { p.style.strokeDashoffset = 0; }); })
    .observe(d, { attributes: true, attributeFilter: ["data-lang"] });

  /* ---------------- 显示标记 ---------------- */
  var FLAGS = [
    ["OUT_TERRAIN", "terrain", "地形", "the terrain"],
    ["OUT_WATER", "water", "河流和湖面", "the rivers and lake"],
    ["OUT_WATERFALLS", "waterfalls", "瀑布", "the waterfalls"],
    ["OUT_BRIDGES", "bridges", "桥", "the bridges"],
    ["OUT_POWER_WIRES", "wires", "电线", "the power lines"],
    ["OUT_INSTANCES", "instances", "建筑和植被的实例点", "the building and tree instances"],
    ["PREVIEW_ALL", "all", "所有图层合在一起的完整场景", "every layer merged into the full scene"],
  ];
  var flagList = document.querySelector("[data-flag-list]"), flagImg = document.querySelector("[data-flag-img]");
  var mini = document.querySelector("[data-mini-net]");
  flagList.innerHTML = FLAGS.map(function (f, i) { return '<li data-i="' + i + '">' + f[0] + "</li>"; }).join("");
  function drawMini(sel) {
    var s = '<g><rect x="70" y="4" width="80" height="22" rx="6"/><text x="110" y="19" text-anchor="middle">WORLD</text></g>';
    for (var i = 0; i < 6; i++) {
      var y = 50 + i * 38, on = i === sel;
      s += '<path d="M110 26 C110 ' + (y - 10) + " 70 " + (y - 14) + " 70 " + y + '"/>';
      s += '<path d="M70 ' + (y + 22) + " C70 " + (y + 40) + " 110 " + (288 - 30) + ' 110 288"/>';
      s += '<g class="' + (on ? "on" : "") + '"><rect x="8" y="' + y + '" width="124" height="22" rx="6"/><text x="16" y="' + (y + 15) + '">' + FLAGS[i][0] + "</text>" +
        (on ? '<circle class="flag-dot" cx="146" cy="' + (y + 11) + '" r="6"/>' : "") + "</g>";
    }
    var on7 = sel === 6;
    s += '<g class="' + (on7 ? "on" : "") + '"><rect x="58" y="288" width="104" height="24" rx="6"/><text x="110" y="304" text-anchor="middle">PREVIEW_ALL</text>' +
      (on7 ? '<circle class="flag-dot" cx="176" cy="300" r="6"/>' : "") + "</g>";
    mini.innerHTML = s;
  }
  function setFlag(i) {
    var f = FLAGS[i];
    flagList.querySelectorAll("li").forEach(function (li, k) { li.classList.toggle("is-on", k === i); });
    document.querySelectorAll("[data-flag-name]").forEach(function (b) { b.textContent = f[0]; });
    document.querySelector("[data-flag-what]").textContent = f[2];
    document.querySelector("[data-flag-what-en]").textContent = f[3];
    var fig = flagImg.parentNode, im = new Image(), want = pic("layer_" + f[1]);
    if (flagImg.getAttribute("src") === want && flagImg.complete && flagImg.naturalWidth) { fig.classList.remove("is-loading"); drawMini(i); return; }
    fig.classList.add("is-loading");
    im.onload = function () { if (fig.dataset.want !== want) return; flagImg.src = want; flagImg.alt = f[0]; fig.classList.remove("is-loading"); };
    im.onerror = function () { if (fig.dataset.want === want) fig.classList.remove("is-loading"); };
    fig.dataset.want = want;
    im.src = want;
    drawMini(i);
  }
  flagList.addEventListener("click", function (e) { var li = e.target.closest("li"); if (li) setFlag(+li.dataset.i); });
  setFlag(1);

  /* ---------------- 版本号 ---------------- */
  fetch("/help/releases.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (rel) {
    if (rel && rel[0]) document.querySelectorAll("[data-version]").forEach(function (el) { el.textContent = rel[0].version; });
  }).catch(function () {});

  /* ---------------- 帧循环 ---------------- */
  var ticking = false;
  function frame() { ticking = false; heroFrame(); wordsFrame(); dayFrame(); }
  function req() { if (!ticking) { ticking = true; requestAnimationFrame(frame); } }
  addEventListener("scroll", req, { passive: true });
  addEventListener("resize", function () { layoutGraph(); req(); });
  frame();
  // 网络快、没开省流量时，空闲后预载其余显示标记图，切换时不用等
  addEventListener("load", function () {
    var c = navigator.connection;
    if (c && (c.saveData || /(^|-)2g|3g/.test(c.effectiveType || ""))) return;
    ["terrain", "water", "waterfalls", "bridges", "wires", "instances", "all"].forEach(function (n) { new Image().src = pic("layer_" + n); });
  });
})();
