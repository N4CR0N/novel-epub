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
  // Konum yalnız bölüm metnine göre (alttaki yorumlar sayılmaz): metnin sonu ekranın altına gelince %100.
  function span() { return art.offsetTop + art.offsetHeight - window.innerHeight; }
  function fraction() {
    var h = span();
    return h > 0 ? Math.min(1, Math.max(0, window.scrollY / h)) : 1;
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
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function note(text) {
    var n = document.createElement("div");
    n.className = "resume-note";
    n.setAttribute("role", "status");
    n.textContent = text;
    document.body.appendChild(n);
    setTimeout(function () { n.classList.add("out"); }, 2600);
    setTimeout(function () { n.remove(); }, 3200);
  }
  window.addEventListener("load", function () {
    paint();
    if (location.hash) return;  // yoruma giden bağlantı: konuma kaydırma, konumu da değiştirme
    if (pos <= 0.02) { save(); return; }
    // Yazı tipleri yüklenince metnin boyu kesinleşir; sonra kaldığın yere kayarak in.
    var ready = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    ready.then(function () {
      setTimeout(function () {
        window.scrollTo({ top: pos * span(), behavior: calm ? "auto" : "smooth" });
        note("Kaldığın yerden devam ediyorsun (%" + Math.round(pos * 100) + ")");
      }, 120);
    });
  });

  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input, textarea") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" && art.dataset.next) location.href = art.dataset.next;
    if (e.key === "ArrowLeft" && art.dataset.prev) location.href = art.dataset.prev;
  });
})();
