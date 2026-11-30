// Okuyucu: ayarlar, kaldığın yeri kaydetme, klavyeyle bölüm geçişi.
(function () {
  var art = document.querySelector(".chapter");
  if (!art) return;
  var root = document.documentElement;
  var ayar = window.kitaplikAyar;
  var panel = document.getElementById("settings");
  var toggle = document.querySelector(".settings-toggle");

  var defaults = { size: 19, lh: 1.75 };
  function cur(name) { return parseFloat(getComputedStyle(root).getPropertyValue(name)); }
  function mark() {
    var st = ayar.get();
    panel.querySelectorAll("[data-set-theme]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.setTheme === root.dataset.theme));
    });
    [["font", "serif"], ["width", "orta"], ["align", "sol"], ["contrast", "normal"]].forEach(function (pair) {
      var key = pair[0], value = root.dataset[key] || pair[1];
      panel.querySelectorAll("[data-" + key + "]").forEach(function (b) {
        b.setAttribute("aria-pressed", String(b.dataset[key] === value));
      });
    });
    panel.querySelector('[data-out="size"]').textContent = Math.round(cur("--read-size"));
    panel.querySelector('[data-out="lh"]').textContent = cur("--read-lh").toFixed(1);
    return st;
  }
  function openPanel(open) {
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("settings-open", open);
    if (open) mark();
  }
  toggle.addEventListener("click", function (e) { e.stopPropagation(); openPanel(panel.hidden); });
  document.addEventListener("click", function (e) {
    if (!panel.hidden && !panel.contains(e.target) && !toggle.contains(e.target)) openPanel(false);
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) openPanel(false); });
  panel.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.setTheme) { root.dataset.theme = b.dataset.setTheme; ayar.set("theme", b.dataset.setTheme); }
    if (b.dataset.size) {
      var size = Math.min(30, Math.max(14, cur("--read-size") + Number(b.dataset.size)));
      root.style.setProperty("--read-size", size + "px"); ayar.set("size", size);
    }
    if (b.dataset.lh) {
      var lh = Math.round(Math.min(2.4, Math.max(1.3, cur("--read-lh") + Number(b.dataset.lh))) * 10) / 10;
      root.style.setProperty("--read-lh", lh); ayar.set("lh", lh);
    }
    ["font", "width", "align", "contrast"].forEach(function (key) {
      if (b.dataset[key]) { root.dataset[key] = b.dataset[key]; ayar.set(key, b.dataset[key]); }
    });
    if (b.hasAttribute("data-reset")) {
      ["font", "width", "align", "contrast"].forEach(function (key) { delete root.dataset[key]; ayar.set(key, ""); });
      root.style.setProperty("--read-size", defaults.size + "px"); root.style.setProperty("--read-lh", defaults.lh);
      ayar.set("size", 0); ayar.set("lh", 0);
    }
    mark();
  });

  // Üst çubuk ve alttaki bölüm düğmeleri: aşağı okurken gizlenir, biraz yukarı kaydırınca ya da sona gelince görünür.
  var lastY = window.scrollY, hidden = false;
  function bars(hide) {
    if (hide === hidden) return;
    hidden = hide;
    document.body.classList.toggle("bars-hidden", hide);
  }
  window.addEventListener("scroll", function () {
    var y = window.scrollY, dy = y - lastY;
    if (Math.abs(dy) < 8) return;
    var nearEnd = y + window.innerHeight >= document.documentElement.scrollHeight - 160;
    if (!panel.hidden || y < 80 || nearEnd) bars(false);
    else bars(dy > 0);
    lastY = y;
  }, { passive: true });
  document.addEventListener("click", function (e) {  // metne dokununca çubuklar aç/kapa (telefonda kolaylık)
    if (e.target.closest("a, button, input, dialog, .settings-panel, .read-dock, .read-bar")) return;
    if (window.getSelection && String(window.getSelection())) return;
    if (e.target.closest(".chapter") && window.scrollY > 80) bars(!hidden);
  });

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
