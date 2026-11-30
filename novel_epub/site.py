"""Kişisel okuma sitesi: sunucudaki kitaplığı (kutuphane/) girişli bir web sitesi olarak sunar.

Herkese açık değildir: her sayfa giriş ister, arama motorlarına kapalıdır (robots.txt + X-Robots-Tag). Kitaplar
telifli eserlerin çevirileri olduğu için yalnız sahibine ve davet ettiği kişilere açılır.

Çalıştırma:
    python -m novel_epub.site kullanici-ekle <ad>            # rastgele şifre üretir, bir kez yazar
    python -m novel_epub.site calistir --kutuphane kutuphane --veri site-veri --port 8095 --onek /kitap \\
        [--sira kitaplar.txt] [--guvenli]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .cleaner import clean_output_paragraphs

ACTIVE_SECONDS = 45 * 60  # son çeviri bu kadar yeniyse kitap "çevriliyor"
PAGE = 100  # kitap sayfasında bir sayfadaki bölüm sayısı


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def _url_key(u: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", (u or "").strip()).rstrip("/").lower()


class Library:
    """Kitaplık klasörünü okur; bölüm başlıklarını dosya değişim zamanına göre önbellekte tutar."""

    def __init__(self, root: Path, queue_file: Path | None = None):
        self.root = Path(root)
        self.queue_file = Path(queue_file) if queue_file else None
        self._meta: dict[str, tuple[float, dict]] = {}
        self._titles: dict[str, dict[int, tuple[int, str]]] = {}
        self._books: tuple[float, list[dict]] | None = None
        self._lock = threading.Lock()

    # --- kitap bilgisi -----------------------------------------------------------------------------------
    def meta(self, slug: str) -> dict | None:
        p = self.root / slug / "kitap.json"
        try:
            mt = p.stat().st_mtime
        except OSError:
            return None
        hit = self._meta.get(slug)
        if hit and hit[0] == mt:
            return hit[1]
        try:
            d = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        self._meta[slug] = (mt, d)
        return d

    def _queue(self) -> list[str]:
        if not self.queue_file or not self.queue_file.exists():
            return []
        return [_url_key(x) for x in self.queue_file.read_text("utf-8").split() if x.strip()]

    def _scan(self, slug: str) -> tuple[int, float]:
        """(çevrilmiş bölüm sayısı, son çeviri zamanı)."""
        d = self.root / slug / "ceviri"
        n, last = 0, 0.0
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.endswith(".json"):
                        n += 1
                        last = max(last, e.stat().st_mtime)
        except OSError:
            pass
        return n, last

    def books(self) -> list[dict]:
        now = time.time()
        if self._books and now - self._books[0] < 20:
            return self._books[1]
        queue = self._queue()
        out = []
        for k in sorted(self.root.glob("*/kitap.json")):
            slug = k.parent.name
            m = self.meta(slug)
            if not m:
                continue
            total = len(m.get("chapters") or []) or 0
            done, last = self._scan(slug)
            done = min(done, total) if total else done
            pct = 100 if total and done >= total else (int(done * 100 / total) if total else 0)
            if total and done >= total:
                status = "tamam"
            elif done and now - last < ACTIVE_SECONDS:
                status = "suruyor"
            elif done:
                status = "yarim"
            else:
                status = "sirada"
            key = _url_key(m.get("url", ""))
            order = next((i for i, q in enumerate(queue) if q == key or key.startswith(q) or q.startswith(key)), 10_000)
            out.append({"slug": slug, "title": m.get("title") or slug, "author": m.get("author") or "",
                        "genres": m.get("genres") or "", "description": m.get("description") or "",
                        "cover_url": m.get("cover_url") or "", "total": total, "done": done, "pct": pct,
                        "status": status, "last": last, "order": order})
        rank = {"suruyor": 0, "yarim": 1, "tamam": 2, "sirada": 3}
        out.sort(key=lambda b: (rank[b["status"]], b["order"], b["title"].lower()))
        self._books = (now, out)
        return out

    def book(self, slug: str) -> dict | None:
        return next((b for b in self.books() if b["slug"] == slug), None)

    # --- bölümler ------------------------------------------------------------------------------------------
    def titles(self, slug: str) -> dict[int, str]:
        """Çevrilmiş bölümlerin Türkçe başlıkları (değişen dosyalar yeniden okunur)."""
        d = self.root / slug / "ceviri"
        with self._lock:
            cache = self._titles.setdefault(slug, {})
            seen = set()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if not e.name.endswith(".json") or not e.name[:-5].isdigit():
                            continue
                        i = int(e.name[:-5])
                        seen.add(i)
                        mt = e.stat().st_mtime_ns
                        if i not in cache or cache[i][0] != mt:
                            try:
                                t = json.loads(Path(e.path).read_text("utf-8")).get("title") or f"Bölüm {i}"
                            except (OSError, ValueError):
                                t = f"Bölüm {i}"
                            cache[i] = (mt, t)
            except OSError:
                pass
            for i in [i for i in cache if i not in seen]:
                cache.pop(i)
            return {i: t for i, (_, t) in cache.items()}

    def chapter(self, slug: str, index: int) -> dict | None:
        p = self.root / slug / "ceviri" / f"{index:05d}.json"
        try:
            d = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return {"index": index, "title": d.get("title") or f"Bölüm {index}",
                "paragraphs": clean_output_paragraphs(d.get("paragraphs") or [])}


class Users:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def add(self, name: str, password: str) -> None:
        d = self._load()
        d[name] = generate_password_hash(password)
        _write_json(self.path, d)
        os.chmod(self.path, 0o600)

    def check(self, name: str, password: str) -> bool:
        h = self._load().get(name)
        return bool(h) and check_password_hash(h, password)


class Progress:
    """Kullanıcı başına kitap → son okunan bölüm ve sayfadaki konum."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def get(self, user: str) -> dict:
        return self._load().get(user, {})

    def set(self, user: str, slug: str, chapter: int, pos: float) -> None:
        with self._lock:
            d = self._load()
            d.setdefault(user, {})[slug] = {"chapter": int(chapter), "pos": round(max(0.0, min(1.0, pos)), 4),
                                            "t": int(time.time())}
            _write_json(self.path, d)


class PrefixMiddleware:
    """Site bir alt yolda yayımlanınca (/kitap) Flask'a doğru SCRIPT_NAME verir."""

    def __init__(self, app, prefix: str):
        self.app, self.prefix = app, prefix.rstrip("/")

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if self.prefix and (path == self.prefix or path.startswith(self.prefix + "/")):
            environ["SCRIPT_NAME"] = self.prefix
            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
        return self.app(environ, start_response)


def _ago(ts: float) -> str:
    s = max(0, int(time.time() - ts))
    if s < 90:
        return "az önce"
    if s < 3600:
        return f"{s // 60} dakika önce"
    if s < 86400:
        return f"{s // 3600} saat önce"
    return f"{s // 86400} gün önce"


def _client_ip() -> str:
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"


def create_app(library: Path, data: Path, queue_file: Path | None = None, secure: bool = False,
               fetch_cover=None) -> Flask:
    base = Path(__file__).parent
    app = Flask(__name__, template_folder=str(base / "templates" / "site"), static_folder=str(base / "static" / "site"),
                static_url_path="/static")
    data = Path(data).resolve()  # send_file göreli yolu uygulama klasörüne göre çözer
    data.mkdir(parents=True, exist_ok=True)
    key_file = data / "gizli.anahtar"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
        os.chmod(key_file, 0o600)
    app.secret_key = key_file.read_text().strip()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=secure,
                      SESSION_COOKIE_NAME="kitaplik", PERMANENT_SESSION_LIFETIME=90 * 86400)
    lib = Library(Path(library).resolve(), queue_file)
    users = Users(data / "kullanicilar.json")
    progress = Progress(data / "ilerleme.json")
    covers = data / "kapak"
    fails: dict[str, list[float]] = {}
    cover_lock = threading.Lock()
    app.jinja_env.globals.update(ago=_ago)
    app.jinja_env.filters["num"] = lambda n: f"{int(n or 0):,}".replace(",", ".")
    # Listede numara ayrı sütunda: başlıktaki "Bölüm 12:" tekrarını at.
    app.jinja_env.filters["short"] = lambda t: re.sub(r"^\s*(Bölüm|Chapter)\s*\d+\s*[:.\-–—]?\s*", "", t or "") or t
    app.jinja_env.filters["pct"] = lambda b: "<%1" if b["done"] and not b["pct"] else f"%{b['pct']}"

    @app.after_request
    def headers(resp: Response):
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; "
            "style-src-attr 'unsafe-inline'; "
            "font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'")
        if request.endpoint not in ("static",):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.before_request
    def guard():
        if request.endpoint in ("login", "robots", "static"):
            return None
        if not session.get("user"):
            if request.path.startswith("/api/"):
                abort(401)
            return redirect(url_for("login", next=request.full_path if request.query_string else request.path))
        if request.method != "GET":  # CSRF: yalnız aynı siteden
            origin = request.headers.get("Origin") or request.headers.get("Referer") or ""
            if origin and not origin.startswith(request.host_url.rstrip("/")):
                abort(403)
        return None

    @app.get("/robots.txt")
    def robots():
        return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")

    @app.route("/giris", methods=["GET", "POST"])
    def login():
        error = ""
        if request.method == "POST":
            ip, now = _client_ip(), time.time()
            recent = [t for t in fails.get(ip, []) if now - t < 900]
            if len(recent) >= 8:
                return render_template("login.html", error="Çok fazla yanlış deneme. 15 dakika sonra yeniden dene."), 429
            name = (request.form.get("ad") or "").strip()
            if users.check(name, request.form.get("sifre") or ""):
                session.clear()
                session.permanent = True
                session["user"] = name
                fails.pop(ip, None)
                nxt = request.args.get("next") or ""
                # next uygulama içi yol (önek yok): alt yolda yayımlanınca öneki ekle.
                return redirect(request.script_root + nxt if nxt.startswith("/") and not nxt.startswith("//")
                                else url_for("home"))
            fails[ip] = recent + [now]
            error = "Ad ya da şifre yanlış."
        return render_template("login.html", error=error)

    @app.post("/cikis")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def home():
        books = lib.books()
        mine = progress.get(session["user"])
        shelf = [b for b in books if b["done"]]
        waiting = [b for b in books if not b["done"]]
        cont = []
        for b in sorted(shelf, key=lambda b: -(mine.get(b["slug"], {}).get("t", 0))):
            p = mine.get(b["slug"])
            if p:
                cont.append({**b, "at": p["chapter"]})
        total_done = sum(b["done"] for b in books)
        total_all = sum(b["total"] for b in books)
        active = [b for b in books if b["status"] == "suruyor"]
        return render_template("home.html", shelf=shelf, waiting=waiting, cont=cont[:4], active=active,
                               total_done=total_done, total_all=total_all, user=session["user"])

    @app.get("/kitap/<slug>")
    def book(slug: str):
        b = lib.book(slug)
        if not b:
            abort(404)
        m = lib.meta(slug) or {}
        titles = lib.titles(slug)
        chapters = [{"index": c.get("index"), "title": titles.get(c.get("index")) or c.get("title") or "",
                     "ready": c.get("index") in titles} for c in (m.get("chapters") or [])]
        pages = max(1, (len(chapters) + PAGE - 1) // PAGE)
        mine = progress.get(session["user"]).get(slug)
        default_page = ((mine["chapter"] - 1) // PAGE + 1) if mine else 1
        page = min(max(1, request.args.get("s", default_page, type=int)), pages)
        first_ready = min(titles) if titles else None
        return render_template("book.html", b=b, chapters=chapters[(page - 1) * PAGE: page * PAGE], page=page,
                               pages=pages, page_size=PAGE, mine=mine, first_ready=first_ready,
                               newest=sorted(titles)[-1] if titles else None)

    @app.get("/kitap/<slug>/<int:index>")
    def read(slug: str, index: int):
        b = lib.book(slug)
        ch = lib.chapter(slug, index) if b else None
        if not ch:
            abort(404)
        titles = lib.titles(slug)
        prev_i = max((i for i in titles if i < index), default=None)
        next_i = min((i for i in titles if i > index), default=None)
        mine = progress.get(session["user"]).get(slug)
        pos = mine["pos"] if mine and mine.get("chapter") == index else 0
        return render_template("read.html", b=b, ch=ch, prev_i=prev_i, next_i=next_i, pos=pos)

    @app.post("/api/ilerleme")
    def save_progress():
        d = request.get_json(silent=True) or {}
        slug, chapter = str(d.get("kitap") or ""), d.get("bolum")
        if not lib.book(slug) or not isinstance(chapter, int):
            abort(400)
        try:
            pos = float(d.get("konum") or 0)
        except (TypeError, ValueError):
            pos = 0.0
        progress.set(session["user"], slug, chapter, pos)
        return jsonify(ok=True)

    @app.get("/api/ara/<slug>")
    def search(slug: str):
        if not lib.book(slug):
            abort(404)
        q = (request.args.get("q") or "").strip().lower()
        if not q:
            return jsonify([])
        if q.isdigit():
            return jsonify([{"index": int(q), "title": lib.titles(slug).get(int(q), "")}])
        hits = [{"index": i, "title": t} for i, t in sorted(lib.titles(slug).items()) if q in t.lower()]
        return jsonify(hits[:50])

    @app.get("/kapak/<slug>")
    def cover(slug: str):
        b = lib.book(slug)
        if not b:
            abort(404)
        f = covers / f"{slug}.jpg"
        if not f.exists() and b["cover_url"] and fetch_cover:
            with cover_lock:
                if not f.exists() and not (covers / f"{slug}.yok").exists():
                    covers.mkdir(parents=True, exist_ok=True)
                    blob = fetch_cover(b["cover_url"])
                    if blob:
                        f.write_bytes(blob)
                    else:
                        (covers / f"{slug}.yok").write_text(str(int(time.time())))
        if f.exists():
            head = f.read_bytes()[:4]
            kind = "image/png" if head == b"\x89PNG" else "image/webp" if head == b"RIFF" else "image/jpeg"
            resp = send_file(f, mimetype=kind, max_age=7 * 86400)
            resp.headers["Cache-Control"] = "private, max-age=604800"
            return resp
        return Response(_placeholder_svg(b["title"]), mimetype="image/svg+xml",
                        headers={"Cache-Control": "private, max-age=86400"})

    return app


def _placeholder_svg(title: str) -> str:
    words = [w for w in re.findall(r"[^\W\d_]+", title)][:3]
    initials = "".join(w[0] for w in words).upper() or "?"
    hue = sum(map(ord, title)) % 360
    esc = (title.replace("&", "&amp;").replace("<", "&lt;"))[:40]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300">'
            f'<rect width="200" height="300" fill="hsl({hue},28%,22%)"/>'
            f'<rect x="12" y="12" width="176" height="276" fill="none" stroke="hsl({hue},30%,45%)" stroke-width="1.5"/>'
            f'<text x="100" y="150" text-anchor="middle" font-family="Georgia,serif" font-size="56" '
            f'fill="hsl({hue},35%,82%)">{initials}</text>'
            f'<text x="100" y="250" text-anchor="middle" font-family="Georgia,serif" font-size="13" '
            f'fill="hsl({hue},20%,70%)">{esc}</text></svg>')


def _fetch_cover(url: str) -> bytes | None:
    try:
        from curl_cffi import requests as cr

        r = cr.get(url, impersonate="chrome", timeout=20)
        if r.status_code == 200 and (r.content[:3] == b"\xff\xd8\xff" or r.content[:4] in (b"\x89PNG", b"RIFF")):
            return r.content
    except Exception:  # kapak yoksa yer tutucu çizilir
        return None
    return None


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m novel_epub.site", description="Kişisel okuma sitesi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("kullanici-ekle", help="kullanıcı ekler (şifre verilmezse rastgele üretip bir kez yazar)")
    u.add_argument("ad")
    u.add_argument("--sifre")
    u.add_argument("--veri", default="site-veri")
    r = sub.add_parser("calistir", help="siteyi başlatır")
    r.add_argument("--kutuphane", default="kutuphane")
    r.add_argument("--veri", default="site-veri")
    r.add_argument("--sira", help="kuyruk dosyası (kitaplar.txt): sıradaki kitapları bu sırayla gösterir")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=8095)
    r.add_argument("--onek", default="", help="alt yol, ör. /kitap")
    r.add_argument("--guvenli", action="store_true", help="çerez yalnız HTTPS (tünel/ters vekil arkasında)")
    a = ap.parse_args(argv)
    if a.cmd == "kullanici-ekle":
        pw = a.sifre or secrets.token_urlsafe(9)
        Users(Path(a.veri) / "kullanicilar.json").add(a.ad, pw)
        print(f"{a.ad} eklendi." + ("" if a.sifre else f" Şifre: {pw}"))
        return
    from werkzeug.serving import run_simple

    app = create_app(Path(a.kutuphane), Path(a.veri), Path(a.sira) if a.sira else None, a.guvenli, _fetch_cover)
    wsgi = PrefixMiddleware(app, a.onek) if a.onek else app
    print(f"Okuma sitesi: http://{a.host}:{a.port}{a.onek}/  ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)")
    run_simple(a.host, a.port, wsgi, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
