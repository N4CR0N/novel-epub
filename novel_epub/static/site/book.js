// Kitap sayfası: bölüm arama (numara ya da başlık).
(function () {
  var box = document.querySelector(".chapters");
  if (!box) return;
  var input = box.querySelector(".chapter-search");
  var out = box.querySelector(".search-results");
  var list = box.querySelector(".chapter-list");
  var pages = box.querySelector(".pages");
  var timer = null;
  var sel = box.querySelector(".page-select");
  if (sel) sel.addEventListener("change", function () { location.search = "?s=" + sel.value; });

  function show(results) {
    out.textContent = "";
    if (!results.length) {
      var li = document.createElement("li");
      li.className = "muted";
      li.textContent = "Eşleşen çevrilmiş bölüm yok.";
      out.appendChild(li);
    }
    results.forEach(function (r) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = box.dataset.readBase + "/" + r.index;
      var n = document.createElement("span");
      n.className = "num";
      n.textContent = r.index;
      a.appendChild(n);
      a.appendChild(document.createTextNode(r.title || ("Bölüm " + r.index)));
      li.appendChild(a);
      out.appendChild(li);
    });
    out.hidden = false;
    list.hidden = true;
    if (pages) pages.hidden = true;
  }

  input.addEventListener("input", function () {
    clearTimeout(timer);
    var q = input.value.trim();
    if (!q) { out.hidden = true; list.hidden = false; if (pages) pages.hidden = false; return; }
    timer = setTimeout(function () {
      fetch(box.dataset.searchUrl + "?q=" + encodeURIComponent(q), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(show)
        .catch(function () { show([]); });
    }, 250);
  });
})();
