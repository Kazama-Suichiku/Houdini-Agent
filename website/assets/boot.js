/* 在首次绘制前定好主题和语言，避免闪烁。ha_theme = light | dark（未设置跟随系统），ha_lang = zh | en（未设置按浏览器语言）。 */
(function () {
  var d = document.documentElement, t = null, l = null;
  try { t = localStorage.getItem("ha_theme"); l = localStorage.getItem("ha_lang"); } catch (e) {}
  if (t !== "light" && t !== "dark") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  if (l !== "zh" && l !== "en") l = /^zh/i.test(navigator.language || "") ? "zh" : "en";
  d.dataset.theme = t;
  d.dataset.lang = l;
  d.lang = l === "zh" ? "zh-CN" : "en";
})();
