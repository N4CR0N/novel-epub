// Telefona kurulum (service worker) ve bildirim aboneliği.
(function () {
  var me = document.currentScript;
  if (!("serviceWorker" in navigator) || !me) return;
  var swUrl = me.dataset.sw, scope = me.dataset.scope;
  window.addEventListener("load", function () {
    navigator.serviceWorker.register(swUrl, { scope: scope }).catch(function () { /* desteklenmiyorsa site yine çalışır */ });
  });

  function b64ToBytes(s) {
    var pad = "=".repeat((4 - s.length % 4) % 4);
    var raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(body) });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var box = document.querySelector("[data-push]");
    if (!box) return;
    var btn = box.querySelector("[data-push-toggle]"), state = box.querySelector("[data-push-state]");
    var ios = /iphone|ipad/i.test(navigator.userAgent) && !window.navigator.standalone;
    if (ios) document.querySelector("[data-ios-note]").hidden = false;
    if (!btn) return;
    if (!("PushManager" in window) || !("Notification" in window)) {
      state.textContent = "Bu tarayıcı bildirimi desteklemiyor" + (ios ? " (önce siteyi ana ekrana ekle)." : ".");
      btn.hidden = true;
      return;
    }
    function show(on) {
      state.textContent = on ? "Bu cihaza yeni bölüm bildirimi geliyor." : "Bu cihazda bildirim kapalı.";
      btn.textContent = on ? "Bildirimleri kapat" : "Bildirimleri aç";
      btn.dataset.on = on ? "1" : "";
    }
    navigator.serviceWorker.ready.then(function (reg) {
      return reg.pushManager.getSubscription();
    }).then(function (sub) { show(!!sub); });
    btn.addEventListener("click", function () {
      btn.disabled = true;
      navigator.serviceWorker.ready.then(function (reg) {
        if (btn.dataset.on) {
          return reg.pushManager.getSubscription().then(function (sub) {
            if (!sub) return show(false);
            return post(box.dataset.unsubUrl, { endpoint: sub.endpoint }).then(function () { return sub.unsubscribe(); })
              .then(function () { show(false); });
          });
        }
        return Notification.requestPermission().then(function (perm) {
          if (perm !== "granted") { state.textContent = "Bildirim izni verilmedi; tarayıcı ayarlarından açabilirsin."; return; }
          return fetch(box.dataset.keyUrl, { credentials: "same-origin" }).then(function (r) { return r.json(); })
            .then(function (d) {
              return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(d.key) });
            })
            .then(function (sub) { return post(box.dataset.subUrl, sub.toJSON()); })
            .then(function (r) { show(r.ok); if (!r.ok) state.textContent = "Abonelik kaydedilemedi."; });
        });
      }).catch(function () { state.textContent = "Bildirim açılamadı."; })
        .then(function () { btn.disabled = false; });
    });
  });
})();
