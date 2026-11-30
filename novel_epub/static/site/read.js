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

// Çevrimdışı: seçilen sayıda sonraki bölümü service worker önbelleğine kaydet; kaç bölüm kayıtlı göster.
(function () {
  var box = document.querySelector("[data-offline]");
  if (!box) return;
  var b = box.querySelector("[data-save-offline]"), count = box.querySelector("[data-offline-count]");
  var msg = document.querySelector("[data-offline-msg]"), saved = document.querySelector("[data-offline-saved]");
  var clear = document.querySelector("[data-offline-clear]");
  if (!("serviceWorker" in navigator) || !window.caches) {
    b.disabled = true; msg.textContent = "Bu tarayıcı çevrimdışı kaydı desteklemiyor."; return;
  }
  function refresh() {
    caches.open("kitaplik-bolumler").then(function (c) { return c.keys(); }).then(function (keys) {
      saved.textContent = keys.length ? "Bu cihazda " + keys.length + " bölüm kayıtlı." : "";
      clear.hidden = !keys.length;
    });
  }
  refresh();
  navigator.serviceWorker.addEventListener("message", function (e) {
    if (e.data && e.data.type === "kaydedildi") {
      msg.textContent = e.data.count + " bölüm kaydedildi; internetsiz de açılır.";
      b.disabled = false; refresh();
    }
  });
  b.addEventListener("click", function () {
    var urls = box.dataset.urls.split(" ").filter(Boolean).slice(0, Number(count.value) || 10);
    b.disabled = true;
    msg.textContent = urls.length + " bölüm kaydediliyor… Sayfadan çıkma.";
    navigator.serviceWorker.ready.then(function (reg) { reg.active.postMessage({ type: "kaydet", urls: urls }); });
  });
  clear.addEventListener("click", function () {
    caches.delete("kitaplik-bolumler").then(function () { msg.textContent = "Kaydedilen bölümler silindi."; refresh(); });
  });
})();

// Hata bildirimi: bir yeri seçince "Hata bildir" çıkar; üstteki bayrak görünen paragrafı bildirir.
(function () {
  var dlg = document.querySelector("[data-report]"), art = document.querySelector(".chapter");
  if (!dlg || !art) return;
  var chip = document.querySelector("[data-select-report]");
  var quote = dlg.querySelector("[data-report-quote]"), where = dlg.querySelector("[data-report-where]");
  var note = dlg.querySelector("[data-report-note]"), err = dlg.querySelector("[data-report-error]");
  var paras = Array.prototype.slice.call(art.querySelectorAll("p"));
  var current = { para: 0, quote: "" };
  function paraOf(node) {
    var el = node && (node.nodeType === 1 ? node : node.parentElement);
    var p = el && el.closest(".chapter p");
    return p ? paras.indexOf(p) + 1 : 0;
  }
  function firstVisible() {
    for (var i = 0; i < paras.length; i++) if (paras[i].getBoundingClientRect().bottom > 90) return i + 1;
    return 1;
  }
  function open(para, text) {
    current = { para: para, quote: (text || (paras[para - 1] || {}).textContent || "").trim().slice(0, 600) };
    quote.textContent = current.quote;
    where.textContent = "paragraf " + para;
    note.value = ""; err.hidden = true;
    chip.hidden = true;
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }
  document.querySelector("[data-report-open]").addEventListener("click", function () { open(firstVisible(), ""); });
  document.addEventListener("selectionchange", function () {
    var sel = window.getSelection();
    var text = sel ? String(sel).trim() : "";
    if (!text || text.length < 2 || !paraOf(sel.anchorNode)) { chip.hidden = true; return; }
    var rect = sel.getRangeAt(0).getBoundingClientRect();
    chip.style.top = Math.max(70, rect.top - 44) + "px";
    chip.style.left = Math.min(window.innerWidth - 130, Math.max(10, rect.left + rect.width / 2 - 55)) + "px";
    chip.hidden = false;
  });
  chip.addEventListener("mousedown", function (e) { e.preventDefault(); });  // seçim kaybolmasın
  chip.addEventListener("click", function () {
    var sel = window.getSelection();
    open(paraOf(sel.anchorNode) || firstVisible(), String(sel).trim());
  });
  dlg.querySelector("[data-close]").addEventListener("click", function () { dlg.close(); });
  dlg.querySelector("[data-report-send]").addEventListener("click", function () {
    var kind = dlg.querySelector("input[name=tur]:checked");
    fetch(dlg.dataset.url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kitap: dlg.dataset.book, bolum: Number(dlg.dataset.chapter), paragraf: current.para,
                             tur: kind ? kind.value : "", alinti: current.quote, not: note.value }) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) { err.textContent = res.d.error || "Gönderilemedi."; err.hidden = false; return; }
        dlg.close();
        var n = document.createElement("div");
        n.className = "resume-note"; n.setAttribute("role", "status"); n.textContent = "Teşekkürler, bildirimin ulaştı.";
        document.body.appendChild(n);
        setTimeout(function () { n.classList.add("out"); }, 2200); setTimeout(function () { n.remove(); }, 2800);
      })
      .catch(function () { err.textContent = "Bağlantı yok; biraz sonra yeniden dene."; err.hidden = false; });
  });
})();

// Sesli okuma: sunucu sesleri (Gemini: en doğal, kadın/erkek; Piper: sınırsız) ya da cihazın Türkçe sesi; paragraf
// paragraf (sunucu sesinde birkaç paragraflık parça), okunan yer işaretlenir ve ortalanır, sıradaki parça önceden hazırlanır.
(function () {
  var synth = window.speechSynthesis, art = document.querySelector(".chapter");
  var open = document.querySelector("[data-tts-open]"), bar = document.querySelector("[data-tts]");
  if (!art || !open || !bar) return;
  open.hidden = false;
  var ayar = window.kitaplikAyar, st = ayar.get();
  var paras = Array.prototype.slice.call(art.querySelectorAll("h1, p"));
  var play = bar.querySelector("[data-tts-play]"), rateSel = bar.querySelector("[data-tts-rate]");
  var voiceSel = bar.querySelector("[data-tts-voice]"), auto = bar.querySelector("[data-tts-auto]");
  var msg = bar.querySelector("[data-tts-msg]"), pitchSel = bar.querySelector("[data-tts-pitch]");
  var pitchWrap = bar.querySelector("[data-tts-pitch-wrap]");
  var idx = 0, playing = false, token = 0, server = [], audio = new Audio(), pre = {}, current = null;
  if (st.ttsRate) rateSel.value = st.ttsRate;
  if (st.ttsPitch) pitchSel.value = st.ttsPitch;
  if (st.ttsAuto === false) auto.checked = false;

  // Cihaz sesleri: en doğal olanlar önce (Edge Natural, Google ağ sesleri, Apple Gelişmiş).
  function quality(v) {
    var n = v.name;
    if (/natural|neural/i.test(n)) return 4;
    if (/online|network|premium|enhanced|geli[sş]mi[sş]/i.test(n) || /-x-.*-network/i.test(v.voiceURI || "")) return 3;
    if (/google/i.test(n) || !v.localService) return 2;
    return 1;
  }
  var LABEL = { 4: "doğal", 3: "yüksek kalite", 2: "iyi", 1: "cihaz" };
  function group(label) { var g = document.createElement("optgroup"); g.label = label; voiceSel.appendChild(g); return g; }
  function option(g, value, text) { var o = document.createElement("option"); o.value = value; o.textContent = text; g.appendChild(o); }
  function voices() {
    var all = synth ? synth.getVoices() : [], tr = all.filter(function (v) { return /^tr/i.test(v.lang); });
    var list = tr.slice().sort(function (a, b) { return quality(b) - quality(a) || a.name.localeCompare(b.name); });
    var keep = voiceSel.value;
    voiceSel.textContent = "";
    var natural = server.filter(function (v) { return v.kind !== "piper"; });
    var free = server.filter(function (v) { return v.kind === "piper"; });
    if (natural.length) { var g1 = group("Doğal sesler"); natural.forEach(function (v) { option(g1, "srv:" + v.id, v.label.replace(/ \(en doğal\)$/, "") + (v.ok ? "" : " · bugünlük doldu")); }); }
    if (free.length) { var g2 = group("Yedek (robotik, sınırsız)"); free.forEach(function (v) { option(g2, "srv:" + v.id, v.label.replace(/ \(sınırsız\)$/, "")); }); }
    if (list.length) {
      var g3 = group("Bu cihazın sesleri");
      list.forEach(function (v) {
        option(g3, v.name, v.name.replace(/^(Microsoft|Google|Apple)\s+/, "").replace(/\s*-\s*Turkish.*$/i, "").replace(/\s*\(.*?\)/, "") + " · " + LABEL[quality(v)]);
      });
    }
    var want = st.ttsVoice || keep;
    var has = function (val) { return Array.prototype.some.call(voiceSel.options, function (o) { return o.value === val; }); };
    if (want && has(want)) voiceSel.value = want;
    else if (natural.some(function (v) { return v.ok; })) voiceSel.value = "srv:" + natural.filter(function (v) { return v.ok; })[0].id;
    else if (free.length) voiceSel.value = "srv:" + free[0].id;
    pitchWrap.hidden = isServer();
    if (!voiceSel.options.length) { msg.hidden = false; msg.textContent = "Bu cihazda Türkçe ses yok, sunucu sesleri de şu an alınamadı."; }
  }
  function isServer() { return voiceSel.value.indexOf("srv:") === 0; }
  fetch(art.dataset.sesler, { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : []; })
    .then(function (list) { server = list || []; voices(); }).catch(function () { voices(); });
  voices();
  if (synth && synth.onvoiceschanged !== undefined) synth.onvoiceschanged = voices;

  // Telefonda ses yalnız dokunuşla başlar: ilk dokunuşta sessiz bir ses çalıp oynatıcının kilidini aç.
  var unlocked = false;
  function unlock() {
    if (unlocked) return;
    unlocked = true;
    var n = 800, buf = new ArrayBuffer(44 + n * 2), dv = new DataView(buf);
    [[0, "RIFF"], [8, "WAVE"], [12, "fmt "], [36, "data"]].forEach(function (x) { for (var k = 0; k < 4; k++) dv.setUint8(x[0] + k, x[1].charCodeAt(k)); });
    dv.setUint32(4, 36 + n * 2, true); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
    dv.setUint32(24, 8000, true); dv.setUint32(28, 16000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); dv.setUint32(40, n * 2, true);
    audio.src = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
    audio.play().catch(function () { /* önemli değil */ });
  }

  function mark(a, b) {
    paras.forEach(function (p) { p.classList.remove("speaking"); });
    if (a < 0) return;
    for (var i = a; i <= (b == null ? a : b) && i < paras.length; i++) paras[i].classList.add("speaking");
    if (paras[a]) paras[a].scrollIntoView({ block: "center", behavior: "smooth" });
  }
  function stop() { token++; if (synth) synth.cancel(); audio.pause(); }
  function fetchChunk(vid, start, first) {
    var key = vid + ":" + start;
    if (!pre[key]) {
      pre[key] = fetch(art.dataset.ses + "/" + start + "?ses=" + encodeURIComponent(vid) + (first ? "&ilk=1" : ""), { credentials: "same-origin" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          var end = Number(r.headers.get("X-Son")), used = r.headers.get("X-Ses");
          return r.blob().then(function (b) { return { url: URL.createObjectURL(b), start: start, end: end, used: used }; });
        });
      pre[key].catch(function () { delete pre[key]; });
    }
    return pre[key];
  }
  function speak(i) {
    stop();
    var mine = token;
    if (i >= paras.length) { finish(); return; }
    idx = Math.max(0, i);
    if (isServer()) speakServer(idx, mine); else speakDevice(idx, mine);
  }
  function speakServer(i, mine) {
    var vid = voiceSel.value.slice(4);
    mark(i);
    if (!pre[vid + ":" + i]) { msg.hidden = false; msg.textContent = "Ses hazırlanıyor…"; }
    fetchChunk(vid, i, !pre[vid + ":" + i]).then(function (c) {
      if (mine !== token) return;
      current = c;
      msg.hidden = true;
      mark(c.start, c.end);
      if (c.used && c.used !== vid) {
        msg.hidden = false;
        msg.textContent = "Doğal sesin bugünlük kotası doldu; sınırsız sesle devam ediliyor.";
      }
      audio.src = c.url;
      audio.playbackRate = Number(rateSel.value) || 1;
      audio.onended = function () { if (playing && mine === token) speak(c.end + 1); };
      audio.play().catch(function () { setPlaying(false); msg.hidden = false; msg.textContent = "Başlatmak için ▶ düğmesine dokun."; });
      if (c.end + 1 < paras.length) fetchChunk(vid, c.end + 1);  // sıradaki parça hazır olsun
    }).catch(function () {
      if (mine !== token) return;
      msg.hidden = false;
      msg.textContent = "Sunucu sesi şu an alınamadı; cihazın sesiyle devam ediliyor.";
      if (synth) speakDevice(i, mine); else setPlaying(false);
    });
  }
  function speakDevice(i, mine) {
    if (!synth) { setPlaying(false); return; }
    mark(i);
    var u = new SpeechSynthesisUtterance(paras[i].textContent);
    u.lang = "tr-TR";
    var v = synth.getVoices().filter(function (x) { return x.name === voiceSel.value; })[0];
    if (v) u.voice = v;
    u.rate = Number(rateSel.value) || 1;
    u.pitch = Number(pitchSel.value) || 1;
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
    unlock();
    showBar();
    if (!playing) { setPlaying(true); speak(firstVisible()); }
  });
  play.addEventListener("click", function () {
    unlock();
    if (playing) { setPlaying(false); if (isServer() && current) audio.pause(); else stop(); return; }
    msg.hidden = true;
    setPlaying(true);
    if (isServer() && current && current.start === idx && audio.src === current.url && !audio.ended && audio.currentTime > 0) {
      var mine = token;
      audio.onended = function () { if (playing && mine === token) speak(current.end + 1); };
      audio.play().catch(function () { speak(idx); });
    } else speak(idx || firstVisible());
  });
  bar.querySelector("[data-tts-prev]").addEventListener("click", function () { unlock(); setPlaying(true); speak(idx - 1); });
  bar.querySelector("[data-tts-next]").addEventListener("click", function () {
    unlock(); setPlaying(true); speak(isServer() && current && current.start === idx ? current.end + 1 : idx + 1);
  });
  bar.querySelector("[data-tts-close]").addEventListener("click", function () {
    setPlaying(false); stop(); mark(-1); bar.hidden = true; document.body.classList.remove("tts-open");
  });
  rateSel.addEventListener("change", function () { ayar.set("ttsRate", rateSel.value); audio.playbackRate = Number(rateSel.value) || 1; if (playing && !isServer()) speak(idx); });
  voiceSel.addEventListener("change", function () {
    ayar.set("ttsVoice", voiceSel.value); st.ttsVoice = voiceSel.value; pitchWrap.hidden = isServer();
    if (playing) speak(idx);
  });
  pitchSel.addEventListener("change", function () { ayar.set("ttsPitch", pitchSel.value); if (playing && !isServer()) speak(idx); });
  auto.addEventListener("change", function () { ayar.set("ttsAuto", auto.checked); });
  window.addEventListener("pagehide", function () { stop(); });
  var resume = false;
  try { resume = sessionStorage.getItem("kitaplik-dinle") === "1"; sessionStorage.removeItem("kitaplik-dinle"); } catch (e) { resume = false; }
  if (resume) { showBar(); setPlaying(true); speak(0); }
})();
