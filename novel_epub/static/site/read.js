// Okuyucu: ayarlar, kaldığın yeri kaydetme, klavyeyle bölüm geçişi.
(function () {
  var art = document.querySelector(".chapter");
  if (!art) return;
  var root = document.documentElement;
  var ayar = window.kitaplikAyar;
  var panel = document.getElementById("settings");
  var toggle = document.querySelector(".settings-toggle");

  toggle.addEventListener("click", function () {
    var open = panel.hidden;
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  });
  function mark() {
    panel.querySelectorAll("[data-set-theme]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.setTheme === root.dataset.theme));
    });
    panel.querySelectorAll("[data-font]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.font === (root.dataset.font || "serif")));
    });
  }
  panel.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    var cs = getComputedStyle(root);
    if (b.dataset.setTheme) { root.dataset.theme = b.dataset.setTheme; ayar.set("theme", b.dataset.setTheme); }
    if (b.dataset.size) {
      var size = Math.min(30, Math.max(14, parseFloat(cs.getPropertyValue("--read-size")) + Number(b.dataset.size)));
      root.style.setProperty("--read-size", size + "px"); ayar.set("size", size);
    }
    if (b.dataset.lh) {
      var lh = Math.min(2.4, Math.max(1.3, parseFloat(cs.getPropertyValue("--read-lh")) + Number(b.dataset.lh)));
      lh = Math.round(lh * 10) / 10;
      root.style.setProperty("--read-lh", lh); ayar.set("lh", lh);
    }
    if (b.dataset.font) { root.dataset.font = b.dataset.font; ayar.set("font", b.dataset.font); }
    mark();
  });
  mark();

  // Kaldığın yer: bölüm açılınca ve kaydırdıkça (en çok 4 saniyede bir) sunucuya yazılır.
  function fraction() {
    var h = document.documentElement.scrollHeight - window.innerHeight;
    return h > 0 ? window.scrollY / h : 0;
  }
  var last = 0, pending = null;
  function save() {
    pending = null; last = Date.now();
    fetch(art.dataset.save, {
      method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kitap: art.dataset.book, bolum: Number(art.dataset.index), konum: fraction() })
    }).catch(function () { /* bağlantı yoksa bir sonraki kaydırmada denenir */ });
  }
  var bar = document.querySelector(".read-progress > span");
  function paint() { if (bar) bar.style.width = Math.round(fraction() * 100) + "%"; }
  window.addEventListener("scroll", paint, { passive: true });
  window.addEventListener("scroll", function () {
    if (pending) return;
    pending = setTimeout(save, Math.max(0, 4000 - (Date.now() - last)));
  }, { passive: true });
  window.addEventListener("pagehide", save);

  var pos = parseFloat(art.dataset.pos || "0");
  window.addEventListener("load", function () {
    if (pos > 0.02) {
      window.scrollTo(0, pos * (document.documentElement.scrollHeight - window.innerHeight));
    }
    paint();
    save();
  });

  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input, textarea") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" && art.dataset.next) location.href = art.dataset.next;
    if (e.key === "ArrowLeft" && art.dataset.prev) location.href = art.dataset.prev;
  });
})();
