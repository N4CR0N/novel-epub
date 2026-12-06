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
from .community import FEEDBACK_TOPICS, REPORT_KINDS, STATUSES, Community, CommentError

GENRES_TR = {
    "action": "Aksiyon", "adventure": "Macera", "fantasy": "Fantastik", "drama": "Dram", "martial arts": "Dövüş Sanatları",
    "xuanhuan": "Xuanhuan", "xianxia": "Xianxia", "wuxia": "Wuxia", "comedy": "Komedi", "mystery": "Gizem",
    "psychological": "Psikolojik", "sci-fi": "Bilim Kurgu", "harem": "Harem", "supernatural": "Doğaüstü",
    "tragedy": "Trajedi", "seinen": "Seinen", "romance": "Romantik", "mature": "Yetişkin", "adult": "Yetişkin",
    "shounen": "Shounen", "historical": "Tarihi", "system": "Sistem", "yaoi": "Yaoi", "mecha": "Mecha",
    "school life": "Okul", "shounen ai": "Shounen Ai", "reincarnation": "Reenkarnasyon", "game": "Oyun",
    "slice of life": "Gündelik Yaşam", "sports": "Spor", "horror": "Korku", "josei": "Josei", "shoujo": "Shoujo",
    "isekai": "Isekai", "military": "Askeri", "magic": "Büyü", "urban": "Şehir", "romantic": "Romantik",
}
ORIGINS = {"cin": "Çin", "kore": "Kore", "japon": "Japon"}
SORTS = {"guncel": "Son güncellenen", "oran": "Çeviri oranı", "bolum": "Bölüm sayısı", "ad": "Ada göre (A-Z)",
         "yeni": "Kitaplığa yeni eklenen", "puan": "En yüksek puan", "populer": "En popüler",
         "favori": "En çok favorilenen"}
LANGS_TR = {"Chinese Novel": "Çince", "Korean Novel": "Korece", "Japanese Novel": "Japonca", "English Novel": "İngilizce",
            "Chinese": "Çince", "Korean": "Korece", "Japanese": "Japonca", "English": "İngilizce"}
WORK_STATUS = {"ongoing": "Yazılmaya devam ediyor", "completed": "Tamamlandı", "complete": "Tamamlandı",
               "hiatus": "Ara verildi"}
STATUS_NAMES = {"suruyor": "Çevriliyor", "tamam": "Çevirisi tamamlandı", "yarim": "Sırası gelince sürecek",
                "sirada": "Sırada"}


def genres_of(meta: dict) -> list[str]:
    seen, out = set(), []
    for g in re.split(r"[,/|]", meta.get("genres") or ""):
        g = g.strip()
        tr = GENRES_TR.get(g.lower(), g)
        if g and tr not in seen:
            seen.add(tr)
            out.append(tr)
    return out


def origin_of(meta: dict) -> str:
    """Kökeni yazar adından, siteden ve türlerden tahmin eder (bilinmiyorsa boş)."""
    if meta.get("origin") in ("japon", "kore", "cin"):
        return meta["origin"]  # hazır Türkçe aktarımında diğer adlardan bulunmuş
    src, author, genres = meta.get("source") or "", meta.get("author") or "", (meta.get("genres") or "").lower()
    if src in ("syosetu", "kakuyomu") or re.search(r"[぀-ヿ]", author):
        return "japon"
    if re.search(r"[가-힯]", author) or "korean" in genres or "manhwa" in genres:
        return "kore"
    if src in ("piaotia", "ixdzs") or re.search(r"[㐀-鿿]", author) or re.search(r"xianxia|xuanhuan|wuxia", genres):
        return "cin"
    return ""


ACTIVE_SECONDS = 45 * 60  # son çeviri bu kadar yeniyse kitap "çevriliyor"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def _url_key(u: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", (u or "").strip()).rstrip("/").lower()


class Library:
    """Kitaplık klasörünü okur; bölüm başlıklarını dosya değişim zamanına göre önbellekte tutar."""

    def __init__(self, root: Path, queue_file: Path | None = None, history_file: Path | None = None):
        self.root = Path(root)
        self.history_file = Path(history_file) if history_file else None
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
        if d.get("display_title") and d.get("display_title") != d.get("title"):
            # okura gösterilen ad ("Solo Leveling"); kaynaktaki ad ("I Alone Level-Up") aramada bulunur
            d = {**d, "orig_title": d.get("title") or "", "title": d["display_title"]}
        self._meta[slug] = (mt, d)
        return d

    def _queue(self) -> list[str]:
        if not self.queue_file or not self.queue_file.exists():
            return []
        return [_url_key(x) for x in self.queue_file.read_text("utf-8").split() if x.strip()]

    def _scan(self, slug: str) -> tuple[int, float, int]:
        """(çevrilmiş bölüm sayısı, en ileri bölümün çevrilme zamanı, en ileri bölüm no). Eski bölümlerin sonradan
        düzeltilmesi (denetim) "yeni çeviri" sayılmasın diye zaman en büyük numaralı bölümün dosyasından alınır."""
        d = self.root / slug / "ceviri"
        n, top, top_entry = 0, -1, None
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.endswith(".json") and e.name[:-5].isdigit():
                        n += 1
                        i = int(e.name[:-5])
                        if i > top:
                            top, top_entry = i, e
        except OSError:
            pass
        last = top_entry.stat().st_mtime if top_entry is not None else 0.0
        return n, last, max(top, 0)

    def _deltas(self, counts: dict[str, int], now: float) -> dict[str, int]:
        """Son 24 saatte çevrilen bölüm sayısı: sayımlar yarım saatte bir `history_file`'a yazılır (3 gün tutulur)."""
        if not self.history_file:
            return {}
        try:
            hist = json.loads(self.history_file.read_text("utf-8"))
        except (OSError, ValueError):
            hist = {}
        last_t = max((h[-1][0] for h in hist.values() if h), default=0)
        if now - last_t > 1800:
            for slug, n in counts.items():
                rows = [r for r in hist.get(slug, []) if now - r[0] < 3 * 86400]
                rows.append([int(now), n])
                hist[slug] = rows
            try:
                _write_json(self.history_file, hist)
            except OSError:
                pass
        out = {}
        for slug, n in counts.items():
            rows = hist.get(slug) or []
            old = [r for r in rows if r[0] <= now - 86400]
            base = old[-1][1] if old else (rows[0][1] if rows else n)
            out[slug] = max(0, n - base)
        return out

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
            done, last, top = self._scan(slug)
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
            try:
                added = (self.root / slug / "kitap.json").stat().st_ctime
            except OSError:
                added = 0.0
            out.append({"slug": slug, "title": m.get("title") or slug, "orig_title": m.get("orig_title") or "",
                        "author": m.get("author") or "",
                        "genres": m.get("genres") or "", "genre_list": genres_of(m), "origin": origin_of(m),
                        "description": m.get("description") or "",
                        "cover_url": m.get("cover_url") or "", "total": total, "done": done, "pct": pct,
                        "status": status, "last": last, "order": order, "added": added, "top": top,
                        # hazır Türkçe hayran çevirisi (hazir.py): dış kaynak puanları kitap.json'da
                        "fan": bool(m.get("fan")), "ext": m.get("ext") or {}, "meta_info": m.get("info") or {},
                        "ext_score": m.get("ext_score"), "ext_count": m.get("ext_count") or 0})
        deltas = self._deltas({b["slug"]: b["done"] for b in out}, now)
        for b in out:
            b["day"] = deltas.get(b["slug"], 0)
        rank = {"suruyor": 0, "yarim": 1, "tamam": 2, "sirada": 3}
        out.sort(key=lambda b: (rank[b["status"]], b["order"], b["title"].lower()))
        self._books = (now, out)
        return out

    def book(self, slug: str) -> dict | None:
        return next((b for b in self.books() if b["slug"] == slug), None)

    # --- bölümler ------------------------------------------------------------------------------------------
    def first_ready(self, slug: str) -> int | None:
        """Çevrilmiş ilk bölümün numarası (yalnız dosya adlarına bakar)."""
        try:
            with os.scandir(self.root / slug / "ceviri") as it:
                nums = [int(e.name[:-5]) for e in it if e.name.endswith(".json") and e.name[:-5].isdigit()]
        except OSError:
            return None
        return min(nums) if nums else None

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

    def recent(self, limit: int = 12) -> list[dict]:
        """Kitap başına en ileri çevrilmiş bölüm (yeniden eskiye) ve son 24 saatte çevrilen bölüm sayısı."""
        rows = []
        for b in self.books():
            if not b["done"] or not b["top"]:
                continue
            ch = self.chapter_title(b["slug"], b["top"])
            rows.append({"slug": b["slug"], "book": b["title"], "index": b["top"], "title": ch, "t": b["last"],
                         "count": b["day"], "status": b["status"]})
        rows.sort(key=lambda r: -r["t"])
        return rows[:limit]

    def chapter_title(self, slug: str, index: int) -> str:
        hit = self._titles.get(slug, {}).get(index)
        if hit:
            return hit[1]
        try:
            return json.loads((self.root / slug / "ceviri" / f"{index:05d}.json").read_text("utf-8")).get("title") or ""
        except (OSError, ValueError):
            return ""

    def chapter(self, slug: str, index: int) -> dict | None:
        p = self.root / slug / "ceviri" / f"{index:05d}.json"
        try:
            d = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return {"index": index, "title": d.get("title") or f"Bölüm {index}",
                "paragraphs": clean_output_paragraphs(d.get("paragraphs") or [], "tr")}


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

    def names(self) -> set[str]:
        return set(self._load())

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


class Shelf:
    """Kullanıcının okuma listesi (eklediği kitaplar)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def get(self, user: str) -> list[str]:
        try:
            return json.loads(self.path.read_text("utf-8")).get(user, [])
        except (OSError, ValueError):
            return []

    def toggle(self, user: str, slug: str) -> bool:
        with self._lock:
            try:
                d = json.loads(self.path.read_text("utf-8"))
            except (OSError, ValueError):
                d = {}
            mine = d.setdefault(user, [])
            on = slug not in mine
            if on:
                mine.insert(0, slug)
            else:
                mine.remove(slug)
            _write_json(self.path, d)
            return on


def browse_books(books: list[dict], status: str = "", genres: list[str] | None = None, origin: str = "",
                 sort: str = "guncel", q: str = "") -> list[dict]:
    """Keşfet sayfası süzgeci: durum, türler (hepsi), köken, arama; sıralama."""
    out = list(books)
    if status in STATUS_NAMES:
        out = [b for b in out if b["status"] == status]
    for g in genres or []:
        out = [b for b in out if g in b["genre_list"]]
    if origin in ORIGINS:
        out = [b for b in out if b["origin"] == origin]
    if q:
        ql = q.lower()
        out = [b for b in out if ql in b["title"].lower() or ql in b.get("orig_title", "").lower()
               or ql in b["author"].lower()]
    keys = {"guncel": lambda b: -b["last"], "oran": lambda b: (-b["pct"], -b["done"]),
            "bolum": lambda b: -b["total"], "ad": lambda b: b["title"].lower(), "yeni": lambda b: -b["added"],
            "puan": lambda b: (-b.get("score", 0), -b.get("score_n", 0)), "favori": lambda b: -b.get("favs", 0),
            "populer": lambda b: -popularity(b)}
    out.sort(key=keys.get(sort, keys["guncel"]))
    return out


RATING_MAX_AGE = 7 * 86400
INFO_VERSION = 2  # künyeye yeni alan eklenince artır: kayıtlar yeniden çekilir
SOURCE_WEIGHT = 20  # kaynak sitenin puanı, birleşik puanda 20 okur oyu sayılır


def parse_rating(html: str) -> tuple[float, int] | None:
    """Kaynak sitenin kitap sayfasındaki okur puanı → (5 üzerinden puan, oy sayısı).
    Önce schema.org aggregateRating (freewebnovel ve çoğu site), sonra novelfull düzeni (10 üzerinden)."""
    m = re.search(r'"aggregateRating"\s*:\s*\{([^{}]*)\}', html or "")
    if m:
        body = m.group(1)

        def num(key: str) -> float | None:
            k = re.search(rf'"{key}"\s*:\s*"?([\d.]+)', body)
            return float(k.group(1)) if k else None

        value, best, count = num("ratingValue"), num("bestRating") or 5.0, num("ratingCount") or num("reviewCount")
        if value is not None and best:
            return round(value / best * 5, 2), int(count or 0)
    m = re.search(r'id="rateVal"\s+value="([\d.]+)"', html or "")
    if m:
        c = re.search(r'<span>(\d+)</span>\s*ratings', html)
        return round(float(m.group(1)) / 2, 2), int(c.group(1)) if c else 0
    return None


_INFO_KEYS = {"alternative names": "alt", "author": "author", "status": "status", "source": "source",
              "original language": "lang"}


def parse_info(html: str) -> dict:
    """Kaynak sayfasındaki künye: diğer adlar, yazar(lar), orijinal eser durumu, dil, İngilizce çeviren."""
    import html as htmlmod

    found: dict[str, str] = {}
    pats = (r'title="([A-Za-z ]+)"></span>\s*<div class="right">(.*?)</div>',  # freewebnovel / libread
            r'<h3>([A-Za-z ]+):</h3>(.*?)</div>')  # novelfull
    for pat in pats:
        for m in re.finditer(pat, html or "", re.S):
            key = _INFO_KEYS.get(m.group(1).strip().lower())
            if key and key not in found:
                text = htmlmod.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
                found[key] = " ".join(text.split())[:300]
    out: dict = {}
    if found.get("alt"):
        out["alt"] = [a.strip() for a in found["alt"].split(",") if a.strip()][:8]
    if found.get("author"):
        out["authors"] = [a.strip() for a in found["author"].split(",") if a.strip()][:4]
    for k in ("status", "source", "lang"):
        if found.get(k):
            out[k] = found[k]
    # Yazarın öbür kitapları (freewebnovel "Same Author", novelfull "More From Author"): yalnız adlar.
    m = (re.search(r"Same Author</h3>(.*?)</ul>", html or "", re.S)
         or re.search(r"More From Author</h4>(.*?)(?:<div class=\"list |$)", html or "", re.S))
    if m:
        block = m.group(1)[:20000]
        more = []
        for item in re.finditer(r'<a href="[^"]*"(?: class="con")? title="([^"]+)"', block):
            title = htmlmod.unescape(item.group(1)).strip()
            if title and title not in more:
                more.append(title)
        if more:
            out["more"] = more[:12]
    # Son güncelleme ("Updated 5 years ago"): tamamlanmış eserde aşağı yukarı bitiş yılı.
    u = re.search(r"Updated\s+(\d+|an?|one)\s+(year|month|week|day|hour|minute)s?\s+ago", html or "", re.I)
    if u:
        n = 1 if u.group(1).lower() in ("a", "an", "one") else int(u.group(1))
        days = n * {"year": 365, "month": 30, "week": 7, "day": 1}.get(u.group(2).lower(), 0)
        out["updated_year"] = (datetime.now(timezone.utc) - __import__("datetime").timedelta(days=days)).year
    return out


class SourceRatings:
    """Kitabın indirildiği sitedeki okur puanı (haftada bir yenilenir; site-veri/kaynak-puan.json)."""

    def __init__(self, path: Path, fetch_page=None):
        self.path = Path(path)
        self.fetch_page = fetch_page
        self._lock = threading.Lock()
        self._busy = False
        self._checked = 0.0

    def get(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def refresh(self, books: list[tuple[str, str]], wait: float = 3.0) -> None:
        """Eskimiş kayıtları sırayla yeniler (siteyi yormamak için istek arası bekleme)."""
        if not self.fetch_page:
            return
        now = time.time()
        have = self.get()
        stale = [(slug, url) for slug, url in books
                 if url and (now - have.get(slug, {}).get("t", 0) > RATING_MAX_AGE
                             or have.get(slug, {}).get("v", 0) < INFO_VERSION)]
        for k, (slug, url) in enumerate(stale):
            if k:
                time.sleep(wait)
            try:
                page = self.fetch_page(url) or ""
                got, info = parse_rating(page), parse_info(page)
            except Exception:  # site erişilemezse bir sonraki yenilemede denenir
                got, info = None, {}
            with self._lock:
                d = self.get()
                d[slug] = {**d.get(slug, {}), "t": int(time.time()), "v": INFO_VERSION}
                if got:
                    d[slug].update(score=got[0], count=got[1])
                if info:
                    d[slug]["info"] = info
                d[slug]["site"] = re.sub(r"^www\.", "", url.split("/")[2]) if "//" in url else ""
                _write_json(self.path, d)

    def refresh_async(self, books: list[tuple[str, str]]) -> None:
        if self._busy or not self.fetch_page or time.time() - self._checked < 600:
            return
        self._busy, self._checked = True, time.time()

        def run():
            try:
                self.refresh(books)
            finally:
                self._busy = False

        threading.Thread(target=run, daemon=True).start()


class Synopses:
    """Tanıtımların Türkçesi (site-veri/tanitim.json): kitap → {"src": özgün metnin özeti, "tr": çeviri}."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def get(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    @staticmethod
    def digest(text: str) -> str:
        import hashlib

        return hashlib.sha1((text or "").strip().encode("utf-8")).hexdigest()[:16]

    def text(self, slug: str, original: str) -> str:
        hit = self.get().get(slug) or {}
        return hit.get("tr", "") if hit.get("src") == self.digest(original) else ""

    def translate_missing(self, books: list[tuple[str, str, str]], models: list[str], complete=None, batch: int = 8,
                          log=print) -> int:
        """books: (kitap, ad, İngilizce tanıtım). Çevirisi olmayan ya da tanıtımı değişenleri çevirir."""
        from . import llm, providers

        done = self.get()
        todo = [(slug, title, desc) for slug, title, desc in books
                if desc.strip() and (done.get(slug) or {}).get("src") != self.digest(desc)]
        count = 0
        for k in range(0, len(todo), batch):
            part = todo[k:k + batch]
            items = {slug: {"ad": title, "metin": desc} for slug, title, desc in part}
            prompt = (
                "Aşağıdaki web romanı tanıtımlarını Türkçeye çevir. Çağdaş, akıcı ve sade bir Türkçe kullan; "
                "anlatım geçmiş zaman değil, tanıtım dili (geniş/şimdiki zaman) olsun. Karakter ve yer adlarını "
                "olduğu gibi bırak, kitap adını çevirme. Paragraf aralarını \\n\\n ile koru. Reklam, site adı ya "
                "da 'Read more' gibi parçalar varsa at. Yalnız JSON döndür: {\"<kimlik>\": \"<Türkçe tanıtım>\"}.\n\n"
                + json.dumps(items, ensure_ascii=False))
            out = None
            for model in models:
                pid, _ = llm.split(model)
                key = os.environ.get(providers.ENV_KEYS.get(pid, ""), "") or None
                try:
                    r = (complete or llm.completion)(model, [{"role": "user", "content": prompt}], api_key=key,
                                                     temperature=0.4, response_format={"type": "json_object"})
                    raw = r.choices[0].message.content or ""
                    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip()
                    out = json.loads(raw)
                    break
                except Exception as e:  # sıradaki modeli dene
                    log(f"tanıtım: {model} olmadı ({type(e).__name__}: {str(e)[:120]})")
            if not isinstance(out, dict):
                continue
            done = self.get()
            for slug, title, desc in part:
                tr = out.get(slug)
                if isinstance(tr, str) and len(tr.strip()) > 20:
                    done[slug] = {"src": self.digest(desc), "tr": tr.strip()}
                    count += 1
            _write_json(self.path, done)
        return count


_TR_VOWELS = set("aeıioöuüâîûAEIİOÖUÜÂÎÛ")


def tr_hyphenate(text: str, min_len: int = 9) -> str:
    """Uzun Türkçe kelimelere hece sınırında yumuşak tire (U+00AD): dar balonda kelime ancak hece arasından
    bölünür ("Ortaokul-daki"), harf ortasından taşmaz. Türkçe hece kuralı: iki ünlü arasındaki ünsüzlerden sonuncusu
    sonraki heceye geçer, yan yana iki ünlü ayrı hecedir."""
    def word(m):
        w = m.group(0)
        if len(w) < min_len:
            return w
        idx = [i for i, c in enumerate(w) if c in _TR_VOWELS]
        cuts = []
        for a, b in zip(idx, idx[1:]):
            cut = b if b - a == 1 else b - 1
            if b - a >= 3 and w[b - 2:b].lower() in ("ch", "sh", "th", "ph"):
                cut = b - 2  # yabancı addaki çift harfli ünsüz bölünmez (Hanami-chi)
            if 2 <= cut <= len(w) - 2:
                cuts.append(cut)
        for c in reversed(cuts):
            w = w[:c] + "\u00ad" + w[c:]
        return w

    return re.sub(r"[^\W\d_]+", word, text or "")


def big_number(n) -> str:
    """Okunuşu kolay büyük sayı: 83379146 → "83 milyon", 1250000 → "1,3 milyon", 45200 → "45 bin"."""
    n = int(n or 0)
    for unit, word in ((1_000_000_000, "milyar"), (1_000_000, "milyon"), (1000, "bin")):
        if n >= unit:
            v = n / unit
            return (f"{v:.1f}".replace(".", ",").replace(",0", "") if v < 10 else f"{v:.0f}") + " " + word
    return str(n)


def rating_url(meta: dict) -> str:
    """Puanın haftalık yenilendiği sayfa: kitabın indirildiği İngilizce sayfa; hayran çevirisinde Webnovel sayfası
    (Türkçe sitenin kendisi değil)."""
    return meta.get("rating_url") or ("" if meta.get("fan") else meta.get("url", ""))


def popularity(b: dict) -> float:
    """Popülerlik: kaynak sitedeki oy sayısı (logaritmik) + buradaki okur, favori, puan, yorum."""
    import math

    return (math.log10(b.get("src_count", 0) + 1) * 10 + b.get("readers", 0) * 4 + b.get("favs", 0) * 5
            + b.get("votes", 0) * 2 + b.get("ncomments", 0))


def reading_stats(reads: list[tuple[str, int, int]], books: dict[str, dict], tz: str = "Europe/Istanbul",
                  now: float | None = None) -> dict:
    """Okuma istatistiği: bugün/hafta/toplam, gün serisi (bugün ya da dün okunduysa sürer), son 30 gün, türler."""
    from datetime import date, timedelta

    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(tz)
    except Exception:  # saat dilimi verisi yoksa UTC
        zone = timezone.utc
    now = now or time.time()
    today = datetime.fromtimestamp(now, zone).date()
    per_day: dict[date, int] = {}
    per_book: dict[str, int] = {}
    genres: dict[str, int] = {}
    for slug, _chapter, t in reads:
        d = datetime.fromtimestamp(t, zone).date()
        per_day[d] = per_day.get(d, 0) + 1
        per_book[slug] = per_book.get(slug, 0) + 1
        for g in (books.get(slug) or {}).get("genre_list", []):
            genres[g] = genres.get(g, 0) + 1
    streak, d = 0, today if per_day.get(today) else today - timedelta(days=1)
    while per_day.get(d):
        streak, d = streak + 1, d - timedelta(days=1)
    best = run = 0
    prev = None
    for d in sorted(per_day):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        best, prev = max(best, run), d
    days = [(today - timedelta(days=k)) for k in range(29, -1, -1)]
    last30 = [{"day": d.strftime("%d.%m"), "n": per_day.get(d, 0)} for d in days]
    week_start = today - timedelta(days=today.weekday())
    return {"total": len(reads), "today": per_day.get(today, 0),
            "week": sum(n for d, n in per_day.items() if d >= week_start), "streak": streak, "best": best,
            "days_read": len(per_day), "last30": last30, "max30": max([x["n"] for x in last30] + [1]),
            "genres": sorted(genres.items(), key=lambda x: -x[1])[:6],
            "books": sorted(per_book.items(), key=lambda x: -x[1])[:5]}


PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.apple.com", "notify.windows.com",
              "push.services.mozilla.com")


def push_endpoint_ok(url: str) -> bool:
    """Yalnız bilinen tarayıcı bildirim servislerine istek atılır (sunucu başka adrese yönlendirilemesin)."""
    from urllib.parse import urlsplit

    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


IMAGE_KINDS = {b"GIF8": "gif", b"\x89PN": "png", b"\xff\xd8\xff": "jpg", b"RIFF": "webp"}


def image_kind(blob: bytes) -> str:
    for magic, ext in IMAGE_KINDS.items():
        if blob.startswith(magic) and (ext != "webp" or blob[8:12] == b"WEBP"):
            return ext
    return ""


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


def _hue(name: str) -> int:
    """Kullanıcı adından sabit renk tonu (avatar)."""
    return sum(map(ord, name or "")) * 47 % 360


def _client_ip() -> str:
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"


def create_app(library: Path, data: Path, queue_file: Path | None = None, secure: bool = False,
               fetch_cover=None, fetch_page=None, notify_every: float = 0, push_post=None,
               manga_root: Path | None = None, manga_pages=None, speech=None, manga_image_get=None) -> Flask:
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
    lib = Library(Path(library).resolve(), queue_file, data / "sayim.json")
    users = Users(data / "kullanicilar.json")
    progress = Progress(data / "ilerleme.json")
    social = Community(data / "topluluk.db")
    try:
        social.migrate_shelf(json.loads((data / "liste.json").read_text("utf-8")))
    except (OSError, ValueError):
        social.migrate_shelf({})
    comment_images = data / "yorum-resim"
    from .manga import MangaStore, page_image as _page_image

    mstore = MangaStore(Path(manga_root) if manga_root else Path(library).resolve().parent / "kutuphane-manga")
    page_cache: dict[str, tuple[float, dict]] = {}

    def manga_pages_for(chapter_id: str, fresh: bool = False) -> dict:
        """Bölüm sayfalarının görsel adresleri (MangaDex at-home; adresler ~15 dk geçerli, 4 dakika önbellek)."""
        hit = page_cache.get(chapter_id)
        if hit and not fresh and time.time() - hit[0] < 240:
            return hit[1]
        if manga_pages:
            got = manga_pages(chapter_id)
        else:
            from .manga import at_home

            got = at_home(chapter_id)
        page_cache[chapter_id] = (time.time(), got)
        return got

    def manga_list() -> list[dict]:
        out = []
        for slug in mstore.slugs():
            m = mstore.meta(slug) or {}
            if (m.get("tr_qc") or {}).get("score", 5) < 3 and not m.get("show"):
                continue  # hazır Türkçesi kalite denetiminden geçmedi (yönetici elle açabilir: "show")
            done = mstore.translated(slug)
            if not done:
                continue  # okunacak Türkçe bölüm yok
            # Toplam: serinin aslındaki bölüm sayısı (MangaDex'te İngilizcesi telif yüzünden kaldırılmış seride elimizdeki
            # liste yalnız Türkçe bölümlerden oluşur; 21/21 tamamlanmış gibi görünmesin, 21/205 görünsün).
            total = max(len(m.get("chapters") or []), int(m.get("original") or 0))
            out.append({"slug": slug, "title": m.get("title") or slug, "status": m.get("status") or "",
                        "year": m.get("year"), "genres": m.get("genres") or [], "authors": m.get("authors") or [],
                        "done": len(done), "total": total, "top": max(done) if done else 0,
                        "pct": int(len(done) * 100 / total) if total else 0, "rank": m.get("rank") or 10 ** 6, "follows": m.get("follows") or 0})
        return out
    from .tts import Speech

    voice = speech or Speech(data / "ses")
    source_ratings = SourceRatings(data / "kaynak-puan.json", fetch_page)
    synopses = Synopses(data / "tanitim.json")
    avatars = data / "avatar"
    covers = data / "kapak"
    fails: dict[str, list[float]] = {}
    cover_lock = threading.Lock()
    app.jinja_env.globals.update(ago=_ago)
    static_dir = base / "static" / "site"

    def asset(name: str) -> str:
        """Durağan dosya adresi + değişiklik zamanı: tarayıcı eski CSS/JS'yi önbellekten getirmesin."""
        try:
            v = int((static_dir / name).stat().st_mtime)
        except OSError:
            v = 0
        return url_for("static", filename=name, v=v)

    app.jinja_env.globals["asset"] = asset

    def has_avatar(name: str) -> bool:
        return bool(name) and (avatars / f"{name}.jpg").exists()

    @app.context_processor
    def current_mode():
        return {"mode": "manga" if request.path.startswith(("/manga", "/api/manga")) else "novel"}

    @app.context_processor
    def current_user():
        u = session.get("user")
        admin = social.is_admin(u)
        return {"user": u, "has_avatar": has_avatar, "is_admin": admin, "unread": social.unread_count(u),
                "STATUSES": STATUSES, "REPORT_KINDS": REPORT_KINDS, "admin_open": sum(social.open_counts().values()) if admin else 0,
                "authors_of": authors_of}

    def authors_of(b: dict) -> list[str]:
        return [a for a in ((b.get("info") or {}).get("authors") or [b.get("author") or ""]) if a]

    def all_books() -> list[dict]:
        """Kitaplar + puan (kaynak site + buradaki okurlar), favori, okur ve yorum sayısı."""
        books = lib.books()
        rates, favs, src = social.ratings(), social.favorite_counts(), source_ratings.get()
        readers, ncomments = social.reader_counts(), social.comment_counts()
        for b in books:
            b["rating"], b["votes"] = rates.get(b["slug"], (0, 0))
            b["favs"] = favs.get(b["slug"], 0)
            b["readers"], b["ncomments"] = readers.get(b["slug"], 0), ncomments.get(b["slug"], 0)
            s_ = src.get(b["slug"], {})
            b["src_score"], b["src_count"], b["src_site"] = s_.get("score"), s_.get("count", 0), s_.get("site", "")
            if not b["src_score"] and b.get("ext_score"):  # hayran çevirisi: dış kaynak (Webnovel/Syosetu) puanı
                b["src_score"], b["src_count"] = b["ext_score"], b.get("ext_count", 0)
            b["info"] = {**(b.get("meta_info") or {}), **{k: v for k, v in (s_.get("info") or {}).items() if v}}
            b["work_done"] = (b["info"].get("status") or "").strip().lower() in ("completed", "complete", "finished")
            b["synopsis"] = synopses.text(b["slug"], b["description"])
            # Birleşik puan: kaynak puanı SOURCE_WEIGHT oy gibi, buradaki her oy bir oy.
            w = SOURCE_WEIGHT if b["src_score"] else 0
            n = w + b["votes"]
            b["score"] = round(((b["src_score"] or 0) * w + b["rating"] * b["votes"]) / n, 1) if n else 0
            b["score_n"] = b["src_count"] + b["votes"]
        source_ratings.refresh_async([(b["slug"], rating_url(lib.meta(b["slug"]) or {})) for b in books])
        return books

    def back_to(slug: str, chapter: int = 0, anchor: str = "yorumlar") -> Response:
        return redirect(f"{url_for('book', slug=slug)}#{anchor}")
    app.jinja_env.filters["num"] = lambda n: f"{int(n or 0):,}".replace(",", ".")
    app.jinja_env.filters["big"] = big_number
    app.jinja_env.filters["hy"] = tr_hyphenate
    # Listede numara ayrı sütunda: başlıktaki "Bölüm 12:" tekrarını at.
    app.jinja_env.filters["short"] = lambda t: re.sub(r"^\s*(Bölüm|Chapter)\s*\d+\s*[:.\-–—]?\s*", "", t or "") or t
    app.jinja_env.globals.update(STATUS_NAMES=STATUS_NAMES, ORIGINS=ORIGINS, SORTS=SORTS, hue=_hue,
                                 LANGS_TR=LANGS_TR, WORK_STATUS=WORK_STATUS)
    app.jinja_env.filters["date"] = lambda ts: datetime.fromtimestamp(ts).strftime("%d.%m.%Y") if ts else ""
    app.jinja_env.filters["pct"] = lambda b: "<%1" if b["done"] and not b["pct"] else f"%{b['pct']}"

    @app.after_request
    def headers(resp: Response):
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob: https://uploads.mangadex.org https://*.mangadex.network; style-src 'self' https://fonts.googleapis.com; "
            "style-src-attr 'unsafe-inline'; "
            "font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'")
        if request.endpoint not in ("static",):
            resp.headers.setdefault("Cache-Control", "no-store")
        if secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        return resp

    @app.before_request
    def guard():
        if request.endpoint in ("login", "robots", "static", "manifest", "service_worker", "offline"):
            return None
        if not session.get("user"):
            if request.path.startswith("/api/"):
                abort(401)
            return redirect(url_for("login", next=request.full_path if request.query_string else request.path))
        if request.method != "GET":  # CSRF: yalnız aynı siteden
            fetch_site = request.headers.get("Sec-Fetch-Site")
            if fetch_site:
                if fetch_site not in ("same-origin", "none"):
                    abort(403)
            else:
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
                social.touch(name)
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
        social.touch(session["user"])
        books = all_books()
        mine = progress.get(session["user"])
        shelf = [b for b in books if b["done"]]
        waiting = [b for b in books if not b["done"]]
        cont = []
        for b in sorted(shelf, key=lambda b: -(mine.get(b["slug"], {}).get("t", 0))):
            p = mine.get(b["slug"])
            if p:
                at, pos = p["chapter"], p.get("pos", 0)
                # Bölümü bitirdiyse ve sonraki çevrildiyse sonrakine götür.
                nxt = at + 1 if pos >= 0.97 and (lib.root / b["slug"] / "ceviri" / f"{at + 1:05d}.json").exists() else None
                cont.append({**b, "at": at, "pos": pos, "t": p["t"], "next": nxt,
                             "ch_title": lib.chapter_title(b["slug"], nxt or at)})
        total_done = sum(b["done"] for b in books)
        total_all = sum(b["total"] for b in books)
        active = [b for b in books if b["status"] == "suruyor"]
        finished = sorted([b for b in books if b["status"] == "tamam"], key=lambda b: -b["last"])
        genre_count: dict[str, int] = {}
        for b in shelf:
            for g in b["genre_list"]:
                genre_count[g] = genre_count.get(g, 0) + 1
        top_genres = sorted(genre_count, key=lambda g: (-genre_count[g], g))[:12]
        genre_covers = {g: [b["slug"] for b in sorted(shelf, key=lambda b: -popularity(b)) if g in b["genre_list"]][:3]
                        for g in top_genres}
        hero = (active or sorted(shelf, key=lambda b: -b["last"]) or [None])[0]
        hero_at = (mine.get(hero["slug"]) or {}).get("chapter") if hero else None
        hero_first = lib.first_ready(hero["slug"]) if hero and not hero_at else None
        popular = sorted(shelf, key=lambda b: -popularity(b))[:6]
        by_slug = {b["slug"]: b for b in books}
        picks = [{**by_slug[p_["slug"]], "note": p_["note"]} for p_ in social.picks() if p_["slug"] in by_slug]
        top_rated = sorted([b for b in shelf if b["score"]], key=lambda b: (-b["score"], -b["score_n"]))[:12]
        return render_template("home.html", shelf=shelf, waiting=waiting, cont=cont[:4], active=active,
                               hero=hero, hero_at=hero_at, hero_first=hero_first, popular=popular, top_rated=top_rated,
                               picks=picks, genre_covers=genre_covers,
                               n_ongoing=sum(1 for b in shelf if b["status"] == "suruyor"),
                               n_done=sum(1 for b in shelf if b["status"] == "tamam"),
                               today=sum(b.get("day", 0) for b in books),
                               finished=finished[:12], recent=lib.recent(8), top_genres=top_genres,
                               ongoing=[b for b in shelf if b["status"] in ("suruyor", "yarim")],
                               genre_count=genre_count, total_done=total_done, total_all=total_all,
                               comments=social.recent_comments(5), titles={b["slug"]: b["title"] for b in books},
                               user=session["user"], nav="home")

    @app.get("/kitaplar")
    def browse():
        books = all_books()
        args = request.args
        genres = [g for g in args.getlist("tur") if g]
        status, origin = args.get("durum", ""), args.get("koken", "")
        sort, q = args.get("sira", "guncel"), (args.get("q") or "").strip()
        found = browse_books(books, status, genres, origin, sort, q)
        all_genres: dict[str, int] = {}
        for b in books:
            for g in b["genre_list"]:
                all_genres[g] = all_genres.get(g, 0) + 1
        status_count = {k: sum(1 for b in books if b["status"] == k) for k in STATUS_NAMES}
        origin_count = {k: sum(1 for b in books if b["origin"] == k) for k in ORIGINS}

        def link(**change):
            params = {"durum": status, "koken": origin, "sira": sort, "q": q, "tur": genres}
            params.update(change)
            return url_for("browse", **{k: v for k, v in params.items() if v})

        return render_template("browse.html", books=found, total=len(books), genres=genres, status=status,
                               origin=origin, sort=sort, q=q, nav="browse", link=link,
                               all_genres=sorted(all_genres, key=lambda g: (-all_genres[g], g)),
                               genre_count=all_genres, status_count=status_count, origin_count=origin_count,
                               mine=progress.get(session["user"]))

    @app.get("/listem")
    def my_list():
        return redirect(url_for("profile", name=session["user"]))

    @app.get("/profil")
    def my_profile():
        return redirect(url_for("profile", name=session["user"]))

    @app.get("/profil/<name>")
    def profile(name: str):
        if name not in users.names():
            abort(404)
        books = {b["slug"]: b for b in all_books()}
        mine = progress.get(name)
        counts = social.read_counts(name)
        st = social.statuses(name)

        def row(k: str) -> dict:
            v = mine.get(k) or {}
            return {**books[k], "at": v.get("chapter"), "pos": v.get("pos", 0), "t": v.get("t", 0),
                    "read": counts.get(k, 0), "my_status": st.get(k, "")}

        # Okuduğu ama durumu olmayan eski kayıtlar "okuyorum" sayılır.
        lists = {key: [] for key in STATUSES}
        for k in books:
            status = st.get(k) or ("okuyor" if k in mine else "")
            if status:
                lists[status].append(row(k))
        for key in lists:
            lists[key].sort(key=lambda b: -(b["t"] or 0))
        favs = [row(k) for k in social.favorites(name) if k in books]
        comments = social.recent_comments(30, user=name)
        tab = request.args.get("sekme", "okuyor")
        if tab == "okuduklari":  # eski bağlantılar
            tab = "okuyor"
        picked = [g for g in request.args.getlist("tur") if g]
        status = request.args.get("durum", "")
        shown = lists.get(tab) or (favs if tab == "favoriler" else [])
        genre_count: dict[str, int] = {}
        for b in shown:
            for g in b["genre_list"]:
                genre_count[g] = genre_count.get(g, 0) + 1

        def keep(lst: list[dict]) -> list[dict]:
            return [b for b in lst if all(g in b["genre_list"] for g in picked) and (not status or b["status"] == status)]

        def link(**change):
            params = {"sekme": tab, "tur": picked, "durum": status}
            params.update(change)
            return url_for("profile", name=name, **{k: v for k, v in params.items() if v})

        stats = reading_stats(social.reads(name), books) if tab == "istatistik" else None
        counts_tab = {key: len(v) for key, v in lists.items()}
        counts_tab.update(favoriler=len(favs), yorumlar=len(comments))
        return render_template("profile.html", name=name, me=name == session["user"], info=social.profile(name),
                               shown=keep(shown), comments=comments, counts=counts_tab, stats=stats,
                               titles={k: b["title"] for k, b in books.items()}, nav="profile", tab=tab,
                               picked=picked, status=status, link=link,
                               genres=sorted(genre_count, key=lambda g: (-genre_count[g], g)), genre_count=genre_count)

    @app.post("/profil")
    def save_profile():
        social.set_bio(session["user"], request.form.get("hakkinda", ""))
        return redirect(url_for("profile", name=session["user"]))

    @app.post("/api/favori")
    def toggle_favorite():
        slug = str((request.get_json(silent=True) or {}).get("kitap") or "")
        if not lib.book(slug):
            abort(400)
        on = social.toggle_favorite(session["user"], slug)
        return jsonify(favorite=on, count=social.favorite_counts().get(slug, 0))

    @app.post("/api/puan")
    def rate():
        d = request.get_json(silent=True) or {}
        slug, score = str(d.get("kitap") or ""), d.get("puan")
        if not lib.book(slug) or not isinstance(score, int) or not 0 <= score <= 5:
            abort(400)
        social.rate(session["user"], slug, score)
        avg, votes = social.ratings().get(slug, (0, 0))
        return jsonify(mine=score, avg=avg, votes=votes)

    @app.post("/kitap/<slug>/yorum")
    def add_comment(slug: str):
        if not lib.book(slug):
            abort(404)
        chapter = 0  # yorumlar yalnız kitap sayfasında
        parent = request.form.get("ust", type=int)
        if parent:  # eski bölüm yorumuna yanıt: aynı yere bağlanır
            chapter = next((c["chapter"] for c in social.comments(slug, None, session["user"])
                            if c["id"] == parent), 0)
        image = ""
        f = request.files.get("resim")
        if f and f.filename:
            blob = f.read(3_000_001)
            kind = image_kind(blob)
            if not kind or len(blob) > 3_000_000:
                session["comment_error"] = "Resim GIF, PNG, JPG ya da WEBP olmalı ve 3 MB'ı geçmemeli."
                session["comment_draft"] = (request.form.get("metin") or "")[:1000]
                return back_to(slug)
            import hashlib

            image = f"{hashlib.sha256(blob).hexdigest()[:24]}.{kind}"
            comment_images.mkdir(parents=True, exist_ok=True)
            (comment_images / image).write_bytes(blob)
        try:
            cid = social.add_comment(session["user"], slug, chapter, request.form.get("metin", ""),
                                     bool(request.form.get("spoiler")), parent, image)
        except CommentError as e:
            session["comment_error"] = str(e)
            session["comment_draft"] = (request.form.get("metin") or "")[:1000]
            return back_to(slug, chapter)
        return back_to(slug, chapter, f"yorum-{cid}")

    @app.post("/yorum/<int:cid>/sil")
    def delete_comment(cid: int):
        place = social.delete_comment(cid, session["user"])
        if not place:
            abort(403)
        return back_to(place["slug"], place["chapter"])

    @app.post("/api/yorum/<int:cid>/begen")
    def like_comment(cid: int):
        res = social.toggle_like(cid, session["user"])
        if not res:
            abort(404)
        return jsonify(liked=res[0], count=res[1])

    def comment_context(slug: str) -> dict:
        """Kitap sayfasındaki yorumlar (eskiden bölümlere yazılmış olanlar da, bölüm numarasıyla)."""
        order = "top" if request.args.get("yorum") == "begeni" else "new"
        return {"comments": social.comments(slug, None, session["user"], order), "comment_order": order,
                "comment_total": social.comment_count(slug), "comment_chapter": 0,
                "comment_error": session.pop("comment_error", ""), "comment_draft": session.pop("comment_draft", "")}

    @app.post("/api/liste")
    def toggle_list():
        slug = str((request.get_json(silent=True) or {}).get("kitap") or "")
        if not lib.book(slug):
            abort(400)
        on = social.statuses(session["user"]).get(slug) != "okuyacak"
        social.set_status(session["user"], slug, "okuyacak" if on else "")
        return jsonify(listed=on)

    @app.post("/api/durum")
    def set_status():
        d = request.get_json(silent=True) or {}
        slug, status = str(d.get("kitap") or ""), str(d.get("durum") or "")
        if not lib.book(slug) or (status and status not in STATUSES):
            abort(400)
        social.set_status(session["user"], slug, status)
        return jsonify(status=status)

    @app.get("/api/rehber/<slug>")
    def guide(slug: str):
        """Karakter ve terim rehberi: çeviri sözlüğü (kaynak → Türkçe) ve hikâye hafızasındaki karakter notları."""
        if not lib.book(slug):
            abort(404)
        d = lib.root / slug

        def load(name: str) -> dict:
            try:
                return json.loads((d / name).read_text("utf-8"))
            except (OSError, ValueError):
                return {}

        terms = load("sozluk.json")
        memory = load("hafiza.json")
        chars = memory.get("characters") or {}
        return jsonify(terms=sorted(([k, v] for k, v in terms.items() if isinstance(v, str)), key=lambda x: x[1].lower()),
                       characters=sorted(([k, v] for k, v in chars.items() if isinstance(v, str)), key=lambda x: x[0].lower()))

    @app.get("/kitap/<slug>")
    def book(slug: str):
        b = next((x for x in all_books() if x["slug"] == slug), None)
        if not b:
            abort(404)
        titles = lib.titles(slug)
        mine = progress.get(session["user"]).get(slug)
        pick = next((p_ for p_ in social.picks() if p_["slug"] == slug), None)
        return render_template("book.html", b=b, mine=mine, first_ready=min(titles) if titles else None,
                               newest=max(titles) if titles else None,
                               my_status=social.statuses(session["user"]).get(slug, ""), nav="browse",
                               favorite=slug in social.favorites(session["user"]),
                               my_rating=social.my_rating(session["user"], slug), pick=pick,
                               **comment_context(slug))

    @app.get("/api/bolumler/<slug>")
    def chapter_list(slug: str):
        """Bölüm listesi (kitap sayfasındaki kaydırmalı liste ve okuyucudaki bölüm seçici): [[no, başlık, hazır]]."""
        m = lib.meta(slug)
        if not m:
            abort(404)
        titles = lib.titles(slug)
        short = re.compile(r"^\s*(Bölüm|Chapter)\s*\d+\s*[:.\-–—]?\s*")
        rows = []
        for c in m.get("chapters") or []:
            i = c.get("index")
            t = titles.get(i)
            rows.append([i, short.sub("", t or "") or (t or ""), 1] if t else [i, "", 0])
        return jsonify(rows)

    @app.post("/kitap/<slug>/secim")
    def toggle_pick(slug: str):
        if not social.is_admin(session["user"]) or not lib.book(slug):
            abort(403)
        social.set_pick(slug, session["user"], request.form.get("ekle") == "1", request.form.get("not", ""))
        return redirect(url_for("book", slug=slug))

    @app.get("/avatar/<name>")
    def avatar(name: str):
        f = avatars / f"{name}.jpg"
        if "/" in name or not f.exists():
            abort(404)
        resp = send_file(f.resolve(), mimetype="image/jpeg", max_age=3600)
        resp.headers["Cache-Control"] = "private, max-age=3600"
        return resp

    @app.post("/profil/foto")
    def upload_avatar():
        f = request.files.get("foto")
        blob = f.read(400_001) if f else b""
        if not blob or len(blob) > 400_000 or blob[:3] != b"\xff\xd8\xff":
            abort(400)
        avatars.mkdir(parents=True, exist_ok=True)
        (avatars / f"{session['user']}.jpg").write_bytes(blob)
        return jsonify(ok=True, url=url_for("avatar", name=session["user"], v=int(time.time())))

    @app.post("/profil/foto/sil")
    def delete_avatar():
        (avatars / f"{session['user']}.jpg").unlink(missing_ok=True)
        return redirect(url_for("profile", name=session["user"]))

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
        ahead = sorted(i for i in titles if i > index)[:300]
        return render_template("read.html", b=b, ch=ch, prev_i=prev_i, next_i=next_i, pos=pos, last_i=max(titles),
                               offline_urls=[url_for("read", slug=slug, index=i) for i in ahead])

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
        social.mark_read(session["user"], slug, chapter)
        social.started_reading(session["user"], slug)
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

    @app.get("/yorum-resim/<name>")
    def comment_image(name: str):
        if not re.fullmatch(r"[0-9a-f]{24}\.(gif|png|jpg|webp)", name) or not (comment_images / name).exists():
            abort(404)
        kind = {"jpg": "jpeg"}.get(name.rsplit(".", 1)[1], name.rsplit(".", 1)[1])
        resp = send_file((comment_images / name).resolve(), mimetype=f"image/{kind}", max_age=30 * 86400)
        resp.headers["Cache-Control"] = "private, max-age=2592000, immutable"
        return resp

    # --- manga ----------------------------------------------------------------------------------------------------
    MANGA_STATUS = {"ongoing": "Yayımlanıyor", "completed": "Tamamlandı", "hiatus": "Ara verildi", "cancelled": "İptal edildi"}
    app.jinja_env.globals["MANGA_STATUS"] = MANGA_STATUS

    @app.get("/manga")
    def manga_home():
        mangas = manga_list()
        q = (request.args.get("q") or "").strip().lower()
        if q:
            mangas = [m for m in mangas if q in m["title"].lower() or any(q in a.lower() for a in m["authors"])]
        mine = progress.get(session["user"])
        everything = mangas
        durum = request.args.get("durum", "")
        if durum == "tamamlanan":
            mangas = [m for m in mangas if m["status"] == "completed"]
        elif durum == "devam":
            mangas = [m for m in mangas if m["status"] != "completed"]
        cont = []
        for m in everything:
            p = mine.get("m:" + m["slug"])
            if p:
                cont.append({**m, "at": p["chapter"], "t": p["t"]})
        cont.sort(key=lambda m: -m["t"])
        return render_template("manga_home.html", mangas=sorted(mangas, key=lambda m: (-m["follows"], m["rank"], -m["done"], m["title"])),
                               cont=cont[:4], q=q, nav="manga", durum=durum,
                               counts={"hepsi": len(everything),
                                       "tamamlanan": sum(1 for m in everything if m["status"] == "completed")})

    @app.get("/manga/<slug>")
    def manga_book(slug: str):
        m = mstore.meta(slug)
        if not m:
            abort(404)
        done = mstore.translated(slug)
        mine = progress.get(session["user"]).get("m:" + slug)
        chapters = [{**c, "ready": c["index"] in done} for c in m.get("chapters") or []]
        return render_template("manga_book.html", m=m, slug=slug, chapters=chapters, done=len(done), mine=mine,
                               synopsis=synopses.text("m:" + slug, m.get("description") or ""), nav="manga",
                               first_ready=min(done) if done else None)

    @app.get("/manga/<slug>/<int:index>")
    def manga_read(slug: str, index: int):
        m = mstore.meta(slug)
        data = mstore.load(slug, index) if m else None
        if not data:
            abort(404)
        try:
            links = manga_pages_for(data["chapter_id"])
        except Exception:  # görsel sunucusuna ulaşılamadı
            links = {"files": [], "full": []}
        url_of = dict(zip(links.get("files") or [], links.get("full") or []))
        stored = data["pages"]
        if not stored and data.get("source") == "tr":  # hazır Türkçe: sayfalar olduğu gibi (künye işaretliyse gizli)
            hide = set(data.get("skip_files") or [])
            stored = [{"file": f, "skip": f in hide, "items": []} for f in links.get("files") or []]
        pages = []
        for p in stored:
            if p.get("skip"):
                continue  # çeviri grubunun künye/bağış sayfası
            items = p.get("items")
            if items is None:  # eski biçim: yalnız kutu
                items = [{**b, "area": [b["box"][0] / 10, b["box"][1] / 10, (b["box"][2] - b["box"][0]) / 10,
                                        (b["box"][3] - b["box"][1]) / 10]} for b in p.get("bubbles") or []]
            pages.append({"url": url_of.get(p["file"], ""), "file": p["file"], "items": items})
        done = sorted(mstore.translated(slug))
        prev_i = max((i for i in done if i < index), default=None)
        next_i = min((i for i in done if i > index), default=None)
        return render_template("manga_read.html", m=m, slug=slug, ch=data, pages=pages, prev_i=prev_i, next_i=next_i,
                               missing=not url_of, ready_made=data.get("source") == "tr", nav="manga")

    # --- sesli okuma (sunucu sesleri) --------------------------------------------------------------------------------
    @app.get("/api/sesler")
    def speech_voices():
        return jsonify(voice.available())

    @app.get("/api/ses/<slug>/<int:index>/<int:start>")
    def speech_audio(slug: str, index: int, start: int):
        """Bölümün `start`. paragrafından (0 = başlık) başlayan parçanın MP3'ü; X-Son = parçanın son paragrafı."""
        from .tts import FALLBACK, QuotaError, chunk

        ch = lib.chapter(slug, index) if lib.meta(slug) else None
        vid = request.args.get("ses", FALLBACK)
        if not ch or not voice.voice(vid):
            abort(404)
        texts = [ch["title"]] + list(ch["paragraphs"])
        if not 0 <= start < len(texts):
            abort(404)
        used = vid
        # ilk parça kısa tutulur (doğal seste uzun parça yarım dakika bekletir); sonrakiler okunurken hazırlanır
        size = min(voice.chunk_size(vid), 350) if request.args.get("ilk") else voice.chunk_size(vid)
        end, text = chunk(texts, start, size)
        try:
            mp3 = voice.audio(vid, text)
        except QuotaError:
            used = FALLBACK
            end, text = chunk(texts, start, voice.chunk_size(used))
            mp3 = voice.audio(used, text)
        except Exception as e:  # sentez çöktü: istemci cihaz sesine döner
            app.logger.warning("ses: %s", e)
            return jsonify(error="Ses üretilemedi"), 502
        resp = Response(mp3, mimetype="audio/mpeg")
        resp.headers["X-Son"] = str(end)
        resp.headers["X-Ses"] = used
        resp.headers["Cache-Control"] = "private, max-age=86400"
        return resp

    @app.get("/api/manga-sayfalar/<slug>/<int:index>")
    def manga_page_links(slug: str, index: int):
        """Okuyucuda bir görsel açılmazsa (adresin süresi dolmuş ya da sunucu düşmüş) taze adresler."""
        data = mstore.load(slug, index) if mstore.meta(slug) else None
        if not data:
            abort(404)
        try:
            links = manga_pages_for(data["chapter_id"], fresh=True)
        except Exception:
            return jsonify(error="MangaDex'e ulaşılamadı"), 502
        files = links.get("files") or []
        saver = links.get("saver") or []
        origin = links.get("origin") or []
        return jsonify({f: {"full": full, "saver": saver[i] if i < len(saver) else "",
                            "origin": origin[i] if i < len(origin) else "",
                            "proxy": url_for("manga_image", slug=slug, index=index, name=f)}
                        for i, (f, full) in enumerate(zip(files, links.get("full") or []))})

    @app.get("/manga-gorsel/<slug>/<int:index>/<name>")
    def manga_image(slug: str, index: int, name: str):
        """Son çare: okurun ağı MangaDex sunucularını açamıyorsa sayfa görselini buradan aktar (diske yazılmaz)."""
        data = mstore.load(slug, index) if mstore.meta(slug) else None
        if not data or not re.fullmatch(r"[\w.-]{1,200}", name):
            abort(404)
        try:
            links = manga_pages_for(data["chapter_id"])
        except Exception:
            abort(502)
        files = links.get("files") or []
        if name not in files:  # yalnız bu bölümün kendi sayfaları (keyfi adres açılmaz)
            abort(404)
        i = files.index(name)
        urls = [x[i] for x in (links.get("origin") or [], links.get("full") or []) if i < len(x)]
        try:
            body, kind = (manga_image_get or _page_image)(urls)
        except Exception:
            abort(502)
        resp = app.response_class(body, mimetype=kind)
        resp.headers["Cache-Control"] = "private, max-age=604800"
        return resp

    @app.get("/manga-yama/<slug>/<int:index>/<name>")
    def manga_patch(slug: str, index: int, name: str):
        if not re.fullmatch(r"\d{3}-\d{2}\.webp", name) or not mstore.meta(slug):
            abort(404)
        f = mstore.root / slug / "yama" / f"{index:05d}" / name
        if not f.exists():
            abort(404)
        resp = send_file(f.resolve(), mimetype="image/webp", max_age=30 * 86400)
        resp.headers["Cache-Control"] = "private, max-age=2592000"
        return resp

    @app.get("/api/manga-bolumler/<slug>")
    def manga_chapter_list(slug: str):
        """Okuyucudaki bölüm seçici: [[sıra, başlık, hazır]]."""
        m = mstore.meta(slug)
        if not m:
            abort(404)
        done = mstore.translated(slug)
        return jsonify([[c["index"], f"Bölüm {c['number']}" + (f": {c['title']}" if c.get("title") else ""),
                         1 if c["index"] in done else 0] for c in m.get("chapters") or []])

    @app.post("/api/manga-ilerleme")
    def manga_progress():
        d = request.get_json(silent=True) or {}
        slug, chapter = str(d.get("manga") or ""), d.get("bolum")
        if not mstore.meta(slug) or not isinstance(chapter, int):
            abort(400)
        progress.set(session["user"], "m:" + slug, chapter, 0)
        return jsonify(ok=True)

    @app.get("/manga-kapak/<slug>")
    def manga_cover(slug: str):
        f = mstore.root / slug / "kapak.jpg"
        if not mstore.meta(slug):
            abort(404)
        if f.exists():
            resp = send_file(f.resolve(), mimetype="image/jpeg", max_age=7 * 86400)
            resp.headers["Cache-Control"] = "private, max-age=604800"
            return resp
        return Response(_placeholder_svg((mstore.meta(slug) or {}).get("title", slug)), mimetype="image/svg+xml")

    # --- yazar sayfası --------------------------------------------------------------------------------------------
    @app.get("/yazar/<path:name>")
    def author(name: str):
        books = all_books()
        key = name.strip().lower()
        mine = [b for b in books if key in (a.lower() for a in authors_of(b))]
        if not mine:
            abort(404)
        names = []
        for b in mine:
            for a in authors_of(b):
                if a not in names:
                    names.append(a)
        have = {b["title"].lower() for b in books}
        others = []
        for b in mine:
            for t in (b.get("info") or {}).get("more", []):
                if t.lower() not in have and t not in others:
                    others.append(t)
        return render_template("author.html", name=name, names=names, books=mine, others=others, nav="browse",
                               mine=progress.get(session["user"]))

    # --- hata bildirimi, geri bildirim, yönetim ------------------------------------------------------------------
    @app.post("/api/hata")
    def report_error():
        d = request.get_json(silent=True) or {}
        slug = str(d.get("kitap") or "")
        try:
            chapter, para = int(d.get("bolum") or 0), int(d.get("paragraf") or 0)
        except (TypeError, ValueError):
            abort(400)
        if not lib.book(slug):
            abort(400)
        try:
            social.add_report(session["user"], slug, chapter, para, str(d.get("tur") or ""),
                              str(d.get("alinti") or ""), str(d.get("not") or ""))
        except CommentError as e:
            return jsonify(error=str(e)), 400
        return jsonify(ok=True)

    @app.route("/geri-bildirim", methods=["GET", "POST"])
    def feedback_page():
        error = sent = ""
        if request.method == "POST":
            try:
                social.add_feedback(session["user"], request.form.get("konu", ""), request.form.get("mesaj", ""))
                sent = "Mesajın ulaştı, teşekkürler. Yanıt gelince burada görünür."
            except CommentError as e:
                error = str(e)
        return render_template("feedback.html", items=social.feedback(user=session["user"]), topics=FEEDBACK_TOPICS,
                               error=error, sent=sent, nav="feedback")

    def admin_only():
        if not social.is_admin(session.get("user")):
            abort(403)

    @app.get("/yonetim")
    def admin_page():
        admin_only()
        titles = {b["slug"]: b["title"] for b in lib.books()}
        tab = request.args.get("sekme", "hatalar")
        return render_template("admin.html", tab=tab, titles=titles, kinds=REPORT_KINDS, topics=FEEDBACK_TOPICS,
                               reports=social.reports(request.args.get("durum", "acik")),
                               feedback=social.feedback(status=request.args.get("durum") or None),
                               users=sorted(users.names()), counts=social.open_counts(),
                               new_user=session.pop("new_user", None), nav="admin")

    @app.post("/yonetim/hata/<int:rid>")
    def admin_report(rid: int):
        admin_only()
        social.set_report(rid, "duzeltildi" if request.form.get("durum") == "duzeltildi" else "kapali")
        return redirect(url_for("admin_page", sekme="hatalar"))

    @app.post("/yonetim/geri/<int:fid>")
    def admin_feedback(fid: int):
        admin_only()
        if request.form.get("yanit", "").strip() and not request.form.get("kapat"):
            social.reply_feedback(fid, request.form["yanit"])
        else:
            social.close_feedback(fid)
        return redirect(url_for("admin_page", sekme="geri"))

    @app.post("/yonetim/kullanici")
    def admin_add_user():
        admin_only()
        name = (request.form.get("ad") or "").strip()
        if not re.fullmatch(r"[\w.\-]{2,30}", name) or name in users.names():
            session["new_user"] = {"error": "Ad 2–30 harf/rakam olmalı ve kullanılmıyor olmalı."}
        else:
            pw = "-".join(secrets.token_urlsafe(4).lower().replace("_", "x").replace("-", "y") for _ in range(3))
            users.add(name, pw)
            social.touch(name)
            session["new_user"] = {"name": name, "password": pw}
        return redirect(url_for("admin_page", sekme="kullanicilar"))

    # --- telefona kurulum (PWA), çevrimdışı okuma, bildirimler -------------------------------------------------
    @app.get("/manifest.webmanifest")
    def manifest():
        base = request.script_root or ""
        body = {"name": "Kitaplık", "short_name": "Kitaplık", "lang": "tr", "start_url": f"{base}/",
                "scope": f"{base}/", "display": "standalone", "background_color": "#0f1918", "theme_color": "#0f1918",
                "icons": [{"src": asset("icon-192.png"), "sizes": "192x192", "type": "image/png"},
                          {"src": asset("icon-512.png"), "sizes": "512x512", "type": "image/png"},
                          {"src": asset("icon-maskable.png"), "sizes": "512x512", "type": "image/png",
                           "purpose": "maskable"}]}
        return Response(json.dumps(body, ensure_ascii=False), mimetype="application/manifest+json")

    @app.get("/sw.js")
    def service_worker():
        js = (static_dir / "sw.js").read_text("utf-8")
        js = js.replace("__BASE__", request.script_root or "").replace("__VERSION__", str(int((static_dir / "sw.js").stat().st_mtime)))
        resp = Response(js, mimetype="application/javascript")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/cevrimdisi")
    def offline():
        return render_template("offline.html")

    @app.get("/api/push/anahtar")
    def push_key():
        return jsonify(key=vapid().public_key if vapid() else "")

    @app.post("/api/push/abone")
    def push_subscribe():
        sub = request.get_json(silent=True) or {}
        endpoint = str(sub.get("endpoint") or "")
        if not vapid() or not push_endpoint_ok(endpoint):
            abort(400)
        # VAPID "sub" https ya da mailto olmalı (tünel arkasında istek http görünür)
        social.add_push(session["user"], endpoint, json.dumps(sub)[:2000], "https://" + request.host)
        return jsonify(ok=True)

    @app.post("/api/push/iptal")
    def push_unsubscribe():
        endpoint = str((request.get_json(silent=True) or {}).get("endpoint") or "")
        if any(x["endpoint"] == endpoint for x in social.push_subs(session["user"])):
            social.drop_push(endpoint)
        return jsonify(ok=True)

    @app.get("/api/bildirimler")
    def notice_feed():
        """Service worker bildirimi gösterirken buradan metni alır (okunmamışlar)."""
        titles = {b["slug"]: b["title"] for b in lib.books()}
        out = []
        for n in social.notices(session["user"], unread_only=True, limit=5):
            count = n["last"] - n["first"] + 1
            out.append({"id": n["id"], "title": titles.get(n["slug"], n["slug"]),
                        "body": f"{count} yeni bölüm: Bölüm {n['first']}" + (f"–{n['last']}" if count > 1 else ""),
                        "url": url_for("read", slug=n["slug"], index=n["first"])})
        return jsonify(out)

    @app.get("/bildirimler")
    def notices_page():
        titles = {b["slug"]: b["title"] for b in lib.books()}
        items = social.notices(session["user"])
        social.mark_notices_read(session["user"])
        return render_template("notices.html", items=items, titles=titles, nav="notices",
                               push_ready=bool(vapid()), subscribed=bool(social.push_subs(session["user"])))

    _vapid: list = []

    def vapid():
        if not _vapid:
            try:
                from .webpush import Vapid

                _vapid.append(Vapid(data / "vapid.pem"))
            except Exception:  # cryptography yoksa bildirim kapalı
                _vapid.append(None)
        return _vapid[0]

    def notify_round() -> int:
        """Takip edilen kitaplarda yeni bölüm varsa bildirim kaydı açar ve aboneliklere dürtü yollar."""
        from .webpush import send

        tops = {b["slug"]: b["top"] for b in lib.books() if b.get("top")}
        sent = 0
        for user in social.users_with_follows():
            new = social.check_new(user, tops)
            if not new or not vapid():
                continue
            for sub in social.push_subs(user):
                code = send(vapid(), sub["endpoint"], sub.get("origin") or "mailto:kitaplik@localhost", push_post)
                if code in (404, 410):
                    social.drop_push(sub["endpoint"])
                elif 200 <= code < 300:
                    sent += 1
        return sent

    @app.errorhandler(404)
    @app.errorhandler(403)
    @app.errorhandler(400)
    @app.errorhandler(500)
    def error_page(e):
        code = getattr(e, "code", 500) or 500
        if request.path.startswith("/api/"):
            return jsonify(error=code), code
        texts = {404: ("Burada bir şey yok", "Aradığın sayfa taşınmış ya da hiç olmamış olabilir."),
                 403: ("Bu sayfaya erişimin yok", "Bu bölüm yalnız yöneticilere açık."),
                 400: ("İstek anlaşılamadı", "Sayfayı yenileyip yeniden dene."),
                 500: ("Bir şeyler ters gitti", "Sorun kaydedildi. Biraz sonra yeniden dene; sürerse Geri bildirim'den yaz.")}
        title, body = texts.get(code, texts[500])
        return render_template("error.html", code=code, title=title, body=body), code

    app.notify_round = notify_round  # testler ve elle çalıştırma için
    app.library = lib
    if notify_every:
        def loop():
            while True:
                time.sleep(notify_every)
                try:
                    notify_round()
                except Exception as e:  # bir tur hata verirse sonraki turda yeniden denenir
                    app.logger.warning("bildirim turu: %s", e)

        threading.Thread(target=loop, daemon=True).start()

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


def _fetch_page(url: str) -> str:
    """Kaynak sitenin kitap sayfası (puan ve künye için; haftada bir)."""
    from curl_cffi import requests as cr

    r = cr.get(url, impersonate="chrome", timeout=25)
    return r.text if r.status_code == 200 else ""


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m novel_epub.site", description="Kişisel okuma sitesi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("kullanici-ekle", help="kullanıcı ekler (şifre verilmezse rastgele üretip bir kez yazar)")
    u.add_argument("ad")
    u.add_argument("--sifre")
    u.add_argument("--veri", default="site-veri")
    y = sub.add_parser("yonetici-ekle", help="kullanıcıyı yönetici yapar (Çevirmenin seçimi)")
    y.add_argument("ad")
    y.add_argument("--veri", default="site-veri")
    t = sub.add_parser("tanitim", help="tanıtımı Türkçesi olmayan kitapları çevirir (anahtar ortam değişkeninden)")
    t.add_argument("--kutuphane", default="kutuphane")
    t.add_argument("--veri", default="site-veri")
    t.add_argument("--model", default="gemini-3.5-flash-lite, gemini-3.1-flash-lite")
    r = sub.add_parser("calistir", help="siteyi başlatır")
    r.add_argument("--kutuphane", default="kutuphane")
    r.add_argument("--veri", default="site-veri")
    r.add_argument("--sira", help="kuyruk dosyası (kitaplar.txt): sıradaki kitapları bu sırayla gösterir")
    r.add_argument("--manga", default=None, help="manga klasörü (varsayılan: kitaplığın yanında kutuphane-manga)")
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
    if a.cmd == "yonetici-ekle":
        Community(Path(a.veri) / "topluluk.db").set_admin(a.ad)
        print(f"{a.ad} yönetici.")
        return
    if a.cmd == "tanitim":
        lib = Library(Path(a.kutuphane))
        items = [(b["slug"], b["title"], b["description"]) for b in lib.books()]
        from .manga import MangaStore

        ms = MangaStore(Path(a.kutuphane).resolve().parent / "kutuphane-manga")
        items += [("m:" + slug, (ms.meta(slug) or {}).get("title", slug), (ms.meta(slug) or {}).get("description") or "")
                  for slug in ms.slugs()]
        n = Synopses(Path(a.veri) / "tanitim.json").translate_missing(
            items, [m.strip() for m in a.model.split(",") if m.strip()])
        print(f"{n} tanıtım çevrildi.")
        return
    from werkzeug.serving import run_simple

    app = create_app(Path(a.kutuphane), Path(a.veri), Path(a.sira) if a.sira else None, a.guvenli, _fetch_cover,
                     _fetch_page, notify_every=900, manga_root=Path(a.manga) if a.manga else None)
    wsgi = PrefixMiddleware(app, a.onek) if a.onek else app
    print(f"Okuma sitesi: http://{a.host}:{a.port}{a.onek}/  ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)")
    try:  # üretim sunucusu (requirements-site.txt); yoksa Werkzeug'un geliştirme sunucusu
        from waitress import serve
    except ImportError:
        run_simple(a.host, a.port, wsgi, threaded=True, use_reloader=False)
    else:
        serve(wsgi, host=a.host, port=a.port, threads=8, ident="kitaplik", url_prefix="", clear_untrusted_proxy_headers=True)


if __name__ == "__main__":
    main()
