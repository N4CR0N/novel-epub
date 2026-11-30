// Manga okuyucu: Türkçe dizgi (özgün boyda başlar, kelime bölmeden alana sığana kadar küçülür, taşmaz),
// Türkçe/orijinal geçişi, kaldığın bölümü kaydetme, ok tuşlarıyla bölüm, okurken çubukları gizleme.
(function () {
  var art = document.querySelector(".manga-pages");
  if (!art) return;

  function fits(b, s) { return s.scrollHeight <= b.clientHeight + 1 && s.scrollWidth <= b.clientWidth + 1; }
  function fit(b) {
    var s = b.firstElementChild, fig = b.closest(".mpage");
    var img = fig && fig.querySelector(".page-img");
    if (!img || !img.clientHeight) return;
    var orig = parseFloat(b.dataset.fs || "0") * img.clientHeight / 100;  // özgün yazının boyu (px)
    var hi = orig > 4 ? orig : Math.max(10, Math.min(24, b.clientHeight / 2.2));
    var lo = Math.max(6, Math.min(hi * 0.5, 9));
    s.style.fontSize = hi + "px";
    if (fits(b, s)) return;
    var best = 0, a = lo, z = hi;
    for (var k = 0; k < 9; k++) {
      var mid = (a + z) / 2;
      s.style.fontSize = mid + "px";
      if (fits(b, s)) { best = mid; a = mid; } else z = mid;
    }
    s.style.fontSize = (best || lo) + "px";
    b.classList.toggle("tight", !best);
  }
  function fitAll(root) { (root || art).querySelectorAll(".tx").forEach(fit); }
  art.querySelectorAll(".page-img").forEach(function (img) {
    if (img.complete && img.naturalWidth) fitAll(img.parentElement);
    else img.addEventListener("load", function () { fitAll(img.parentElement); });
  });
  // Görsel açılmazsa (MangaDex adresinin süresi doldu ya da o sunucu düştü): taze adresle bir kez, olmazsa küçük
  // (data-saver) sürümüyle bir kez daha dene.
  var fresh = null;
  function links() {
    if (!fresh) fresh = fetch(art.dataset.pages, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
    return fresh;
  }
  art.querySelectorAll(".page-img").forEach(function (img) {
    img.addEventListener("error", function () {
      var tries = Number(img.dataset.tries || "0");
      if (tries >= 2) { img.classList.add("broken"); return; }
      img.dataset.tries = String(tries + 1);
      if (tries === 1) fresh = null;  // ikinci denemede adresleri yeniden iste
      links().then(function (map) {
        var m = map[img.dataset.file];
        if (!m) { img.classList.add("broken"); return; }
        var next = tries === 0 ? m.full : (m.saver || m.full);
        img.src = next + (next === img.src ? (next.indexOf("?") < 0 ? "?" : "&") + "r=" + Date.now() : "");
      });
    });
  });
  var rt = null;
  window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(function () { fitAll(); }, 120); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fitAll(); });

  var toggle = document.querySelector("[data-overlay-toggle]");
  if (toggle) toggle.addEventListener("click", function () {
    var off = document.body.classList.toggle("overlay-off");
    toggle.setAttribute("aria-pressed", String(off));
    toggle.textContent = off ? "Türkçe" : "Orijinal";
  });
  art.addEventListener("click", function (e) {  // yazıya dokununca yalnız o yerin özgününü göster / geri al
    var it = e.target.closest(".it");
    if (it) { it.classList.toggle("peek"); e.stopPropagation(); }
  });

  fetch(art.dataset.save, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ manga: art.dataset.manga, bolum: Number(art.dataset.index) }) }).catch(function () {});
  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input, textarea, dialog") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" && art.dataset.next) location.href = art.dataset.next;
    if (e.key === "ArrowLeft" && art.dataset.prev) location.href = art.dataset.prev;
  });

  // Üst çubuk ve alttaki bölüm düğmeleri: aşağı okurken gizlenir, yukarı kaydırınca, sona gelince ya da dokununca görünür.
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
    bars(!(y < 80 || nearEnd) && dy > 0);
    lastY = y;
  }, { passive: true });
  document.addEventListener("click", function (e) {
    if (e.target.closest("a, button, input, dialog, .read-dock, .read-bar, .it")) return;
    if (e.target.closest(".manga-pages") && window.scrollY > 80) bars(!hidden);
  });
})();
