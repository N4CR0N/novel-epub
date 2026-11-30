// Manga okuyucu: balon yazısını kutuya sığdır, Türkçe/orijinal geçişi, kaldığın bölümü kaydet, ok tuşlarıyla bölüm.
(function () {
  var art = document.querySelector(".manga-pages");
  if (!art) return;
  function fit(b) {
    var span = b.firstElementChild, size = Math.min(22, Math.max(9, b.clientHeight / 2.2));
    span.style.fontSize = size + "px";
    while (size > 7 && (span.scrollHeight > b.clientHeight + 1 || span.scrollWidth > b.clientWidth + 1)) {
      size -= 0.5; span.style.fontSize = size + "px";
    }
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
