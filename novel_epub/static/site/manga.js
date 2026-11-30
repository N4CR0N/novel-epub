// Manga okuyucu: balon yazısını kutuya sığdır, Türkçe/orijinal geçişi, kaldığın bölümü kaydet, ok tuşlarıyla bölüm.
(function () {
  var art = document.querySelector(".manga-pages");
  if (!art) return;
  function fits(b, s) { return s.scrollHeight <= b.clientHeight + 1 && s.scrollWidth <= b.clientWidth + 1; }
  // Yazıyı kelime bölmeden kutuya sığdır: önce yazı boyutu (ikili arama), en küçük boyutta da sığmazsa kutuyu
  // ortasından büyüt (ekranda balonun biraz dışına taşar ama okunur kalır).
  function fit(b) {
    var s = b.firstElementChild;
    if (!b.dataset.box) b.dataset.box = [b.style.top, b.style.left, b.style.width, b.style.height].join(";");
    var o = b.dataset.box.split(";").map(parseFloat);
    var least = Math.max(9, Math.min(13, b.parentElement.clientWidth * 0.016));  // geniş ekranda okunur en küçük boyut
    for (var grow = 1; grow <= 2.21; grow += 0.3) {
      var w = Math.min(100, o[2] * grow), h = Math.min(100, o[3] * Math.min(grow, 1.6));
      b.style.width = w + "%"; b.style.height = h + "%";
      b.style.left = Math.max(0, Math.min(100 - w, o[1] - (w - o[2]) / 2)) + "%";
      b.style.top = Math.max(0, Math.min(100 - h, o[0] - (h - o[3]) / 2)) + "%";
      var lo = least, hi = Math.max(least + 1, Math.min(24, b.clientHeight / 2)), best = 0;
      s.style.fontSize = lo + "px";
      if (!fits(b, s)) continue;
      best = lo;
      while (hi - lo > 0.4) {
        var mid = (lo + hi) / 2;
        s.style.fontSize = mid + "px";
        if (fits(b, s)) { best = mid; lo = mid; } else hi = mid;
      }
      s.style.fontSize = best + "px";
      return;
    }
    s.style.fontSize = "8px";
  }
  function fitAll(root) { (root || art).querySelectorAll(".bubble").forEach(fit); }
  art.querySelectorAll("img").forEach(function (img) {
    if (img.complete) fitAll(img.parentElement);
    else img.addEventListener("load", function () { fitAll(img.parentElement); });
  });
  window.addEventListener("resize", function () { fitAll(); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fitAll(); });

  var toggle = document.querySelector("[data-overlay-toggle]");
  toggle.addEventListener("click", function () {
    var off = document.body.classList.toggle("overlay-off");
    toggle.setAttribute("aria-pressed", String(off));
    toggle.textContent = off ? "Türkçe" : "Orijinal";
  });
  art.addEventListener("click", function (e) {  // balona dokununca tek balonun altındaki özgün yazıyı göster
    var b = e.target.closest(".bubble");
    if (b) b.classList.toggle("peek");
  });
  fetch(art.dataset.save, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ manga: art.dataset.manga, bolum: Number(art.dataset.index) }) }).catch(function () {});
  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input, textarea") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" && art.dataset.next) location.href = art.dataset.next;
    if (e.key === "ArrowLeft" && art.dataset.prev) location.href = art.dataset.prev;
  });
})();
