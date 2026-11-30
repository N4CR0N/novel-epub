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
