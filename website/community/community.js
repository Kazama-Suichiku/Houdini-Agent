/* 社区页面共用：接口调用、登录状态、顶栏用户入口、DOM / 格式化 / 对话框小工具。约定见 deploy/community_server/API.md。
   用户写的内容（标题、简介、评论、昵称……）一律用 textContent 放进页面，不拼 HTML。 */
(function () {
  var d = document.documentElement;
  // 社区页面只有中文：不管 ha_lang 是什么都按中文显示顶栏
  d.dataset.lang = "zh"; d.lang = "zh-CN";

  var API = "/api/community";
  var TOKEN_KEY = "ha_community_token";

  function getToken() { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; } }
  function setToken(t) { try { if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY); } catch (e) {} }

  var ERR_TEXT = {
    unauthorized: "请先登录", forbidden: "没有权限", banned: "账号已被封禁", not_found: "内容不存在或已删除",
    invalid: "填写的内容不对", too_large: "文件太大", rate_limited: "操作太频繁，请稍后再试",
    github_not_configured: "GitHub 登录暂不可用"
  };

  // api("GET", "/posts", null, {query:{page:1}}) → JSON；失败抛 Error（.status .code .message 是给用户看的中文）
  function api(method, path, body, opts) {
    opts = opts || {};
    var url = API + path;
    if (opts.query) {
      var qs = Object.keys(opts.query).filter(function (k) { var v = opts.query[k]; return v !== "" && v != null; })
        .map(function (k) { return encodeURIComponent(k) + "=" + encodeURIComponent(opts.query[k]); }).join("&");
      if (qs) url += (url.indexOf("?") < 0 ? "?" : "&") + qs;
    }
    var headers = { "Accept": "application/json" };
    var t = getToken();
    if (t) headers["Authorization"] = "Bearer " + t;
    var init = { method: method, headers: headers };
    if (body !== null && body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : {}; } catch (e) { data = null; }
        if (r.ok && data !== null) return data;
        var code = (data && data.error) || (r.ok ? "bad_response" : "http_" + r.status);
        var msg = (data && data.message) || ERR_TEXT[code] || (r.status >= 500 || r.status === 0 ? "服务器暂时不可用，请稍后再试" : "请求失败（" + r.status + "）");
        if (r.status === 401 && t) { setToken(""); mePromise = null; }
        var err = new Error(msg); err.status = r.status; err.code = code; err.data = data;
        throw err;
      });
    }, function () {
      var err = new Error("网络连接失败，请检查网络后重试"); err.status = 0; err.code = "network"; throw err;
    });
  }

  var mePromise = null;
  // 当前用户：没登录 / token 失效时为 null
  function me(force) {
    if (!getToken()) return Promise.resolve(null);
    if (!mePromise || force) {
      mePromise = api("GET", "/me").then(function (r) { return r && r.user ? r.user : r; }, function (e) {
        if (e.status === 401) return null;
        mePromise = null; throw e;
      });
    }
    return mePromise;
  }

  // 只允许回到本站 /community/ 下的页面
  function safeReturn(r) {
    if (!r || typeof r !== "string") return "";
    try {
      var u = new URL(r, location.origin);
      if (u.origin !== location.origin || u.pathname.indexOf("/community/") !== 0) return "";
      return u.pathname + u.search + u.hash;
    } catch (e) { return ""; }
  }
  function here() { return location.pathname + location.search; }
  function loginUrl(ret) { return "/community/login.html?return=" + encodeURIComponent(safeReturn(ret || here()) || "/community/"); }
  function goLogin(ret) { location.href = loginUrl(ret); }

  // el("a", {href:"/", class:"x", text:"用户内容", onclick:fn}, [子节点 / 字符串]) —— 字符串按文本放
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === "text") n.textContent = v;
      else if (k === "html") n.innerHTML = v; // 只用于本文件里的固定图标
      else if (k === "class") n.className = v;
      else if (k.slice(0, 2) === "on" && typeof v === "function") n.addEventListener(k.slice(2), v);
      else if (k === "style" && typeof v === "object") Object.keys(v).forEach(function (s) { n.style.setProperty(s, v[s]); });
      else if (v === true) n.setAttribute(k, "");
      else n.setAttribute(k, v);
    });
    (kids || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      n.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return n;
  }

  var ICON = {
    heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.8C19.5 15.4 12 20 12 20Z"/></svg>',
    heartFill: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.8C19.5 15.4 12 20 12 20Z"/></svg>',
    comment: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4.5 5.5h15v10h-8l-4 3.5v-3.5h-3z"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
    cross: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg>',
    spark: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2.5c.5 4.6 2.4 6.5 7 7-4.6.5-6.5 2.4-7 7-.5-4.6-2.4-6.5-7-7 4.6-.5 6.5-2.4 7-7Z"/><path d="M19 15c.2 1.8 1 2.6 2.8 2.8-1.8.2-2.6 1-2.8 2.8-.2-1.8-1-2.6-2.8-2.8 1.8-.2 2.6-1 2.8-2.8Z"/></svg>',
    external: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4.5h5.5V10M19.5 4.5 11 13M18 14v5.5H4.5V6H10"/></svg>',
    flower: '<svg viewBox="0 0 100 100" fill="currentColor" aria-hidden="true"><path d="M65.64 22.35 A17.00 17.00 0 1 0 49.10 45.98 A14.50 14.50 0 0 1 65.64 22.35Z"/><path d="M81.13 56.33 A17.00 17.00 0 1 0 53.55 47.90 A14.50 14.50 0 0 1 81.13 56.33Z"/><path d="M53.60 81.57 A17.00 17.00 0 1 0 53.09 52.73 A14.50 14.50 0 0 1 53.60 81.57Z"/><path d="M21.09 63.18 A17.00 17.00 0 1 0 48.36 53.78 A14.50 14.50 0 0 1 21.09 63.18Z"/><path d="M28.54 26.58 A17.00 17.00 0 1 0 45.90 49.61 A14.50 14.50 0 0 1 28.54 26.58Z"/></svg>'
  };
  function icon(name) { var s = document.createElement("span"); s.style.display = "contents"; s.innerHTML = ICON[name]; return s.firstChild; }

  var APP = { houdini: "Houdini", unreal: "Unreal", other: "其他" };
  function appBadge(app) { var a = APP[app] ? app : "other"; return el("span", { class: "cm-badge is-" + a, text: APP[a] }); }
  function agentBadge() { return el("span", { class: "cm-badge is-agent", title: "这个作品由 Houdini Agent 生成" }, [icon("spark"), "由 Agent 生成"]); }
  var STATUS = { pending: ["审核中", "is-warn"], rejected: ["未通过", "is-bad"], removed: ["已下架", "is-bad"] };
  function statusBadge(s) { return STATUS[s] ? el("span", { class: "cm-badge " + STATUS[s][1], text: STATUS[s][0] }) : null; }

  function hue(s) { var h = 0; s = String(s || ""); for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return [18, 32, 48, 150, 190, 215, 265, 330][h % 8]; }
  function firstGlyph(s) { var m = String(s || "").trim().match(/[\s\S]/u); return m ? m[0].toUpperCase() : "·"; }
  // 封面：有 cover 用图片，加载失败或没有时用按 id 取色的默认图
  function cover(post) {
    var box = el("div", { class: "cm-cover" });
    function fallback() {
      box.querySelectorAll("img,.cm-fb").forEach(function (n) { n.remove(); });
      var fb = el("div", { class: "cm-fb", style: { "--h": hue(post.id) } }, [icon("flower"), el("b", { text: firstGlyph(post.title) })]);
      box.insertBefore(fb, box.firstChild);
    }
    if (post.cover) {
      var img = el("img", { src: post.cover, alt: "", loading: "lazy", decoding: "async" });
      img.addEventListener("error", fallback);
      box.appendChild(img);
    } else fallback();
    return box;
  }
  function avatar(user, cls) {
    user = user || {};
    var a = el("span", { class: "cm-av" + (cls ? " " + cls : "") });
    if (user.avatar && /^https?:\/\/|^\//.test(user.avatar)) {
      var img = el("img", { src: user.avatar, alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
      img.addEventListener("error", function () { a.textContent = firstGlyph(user.name); });
      a.appendChild(img);
    } else a.textContent = firstGlyph(user.name);
    return a;
  }

  function pad(n) { return n < 10 ? "0" + n : "" + n; }
  function fmtDate(ts) { if (!ts) return ""; var t = new Date(ts * 1000); return t.getFullYear() + "-" + pad(t.getMonth() + 1) + "-" + pad(t.getDate()); }
  function fmtTime(ts) { if (!ts) return ""; var t = new Date(ts * 1000); return fmtDate(ts) + " " + pad(t.getHours()) + ":" + pad(t.getMinutes()); }
  function fmtRel(ts) {
    if (!ts) return "";
    var s = Date.now() / 1000 - ts;
    if (s < 60) return "刚刚";
    if (s < 3600) return Math.floor(s / 60) + " 分钟前";
    if (s < 86400) return Math.floor(s / 3600) + " 小时前";
    if (s < 86400 * 30) return Math.floor(s / 86400) + " 天前";
    return fmtDate(ts);
  }
  function fmtSize(b) {
    b = +b || 0;
    if (b < 1024) return b + " B";
    if (b < 1048576) return (b / 1024).toFixed(b < 10240 ? 1 : 0) + " KB";
    if (b < 1073741824) return (b / 1048576).toFixed(b < 10485760 ? 1 : 0) + " MB";
    return (b / 1073741824).toFixed(1) + " GB";
  }
  function fmtNum(n) { n = +n || 0; return n >= 10000 ? (n / 10000).toFixed(n >= 100000 ? 0 : 1) + " 万" : String(n); }

  var toastTimer = null, toastEl = null;
  function toast(msg, err) {
    if (!toastEl) { toastEl = el("div", { class: "cm-toast", role: "status", "aria-live": "polite" }); document.body.appendChild(toastEl); }
    toastEl.textContent = msg;
    toastEl.classList.toggle("is-err", !!err);
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-show"); }, err ? 4200 : 2600);
  }
  function fail(e) { toast(e && e.message ? e.message : "操作失败", true); }

  // 对话框：ask({title, text, label, placeholder, multiline, ok, danger, required}) → Promise<string|null>；不带 label 时是确认框（确认返回 ""）
  function ask(o) {
    return new Promise(function (resolve) {
      var input = null;
      if (o.label !== undefined) {
        input = o.multiline
          ? el("textarea", { class: "cm-textarea", rows: 3, maxlength: o.max || 500, placeholder: o.placeholder || "", "aria-label": o.label })
          : el("input", { class: "cm-input", style: { width: "100%" }, maxlength: o.max || 200, placeholder: o.placeholder || "", "aria-label": o.label });
        if (o.value) input.value = o.value;
      }
      var settled = false;
      function finish(v) {
        if (settled) return;
        settled = true;
        if (dlg.open) dlg.close();
        dlg.remove();
        resolve(v);
      }
      var okBtn = el("button", { class: "btn btn-sm " + (o.danger ? "btn-danger" : "btn-dark"), type: "submit", text: o.ok || "确定" });
      var dlg = el("dialog", { class: "cm-dialog" }, [
        el("form", null, [
          el("h3", { text: o.title || "" }),
          o.text ? el("p", { text: o.text }) : null,
          input,
          el("div", { class: "cm-dialog-btns" }, [el("button", { class: "btn btn-line btn-sm", type: "button", onclick: function () { finish(null); }, text: "取消" }), okBtn])
        ])
      ]);
      dlg.querySelector("form").addEventListener("submit", function (e) {
        e.preventDefault();
        if (input && o.required && !input.value.trim()) { input.focus(); return; }
        finish(input ? input.value.trim() : "");
      });
      dlg.addEventListener("cancel", function (e) { e.preventDefault(); finish(null); }); // Esc
      dlg.addEventListener("close", function () { finish(null); });
      document.body.appendChild(dlg);
      dlg.showModal();
      if (input) input.focus();
    });
  }

  function qs(name) { return new URLSearchParams(location.search).get(name) || ""; }

  // 顶栏：登录入口 / 当前用户
  function renderUserSlot() {
    var slot = document.querySelector("[data-cm-user]");
    if (!slot) return;
    me().then(function (u) {
      slot.textContent = "";
      if (u) {
        slot.appendChild(el("a", { class: "cm-user", href: "/community/login.html", title: u.name }, [avatar(u), el("span", { text: u.name })]));
      } else if (location.pathname !== "/community/login.html") {
        slot.appendChild(el("a", { class: "cm-user", href: loginUrl() }, [el("span", { text: "登录", style: { display: "inline" } })]));
      }
    }, function () {});
  }

  window.HAC = {
    api: api, me: me, token: getToken, setToken: setToken, loginUrl: loginUrl, goLogin: goLogin, safeReturn: safeReturn,
    el: el, icon: icon, appBadge: appBadge, agentBadge: agentBadge, statusBadge: statusBadge, cover: cover, avatar: avatar,
    fmtDate: fmtDate, fmtTime: fmtTime, fmtRel: fmtRel, fmtSize: fmtSize, fmtNum: fmtNum, APP: APP,
    toast: toast, fail: fail, ask: ask, qs: qs, renderUserSlot: renderUserSlot
  };
  document.addEventListener("DOMContentLoaded", renderUserSlot);
})();
