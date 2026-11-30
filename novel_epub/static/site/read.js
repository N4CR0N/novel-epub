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

// Çevrimdışı: sonraki bölümleri service worker önbelleğine kaydet.
(function () {
  var b = document.querySelector("[data-save-offline]");
  if (!b) return;
  var msg = document.querySelector("[data-offline-msg]");
  if (!("serviceWorker" in navigator)) { b.disabled = true; msg.textContent = "Bu tarayıcı çevrimdışı kaydı desteklemiyor."; return; }
  navigator.serviceWorker.addEventListener("message", function (e) {
    if (e.data && e.data.type === "kaydedildi") { msg.textContent = e.data.count + " bölüm kaydedildi; internetsiz de açılır."; b.disabled = false; }
  });
  b.addEventListener("click", function () {
    b.disabled = true;
    msg.textContent = "Kaydediliyor…";
    navigator.serviceWorker.ready.then(function (reg) {
      reg.active.postMessage({ type: "kaydet", urls: b.dataset.urls.split(" ").filter(Boolean) });
    });
  });
})();

// Sesli okuma: tarayıcının Türkçe sesiyle paragraf paragraf; okunan paragraf işaretlenir ve ortalanır.
(function () {
  var synth = window.speechSynthesis, art = document.querySelector(".chapter");
  var open = document.querySelector("[data-tts-open]"), bar = document.querySelector("[data-tts]");
  if (!synth || !art || !open || !bar) return;
  open.hidden = false;
  var ayar = window.kitaplikAyar, st = ayar.get();
  var paras = Array.prototype.slice.call(art.querySelectorAll("h1, p"));
  var play = bar.querySelector("[data-tts-play]"), rateSel = bar.querySelector("[data-tts-rate]");
  var voiceSel = bar.querySelector("[data-tts-voice]"), auto = bar.querySelector("[data-tts-auto]");
  var msg = bar.querySelector("[data-tts-msg]");
  var idx = 0, playing = false, token = 0;
  if (st.ttsRate) rateSel.value = st.ttsRate;
  if (st.ttsAuto === false) auto.checked = false;

  function voices() {
    var all = synth.getVoices(), tr = all.filter(function (v) { return /^tr/i.test(v.lang); });
    voiceSel.textContent = "";
    (tr.length ? tr : all).forEach(function (v) {
      var o = document.createElement("option"); o.value = v.name; o.textContent = v.name.replace(/Microsoft |Google /, "");
      voiceSel.appendChild(o);
    });
    if (st.ttsVoice) voiceSel.value = st.ttsVoice;
    msg.hidden = !!tr.length;
    if (!tr.length) msg.textContent = "Bu cihazda Türkçe ses bulunamadı; ayarlardan Türkçe konuşma sesi indirebilirsin.";
  }
  voices();
  if (synth.onvoiceschanged !== undefined) synth.onvoiceschanged = voices;

  function mark(i) {
    paras.forEach(function (p) { p.classList.remove("speaking"); });
    if (paras[i]) {
      paras[i].classList.add("speaking");
      paras[i].scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }
  function speak(i) {
    token++;
    var mine = token;
    synth.cancel();
    if (i >= paras.length) { finish(); return; }
    idx = Math.max(0, i);
    mark(idx);
    var u = new SpeechSynthesisUtterance(paras[idx].textContent);
    u.lang = "tr-TR";
    var v = synth.getVoices().filter(function (x) { return x.name === voiceSel.value; })[0];
    if (v) u.voice = v;
    u.rate = Number(rateSel.value) || 1;
    u.onend = function () { if (playing && mine === token) speak(idx + 1); };
    u.onerror = function (e) {
      if (mine !== token || e.error === "interrupted" || e.error === "canceled") return;
      setPlaying(false);
      msg.hidden = false;
      msg.textContent = e.error === "not-allowed" ? "Başlatmak için ▶ düğmesine dokun." : "Sesli okuma durdu (" + e.error + ").";
    };
    synth.speak(u);
  }
  function setPlaying(on) {
    playing = on;
    play.textContent = on ? "⏸" : "▶";
    play.setAttribute("aria-label", on ? "Duraklat" : "Oynat");
    document.body.classList.toggle("tts-on", on);
  }
  function finish() {
    setPlaying(false);
    mark(-1);
    if (auto.checked && art.dataset.next) {
      try { sessionStorage.setItem("kitaplik-dinle", "1"); } catch (e) { /* yoksa elle başlatılır */ }
      location.href = art.dataset.next;
    }
  }
  function firstVisible() {
    for (var i = 0; i < paras.length; i++) {
      if (paras[i].getBoundingClientRect().bottom > 90) return i;
    }
    return 0;
  }
  function showBar() { bar.hidden = false; document.body.classList.add("tts-open"); }
  open.addEventListener("click", function () {
    showBar();
    if (!playing) { setPlaying(true); speak(firstVisible()); }
  });
  play.addEventListener("click", function () {
    if (playing) { setPlaying(false); token++; synth.cancel(); }
    else { msg.hidden = true; setPlaying(true); speak(idx || firstVisible()); }
  });
  bar.querySelector("[data-tts-prev]").addEventListener("click", function () { setPlaying(true); speak(idx - 1); });
  bar.querySelector("[data-tts-next]").addEventListener("click", function () { setPlaying(true); speak(idx + 1); });
  bar.querySelector("[data-tts-close]").addEventListener("click", function () {
    setPlaying(false); token++; synth.cancel(); mark(-1); bar.hidden = true; document.body.classList.remove("tts-open");
  });
  rateSel.addEventListener("change", function () { ayar.set("ttsRate", rateSel.value); if (playing) speak(idx); });
  voiceSel.addEventListener("change", function () { ayar.set("ttsVoice", voiceSel.value); if (playing) speak(idx); });
  auto.addEventListener("change", function () { ayar.set("ttsAuto", auto.checked); });
  window.addEventListener("pagehide", function () { synth.cancel(); });
  var resume = false;
  try { resume = sessionStorage.getItem("kitaplik-dinle") === "1"; sessionStorage.removeItem("kitaplik-dinle"); } catch (e) { resume = false; }
  if (resume) { showBar(); setPlaying(true); speak(0); }
})();
