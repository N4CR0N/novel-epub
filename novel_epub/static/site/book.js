// Kitap sayfası: okuyacaklarıma ekle, kaydırmalı bölüm listesi (arama, sıralama), kaldığın bölüme gitme.
(function () {
  var t = document.querySelector("[data-list-toggle]");
  if (t) t.addEventListener("click", function () {
    fetch(t.dataset.url, {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kitap: t.dataset.book })
    }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      t.setAttribute("aria-pressed", String(d.listed));
      t.textContent = d.listed ? "Okuyacaklarımda" : "Okuyacaklarıma ekle";
    });
  });
})();
