// Favori, puan, yorum beğenme ve silme onayı.
(function () {
  function post(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }

  var fav = document.querySelector("[data-fav]");
  if (fav) fav.addEventListener("click", function () {
    post(fav.dataset.url, { kitap: fav.dataset.book }).then(function (d) {
      if (!d) return;
      fav.setAttribute("aria-pressed", String(d.favorite));
      fav.textContent = d.favorite ? "Favorilerde" : "Favorilere ekle";
      var n = document.querySelector("[data-favs]");
      if (n) n.textContent = d.count;
    });
  });

  var rate = document.querySelector("[data-rate]");
  if (rate) {
    var stars = rate.querySelectorAll(".stars button");
    var clear = rate.querySelector(".text-button");
    function paint(score) {
      stars.forEach(function (s) {
        var n = Number(s.dataset.score);
        s.classList.toggle("on", n <= score);
        s.setAttribute("aria-checked", String(n === score));
      });
      clear.hidden = !score;
    }
    rate.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-score]");
      if (!b) return;
      post(rate.dataset.url, { kitap: rate.dataset.book, puan: Number(b.dataset.score) }).then(function (d) {
        if (!d) return;
        paint(d.mine);
        var avg = document.querySelector("[data-avg]"), votes = document.querySelector("[data-votes]");
        if (avg) avg.textContent = d.votes ? d.avg : "–";
        if (votes) votes.textContent = d.votes;
      });
    });
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-like]");
    if (!b) return;
    post(b.dataset.like).then(function (d) {
      if (!d) return;
      b.setAttribute("aria-pressed", String(d.liked));
      b.querySelector("[data-count]").textContent = d.count || "";
    });
  });

  document.addEventListener("submit", function (e) {
    var f = e.target.closest("form[data-confirm]");
    if (f && !window.confirm(f.dataset.confirm)) e.preventDefault();
  });
})();

// Okuma durumu (Okuyorum / Okuyacağım / Bitirdim / Bıraktım): aynısına basınca kaldırılır.
(function () {
  var box = document.querySelector("[data-status]");
  if (!box) return;
  box.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-value]");
    if (!b) return;
    var value = b.getAttribute("aria-pressed") === "true" ? "" : b.dataset.value;
    fetch(box.dataset.url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                             body: JSON.stringify({ kitap: box.dataset.book, durum: value }) })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        box.querySelectorAll("button[data-value]").forEach(function (x) {
          x.setAttribute("aria-pressed", String(x.dataset.value === d.status));
        });
      });
  });
})();

// Karakter ve terim rehberi: açılınca yüklenir, aramayla süzülür.
(function () {
  var g = document.querySelector("details.guide");
  if (!g) return;
  var loaded = false, data = { terms: [], characters: [] };
  var input = g.querySelector(".guide-search");
  function fill(el, rows, q) {
    el.textContent = "";
    var shown = rows.filter(function (r) { return !q || (r[0] + " " + r[1]).toLowerCase().indexOf(q) >= 0; });
    if (!shown.length) {
      var e = document.createElement("dt"); e.className = "muted"; e.textContent = q ? "Eşleşen yok." : "Henüz kayıt yok.";
      el.appendChild(e); return;
    }
    shown.slice(0, 800).forEach(function (r) {
      var dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = el.hasAttribute("data-terms") ? r[1] : r[0];
      dd.textContent = el.hasAttribute("data-terms") ? r[0] : r[1];
      el.appendChild(dt); el.appendChild(dd);
    });
  }
  function render() {
    var q = input.value.trim().toLowerCase();
    fill(g.querySelector("[data-terms]"), data.terms, q);
    fill(g.querySelector("[data-chars]"), data.characters, q);
  }
  g.addEventListener("toggle", function () {
    if (!g.open || loaded) return;
    loaded = true;
    fetch(g.dataset.url, { credentials: "same-origin" }).then(function (r) { return r.json(); })
      .then(function (d) { data = d; render(); });
  });
  input.addEventListener("input", render);
})();

// Yorum: emoji ekleme ve resim/GIF önizleme.
(function () {
  var form = document.querySelector("[data-comment-form]");
  if (!form) return;
  var area = form.querySelector("textarea[name=metin]");
  var grid = form.querySelector("[data-emoji-grid]"), toggle = form.querySelector("[data-emoji-toggle]");
  toggle.addEventListener("click", function () {
    grid.hidden = !grid.hidden;
    toggle.setAttribute("aria-expanded", String(!grid.hidden));
  });
  grid.addEventListener("click", function (e) {
    var b = e.target.closest("[data-emoji]");
    if (!b) return;
    var s = area.selectionStart || area.value.length, t = area.selectionEnd || s;
    area.value = area.value.slice(0, s) + b.dataset.emoji + area.value.slice(t);
    area.focus();
    area.selectionStart = area.selectionEnd = s + b.dataset.emoji.length;
  });
  var input = form.querySelector("[data-image-input]"), preview = form.querySelector("[data-preview]");
  var img = preview.querySelector("img"), url = null;
  input.addEventListener("change", function () {
    var f = input.files && input.files[0];
    if (url) { URL.revokeObjectURL(url); url = null; }
    if (!f) { preview.hidden = true; return; }
    if (f.size > 3000000) { alert("Resim 3 MB'ı geçmemeli."); input.value = ""; preview.hidden = true; return; }
    url = URL.createObjectURL(f);
    img.src = url;
    preview.hidden = false;
    area.required = false;
  });
  preview.querySelector("[data-clear-image]").addEventListener("click", function () {
    input.value = ""; preview.hidden = true; area.required = true;
  });
})();
