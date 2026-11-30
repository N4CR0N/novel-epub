// Keşfet: sıralama seçimi değişince o sıralamanın bağlantısına git.
(function () {
  var s = document.querySelector("[data-sort-select]");
  if (s) s.addEventListener("change", function () { location.href = s.value; });
})();
// Telefonda süzgeç paneli kapalı başlar (sonuçlar ilk ekranda görünsün).
(function () {
  var d = document.querySelector("details.filters");
  if (d && window.matchMedia && window.matchMedia("(max-width: 60rem)").matches) d.open = false;
})();
