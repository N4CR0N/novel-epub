// Tema ve okuma ayarları sayfa çizilmeden uygulanır (yanıp sönme olmasın). localStorage yoksa varsayılanlar.
(function () {
  var s = {};
  try { s = JSON.parse(localStorage.getItem("kitaplik") || "{}"); } catch (e) { s = {}; }
  var root = document.documentElement;
  root.dataset.theme = s.theme || "gece";
  if (s.size) root.style.setProperty("--read-size", s.size + "px");
  if (s.lh) root.style.setProperty("--read-lh", s.lh);
  if (s.font) root.dataset.font = s.font;
  if (s.width) root.dataset.width = s.width;
  if (s.align) root.dataset.align = s.align;
  if (s.contrast) root.dataset.contrast = s.contrast;
  window.kitaplikAyar = {
    get: function () { return s; },
    set: function (k, v) {
      s[k] = v;
      try { localStorage.setItem("kitaplik", JSON.stringify(s)); } catch (e) { /* gizli sekme: yalnız bu sayfa */ }
    }
  };
  // Fare tekerleğinde yumuşak kayma (dokunmatik yüzey ve "hareketi azalt" ayarında tarayıcıya bırakılır).
  (function () {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var target = null, frame = null;
    function step() {
      var y = window.scrollY, d = target - y;
      // "instant": sayfadaki scroll-behavior: smooth her adımı ayrıca yavaşlatmasın
      if (Math.abs(d) < 1) { window.scrollTo({ top: target, behavior: "instant" }); frame = null; target = null; return; }
      window.scrollTo({ top: y + d * 0.12, behavior: "instant" });
      frame = requestAnimationFrame(step);
    }
    window.addEventListener("wheel", function (e) {
      if (e.ctrlKey || e.shiftKey || e.deltaX || !e.deltaY) return;
      // Fare tekerleği: satır kipi ya da tek seferde büyük adım (Windows ölçeklemesinde küsuratlı da gelebilir).
      var mouse = e.deltaMode === 1 || Math.abs(e.deltaY) >= 50;
      if (!mouse) return;  // dokunmatik yüzey zaten yumuşak
      var el = e.target.closest && e.target.closest("textarea, select, dialog, .filters, .settings, [data-own-scroll]");
      if (el) return;
      e.preventDefault();
      var max = document.documentElement.scrollHeight - window.innerHeight;
      var step_ = e.deltaMode === 1 ? e.deltaY * 40 : e.deltaY;
      target = Math.max(0, Math.min(max, (target === null ? window.scrollY : target) + step_ * 1.2));
      if (!frame) frame = requestAnimationFrame(step);
    }, { passive: false });
    // Klavye ya da kaydırma çubuğuyla gidince hedefi bırak.
    ["keydown", "mousedown", "touchstart"].forEach(function (ev) {
      window.addEventListener(ev, function () { if (frame) { cancelAnimationFrame(frame); frame = null; } target = null; },
                              { passive: true });
    });
  })();

  document.addEventListener("DOMContentLoaded", function () {
    var t = document.querySelector("[data-theme-toggle]");
    if (!t) return;
    t.addEventListener("click", function () {
      var dark = ["gece", "siyah", "alacakaranlik"].indexOf(root.dataset.theme) >= 0;
      var next = dark ? "kagit" : "gece";
      root.dataset.theme = next;
      window.kitaplikAyar.set("theme", next);
    });
  });
})();
