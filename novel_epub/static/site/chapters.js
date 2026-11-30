// Bölüm listesi: kitap sayfasında kaydırmalı kutu, okuyucuda açılır pencere. Liste kutunun içinde kayar, sayfa kaymaz.
(function () {
  function setup(box, lazy) {
    var list = box.querySelector(".chapter-list");
    var scroller = box.querySelector(".chapter-box");
    var input = box.querySelector(".chapter-search");
    var sortBtn = box.querySelector("[data-sort]");
    var jump = box.querySelector("[data-jump]");
    var current = Number(box.dataset.current || 0);
    var rows = null, desc = false, loading = null;
    try { desc = localStorage.getItem("kitaplik-sira") === "ters"; } catch (e) { desc = false; }

    function render() {
      var q = input.value.trim().toLowerCase();
      var shown = rows.filter(function (r) {
        return !q || String(r[0]).indexOf(q) === 0 || (r[1] || "").toLowerCase().indexOf(q) >= 0;
      });
      if (desc) shown = shown.slice().reverse();
      var frag = document.createDocumentFragment();
      shown.forEach(function (r) {
        var li = document.createElement("li");
        var el = document.createElement(r[2] ? "a" : "span");
        if (r[2]) el.href = box.dataset.readBase + "/" + r[0]; else el.className = "pending";
        var n = document.createElement("span");
        n.className = "num"; n.textContent = r[0];
        var t = document.createElement("span");
        t.className = "ch-t"; t.textContent = r[2] ? (r[1] || ("Bölüm " + r[0])) : "Henüz çevrilmedi";
        el.appendChild(n); el.appendChild(t);
        if (r[0] === current) { li.className = "here"; li.setAttribute("data-here", ""); if (r[2]) el.setAttribute("aria-current", "page"); }
        li.appendChild(el);
        frag.appendChild(li);
      });
      if (!shown.length) {
        var e = document.createElement("li");
        e.className = "muted loading"; e.textContent = "Eşleşen bölüm yok.";
        frag.appendChild(e);
      }
      list.textContent = "";
      list.appendChild(frag);
      sortBtn.setAttribute("aria-pressed", String(desc));
      sortBtn.title = desc ? "Sıralama: sondan başa" : "Sıralama: baştan sona";
    }
    function toCurrent() {
      var here = list.querySelector("[data-here]");
      if (here) scroller.scrollTop = here.offsetTop - scroller.clientHeight / 2 + here.offsetHeight / 2;
    }
    function load() {
      if (!loading) {
        loading = fetch(box.dataset.listUrl, { credentials: "same-origin" })
          .then(function (r) { return r.ok ? r.json() : []; })
          .then(function (d) { rows = d; render(); });
      }
      return loading;
    }
    var timer = null;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () { if (rows) { render(); scroller.scrollTop = 0; } }, 120);
    });
    sortBtn.addEventListener("click", function () {
      desc = !desc;
      try { localStorage.setItem("kitaplik-sira", desc ? "ters" : "duz"); } catch (e) { /* yalnız bu sayfa */ }
      if (rows) { render(); scroller.scrollTop = 0; }
    });
    if (jump) jump.addEventListener("click", function () { input.value = ""; if (rows) { render(); toCurrent(); } });
    if (!lazy) load().then(toCurrent);
    return { open: function () { return load().then(toCurrent); } };
  }

  var page = document.querySelector(".chapters[data-list-url]");
  if (page) setup(page, false);

  var dialog = document.querySelector("dialog.ch-dialog");
  if (dialog) {
    var ctl = setup(dialog, true);
    document.querySelectorAll("[data-open-chapters]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (dialog.showModal) dialog.showModal(); else dialog.setAttribute("open", "");
        ctl.open();
      });
    });
    dialog.querySelector("[data-close]").addEventListener("click", function () { dialog.close(); });
    dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });  // dışına dokununca kapan
  }
})();
