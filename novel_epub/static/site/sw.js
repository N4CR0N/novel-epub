// Kitaplık service worker: tasarım dosyaları önbellekte; okunan ve "çevrimdışı kaydet"ilen bölümler internetsiz açılır;
// yeni bölüm bildirimi (sunucu içeriksiz dürtü yollar, metin /api/bildirimler'den alınır).
var BASE = "__BASE__";
var STATIC = "kitaplik-static-__VERSION__";
var PAGES = "kitaplik-bolumler";
var OFFLINE = BASE + "/cevrimdisi";

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(STATIC).then(function (c) { return c.addAll([OFFLINE]); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k.indexOf("kitaplik-static-") === 0 && k !== STATIC; })
      .map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

function isChapter(url) { return new RegExp("^" + BASE + "/kitap/[^/]+/\\d+$").test(url.pathname); }

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  if (url.origin !== location.origin || url.pathname.indexOf(BASE + "/") !== 0 && url.pathname !== BASE) return;
  if (url.pathname.indexOf(BASE + "/static/") === 0 || url.pathname.indexOf(BASE + "/kapak/") === 0) {
    e.respondWith(caches.open(STATIC).then(function (c) {
      return c.match(req).then(function (hit) {
        return hit || fetch(req).then(function (r) { if (r.ok) c.put(req, r.clone()); return r; });
      });
    }));
    return;
  }
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).then(function (r) {
      if (r.ok && isChapter(url) && !r.redirected) {
        var copy = r.clone();
        caches.open(PAGES).then(function (c) { c.put(url.pathname, copy); trim(c); });
      }
      return r;
    }).catch(function () {
      return caches.open(PAGES).then(function (c) { return c.match(url.pathname); })
        .then(function (hit) { return hit || caches.match(OFFLINE); });
    }));
  }
});

function trim(cache) {  // en çok 300 bölüm sakla (en eskileri at)
  cache.keys().then(function (keys) {
    if (keys.length > 300) keys.slice(0, keys.length - 300).forEach(function (k) { cache.delete(k); });
  });
}

self.addEventListener("message", function (e) {
  var d = e.data || {};
  if (d.type !== "kaydet" || !d.urls) return;
  e.waitUntil(caches.open(PAGES).then(function (c) {
    var done = 0;
    return d.urls.reduce(function (p, u) {
      return p.then(function () {
        return fetch(u, { credentials: "same-origin" }).then(function (r) {
          if (r.ok && !r.redirected) { done++; return c.put(new URL(u, location.href).pathname, r); }
        }).catch(function () { /* bağlantı koptuysa kalanı atla */ });
      });
    }, Promise.resolve()).then(function () {
      trim(c);
      if (e.source) e.source.postMessage({ type: "kaydedildi", count: done });
    });
  }));
});

self.addEventListener("push", function (e) {
  e.waitUntil(fetch(BASE + "/api/bildirimler", { credentials: "include" }).then(function (r) { return r.json(); })
    .then(function (items) {
      if (!items.length) return self.registration.showNotification("Kitaplık", { body: "Yeni bölümler var.", icon: BASE + "/static/icon-192.png", data: { url: BASE + "/bildirimler" } });
      return Promise.all(items.map(function (n) {
        return self.registration.showNotification(n.title, { body: n.body, tag: "kitap-" + n.id, icon: BASE + "/static/icon-192.png",
                                                             badge: BASE + "/static/icon-192.png", data: { url: n.url } });
      }));
    }).catch(function () {
      return self.registration.showNotification("Kitaplık", { body: "Yeni bölümler var.", data: { url: BASE + "/bildirimler" } });
    }));
});

self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  var url = (e.notification.data && e.notification.data.url) || BASE + "/";
  e.waitUntil(self.clients.matchAll({ type: "window" }).then(function (list) {
    for (var i = 0; i < list.length; i++) { if ("focus" in list[i]) { list[i].navigate(url); return list[i].focus(); } }
    return self.clients.openWindow(url);
  }));
});
