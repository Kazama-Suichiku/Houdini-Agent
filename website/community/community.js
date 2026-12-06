/* 社区页面共用：接口调用、登录状态、顶栏用户入口、中英文切换、DOM / 格式化 / 对话框小工具。接口约定在私有仓库 houdini-agent-community 的 API.md。
   用户写的内容（标题、简介、评论、昵称……）一律用 textContent 放进页面，不拼 HTML。
   中英文：页面跟随全站语言（html[data-lang]，site.js 负责切换）。
   - 长期留在页面上的文字用 L(zh, en) / el(..., {text: T(zh, en)})：同时放两种语言的 <span lang>，由 site.css 按语言显示，切换时不用重画；
   - title / placeholder / aria-label 用 T(zh, en) 传给 el()，或在 HTML 里写 data-i18n="placeholder" data-placeholder-en="…"，切换时统一改写；
   - 弹窗、提示这类一次性的文字用 t(zh, en) 取当前语言；其余需要切换时重算的用 onLang(fn)。 */
(function () {
  var d = document.documentElement;

  function lang() { return d.dataset.lang === "en" ? "en" : "zh"; }
  function t(zh, en) { return lang() === "en" ? en : zh; }
  function pick(l, zh, en) { return l === "en" ? en : zh; }
  function T(zh, en) { return { __bi: 1, zh: zh, en: en }; }
  function Tf(fn) { return T(fn("zh"), fn("en")); }
  function L(zh, en) {
    var f = document.createDocumentFragment();
    if (zh === en) { f.appendChild(document.createTextNode(zh)); return f; }
    var a = document.createElement("span"); a.lang = "zh"; a.textContent = zh;
    var b = document.createElement("span"); b.lang = "en"; b.textContent = en;
    f.append(a, b);
    return f;
  }
  function Lf(fn) { return L(fn("zh"), fn("en")); }
  function isBi(v) { return v && typeof v === "object" && v.__bi === 1; }

  // 带 data-i18n="placeholder title text …" 的元素：按当前语言改写这些属性（text = 元素文字，只用于 <option> 这类不能放 span 的地方）
  function attrKey(a) { return a.replace(/-([a-z])/g, function (_, c) { return c.toUpperCase(); }); }
  function applyAttrs(root) {
    var l = lang();
    (root || document).querySelectorAll("[data-i18n]").forEach(function (n) {
      n.dataset.i18n.split(/\s+/).forEach(function (a) {
        if (!a) return;
        var k = attrKey(a);
        if (n.dataset[k + "Zh"] === undefined) n.dataset[k + "Zh"] = a === "text" ? n.textContent : (n.getAttribute(a) || "");
        var v = n.dataset[k + (l === "en" ? "En" : "Zh")];
        if (v === undefined) return;
        if (a === "text") n.textContent = v; else n.setAttribute(a, v);
      });
    });
  }
  var langFns = [];
  function onLang(fn) { langFns.push(fn); }
  var lastLang = lang();
  new MutationObserver(function () {
    if (lang() === lastLang) return;
    lastLang = lang();
    applyAttrs();
    langFns.forEach(function (fn) { try { fn(lastLang); } catch (e) { setTimeout(function () { throw e; }); } });
  }).observe(d, { attributes: true, attributeFilter: ["data-lang"] });

  var API = "/api/community";
  var TOKEN_KEY = "ha_community_token";

  function getToken() { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; } }
  function setToken(v) { try { if (v) localStorage.setItem(TOKEN_KEY, v); else localStorage.removeItem(TOKEN_KEY); } catch (e) {} }

  // 服务器返回 {error: code, message: 中文}。中文直接用服务器的说明；英文按 code（和常见的具体说明）给英文
  var ERR_ZH = {
    unauthorized: "请先登录", forbidden: "没有权限", banned: "账号已被封禁", not_found: "内容不存在或已删除",
    invalid: "填写的内容不对", too_large: "文件太大", rate_limited: "操作太频繁，请稍后再试",
    github_not_configured: "GitHub 登录暂不可用", mail_failed: "验证码邮件发送失败，请稍后再试",
    method_not_allowed: "不支持的请求方法", network: "网络连接失败，请检查网络后重试",
    github_taken: "这个 GitHub 账号已经绑定了另一个社区账号。", account_deleted: "这个账号已注销。",
    quota_storage: "作品空间不够", quota_download: "本月下载额度不够", expired: "下载链接已失效，请重新下载",
    pay_unavailable: "这个支付方式暂未开放", pay_failed: "支付渠道暂时出错，请稍后再试或换一种支付方式"
  };
  var ERR_EN = {
    unauthorized: "Please sign in first.", forbidden: "You don't have permission to do that.",
    banned: "Your account has been banned.", not_found: "This content doesn't exist or has been deleted.",
    invalid: "Some of what you entered isn't valid.", too_large: "The file is too large.",
    rate_limited: "Too many requests. Please try again later.", github_not_configured: "GitHub sign-in isn't available right now.",
    mail_failed: "Couldn't send the verification email. Please try again later.", method_not_allowed: "This request isn't supported.",
    network: "Couldn't connect. Check your network and try again.",
    github_taken: "This GitHub account is already linked to another community account.", account_deleted: "This account has been deleted.",
    quota_storage: "Not enough storage left on your account.", quota_download: "Not enough download allowance left this month.",
    expired: "This download link has expired. Download it again from the post page.",
    pay_unavailable: "This payment method isn't available.", pay_failed: "The payment provider returned an error. Try again later or use another payment method."
  };
  var MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var NOT_FOUND_EN = { "作品": "This post", "评论": "This comment", "文件": "This file", "用户": "This user", "举报": "This report", "要回复的评论": "The comment you're replying to", "订单": "This order", "支付渠道": "This payment method" };
  // 服务器的具体说明 → 英文（只收用户常见的；没收的退回按 code 的通用说明）
  var MSG_EN = [
    [/^验证码不正确/, function () { return "The code is incorrect."; }],
    [/^验证码已过期/, function () { return "The code has expired. Please request a new one."; }],
    [/^验证码错误次数过多/, function () { return "Too many wrong attempts. Please request a new code."; }],
    [/^验证码已发送，请 (\d+) 秒后再试/, function (m) { return "A code was just sent. Try again in " + m[1] + " s."; }],
    [/^邮箱格式不正确/, function () { return "Enter a valid email address."; }],
    [/^昵称需要/, function () { return "Nickname must be 2–32 characters."; }],
    [/^评论内容不能为空/, function () { return "Comment can't be empty."; }],
    [/^评论不能超过/, function () { return "Comments can be up to 2,000 characters."; }],
    [/^举报理由不能超过/, function () { return "The reason can be up to 500 characters."; }],
    [/^不能封禁自己/, function () { return "You can't ban yourself."; }],
    [/^需要管理员权限/, function () { return "Admins only."; }],
    [/^只有作者可以修改作品/, function () { return "Only the author can change this post."; }],
    [/^作品文件已删除/, function () { return "This post's files were deleted, so it can't be published again."; }],
    [/^账号已被封禁/, function () { return "Your account has been banned and can't do this."; }],
    [/^头像只支持/, function () { return "Avatars must be PNG, JPG, GIF or WebP images."; }],
    [/^头像不能超过/, function () { return "Avatars can be up to 1 MB."; }],
    [/^缺少图片/, function () { return "Choose an image first."; }],
    [/^请输入你的昵称确认注销/, function () { return "Type your nickname to confirm."; }],
    [/^没有绑定 GitHub/, function () { return "No GitHub account is linked."; }],
    [/^这个账号只能用 GitHub 登录/, function () { return "This account can only sign in with GitHub, so it can't be unlinked."; }],
    [/^这个账号已注销/, function () { return "This account has been deleted."; }],
    [/^GitHub 登录未开启/, function () { return ERR_EN.github_not_configured; }],
    [/^作品空间不够：(?:这个作品解压后|上传的作品包有) (.+?)，账号剩余 (.+)$/, function (m) { return "Not enough storage: this post needs " + m[1] + " and your account has " + m[2] + " left."; }],
    [/^本月下载额度不够：这个文件 (.+?)，本月还剩 (.+?)(?:（流量包余额 (.+?)）)?，(\d+) 月 (\d+) 日 重置$/, function (m) {
      return "Not enough download allowance: this file is " + m[1] + " and you have " + m[2] + " left this month" +
        (m[3] ? " (plus " + m[3] + " in download packs)" : "") + ". It resets on " + MONTHS_EN[+m[4] - 1] + " " + m[5] + "."; }],
    [/^没有这个商品/, function () { return "This product doesn't exist."; }],
    [/^idem_key 需要/, function () { return "Checkout failed. Refresh the page and try again."; }],
    [/^.+ 不支持用 (\w+) 付款$/, function (m) { return "This payment method doesn't accept " + m[1] + "."; }],
    [/^你的会员没有到期时间，不需要购买/, function () { return "Your membership doesn't expire, so there's no need to buy one."; }],
    [/^下单太频繁/, function () { return "Too many orders. Please try again later."; }],
    [/下单失败，请稍后再试或换一种支付方式$/, function () { return ERR_EN.pay_failed; }],
    [/^这个支付方式暂未开放/, function () { return ERR_EN.pay_unavailable; }],
    [/^没有这种付款方式/, function () { return "Choose a payment method."; }],
    [/^请先勾选同意购买条款/, function () { return "Tick the box to agree to the purchase terms first."; }],
    [/^只有待支付的订单可以取消/, function () { return "Only unpaid orders can be cancelled."; }],
    [/^取消失败，请稍后再试/, function () { return "Couldn't cancel the order. Please try again later."; }],
    [/^只有已支付的订单可以申请退款/, function () { return "Only paid orders can be refunded."; }],
    [/^已超过付款后 14 天/, function () { return "The 14-day refund window has passed."; }],
    [/^这笔购买带来的额度已经开始使用/, function () { return "You've started using what this purchase added, so it no longer qualifies for a no-reason refund."; }],
    [/^只有已支付的订单可以退款/, function () { return "Only paid orders can be refunded."; }],
    [/^via 只能是/, function () { return "Choose a refund method."; }],
    [/^这个订单的支付渠道没有启用/, function () { return "This order's payment method isn't enabled, so it can't be refunded to the original payment."; }],
    [/^订单状态已变化/, function () { return "The order's status has changed. Refresh and try again."; }],
    [/^(.+?)不存在或已被删除$/, function (m) { return NOT_FOUND_EN[m[1]] ? NOT_FOUND_EN[m[1]] + " doesn't exist or has been deleted." : null; }]
  ];
  function errText(e, l) {
    l = l || lang();
    var code = e && e.code || "", status = e && e.status || 0, server = e && e.data && typeof e.data.message === "string" ? e.data.message : "";
    if (!code) return pick(l, "操作失败", "Something went wrong."); // 不是接口错误
    var unavailable = status >= 500 || (status === 0 && code !== "network");
    if (l === "zh") return server || ERR_ZH[code] || (unavailable ? "服务器暂时不可用，请稍后再试" : "请求失败（" + status + "）");
    for (var i = 0; i < MSG_EN.length && server; i++) {
      var m = server.match(MSG_EN[i][0]);
      if (m) { var s = MSG_EN[i][1](m); if (s) return s; }
    }
    return ERR_EN[code] || (unavailable ? "The server is unavailable right now. Please try again later." : "Request failed (" + status + ").");
  }
  function apiError(status, code, data) {
    var err = new Error();
    err.status = status; err.code = code; err.data = data;
    // message 每次按当前语言取
    Object.defineProperty(err, "message", { get: function () { return errText(err); }, configurable: true });
    return err;
  }
  function errNode(e) { return L(errText(e, "zh"), errText(e, "en")); }

  // api("GET", "/posts", null, {query:{page:1}}) → JSON；失败抛 Error（.status .code；.message 是按当前语言给用户看的说明）
  function api(method, path, body, opts) {
    opts = opts || {};
    var url = API + path;
    if (opts.query) {
      var qs = Object.keys(opts.query).filter(function (k) { var v = opts.query[k]; return v !== "" && v != null; })
        .map(function (k) { return encodeURIComponent(k) + "=" + encodeURIComponent(opts.query[k]); }).join("&");
      if (qs) url += (url.indexOf("?") < 0 ? "?" : "&") + qs;
    }
    var headers = { "Accept": "application/json" };
    var tok = getToken();
    if (tok) headers["Authorization"] = "Bearer " + tok;
    var init = { method: method, headers: headers };
    if (typeof FormData !== "undefined" && body instanceof FormData) init.body = body;   // 上传文件：浏览器自己写 multipart 边界
    else if (body !== null && body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : {}; } catch (e) { data = null; }
        if (r.ok && data !== null) return data;
        var code = (data && typeof data.error === "string" && data.error) || (r.ok ? "bad_response" : "http_" + r.status);
        if (r.status === 401 && tok) { setToken(""); mePromise = null; }
        throw apiError(r.status, code, data);
      });
    }, function () {
      throw apiError(0, "network", null);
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

  // el("a", {href:"/", class:"x", text:"用户内容", onclick:fn}, [子节点 / 字符串 / T(zh, en)]) —— 字符串按文本放；
  // text / 属性也可以是 T(zh, en)：text 放两种语言的 span，属性随语言切换改写
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (isBi(v)) {
        if (k === "text") { n.appendChild(L(v.zh, v.en)); return; }
        var key = attrKey(k);
        n.dataset[key + "Zh"] = v.zh; n.dataset[key + "En"] = v.en;
        n.dataset.i18n = ((n.dataset.i18n || "") + " " + k).trim();
        n.setAttribute(k, lang() === "en" ? v.en : v.zh);
        return;
      }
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
      if (isBi(c)) n.appendChild(L(c.zh, c.en));
      else n.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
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
    mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7 8 6 8-6"/></svg>',
    github: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2.2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.7c-2.78.6-3.37-1.34-3.37-1.34-.45-1.16-1.11-1.47-1.11-1.47-.91-.62.07-.61.07-.61 1 .07 1.53 1.03 1.53 1.03.9 1.52 2.34 1.08 2.91.83.09-.65.35-1.09.63-1.34-2.22-.25-4.55-1.11-4.55-4.94 0-1.09.39-1.98 1.03-2.68-.1-.25-.45-1.27.1-2.64 0 0 .84-.27 2.75 1.02a9.5 9.5 0 0 1 5 0c1.91-1.29 2.75-1.02 2.75-1.02.55 1.37.2 2.39.1 2.64.64.7 1.03 1.59 1.03 2.68 0 3.84-2.34 4.69-4.57 4.93.36.31.68.92.68 1.85v2.75c0 .27.18.58.69.48A10 10 0 0 0 12 2.2Z"/></svg>',
    lock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>',
    spin: '<svg class="ac-spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3.5a8.5 8.5 0 1 1-8.5 8.5" /></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5.5M12 16.3v.2"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15.5V4.5M7 9l5-5 5 5M5 19.5h14"/></svg>',
    flower: '<svg viewBox="0 0 100 100" fill="currentColor" aria-hidden="true"><path d="M65.64 22.35 A17.00 17.00 0 1 0 49.10 45.98 A14.50 14.50 0 0 1 65.64 22.35Z"/><path d="M81.13 56.33 A17.00 17.00 0 1 0 53.55 47.90 A14.50 14.50 0 0 1 81.13 56.33Z"/><path d="M53.60 81.57 A17.00 17.00 0 1 0 53.09 52.73 A14.50 14.50 0 0 1 53.60 81.57Z"/><path d="M21.09 63.18 A17.00 17.00 0 1 0 48.36 53.78 A14.50 14.50 0 0 1 21.09 63.18Z"/><path d="M28.54 26.58 A17.00 17.00 0 1 0 45.90 49.61 A14.50 14.50 0 0 1 28.54 26.58Z"/></svg>'
  };
  function icon(name) { var s = document.createElement("span"); s.style.display = "contents"; s.innerHTML = ICON[name]; return s.firstChild; }

  var APP = { houdini: ["Houdini", "Houdini"], unreal: ["Unreal", "Unreal"], other: ["其他", "Other"] };
  // 软件名：appName("unreal", "en")；不认识的按“其他”
  function appName(app, l) { var a = APP[app] || APP.other; return pick(l || lang(), a[0], a[1]); }
  function appBadge(app) { var a = APP[app] ? app : "other"; return el("span", { class: "cm-badge is-" + a, text: T(APP[a][0], APP[a][1]) }); }
  function agentBadge() {
    return el("span", { class: "cm-badge is-agent", title: T("这个作品由 Houdini Agent 生成", "This post was made by Houdini Agent") },
      [icon("spark"), T("由 Agent 生成", "Made by Agent")]);
  }
  var STATUS = { removed: ["已下架", "Removed", "is-bad"] };
  function statusBadge(s) { return STATUS[s] ? el("span", { class: "cm-badge " + STATUS[s][2], text: T(STATUS[s][0], STATUS[s][1]) }) : null; }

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
  function fmtRel(ts, l) {
    if (!ts) return "";
    l = l || lang();
    var s = Date.now() / 1000 - ts, n;
    if (s < 60) return pick(l, "刚刚", "just now");
    if (s < 3600) { n = Math.floor(s / 60); return pick(l, n + " 分钟前", n + " min ago"); }
    if (s < 86400) { n = Math.floor(s / 3600); return pick(l, n + " 小时前", n + " h ago"); }
    if (s < 86400 * 30) { n = Math.floor(s / 86400); return pick(l, n + " 天前", n + " d ago"); }
    return fmtDate(ts);
  }
  function fmtSize(b) {
    b = +b || 0;
    function n(v, d) { return v.toFixed(d).replace(/\.0$/, ""); }   // 20.0 GB → 20 GB
    if (b < 1024) return b + " B";
    if (b < 1048576) return n(b / 1024, b < 10240 ? 1 : 0) + " KB";
    if (b < 1073741824) return n(b / 1048576, b < 10485760 ? 1 : 0) + " MB";
    return n(b / 1073741824, 1) + " GB";
  }
  // 中文：12345 → 1.2 万；英文：1234 → 1.2k、1234567 → 1.2M
  function fmtNum(n, l) {
    n = +n || 0;
    if ((l || lang()) === "en") {
      if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M";
      if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(/\.0$/, "") + "k";
      return String(n);
    }
    return n >= 10000 ? (n / 10000).toFixed(n >= 100000 ? 0 : 1) + " 万" : String(n);
  }

  var toastTimer = null, toastEl = null;
  function toast(msg, err) {
    if (!toastEl) { toastEl = el("div", { class: "cm-toast", role: "status", "aria-live": "polite" }); document.body.appendChild(toastEl); }
    toastEl.textContent = msg;
    toastEl.classList.toggle("is-err", !!err);
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-show"); }, err ? 4200 : 2600);
  }
  function fail(e) { toast(errText(e), true); }

  // 对话框：ask({title, text, label, placeholder, multiline, ok, cancel, danger, required}) → Promise<string|null>；不带 label 时是确认框（确认返回 ""）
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
      var okBtn = el("button", { class: "btn btn-sm " + (o.danger ? "btn-danger" : "btn-dark"), type: "submit", text: o.ok || t("确定", "OK") });
      var dlg = el("dialog", { class: "cm-dialog" }, [
        el("form", null, [
          el("h3", { text: o.title || "" }),
          o.text ? el("p", { text: o.text }) : null,
          input,
          el("div", { class: "cm-dialog-btns" }, [el("button", { class: "btn btn-line btn-sm", type: "button", onclick: function () { finish(null); }, text: o.cancel || t("取消", "Cancel") }), okBtn])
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
        slot.appendChild(el("a", { class: "cm-user", href: loginUrl() }, [el("span", { text: T("登录", "Sign in"), style: { display: "inline" } })]));
      }
    }, function () {});
  }

  // 空间上限里的加购部分（T）：购买 / 管理员给的限时空间（写最早到期日）+ 永久空间；都没有时返回 null
  function storageNote(s) {
    var timed = (s && s.timed) || [], tb = 0;
    timed.forEach(function (g) { tb += g.bytes; });
    if (!s || (!s.extra && !tb)) return null;
    return Tf(function (l) {
      var parts = [];
      if (tb) parts.push(pick(l, "加购 " + fmtSize(tb) + "（" + (timed.length > 1 ? "最早 " : "") + fmtDate(timed[0].expires_at) + " 到期）",
        fmtSize(tb) + " of extra storage (" + (timed.length > 1 ? "first " : "") + "expires " + fmtDate(timed[0].expires_at) + ")"));
      if (s.extra) parts.push(pick(l, "永久加空间 " + fmtSize(s.extra), fmtSize(s.extra) + " of permanent extra storage"));
      return pick(l, "含", "Includes ") + parts.join(pick(l, "、", ", "));
    });
  }

  // 额度进度条：meter(T 标签, 已用, 上限, T 说明?)
  function meter(label, used, limit, note) {
    var pct = limit > 0 ? Math.min(100, Math.round(used / limit * 100)) : 100;
    return el("div", { class: "cm-meter" }, [
      el("div", { class: "cm-meter-head" }, [el("span", { text: label }), el("span", { text: pct + "%" })]),
      el("div", { class: "cm-meter-val" }, [el("b", { text: fmtSize(used) }), el("span", { text: "/ " + fmtSize(limit) })]),
      el("div", { class: "cm-meter-bar" + (pct >= 90 ? " is-full" : ""), role: "progressbar", "aria-valuenow": pct, "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": label }, [el("span", { style: { width: pct + "%" } })]),
      note ? el("small", { class: "cm-meter-note", text: note }) : null
    ]);
  }

  // ---------- 购买：订单状态、金额、渠道名、去收银台、轮询 ----------
  // 付款是否成功只看服务器的订单状态（服务器只在验签通过的支付回调里履约）
  var ORDER_STATUS = { pending: ["待支付", "Pending", "is-warn"], paid: ["已支付", "Paid", "is-ok"], refunding: ["退款审核中", "Refund pending", "is-warn"], refunded: ["已退款", "Refunded", ""], closed: ["已关闭", "Closed", ""] };
  function orderBadge(s) { var x = ORDER_STATUS[s] || [s, s, ""]; return el("span", { class: "cm-badge" + (x[2] ? " " + x[2] : ""), text: T(x[0], x[1]) }); }
  function orderStatusText(s, l) { var x = ORDER_STATUS[s]; return x ? pick(l || lang(), x[0], x[1]) : s; }
  // 金额单位是分 / 美分：money(2900, "CNY") → ¥29.00
  function money(amount, cur) { return (cur === "CNY" ? "¥" : cur === "USD" ? "$" : (cur || "") + " ") + ((+amount || 0) / 100).toFixed(2); }
  function randKey() {
    var a = new Uint8Array(16); crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
  }
  // GET /shop（同一页面只取一次）；渠道名只用它返回的 name.zh / en
  var shopPromise = null;
  function shop() {
    if (!shopPromise) shopPromise = api("GET", "/shop").catch(function (e) { shopPromise = null; throw e; });
    return shopPromise;
  }
  // 渠道名 {zh, en}：没启用（不在 /shop 里）的渠道显示 id
  function provName(shopData, id) {
    var p = (shopData && shopData.providers || []).filter(function (x) { return x.id === id; })[0];
    return { zh: p && p.name && p.name.zh || id, en: p && p.name && p.name.en || id };
  }
  // 待支付订单去渠道收银台（所有渠道都是跳转，付完回到 /community/buy.html?order=<id>）。地址不对时返回 false
  function goPay(order) {
    var u = order && order.pay && order.pay.type === "redirect" ? order.pay.url : "";
    if (typeof u !== "string" || !(/^https:\/\//i.test(u) || /^\/(?!\/)/.test(u))) return false;
    location.href = u;
    return true;
  }

  // 取消待支付订单 / 自助退款：先确认，成功返回服务器的新订单，用户放弃或失败返回 null（失败已提示）
  function cancelOrder(o) {
    return ask({ title: t("取消这笔订单？", "Cancel this order?"), text: t("取消后结账链接失效，不能再用它付款。需要时可以重新购买。", "The checkout link stops working and can't be used to pay. You can buy again any time."),
      ok: t("取消订单", "Cancel order"), cancel: t("不取消", "Keep order"), danger: true }).then(function (v) {
      if (v === null) return null;
      return api("POST", "/orders/" + encodeURIComponent(o.id) + "/cancel").then(function (r) {
        toast(r.order.status === "closed" ? t("订单已取消", "Order cancelled") : t("这笔订单已经付款，不能取消", "This order has already been paid, so it can't be cancelled"), r.order.status !== "closed");
        return r.order;
      }, function (e) { fail(e); return null; });
    });
  }
  function refundOrder(o) {
    return ask({ title: t("申请全额退款？", "Request a full refund?"),
      text: t("退款会原路退回你付款的账户，同时收回这笔购买带来的会员时长或额度。退款一般 5–10 个工作日到账。", "The money goes back to your original payment method, and the membership time or allowance from this purchase is removed. Refunds usually arrive in 5–10 business days."),
      ok: t("申请退款", "Request refund"), cancel: t("不退款", "Keep purchase"), danger: true }).then(function (v) {
      if (v === null) return null;
      return api("POST", "/orders/" + encodeURIComponent(o.id) + "/refund").then(function (r) {
        toast(r.order.status === "refunded" ? t("已退款", "Refunded") : t("退款已提交", "Refund requested"));
        return r.order;
      }, function (e) { fail(e); return null; });
    });
  }

  // 轮询订单直到 paid / refunded / closed 或到 until（毫秒时间戳）→ 最后一次的 {order, quota}。登录失效 / 订单不存在时抛错
  function pollOrder(id, o) {
    o = o || {};
    var every = o.every || 3000, until = o.until || Date.now() + 120000;
    return new Promise(function (resolve, reject) {
      var last = null;
      function tick() {
        api("GET", "/orders/" + encodeURIComponent(id)).then(function (r) {
          last = r;
          if (o.onTick) o.onTick(r);
          if (r.order && r.order.status !== "pending") resolve(r);
          else if (Date.now() >= until) resolve(last);
          else setTimeout(tick, every);
        }, function (e) {
          if (e.status === 401 || e.status === 403 || e.status === 404) { reject(e); return; }
          if (Date.now() >= until) resolve(last); else setTimeout(tick, every); // 网络抖动继续等
        });
      }
      tick();
    });
  }

  window.HAC = {
    api: api, me: me, token: getToken, setToken: setToken, loginUrl: loginUrl, goLogin: goLogin, safeReturn: safeReturn,
    el: el, icon: icon, appBadge: appBadge, agentBadge: agentBadge, statusBadge: statusBadge, cover: cover, avatar: avatar,
    fmtDate: fmtDate, fmtTime: fmtTime, fmtRel: fmtRel, fmtSize: fmtSize, fmtNum: fmtNum, appName: appName,
    toast: toast, fail: fail, ask: ask, qs: qs, renderUserSlot: renderUserSlot, meter: meter, storageNote: storageNote, applyAttrs: applyAttrs,
    orderBadge: orderBadge, orderStatusText: orderStatusText, money: money, randKey: randKey,
    shop: shop, provName: provName, goPay: goPay, pollOrder: pollOrder, cancelOrder: cancelOrder, refundOrder: refundOrder,
    lang: lang, t: t, pick: pick, T: T, Tf: Tf, L: L, Lf: Lf, onLang: onLang, errText: errText, errNode: errNode
  };
  applyAttrs();
  document.addEventListener("DOMContentLoaded", function () { applyAttrs(); renderUserSlot(); });
})();
