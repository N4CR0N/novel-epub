// Tema ve okuma ayarları sayfa çizilmeden uygulanır (yanıp sönme olmasın). localStorage yoksa varsayılanlar.
(function () {
  var s = {};
  try { s = JSON.parse(localStorage.getItem("kitaplik") || "{}"); } catch (e) { s = {}; }
  var root = document.documentElement;
  root.dataset.theme = s.theme || "gece";
  if (s.size) root.style.setProperty("--read-size", s.size + "px");
  if (s.lh) root.style.setProperty("--read-lh", s.lh);
  if (s.font) root.dataset.font = s.font;
  window.kitaplikAyar = {
    get: function () { return s; },
    set: function (k, v) {
      s[k] = v;
      try { localStorage.setItem("kitaplik", JSON.stringify(s)); } catch (e) { /* gizli sekme: yalnız bu sayfa */ }
    }
  };
  document.addEventListener("DOMContentLoaded", function () {
    var t = document.querySelector("[data-theme-toggle]");
    if (!t) return;
    t.addEventListener("click", function () {
      var next = root.dataset.theme === "gece" ? "kagit" : "gece";
      root.dataset.theme = next;
      window.kitaplikAyar.set("theme", next);
    });
  });
})();
