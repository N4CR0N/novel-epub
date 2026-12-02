"""Manga: MangaDex'ten bilgi ve bölüm listesi, sayfa görsellerinin yapay zekâyla (görsel okuyan model) çevirisi.

Görseller sunucuda saklanmaz (disk): okuyucu sayfaları MangaDex'in görsel sunucusundan açar. Burada her yazının yeri,
Türkçesi, biçimi (renk, kontur, eğik/kalın, açı, boy) ve özgün yazıyı silen küçük yamalar (`manga_clean`) tutulur;
okuyucu yamayı görselin üstüne koyup Türkçeyi aynı biçimde yazar. Hazır Türkçe bölüm varsa (MangaDex `tr`) model
örnek sayfalarla kalite denetimi yapar; geçerse o kullanılır. Çeviri grubu künye/bağış sayfaları gizlenir.

Klasör (kitaplık klasörünün yanında `kutuphane-manga/`):
  <slug>/manga.json     bilgi + bölümler [{index, number, title, id, pages}]
  <slug>/kapak.jpg      kapak
  <slug>/sozluk.json    adlar/terimler (İngilizce → Türkçe), çeviri boyunca büyür
  <slug>/ceviri/00012.json  {index, number, chapter_id, v: 2, source?: "tr", pages: [{file, skip, items: [{box, text, tr,
                         kind, color, stroke, italic, bold, caps, angle, area, fs, patch, patch_file}]}], model, t}
  <slug>/yama/00012/005-03.webp  5. sayfanın 3. yaması (özgün yazısı silinmiş parça)

CLI: python -m novel_epub.manga populer | ekle <mangadex linki> | cevir <slug> [--ilk N --son M --en-cok K] | guncelle
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

KINDS = ("balon", "dusunce", "anlatim", "bagirma", "efekt", "yazi", "el", "kredi")

API = "https://api.mangadex.org"
UA = "Kitaplik/1.0 (kisisel okuma; github.com/N4CR0N/novel-epub)"
RATINGS = ("safe", "suggestive")
PAGES_PER_REQUEST = 4  # işaretsiz yol (model yerleri kendisi bulur): yanıt büyük, paket küçük
MARKED_PAGES = 15  # işaretli yol: ücretsiz kota istek başına sayıldığından bir bölüm 1–3 istekte biter
MARKED_MARKS = 400  # bir istekteki en çok işaret (yazısız işaret yanıtlanmaz; yazılı ~50 token: max_tokens'a sığar)
DEFAULT_MODELS = "gemini-3.5-flash-lite, gemini-3.1-flash-lite"
# Kullanıcı kararı (2026-12-01): ana iş romanlar; manga ücretsiz kotanın en çok ~%20'sini kullanır.
DAILY_REQUESTS = 200


class BudgetExhausted(RuntimeError):
    pass


class DailyBudget:
    """Manganın günlük model isteği sınırı. Gemini'nin ücretsiz kotası Pasifik gece yarısında yenilendiğinden gün
    UTC-8'e göre sayılır. Sunucu yoğunluğu (5xx) kotadan düşmediği için sayılmaz."""

    def __init__(self, path: Path, limit: int):
        self.path, self.limit = Path(path), limit

    @staticmethod
    def today() -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600))

    def used(self) -> int:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        return int(data.get(self.today(), 0)) if isinstance(data, dict) else 0

    def check(self) -> None:
        if self.limit and self.used() >= self.limit:
            raise BudgetExhausted(f"mangaya ayrılan günlük {self.limit} istek doldu (romanlara bırakıldı)")

    def add(self) -> None:
        day = self.today()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            data = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            data = {}
        data = {k: v for k, v in data.items() if k >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 40 * 86400))}
        data[day] = int(data.get(day, 0)) + 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data), encoding="utf-8")


BUDGET: DailyBudget | None = None


def _get(url: str, params: list[tuple[str, str]] | None = None, raw: bool = False, retries: int = 3):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    last: Exception | None = None
    for k in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                body = r.read()
            time.sleep(0.25)  # MangaDex: saniyede en çok ~5 istek
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 or e.code >= 500:
                time.sleep(5 * (k + 1))
                continue
            raise
        except OSError as e:
            last = e
            time.sleep(3 * (k + 1))
    raise last or RuntimeError(url)


def manga_id(text: str) -> str:
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text or "")
    if not m:
        raise ValueError("MangaDex manga linki ya da kimliği bekleniyor")
    return m.group(0)


def slugify(title: str, mid: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]
    return s or mid[:8]


def _title(attrs: dict) -> str:
    t = attrs.get("title") or {}
    if t.get("en"):
        return t["en"]
    for alt in attrs.get("altTitles") or []:
        if alt.get("en"):
            return alt["en"]
    return next(iter(t.values()), "")


def fetch_info(mid: str) -> dict:
    d = _get(f"{API}/manga/{mid}", [("includes[]", "cover_art"), ("includes[]", "author"), ("includes[]", "artist")])["data"]
    a = d["attributes"]
    rel = d.get("relationships") or []
    cover = next((r["attributes"]["fileName"] for r in rel if r["type"] == "cover_art" and r.get("attributes")), "")
    people = []
    for r in rel:
        if r["type"] in ("author", "artist") and r.get("attributes") and r["attributes"].get("name") not in people:
            people.append(r["attributes"]["name"])
    alts = []
    for alt in a.get("altTitles") or []:
        for lang, v in alt.items():
            if lang in ("en", "ja", "ja-ro", "ko", "zh", "tr") and v not in alts:
                alts.append(v)
    return {"id": mid, "url": f"https://mangadex.org/title/{mid}", "title": _title(a), "alt": alts[:6],
            "description": (a.get("description") or {}).get("en", ""), "status": a.get("status") or "",
            "year": a.get("year"), "lang": a.get("originalLanguage") or "", "authors": people,
            "genres": [t["attributes"]["name"].get("en", "") for t in a.get("tags") or []
                       if t["attributes"].get("group") in ("genre", "theme")],
            "cover_url": f"https://uploads.mangadex.org/covers/{mid}/{cover}.512.jpg" if cover else "",
            "content_rating": a.get("contentRating") or "", "last_chapter": a.get("lastChapter") or ""}


def _feed(mid: str, lang: str) -> dict[str, dict]:
    """Bir dildeki bölümler: numara → en çok sayfalı çeviri."""
    best: dict[str, dict] = {}
    offset = 0
    while True:
        d = _get(f"{API}/manga/{mid}/feed", [("translatedLanguage[]", lang), ("limit", "500"), ("offset", str(offset)),
                                             ("order[chapter]", "asc"), ("includeExternalUrl", "0")]
                 + [("contentRating[]", r) for r in RATINGS + ("erotica",)])
        for c in d.get("data") or []:
            a = c["attributes"]
            if a.get("externalUrl") or not a.get("pages"):
                continue
            num = a.get("chapter") or "0"
            if num not in best or a["pages"] > best[num]["pages"]:
                best[num] = {"title": a.get("title") or "", "id": c["id"], "pages": a["pages"]}
        offset += 500
        if offset >= d.get("total", 0):
            break
    return best


def fetch_chapters(mid: str) -> list[dict]:
    """Bölümler numara sırasıyla: İngilizcesi (çeviri kaynağı) ve varsa hazır Türkçesi (`tr_id`)."""
    en, tr = _feed(mid, "en"), _feed(mid, "tr")

    def key(num: str) -> float:
        try:
            return float(num)
        except ValueError:
            return 1e9

    out = []
    for num in sorted(set(en) | set(tr), key=key):
        e, t = en.get(num), tr.get(num)
        c = {"number": num, "title": (t or {}).get("title") or (e or t)["title"], "id": e["id"] if e else "", "pages": (e or t)["pages"]}
        if t:
            c.update(tr_id=t["id"], tr_pages=t["pages"])
        out.append(c)
    for i, c in enumerate(out, 1):
        c["index"] = i
    return out


def at_home(chapter_id: str) -> dict:
    """Sayfa görsellerinin adresleri (yaklaşık 15 dakika geçerli)."""
    d = _get(f"{API}/at-home/server/{chapter_id}")
    base, ch = d["baseUrl"], d["chapter"]
    return {"files": ch["data"], "full": [f"{base}/data/{ch['hash']}/{f}" for f in ch["data"]],
            "saver": [f"{base}/data-saver/{ch['hash']}/{f}" for f in ch["dataSaver"]],
            "origin": [f"{ORIGIN}/data/{ch['hash']}/{f}" for f in ch["data"]]}


ORIGIN = "https://uploads.mangadex.org"  # MangaDex'in kendi sunucusu (gönüllü @Home düğümü açılmazsa)


def page_image(urls: list[str]) -> tuple[bytes, str]:
    """Okurun ağı MangaDex sunucularına ulaşamıyorsa görseli sunucu üzerinden aktarmak için: ilk açılan adres."""
    last: Exception | None = None
    for u in urls:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as r:
                kind = r.headers.get_content_type()
                body = r.read(20 * 1024 * 1024)
            if kind.startswith("image/") and body:
                return body, kind
        except Exception as e:  # noqa: BLE001 — sıradaki adres
            last = e
    raise last or RuntimeError("görsel yok")


def popular(limit: int = 40, lang: str = "en", offset: int = 0, status: str = "") -> list[dict]:
    """En çok takip edilenler (o dilde bölümü olanlar; `status="completed"` → yalnız tamamlanmış seriler)."""
    d = _get(f"{API}/manga", [("limit", str(min(100, limit))), ("offset", str(offset)), ("order[followedCount]", "desc"),
                              ("availableTranslatedLanguage[]", lang), ("hasAvailableChapters", "true")]
             + [("contentRating[]", r) for r in RATINGS] + ([("status[]", status)] if status else []))
    return [{"id": m["id"], "title": _title(m["attributes"]), "status": m["attributes"].get("status"),
             "lang": m["attributes"].get("originalLanguage")} for m in d.get("data") or []]


def original_length(mid: str, last_chapter: str = "") -> int:
    """Serinin aslındaki bölüm sayısı (yaklaşık): yazar bitirdiyse MangaDex'in son bölüm alanı, yoksa herhangi bir dilde
    yüklenmiş en büyük tam sayı bölüm numarası (ara bölümler, .5'ler sayılmaz)."""
    try:
        last = int(float(last_chapter))
    except (TypeError, ValueError):
        last = 0
    vols = _get(f"{API}/manga/{mid}/aggregate").get("volumes") or {}
    vols = vols.values() if isinstance(vols, dict) else vols
    top = 0
    for v in vols:
        chs = v.get("chapters") or {}
        # Çoğu zaman {"12": {...}}, bazen [{"chapter": "12", ...}] biçiminde gelir.
        nums = chs.keys() if isinstance(chs, dict) else [c.get("chapter") for c in chs if isinstance(c, dict)]
        for num in nums:
            try:
                n = float(num)
            except (TypeError, ValueError):
                continue
            if n == int(n):
                top = max(top, int(n))
    return max(last, top)


def chapter_count(mid: str, lang: str = "") -> int:
    """Bölüm sayısı (MangaDex aggregate; dil verilmezse bütün dillerdeki farklı bölüm numaraları)."""
    vols = _get(f"{API}/manga/{mid}/aggregate", [("translatedLanguage[]", lang)] if lang else []).get("volumes") or {}
    vols = vols.values() if isinstance(vols, dict) else vols
    return sum(len(v.get("chapters") or {}) for v in vols)


def turkish_count(mid: str) -> int:
    """Hazır Türkçe bölüm sayısı."""
    return chapter_count(mid, "tr")


def follows(ids: list[str]) -> dict[str, int]:
    """Takipçi sayıları (sitede popülerlik sırası; MangaDex statistics, 100'erli)."""
    out: dict[str, int] = {}
    for k in range(0, len(ids), 100):
        d = _get(f"{API}/statistics/manga", [("manga[]", i) for i in ids[k:k + 100]]).get("statistics") or {}
        out.update({i: int((v or {}).get("follows") or 0) for i, v in d.items()})
    return out


# --- depo ---------------------------------------------------------------------------------------------------------
class MangaStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def slugs(self) -> list[str]:
        return sorted(p.parent.name for p in self.root.glob("*/manga.json")) if self.root.exists() else []

    def meta(self, slug: str) -> dict | None:
        try:
            return json.loads((self.root / slug / "manga.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def save_meta(self, slug: str, meta: dict) -> None:
        d = self.root / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "manga.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")

    def translated(self, slug: str) -> set[int]:
        d = self.root / slug / "ceviri"
        return {int(p.stem) for p in d.glob("*.json") if p.stem.isdigit()} if d.exists() else set()

    def load(self, slug: str, index: int) -> dict | None:
        try:
            return json.loads((self.root / slug / "ceviri" / f"{index:05d}.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, slug: str, data: dict) -> None:
        d = self.root / slug / "ceviri"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".{data['index']:05d}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        os.replace(tmp, d / f"{data['index']:05d}.json")

    def glossary(self, slug: str) -> dict:
        try:
            return json.loads((self.root / slug / "sozluk.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def save_glossary(self, slug: str, g: dict) -> None:
        (self.root / slug / "sozluk.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), "utf-8")

    def memory(self, slug: str) -> dict:
        """Seri hafızası: hikâye özeti, karakter notları, kalıcı sen/siz tablosu (romanlardaki hafiza.json gibi)."""
        try:
            data = json.loads((self.root / slug / "hafiza.json").read_text("utf-8"))
        except (OSError, ValueError):
            data = {}
        return {"summary": str(data.get("summary") or ""), "characters": list(data.get("characters") or []),
                "address": list(data.get("address") or [])}

    def save_memory(self, slug: str, mem: dict) -> None:
        (self.root / slug / "hafiza.json").write_text(json.dumps(mem, ensure_ascii=False, indent=1), "utf-8")


def add(store: MangaStore, link: str) -> str:
    mid = manga_id(link)
    for slug in store.slugs():
        if (store.meta(slug) or {}).get("id") == mid:
            break
    else:
        slug = None
    info = fetch_info(mid)
    slug = slug or slugify(info["title"], mid)
    info["chapters"] = fetch_chapters(mid)
    info["updated"] = int(time.time())
    try:
        info["original"] = original_length(mid, info.get("last_chapter", ""))
    except Exception:  # noqa: BLE001 — bilinmezse sitede yalnız elimizdeki bölüm sayısı görünür
        pass
    # Güncellemede bizim eklediğimiz alanlar (kalite denetimi, takipçi sayısı, sıra…) korunur.
    old = store.meta(slug) or {}
    store.save_meta(slug, {**old, **info})
    if info["cover_url"] and not (store.root / slug / "kapak.jpg").exists():
        try:
            (store.root / slug / "kapak.jpg").write_bytes(_get(info["cover_url"], raw=True))
        except Exception:  # kapak yoksa sitede yer tutucu çizilir
            pass
    return slug


# --- çeviri -------------------------------------------------------------------------------------------------------
PROMPT = """Sen deneyimli bir manga çevirmeni ve dizgicisisin. Sana bir mangadan sırayla {n} sayfa veriliyor (sayfa 1–{n}).
Her sayfada okunması gereken bütün yazıları bul: konuşma ve düşünce balonları, anlatım kutuları, bağırışlar, çizim
üstündeki yazılar (tabela, not, ekran), el yazıları ve sahne için anlamlı ses efektleri.
Çeviri grubunun yazıları (künye, "translated by", Discord/Patreon/PayPal/bağış çağrısı, işe alım, site reklamı, filigran)
"kredi" türüyle işaretlenir ve çevrilmez ("tr" boş; okuyucuda silinir). Sayfada hikâye çizimi ya da kapak yoksa,
yalnız künye/bağış/reklamsa sayfaya "skip": true yaz; kapak ya da çizimle aynı sayfadaysa "skip" yazma, yalnız o yazıları
"kredi" yap (bölüm başlığı gibi hikâyeye ait yazıları çevir).
Her yazı için:
- "box": yazının sıkı sınırları (balonun tamamı değil, yalnız harflerin kapladığı alan), [ymin, xmin, ymax, xmax],
  0–1000 ölçeğinde tam sayılar
- "text": görseldeki özgün metin
- "tr": Türkçesi: doğal, gündelik konuşma dili; özgün metinden belirgin uzun olmasın; karakterin konuşma tarzını koru;
  ses efektlerini Türkçe yansıma sözcüklerle ver (ör. "GÜM", "ŞAK", "hıh")
- "kind": "balon" (konuşma), "dusunce", "anlatim" (kutu), "bagirma" (sivri/patlamalı balon), "efekt" (ses efekti),
  "yazi" (çizim üstündeki yazı), "el" (el yazısı), "kredi"
- "color": harflerin rengi ("#rrggbb"), "stroke": harflerin çevresinde kontur varsa onun rengi, yoksa ""
- "italic", "bold", "caps" (özgün yazı tamamen büyük harfse true): true/false
- "angle": yazının eğim açısı (derece; düzse 0, saat yönü artı)
- "lines": özgün yazının satır sayısı
Okuma sırasını koru (Japon mangasında sağdan sola, yukarıdan aşağı; webtoon/manhwada yukarıdan aşağı).
Adları ve terimleri aşağıdaki sözlükle tutarlı çevir; yeni karakter, yer ya da teknik adı geçerse "terms" alanına ekle.
Sözlük: {glossary}
Bir önceki sayfaların son satırları (bağlam): {context}
Yalnız JSON döndür: {{"pages": [{{"page": 1, "skip": false, "items": [{{"box": [0,0,0,0], "text": "...", "tr": "...",
"kind": "balon", "color": "#000000", "stroke": "", "italic": false, "bold": false, "caps": true, "angle": 0, "lines": 2}}]}}],
"terms": [{{"src": "...", "tr": "..."}}]}}"""

PROMPT_MARKS = """Sen deneyimli bir manga çevirmenisin. Sana bir mangadan sırayla {n} sayfa veriliyor (sayfa 1–{n}).
Sayfalardaki yazı alanları kırmızı çerçeve ve numarayla işaretlendi; numaralar her sayfada 1'den başlar
(sayfa başına işaret sayısı: {marks}). Bazı işaretlerde yazı olmayabilir (çizimin açık renkli bir parçası): onları atla.
Her yazılı işaret için "marks" listesine:
- "id": işaretin numarası
- "text": çerçevedeki özgün metin
- "tr": Türkçesi: doğal, gündelik konuşma dili; özgün metinden belirgin uzun olmasın; karakterin konuşma tarzını koru
- "kind": "balon" (konuşma), "dusunce", "anlatim" (kutu), "bagirma", "yazi" (tabela/ekran), "el" (el yazısı),
  "efekt" (ses efekti) ya da "kredi" (çeviri grubunun künyesi, bağış/Discord/site reklamı; bölüm başlığı kredi değildir)
- "italic", "bold", "caps" (özgün yazı tamamen büyük harfse true); yalnız true olanları yaz
Her sayfa için bir "pages" girdisi yaz (yazısız sayfa: boş "marks").
İşaretlenmemiş ama okunması gereken yazı varsa (çizim üstündeki anlatım, işaretlenmemiş balon, bölüm başlığı) onu
"extra" listesine ekle: "box" yalnız harflerin kapladığı alan [ymin, xmin, ymax, xmax], 0–1000 ölçeğinde tam sayılar;
"text", "tr", "kind", "color" ("#rrggbb"), "stroke" (kontur rengi ya da ""), "italic", "bold", "caps", "lines".
Ses efektlerini ve künyeyi "extra"ya ekleme. Sayfada hikâye yoksa (yalnız künye/bağış/reklam sayfası) "skip": true.
Adları ve terimleri aşağıdaki sözlükle tutarlı çevir; yeni karakter, yer ya da teknik adı geçerse "terms" alanına ekle.
Sözlük: {glossary}
Bir önceki sayfaların son satırları (bağlam): {context}
Yalnız JSON döndür: {{"pages": [{{"page": 1, "skip": false, "marks": [{{"id": 1, "text": "...", "tr": "...",
"kind": "balon", "italic": false, "bold": false, "caps": true}}], "extra": []}}], "terms": [{{"src": "...", "tr": "..."}}]}}"""

PROMPT_OCR = """Sen deneyimli bir manga çevirmenisin. "{title}" adlı seriden bir bölümün {n} sayfasını Türkçeye çeviriyorsun.
Sayfalardaki yazılar OCR ile okundu; aşağıda her biri "s<sayfa>-<no>" kimliğiyle, okuma sırasıyla (sağdan sola)
listelendi. Köşeli parantezde yeri: "balon" = konuşma balonu ya da kutu içinde, "serbest" = çizim ya da desenli zemin
üstünde. Sayfaların küçük görselleri ekte: kimin kime konuştuğunu, sahneyi ve tonu görsellerden anla, metni listeden al.
OCR bazen harf karıştırır ya da kelimeyi böler: bağlamdan ve görselden düzelterek çevir.
Her kimliği ayrı çevir: iki kimliğin metnini birleştirme, hiçbir yazıyı boş bırakma (cümle iki balona bölünmüşse her
balona kendi parçasını yaz). Her kimlik için "items" listesine: "id", "tr", "kind":
- "tr": Türkçesi: doğal, çağdaş, gündelik konuşma dili; balona sığsın diye özgün metinden belirgin uzun olmasın;
  karakterin konuşma tarzını koru. Anlatımda "-maktadır" kullanma; eski/ağdalı kelime kullanma.
- "kind": "balon" (konuşma), "dusunce", "anlatim" (anlatım kutusu), "bagirma", "yazi" (tabela/ekran/kâğıt),
  "el" (el yazısı), "efekt" (ses efekti: "tr" boş), "kredi" (çeviri grubunun künyesi, bağış/Discord/site reklamı;
  bölüm başlığı kredi değildir: "tr" boş), "cop" (sayfa numarası, filigran, anlamsız OCR okuması: "tr" boş).
Yalnız çeviri grubunun künyesi/reklamı/bağış çağrısından oluşan sayfaların numaralarını "skip_pages" listesine yaz
(yazısız çizim sayfası hikâyenin parçasıdır, atlanmaz).
{style}Adları ve terimleri sözlükle tutarlı çevir; yeni karakter, yer ya da teknik ad çıkarsa "terms" listesine ekle.
Sözlük: {glossary}
Sen/siz: aşağıdaki hitap tablosuna uy (bir kez belirlenen hitap değişmez); yeni bir ilişkide hitap belirlersen
"address" listesine ekle ("from" konuşan, "to" konuşulan, "form": "sen" ya da "siz").
Hitap tablosu: {address}
Hikâyenin şimdiye kadarki özeti: {summary}
Karakterler: {characters}
Önceki bölümün son satırları: {context}
Bölümün sonunda "memory" alanına: "summary" (bu bölüm dahil hikâyenin en çok 120 kelimelik güncel özeti),
"characters" (yalnız yeni ya da durumu değişen karakterler: {{"name", "note"}}, kısa not).
Yazılar:
{lines}
Yalnız JSON döndür: {{"items": [{{"id": "s1-1", "tr": "...", "kind": "balon"}}], "skip_pages": [],
"terms": [{{"src": "...", "tr": "..."}}], "address": [], "memory": {{"summary": "...", "characters": []}}}}"""

QC_PROMPT = """Aşağıdaki {n} sayfa, bir mangaya yapılmış hazır bir Türkçe hayran çevirisinden örnek sayfalar (sayfa 1–{n}).
Değerlendir:
- "turkish": balonlardaki yazılar Türkçe mi (true/false)
- "score": 1–5 arası çeviri kalitesi (yazım ve dilbilgisi, anlaşılırlık, doğallık, eksik/İngilizce kalmış balon,
  okunaklı dizgi). 3 = kabul edilebilir.
- "credit_pages": bu örnek sayfalardan yalnız çeviri grubunun künye/reklam/bağış/Discord/işe alım sayfası olanların
  numaraları (hikâye sayfası değil)
- "note": tek cümlelik gerekçe
Yalnız JSON döndür: {{"turkish": true, "score": 4, "credit_pages": [], "note": "..."}}"""

STYLE_KEYS = ("color", "stroke", "italic", "bold", "caps", "angle", "lines")


def _clean_box(box) -> list[int] | None:
    try:
        y0, x0, y1, x1 = (max(0, min(1000, int(round(float(v))))) for v in box)
    except (TypeError, ValueError):
        return None
    if y1 <= y0 or x1 <= x0:
        return None
    return [y0, x0, y1, x1]


def _mime(blob: bytes) -> str:
    return "image/png" if blob[:4] == b"\x89PNG" else "image/webp" if blob[:4] == b"RIFF" else "image/jpeg"


def _loads(raw: str):
    """Modelin JSON'u; sık bozukluklar onarılır: geçersiz ters bölü kaçışı (\\ö, \\ş…) ve sondaki fazla virgül."""
    try:
        return json.loads(raw)
    except ValueError:
        fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", raw)
        fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
        return json.loads(fixed)


def _ask(parts: list[dict], models: list[str], complete=None, log=print, max_tokens: int = 12000) -> tuple[dict, str]:
    """Görselli isteği modeller sırasıyla dener: kota/erişim hatasında sıradakine geçer, yoğunlukta bekleyip yineler."""
    from . import llm, providers

    last = None
    for model in models:
        pid, _ = llm.split(model)
        key = os.environ.get(providers.ENV_KEYS.get(pid, ""), "") or None
        for attempt in range(6):
            if BUDGET:
                BUDGET.check()
            try:
                r = (complete or llm.completion)(model, [{"role": "user", "content": parts}], api_key=key,
                                                 temperature=0.4, max_tokens=max_tokens,
                                                 response_format={"type": "json_object"},
                                                 reasoning_effort="low" if pid == "gemini" else None)
                if BUDGET:
                    BUDGET.add()
                raw = re.sub(r"^```(?:json)?|```$", "", (r.choices[0].message.content or "").strip()).strip()
                return _loads(raw), model
            except Exception as e:
                last = e
                code = getattr(e, "status_code", 0) or 0
                if BUDGET and code not in (500, 502, 503, 504) and code:
                    BUDGET.add()
                text = str(e)
                log(f"  {model}: {type(e).__name__}: {text[:120]}")
                quota = code == 429 and ("quota" in text.lower() or "exhausted" in text.lower())
                if quota or code in (400, 401, 403, 404):
                    break  # bu model olmaz: sıradakine geç
                time.sleep(min(120, 20 * (attempt + 1)))  # yoğunluk (503) / geçici hata / bozuk JSON: bekleyip yeniden
    raise RuntimeError(f"Hiçbir model yanıt veremedi: {last}")


def _image_parts(prompt: str, images: list[tuple[bytes, str]]) -> list[dict]:
    parts = [{"type": "text", "text": prompt}]
    for k, (blob, mime) in enumerate(images, 1):
        parts.append({"type": "text", "text": f"Sayfa {k}:"})
        parts.append({"type": "image", "mime": mime, "data": base64.b64encode(blob).decode("ascii")})
    return parts


def translate_pages(images: list[tuple[bytes, str]], glossary: dict, context: list[str], models: list[str],
                    complete=None, log=print) -> tuple[list[dict], dict]:
    """images: [(bayt, mime)] → ([{skip, items}] sayfa başına, {model, terms})."""
    prompt = PROMPT.format(n=len(images), glossary=json.dumps(glossary, ensure_ascii=False)[:4000],
                           context=json.dumps(context[-6:], ensure_ascii=False))
    data, model = _ask(_image_parts(prompt, images), models, complete, log)
    pages: list[dict] = [{"skip": False, "items": []} for _ in images]
    for page in data.get("pages") or []:
        try:
            i = int(page.get("page")) - 1
        except (TypeError, ValueError):
            continue
        if not 0 <= i < len(images):
            continue
        pages[i]["skip"] = bool(page.get("skip"))
        for it in page.get("items") or []:
            box = _clean_box(it.get("box"))
            kind = str(it.get("kind") or "balon")[:10]
            tr = str(it.get("tr") or "").strip()
            if kind not in KINDS:
                kind = "balon"
            if not box or (not tr and kind != "kredi"):
                continue
            o = {"box": box, "text": str(it.get("text") or "")[:400], "tr": "" if kind == "kredi" else tr[:500], "kind": kind}
            for k in STYLE_KEYS:
                if k in it:
                    o[k] = it[k]
            try:
                o["angle"] = max(-60.0, min(60.0, float(o.get("angle") or 0)))
            except (TypeError, ValueError):
                o["angle"] = 0.0
            pages[i]["items"].append(o)
    terms = {str(t.get("src")): str(t.get("tr")) for t in data.get("terms") or []
             if isinstance(t, dict) and t.get("src") and t.get("tr")}
    return pages, {"model": model, "terms": terms}


def translate_marked(images: list[tuple[bytes, str]], cands: list[list[dict]], sizes: list[tuple[int, int]],
                     glossary: dict, context: list[str], models: list[str], complete=None,
                     log=print) -> tuple[list[dict], dict]:
    """İşaretli sayfalarla çeviri: images işaretli JPEG'ler, cands sayfa başına aday balonlar (manga_clean.page_bubbles),
    sizes tam görsel boyları. Döner: ([{skip, items}], {model, terms}); işaretli öğelerde "mark_box" (kesin yer).
    Yanıtta eksik kalan (kesik yanıt) işaretli sayfalar ikiye bölünüp yeniden sorulur."""
    marks = ", ".join(f"sayfa {k + 1}: {len(c)}" for k, c in enumerate(cands))
    prompt = PROMPT_MARKS.format(n=len(images), marks=marks, glossary=json.dumps(glossary, ensure_ascii=False)[:4000],
                                 context=json.dumps(context[-6:], ensure_ascii=False))
    data, model = _ask(_image_parts(prompt, images), models, complete, log, max_tokens=32000)
    pages: list[dict] = [{"skip": False, "items": []} for _ in images]
    seen: set[int] = set()
    for page in data.get("pages") or []:
        try:
            i = int(page.get("page")) - 1
        except (TypeError, ValueError):
            continue
        if not 0 <= i < len(images):
            continue
        seen.add(i)
        pages[i]["skip"] = bool(page.get("skip"))
        W, H = sizes[i]
        for m in page.get("marks") or []:
            try:
                c = cands[i][int(m.get("id")) - 1]
            except (TypeError, ValueError, IndexError):
                continue
            kind = str(m.get("kind") or "balon")[:10]
            kind = kind if kind in KINDS else "balon"
            tr = str(m.get("tr") or "").strip()
            if not tr and kind != "kredi":
                continue
            x0, y0, x1, y1 = c["text_bbox"]
            o = {"box": [int(y0 * 1000 / H), int(x0 * 1000 / W), int(y1 * 1000 / H), int(x1 * 1000 / W)],
                 "mark_box": [round(y0 * 100 / H, 3), round(x0 * 100 / W, 3), round((y1 - y0) * 100 / H, 3),
                              round((x1 - x0) * 100 / W, 3)],
                 "text": str(m.get("text") or "")[:400], "tr": "" if kind == "kredi" else tr[:500], "kind": kind}
            for k in ("italic", "bold", "caps"):
                if k in m:
                    o[k] = m[k]
            o["angle"] = 0.0
            pages[i]["items"].append(o)
        for it in page.get("extra") or []:
            box = _clean_box(it.get("box"))
            kind = str(it.get("kind") or "anlatim")[:10]
            kind = kind if kind in KINDS else "anlatim"
            tr = str(it.get("tr") or "").strip()
            if not box or not tr or kind in ("efekt", "kredi"):
                continue
            o = {"box": box, "text": str(it.get("text") or "")[:400], "tr": tr[:500], "kind": kind, "extra": True}
            for k in STYLE_KEYS:
                if k in it:
                    o[k] = it[k]
            o["angle"] = 0.0
            pages[i]["items"].append(o)
    terms = {str(t.get("src")): str(t.get("tr")) for t in data.get("terms") or []
             if isinstance(t, dict) and t.get("src") and t.get("tr")}
    missing = [i for i in range(len(images)) if i not in seen and cands[i]]
    if missing and seen and len(images) > 1:  # yanıt kesildi: eksik sayfaları küçük paketlerle yeniden sor
        log(f"  yanıtta {len(missing)} sayfa eksik; yeniden soruluyor")
        half = max(1, (len(missing) + 1) // 2)
        for part in (missing[:half], missing[half:]):
            if not part:
                continue
            sub, extra = translate_marked([images[i] for i in part], [cands[i] for i in part], [sizes[i] for i in part],
                                          {**glossary, **terms}, context, models, complete, log)
            for i, p in zip(part, sub):
                pages[i] = p
            terms.update(extra["terms"])
    return pages, {"model": model, "terms": terms}


def mark_groups(counts: list[int], max_pages: int = MARKED_PAGES, max_marks: int = MARKED_MARKS) -> list[list[int]]:
    """Sayfaları istek paketlerine böler: en az paket sayısı (sayfa ve işaret sınırı), paketler işaretçe dengeli."""
    if not counts:
        return []
    total = sum(counts)
    n = max(math.ceil(len(counts) / max_pages), math.ceil(total / max_marks), 1)
    while True:
        target = total / n
        groups, cur, acc = [], [], 0
        for i, c in enumerate(counts):
            if cur and (len(cur) >= max_pages or acc + c > max_marks or (acc >= target and len(groups) < n - 1)):
                groups.append(cur)
                cur, acc = [], 0
            cur.append(i)
            acc += c
        groups.append(cur)
        if len(groups) <= n or n >= len(counts):
            return groups
        n += 1


def _layout(page: dict, blob: bytes | None, patch_dir: Path, pno: int, log=print) -> dict:
    """Sayfanın dizgi bilgileri: özgün yazıyı silen yamalar + Türkçenin alanı, boyu ve rengi (manga_clean)."""
    items = page["items"]
    if page.get("skip") or not items or blob is None:
        return {"skip": page.get("skip", False), "items": [_bare(it) for it in items]}
    try:
        from .manga_clean import process_page
    except ImportError:  # numpy/opencv yok (masaüstü): yalnız kutular
        return {"skip": False, "items": [_bare(it) for it in items]}
    try:
        laid, patches, _ = process_page(blob, items)
    except Exception as e:  # tek sayfa yüzünden bölüm durmasın
        log(f"  sayfa {pno + 1}: dizgi hesaplanamadı ({type(e).__name__}: {e})")
        return {"skip": False, "items": [_bare(it) for it in items]}
    patch_dir.mkdir(parents=True, exist_ok=True)
    for k, blob_p in enumerate(patches):
        (patch_dir / f"{pno:03d}-{k:02d}.webp").write_bytes(blob_p)
    for o in laid:
        pi = o.pop("pi", -1)
        if pi >= 0:
            o["patch_file"] = f"{pno:03d}-{pi:02d}.webp"
    return {"skip": False, "items": laid}


MODEL_KEYS = ("box", "text", "tr", "kind", "mark_box", "extra") + STYLE_KEYS


def model_items(page: dict) -> list[dict]:
    """Kaydedilmiş sayfadan modelin ilk verdiği öğeler (dizgi hesapları atılır; yeniden dizgi için)."""
    out = []
    for it in page.get("items") or []:
        if it.get("merged"):
            o = {k: it[k] for k in MODEL_KEYS if k in it}
        else:
            o = {k: it[k] for k in MODEL_KEYS if k in it}
            if "tr0" in it:
                o["tr"] = it["tr0"]
        for k in ("color", "stroke"):
            if f"m{k}" in it:
                o[k] = it[f"m{k}"]
        out.append(o)
    return out


def relayout(store: "MangaStore", slug: str, index: int, fetch=None, get=None, log=print) -> bool:
    """Çevrilmiş bölümün dizgisini (yamalar, alanlar) modele sormadan yeniden hesaplar."""
    data = store.load(slug, index)
    if not data or data.get("source") == "tr" or not data.get("pages"):
        return False
    get = get or (lambda u: _get(u, raw=True))
    links = (fetch or at_home)(data["chapter_id"])
    full = dict(zip(links["files"], links.get("full") or links["saver"]))
    patch_dir = store.root / slug / "yama" / f"{index:05d}"
    if patch_dir.exists():
        import shutil

        shutil.rmtree(patch_dir)
    pages = []
    for pno, page in enumerate(data["pages"]):
        items = model_items(page)
        blob = None
        if items and not page.get("skip") and page.get("file") in full:
            blob = get(full[page["file"]])
        laid = _layout({"skip": page.get("skip", False), "items": items}, blob, patch_dir, pno, log)
        pages.append({"file": page.get("file"), **laid})
    data["pages"] = pages
    data["layout_t"] = int(time.time())
    store.save(slug, data)
    return True


def _bare(it: dict) -> dict:
    y0, x0, y1, x1 = it["box"]
    return {**it, "area": [y0 / 10, x0 / 10, (y1 - y0) / 10, (x1 - x0) / 10], "fs": 0}


OCR_PAGES = 40  # OCR yolunda tek istekteki en çok sayfa (metin ve küçük görseller ufak: bölüm çoğu zaman tek istek)


def _where(bbox, W: int, H: int) -> str:
    cx, cy = (bbox[0] + bbox[2]) / 2 / W, (bbox[1] + bbox[3]) / 2 / H
    return ("üst" if cy < 1 / 3 else "orta" if cy < 2 / 3 else "alt") + "-" + \
        ("sol" if cx < 1 / 3 else "orta" if cx < 2 / 3 else "sağ")


def merge_memory(mem: dict, new: dict | None, address: list | None) -> dict:
    """Seri hafızasına bölümün getirdiklerini ekler: özet yenilenir, karakter notu güncellenir, hitap ilk kayıtta sabit."""
    new = new if isinstance(new, dict) else {}
    chars = {c["name"]: c for c in mem.get("characters") or [] if isinstance(c, dict) and c.get("name")}
    for c in new.get("characters") or []:
        if isinstance(c, dict) and str(c.get("name") or "").strip():
            name = str(c["name"]).strip()[:60]
            chars.pop(name, None)  # güncellenen sona: en yeniler kalır
            chars[name] = {"name": name, "note": str(c.get("note") or "").strip()[:200]}
    addr = [a for a in mem.get("address") or [] if isinstance(a, dict)]
    seen = {(str(a.get("from", "")).lower(), str(a.get("to", "")).lower()) for a in addr}
    for a in address or []:
        if not isinstance(a, dict) or str(a.get("form", "")).lower() not in ("sen", "siz"):
            continue
        key = (str(a.get("from", "")).strip().lower(), str(a.get("to", "")).strip().lower())
        if all(key) and key not in seen:
            seen.add(key)
            addr.append({"from": str(a["from"]).strip()[:60], "to": str(a["to"]).strip()[:60],
                         "form": str(a["form"]).lower()})
    summary = str(new.get("summary") or "").strip() or mem.get("summary", "")
    return {"summary": summary[:1500], "characters": list(chars.values())[-80:], "address": addr[:200]}


def translate_ocr(blocks: list[list[dict]], cands: list[list[dict]], thumbs: list[bytes], sizes: list[tuple[int, int]],
                  title: str, glossary: dict, memory: dict, context: list[str], style: str, models: list[str],
                  complete=None, log=print) -> tuple[list[dict], dict]:
    """OCR yolu: yazıları yerel OCR okudu (manga_clean.ocr_blocks), model metni çevirir ve küçük görsellerden sahneyi
    görür; bölüm tek istekte gider. Döner ([{skip, items}], {model, terms, memory, address})."""
    from .translator import relevant_glossary

    lines, ids = [], {}
    for p, page in enumerate(blocks):
        W, H = sizes[p]
        for k, b in enumerate(page, 1):
            bid = f"s{p + 1}-{k}"
            ids[bid] = (p, b)
            lines.append(f"{bid} [{'balon' if b['cand'] is not None else 'serbest'}, {_where(b['bbox'], W, H)}]: "
                         f"{b['text'][:300]}")
    pages: list[dict] = [{"skip": False, "items": []} for _ in blocks]
    empty = {"model": "", "terms": {}, "memory": None, "address": []}
    if not ids:
        return pages, empty
    text_all = " ".join(b["text"] for page in blocks for b in page)
    chars = [f"{c['name']}: {c.get('note', '')}" for c in memory.get("characters") or []][-40:]
    prompt = PROMPT_OCR.format(
        title=title, n=len(blocks), style=style, lines="\n".join(lines),
        glossary=json.dumps(relevant_glossary(glossary, text_all, 150), ensure_ascii=False),
        address=json.dumps(memory.get("address") or [], ensure_ascii=False)[:3000],
        summary=memory.get("summary") or "(ilk bölüm)", characters="; ".join(chars)[:3000] or "-",
        context=json.dumps(context[-6:], ensure_ascii=False))
    data, model = _ask(_image_parts(prompt, [(t, "image/jpeg") for t in thumbs]), models, complete, log,
                       max_tokens=24000)
    skip_asked: set[int] = set()
    for n in data.get("skip_pages") or []:
        try:
            if 1 <= int(n) <= len(pages):
                skip_asked.add(int(n) - 1)
        except (TypeError, ValueError):
            pass
    credit_pages: set[int] = set()
    got: set[str] = set()
    for it in data.get("items") or []:
        bid = str((it or {}).get("id") or "") if isinstance(it, dict) else ""
        if bid not in ids:
            continue
        got.add(bid)
        p, b = ids[bid]
        kind = str(it.get("kind") or "balon")[:10]
        tr = str(it.get("tr") or "").strip()
        if kind == "kredi":
            credit_pages.add(p)
        if kind in ("cop", "efekt") or (kind != "kredi" and not tr):
            continue
        kind = kind if kind in KINDS else "balon"
        if kind == "kredi" and b["cand"] is None:
            continue  # balonsuz künyeye dokunma (bölüm başlığıyla iç içe olabiliyor)
        W, H = sizes[p]
        x0, y0, x1, y1 = cands[p][b["cand"]]["text_bbox"] if b["cand"] is not None else b["bbox"]
        o = {"box": [int(y0 * 1000 / H), int(x0 * 1000 / W), int(y1 * 1000 / H), int(x1 * 1000 / W)],
             "text": b["text"][:400], "tr": "" if kind == "kredi" else tr[:500], "kind": kind, "angle": 0.0,
             "ocr": True, "lines": b["lines"]}
        letters = [ch for ch in b["text"] if ch.isalpha()]
        if letters and sum(ch.isupper() for ch in letters) >= 0.8 * len(letters):
            o["caps"] = True  # özgün yazı büyük harfli: Türkçesi de öyle dizilir
        if b["cand"] is not None:
            o["mark_box"] = [round(y0 * 100 / H, 3), round(x0 * 100 / W, 3), round((y1 - y0) * 100 / H, 3),
                             round((x1 - x0) * 100 / W, 3)]
        pages[p]["items"].append(o)
    for p in skip_asked & credit_pages:  # yalnız künye/reklam sayfası gizlenir; yazısız çizim sayfası asla
        pages[p]["skip"] = True
    terms = {str(t.get("src")): str(t.get("tr")) for t in data.get("terms") or []
             if isinstance(t, dict) and t.get("src") and t.get("tr")}
    missing = sorted({p for bid, (p, _) in ids.items() if bid not in got}
                     - {p for bid, (p, _) in ids.items() if bid in got})
    if missing and got and len(blocks) > 1:  # yanıt kesildi: hiç yanıtlanmayan sayfalar bir kez daha
        log(f"  yanıtta {len(missing)} sayfa eksik; yeniden soruluyor")
        sub, extra = translate_ocr([blocks[i] for i in missing], [cands[i] for i in missing],
                                   [thumbs[i] for i in missing], [sizes[i] for i in missing], title,
                                   {**glossary, **terms}, memory, context, style, models, complete, log)
        for i, page in zip(missing, sub):
            pages[i] = page
        terms.update(extra["terms"])
    mem = data.get("memory") if isinstance(data.get("memory"), dict) else None
    return pages, {"model": model, "terms": terms, "memory": mem, "address": data.get("address") or []}


def _trim() -> None:
    """Sayfa sonrası serbest belleği işletim sistemine geri ver: görüntü işleme binlerce orta boy dizi açıp kapatıyor,
    glibc bunları süreçte tutunca RSS sayfadan sayfaya büyüyordu."""
    import gc

    gc.collect()
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def _light(cands: list[dict]) -> list[dict]:
    """Adayların yalnız kutuları: maskeler (balon/yazı/şekil) sayfa başına yüzlerce MB tutabiliyor (karanlık Berserk
    sayfasında 330 aday ~750 MB); bölümün bütün sayfaları için tutulunca süreç 5,5 GB'a çıkıp OOM ile öldü. Dizgi
    (process_page) adayları sayfa sayfa yeniden hesaplar."""
    return [{"bbox": c["bbox"], "text_bbox": c["text_bbox"]} for c in cands]


def translate_chapter(store: MangaStore, slug: str, chapter: dict, models: list[str], complete=None, fetch=None,
                      log=print, get=None, mode: str = "isaret") -> dict:
    """Bölümü çevirir. mode "isaret": yazı alanları numaralı çerçevelerle işaretlenir, model görselden okuyup çevirir;
    "ocr": yazıları yerel OCR okur, model metni çevirir (bölüm tek istek, seri hafızasıyla). Dizgi tam boy görselden."""
    get = get or (lambda u: _get(u, raw=True))
    links = (fetch or at_home)(chapter["id"])
    glossary = store.glossary(slug)
    prev = store.load(slug, chapter["index"] - 1) or {}
    context = [b["tr"] for p in (prev.get("pages") or [])[-2:] for b in p.get("items", p.get("bubbles", [])) if b.get("tr")]
    patch_dir = store.root / slug / "yama" / f"{chapter['index']:05d}"
    if patch_dir.exists():
        import shutil

        shutil.rmtree(patch_dir)
    out_pages: list[dict] = []
    model = ""
    try:
        from . import manga_clean as mc
    except ImportError:  # numpy/opencv yok (masaüstü): model yazıların yerini kendisi bulur
        mc = None
    saver = links["saver"]
    images = [None] * len(saver)
    fulls: list[bytes | None] = [None] * len(saver)
    prepared = None
    ocr = None
    if mode == "ocr" and mc is not None and mc.ocr_available():
        try:
            blocks, cands, thumbs, sizes = [], [], [], []
            for pno, u in enumerate(saver):
                full = get(links["full"][pno]) if links.get("full") else get(u)
                fulls[pno] = full
                im = mc.decode(full)
                c = mc.page_bubbles(im)
                blocks.append(mc.ocr_blocks(im, c))
                cands.append(_light(c))
                thumbs.append(mc.thumb(im))
                sizes.append((im.shape[1], im.shape[0]))
                del im, c
                _trim()
            ocr = (blocks, cands, thumbs, sizes)
        except Exception as e:  # noqa: BLE001 — OCR olmadı: işaretli yol
            log(f"  OCR yapılamadı ({type(e).__name__}); işaretli yoldan çevriliyor")
    if ocr is None and mc is not None:
        # Yazı alanları önce görüntü işlemeyle bulunur, model numaralı işaretleri okuyup çevirir (yer kaymaz).
        try:
            marked, cands, sizes = [], [], []
            for pno, u in enumerate(saver):
                full = get(links["full"][pno]) if links.get("full") else get(u)
                fulls[pno] = full
                im = mc.decode(full)
                c = mc.page_bubbles(im)
                marked.append((mc.annotate(im, c), "image/jpeg"))
                cands.append(_light(c))
                sizes.append((im.shape[1], im.shape[0]))
                del im, c
                _trim()
            prepared = (marked, cands, sizes)
        except Exception as e:  # görsel çözülemedi: eski yol (model yerleri kendisi bulur)
            log(f"  işaretleme yapılamadı ({type(e).__name__}); işaretsiz çevriliyor")
    if ocr:
        from . import translator as _tr

        meta = store.meta(slug) or {}
        key = _tr.pick_style(meta.get("genres") or [])
        style = _tr.STYLE_PRESETS[key]["text"].format(target="Türkçe") + "\n" if key else ""
        memory = store.memory(slug)
        n = len(saver)
        groups = [list(range(k, min(k + OCR_PAGES, n))) for k in range(0, n, OCR_PAGES)]
    elif prepared:
        groups = mark_groups([len(c) for c in prepared[1]])
    else:
        groups = [list(range(k, min(k + PAGES_PER_REQUEST, len(saver)))) for k in range(0, len(saver), PAGES_PER_REQUEST)]
    by_page: dict[int, dict] = {}
    for group in groups:
        if ocr:
            pages, extra = translate_ocr([ocr[0][i] for i in group], [ocr[1][i] for i in group],
                                         [ocr[2][i] for i in group], [ocr[3][i] for i in group],
                                         meta.get("title") or slug, glossary, memory, context, style, models,
                                         complete, log)
            if extra["memory"] is not None or extra["address"]:
                memory = merge_memory(memory, extra["memory"], extra["address"])
                store.save_memory(slug, memory)
        elif prepared:
            pages, extra = translate_marked([prepared[0][i] for i in group], [prepared[1][i] for i in group],
                                            [prepared[2][i] for i in group], glossary, context, models, complete, log)
        else:
            for i in group:
                if images[i] is None:
                    blob = get(saver[i])
                    images[i] = (blob, _mime(blob))
            pages, extra = translate_pages([images[i] for i in group], glossary, context, models, complete, log)
        model = extra["model"]
        new = {s: t for s, t in extra["terms"].items() if s not in glossary}
        if new:
            glossary.update(new)
            store.save_glossary(slug, glossary)
        for pno, page in zip(group, pages):
            by_page[pno] = page
            context.extend(it["tr"] for it in page["items"] if it.get("tr"))
    for pno in range(len(saver)):
        page = by_page[pno]
        full = fulls[pno]
        if full is None and mc is not None and page["items"] and not page["skip"]:
            try:
                full = get(links["full"][pno]) if links.get("full") else images[pno][0]
            except Exception:
                full = images[pno][0] if images[pno] else None
        laid = _layout(page, full, patch_dir, pno, log)
        _trim()
        out_pages.append({"file": links["files"][pno], **laid})
    data = {"index": chapter["index"], "number": chapter["number"], "chapter_id": chapter["id"], "v": 2,
            "title": chapter.get("title") or "", "pages": out_pages, "model": model, "t": int(time.time()),
            "yol": "ocr" if ocr else "isaret" if prepared else "kutu"}
    store.save(slug, data)
    return data


def use_turkish(store: MangaStore, slug: str, chapter: dict, models: list[str], complete=None, fetch=None, log=print,
                get=None, min_score: int = 3) -> dict | None:
    """Hazır Türkçe bölümü kalite denetiminden geçirip kullanır (örnek sayfaları model değerlendirir).

    Geçemezse None (İngilizcesinden çevrilir). Künye/reklam sayfaları gizlenir."""
    get = get or (lambda u: _get(u, raw=True))
    links = (fetch or at_home)(chapter["tr_id"])
    n = len(links["saver"])
    if not n:
        return None
    picks = sorted({0, 1, n // 2, n - 2, n - 1} & set(range(n)))
    images = []
    for i in picks:
        blob = get(links["saver"][i])
        images.append((blob, _mime(blob)))
    try:
        qc, model = _ask(_image_parts(QC_PROMPT.format(n=len(images)), images), models, complete, log, max_tokens=800)
        qc = _obj(qc)
    except RuntimeError as e:
        log(f"  Türkçe bölüm denetlenemedi: {e}")
        return None
    try:
        score = int(qc.get("score") or 0)
    except (TypeError, ValueError):
        score = 0
    if not qc.get("turkish") or score < min_score:
        log(f"  hazır Türkçe bölüm {chapter['number']} geçmedi (puan {score}): {str(qc.get('note') or '')[:120]}")
        return None
    credit = set()
    for c in qc.get("credit_pages") or []:
        try:
            credit.add(picks[int(c) - 1])
        except (TypeError, ValueError, IndexError):
            pass
    data = {"index": chapter["index"], "number": chapter["number"], "chapter_id": chapter["tr_id"], "v": 2,
            "source": "tr", "qc": {"score": score, "note": str(qc.get("note") or "")[:300], "model": model},
            "title": chapter.get("title") or "", "model": model, "t": int(time.time()),
            "pages": [{"file": f, "skip": i in credit, "items": []} for i, f in enumerate(links["files"])]}
    store.save(slug, data)
    return data


def mark_turkish(store: MangaStore, slug: str) -> int:
    """Hazır Türkçesi olan bölümleri ağa gitmeden "hazır" yazar (sayfalar okurken MangaDex'ten gelir). Yeni sayısı döner."""
    meta = store.meta(slug) or {}
    done = store.translated(slug)
    n = 0
    for c in meta.get("chapters") or []:
        if c.get("tr_id") and c["index"] not in done:
            store.save(slug, {"index": c["index"], "number": c["number"], "chapter_id": c["tr_id"], "v": 2,
                              "source": "tr", "title": c.get("title") or "", "pages": [], "t": int(time.time())})
            n += 1
    return n


def _obj(x) -> dict:
    """Model bazen nesne yerine tek elemanlı liste döndürüyor: ilk nesneyi al."""
    if isinstance(x, list):
        x = next((v for v in x if isinstance(v, dict)), {})
    return x if isinstance(x, dict) else {}


def qc_manga(store: MangaStore, slug: str, models: list[str], complete=None, fetch=None, get=None, log=print) -> dict | None:
    """Serinin hazır Türkçesini iki örnek bölümle denetler (Türkçe mi, kaliteli mi); sonucu manga.json'a yazar."""
    meta = store.meta(slug) or {}
    tr = [c for c in meta.get("chapters") or [] if c.get("tr_id")]
    if not tr:
        return None
    get = get or (lambda u: _get(u, raw=True))
    scores, notes, model = [], [], ""
    for c in {tr[0]["index"]: tr[0], tr[len(tr) // 2]["index"]: tr[len(tr) // 2]}.values():
        links = (fetch or at_home)(c["tr_id"])
        n = len(links["saver"])
        if not n:
            continue
        images = []
        for i in sorted({1, n // 2, n - 2} & set(range(n))):
            blob = get(links["saver"][i])
            images.append((blob, _mime(blob)))
        qc, model = _ask(_image_parts(QC_PROMPT.format(n=len(images)), images), models, complete, log, max_tokens=800)
        qc = _obj(qc)
        try:
            scores.append(int(qc.get("score") or 0) if qc.get("turkish") else 0)
        except (TypeError, ValueError):
            scores.append(0)
        notes.append(str(qc.get("note") or "")[:200])
    if not scores:
        return None
    meta["tr_qc"] = {"score": min(scores), "notes": notes, "model": model, "t": int(time.time())}
    store.save_meta(slug, meta)
    return meta["tr_qc"]


def import_turkish(store: MangaStore, limit: int, min_chapters: int = 15, models: list[str] | None = None,
                   log=print, scan: int = 400, status: str = "", min_ratio: float = 0.0) -> list[str]:
    """En popüler, hazır Türkçe bölümü olan mangaları ekler (çeviri yok). `limit` seriye ulaşınca durur.

    `status="completed"`: yalnız tamamlanmış seriler; `min_ratio`: Türkçe bölüm sayısının bütün bölümlere oranı en az bu
    kadar olmalı (ör. 0.8 → hikâyenin çoğu Türkçe okunabilsin)."""
    have = {(store.meta(s) or {}).get("id"): s for s in store.slugs()}
    added: list[str] = []
    for off in range(0, scan, 100):
        page = popular(100, "tr", off, status)
        stats = follows([m["id"] for m in page])
        for pos, m in enumerate(page):
            if len(added) >= limit:
                return added
            if m["id"] in have:
                slug = have[m["id"]]
            else:
                tr = turkish_count(m["id"])
                if tr < min_chapters:
                    continue
                if min_ratio and tr < min_ratio * max(1, chapter_count(m["id"])):
                    continue  # Türkçesi yarım kalmış
                slug = add(store, m["id"])
            n = mark_turkish(store, slug)
            meta = store.meta(slug) or {}
            if not status:
                meta["rank"] = off + pos + 1  # MangaDex takip sırası
            meta["follows"] = stats.get(m["id"], meta.get("follows", 0))  # sitede popülerlik
            store.save_meta(slug, meta)
            if models and "tr_qc" not in meta:
                try:
                    qc = qc_manga(store, slug, models, log=log)
                except RuntimeError as e:
                    log(f"  {slug}: denetlenemedi ({e})")
                    qc = None
                if qc and qc["score"] < 3:
                    log(f"  {slug}: Türkçesi denetimden geçmedi (puan {qc['score']}) — gizli")
            added.append(slug)
            q = (store.meta(slug) or {}).get("tr_qc")
            log(f"{len(added):3}. {meta.get('title', slug)[:50]}: {n} yeni Türkçe bölüm" + (f", denetim {q['score']}" if q else ""))
    return added


def process_chapter(store: MangaStore, slug: str, chapter: dict, models: list[str], log=print, prefer_tr: bool = True,
                    mode: str = "isaret", **kw) -> dict | None:
    """Önce hazır Türkçe (denetimden geçerse), yoksa İngilizcesinden yapay zekâ çevirisi."""
    if prefer_tr and chapter.get("tr_id"):
        data = use_turkish(store, slug, chapter, models, log=log, **kw)
        if data:
            return data
    if chapter.get("id"):
        return translate_chapter(store, slug, chapter, models, log=log, mode=mode, **kw)
    return None


def chapter_in_subprocess(store: MangaStore, slug: str, chapter: dict, models: list[str], mode: str = "ocr",
                          log=print) -> dict | None:
    """Bölümü ayrı süreçte çevirir: OCR (onnxruntime) belleği bölümden bölüme büyüyordu, günlük iş 14 bölümde 4,8 GB'a
    çıkıp OOM ile öldü. Süreç bitince bellek geri döner. Pay dolunca BudgetExhausted, çeviri olmazsa RuntimeError."""
    cmd = [sys.executable, "-m", "novel_epub.manga", "--klasor", str(store.root), "cevir", slug,
           "--ilk", str(chapter["index"]), "--son", str(chapter["index"]), "--yol", mode, "--model", ", ".join(models)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("bölüm 1 saatte bitmedi") from e
    out = (r.stdout or "") + (r.stderr or "")
    for line in out.splitlines():
        if line.startswith("  ") and ("eksik" in line or "OCR" in line):
            log(line)
    if "günlük" in out and "doldu" in out and "durdu" in out:
        raise BudgetExhausted("mangaya ayrılan günlük istek doldu")
    data = store.load(slug, chapter["index"])
    if data is None and ("durdu" in out or r.returncode):
        tail = [ln for ln in out.splitlines() if ln.strip()][-1:] or ["?"]
        raise RuntimeError(tail[0][:200])
    return data


def daily(store: MangaStore, links: list[str], models: list[str], mode: str = "ocr", log=print, add_fn=None,
          process=None, max_failures: int = 3) -> int:
    """Günlük kendi çevirimiz (kullanıcı onayı 2026-12-02): listedeki seriler öncelik sırasıyla, her seride en küçük
    çevrilmemiş bölümden başlayarak çevrilir (seri hafızası sırayla dolsun). Hazır Türkçesi olan bölümler önce ağsız
    işaretlenir, kalanlar çevrilir. Manga payı (DailyBudget) dolunca ya da modeller art arda yanıt vermeyince durur.
    Döner: çevrilen bölüm sayısı."""
    add_fn = add_fn or add
    process = process or (lambda st, sl, ch, ms, mode: chapter_in_subprocess(st, sl, ch, ms, mode, log))
    by_id = {(store.meta(s) or {}).get("id"): s for s in store.slugs()}
    done_n, fails = 0, 0
    for link in links:
        mid = manga_id(link)
        slug = by_id.get(mid)
        if not slug:
            try:
                slug = add_fn(store, link)
            except Exception as e:  # noqa: BLE001 — bir seri eklenemezse sıradakine geç
                log(f"{link}: eklenemedi ({type(e).__name__})")
                continue
            by_id[mid] = slug
            log(f"{slug}: eklendi")
            try:
                mark_turkish(store, slug)
            except Exception:  # noqa: BLE001
                pass
        meta = store.meta(slug) or {}
        done = store.translated(slug)
        for ch in sorted(meta.get("chapters") or [], key=lambda c: c["index"]):
            if ch["index"] in done:
                continue
            t0 = time.time()
            try:
                data = process(store, slug, ch, models, mode=mode)
            except BudgetExhausted as e:
                log(f"{slug} {ch['number']}: durdu ({e})")
                return done_n
            except RuntimeError as e:
                fails += 1
                log(f"{slug} {ch['number']}: çevrilemedi ({str(e)[:160]})")
                if fails >= max_failures:
                    log("art arda yanıt alınamadı; bugünlük duruldu")
                    return done_n
                break  # bu seri yarın kaldığı yerden
            fails = 0
            if data:
                done_n += 1
                n = sum(len(p.get("items") or []) for p in data["pages"])
                log(f"{slug} {ch['number']}: {len(data['pages'])} sayfa, {n} yazı ({time.time() - t0:.0f} sn)")
    return done_n


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m novel_epub.manga", description="Manga ekleme ve çevirme")
    ap.add_argument("--klasor", default="kutuphane-manga")
    ap.add_argument("--gunluk-istek", type=int, default=int(os.environ.get("NOVEL_EPUB_MANGA_DAILY", DAILY_REQUESTS)),
                    help="mangaya ayrılan günlük model isteği (0 = sınırsız; kullanıcı: en çok 200)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("populer", help="MangaDex'te en çok takip edilen ve İngilizce bölümü olanlar")
    e = sub.add_parser("ekle", help="mangayı ekler ya da bölüm listesini yeniler")
    e.add_argument("link")
    g = sub.add_parser("gunluk", help="listedeki serilerin çevrilmemiş bölümlerini sırayla, günlük payla çevirir")
    g.add_argument("liste", help="her satırda bir MangaDex bağlantısı (öncelik sırasıyla)")
    g.add_argument("--model", default=DEFAULT_MODELS)
    g.add_argument("--yol", choices=("isaret", "ocr"), default=os.environ.get("NOVEL_EPUB_MANGA_PATH", "ocr"))
    c = sub.add_parser("cevir", help="çevrilmemiş bölümleri çevirir")
    c.add_argument("slug")
    c.add_argument("--ilk", type=int, default=1)
    c.add_argument("--son", type=int, default=0)
    c.add_argument("--en-cok", type=int, default=0, help="bu çalıştırmada en çok kaç bölüm")
    c.add_argument("--model", default=os.environ.get("NOVEL_EPUB_MANGA_MODELS", DEFAULT_MODELS))
    c.add_argument("--makine", action="store_true", help="hazır Türkçe bölümü kullanma, hep İngilizcesinden çevir")
    c.add_argument("--yeniden", action="store_true", help="çevrilmiş bölümleri de baştan çevir")
    c.add_argument("--yol", choices=("isaret", "ocr"), default=os.environ.get("NOVEL_EPUB_MANGA_PATH", "ocr"),
                   help="isaret: model işaretli görselden okur; ocr: yerel OCR okur, model metni çevirir (tek istek)")
    sub.add_parser("guncelle", help="bütün mangaların bölüm listesini yeniler, yeni hazır Türkçe bölümleri işaretler")
    t = sub.add_parser("turkce", help="en popüler, hazır Türkçesi olan mangaları ekler (yapay zekâ çevirisi yok)")
    t.add_argument("--en-cok", type=int, default=50)
    t.add_argument("--en-az-bolum", type=int, default=15)
    t.add_argument("--denetim-model", default=os.environ.get("NOVEL_EPUB_MANGA_MODELS", DEFAULT_MODELS),
                   help="kalite denetimi modeli (boş: denetim yok)")
    t.add_argument("--tamamlanan", action="store_true", help="yalnız tamamlanmış seriler (Türkçesi en az %%80)")
    t.add_argument("--en-az-oran", type=float, default=None, help="Türkçe bölüm / bütün bölümler alt sınırı")
    rl = sub.add_parser("yeniden-diz", help="çevrilmiş bölümlerin dizgisini modele sormadan yeniden hesaplar")
    rl.add_argument("slug")
    rl.add_argument("--ilk", type=int, default=1)
    rl.add_argument("--son", type=int, default=0)
    dn = sub.add_parser("denetle", help="kalite denetimi yapılmamış serileri denetler")
    dn.add_argument("--model", default=os.environ.get("NOVEL_EPUB_MANGA_MODELS", DEFAULT_MODELS))
    a = ap.parse_args(argv)
    store = MangaStore(Path(a.klasor))
    global BUDGET
    BUDGET = DailyBudget(store.root / "istek-sayaci.json", a.gunluk_istek) if a.gunluk_istek else None
    if BUDGET:
        print(f"Günlük manga isteği: {BUDGET.used()} / {BUDGET.limit}")
    if a.cmd == "populer":
        for m in popular():
            print(f"{m['title'][:50]:50} {m['status'] or '':10} {m['lang']:3} https://mangadex.org/title/{m['id']}")
    elif a.cmd == "ekle":
        slug = add(store, a.link)
        meta = store.meta(slug)
        tr = sum(1 for c in meta["chapters"] if c.get("tr_id"))
        print(f"{slug}: {meta['title']} — {len(meta['chapters'])} bölüm ({tr} tanesinin hazır Türkçesi var)")
    elif a.cmd == "guncelle":
        for slug in store.slugs():
            add(store, store.meta(slug)["id"])
            print(slug, len(store.meta(slug)["chapters"]), f"+{mark_turkish(store, slug)} Türkçe")
    elif a.cmd == "turkce":
        models = [m.strip() for m in a.denetim_model.split(",") if m.strip()]
        ratio = a.en_az_oran if a.en_az_oran is not None else (0.8 if a.tamamlanan else 0.0)
        import_turkish(store, a.en_cok, a.en_az_bolum, models, status="completed" if a.tamamlanan else "", min_ratio=ratio)
    elif a.cmd == "gunluk":
        links = [ln.strip() for ln in Path(a.liste).read_text(encoding="utf-8").splitlines()
                 if ln.strip() and not ln.lstrip().startswith("#")]
        n = daily(store, links, [m.strip() for m in a.model.split(",") if m.strip()], a.yol)
        print(f"Bugün çevrilen manga bölümü: {n}" + (f" (istek {BUDGET.used()} / {BUDGET.limit})" if BUDGET else ""))
    elif a.cmd == "yeniden-diz":
        for idx in sorted(store.translated(a.slug)):
            if idx < a.ilk or (a.son and idx > a.son):
                continue
            if relayout(store, a.slug, idx):
                print(f"{a.slug} {idx}: dizgi yenilendi")
    elif a.cmd == "denetle":
        models = [m.strip() for m in a.model.split(",") if m.strip()]
        for slug in store.slugs():
            meta = store.meta(slug) or {}
            if "tr_qc" in meta or not any(c.get("tr_id") for c in meta.get("chapters") or []):
                continue
            try:
                qc = qc_manga(store, slug, models)
            except RuntimeError as e:
                print(f"{slug}: durdu ({e})")
                break
            except Exception as e:  # noqa: BLE001 — tek serinin hatası bütün denetimi durdurmasın
                print(f"{slug}: atlandı ({type(e).__name__})")
                continue
            print(f"{meta.get('title', slug)[:50]}: denetim {qc['score'] if qc else '-'}")
    else:
        meta = store.meta(a.slug)
        if not meta:
            raise SystemExit(f"{a.slug} yok")
        done = store.translated(a.slug)
        todo = [ch for ch in meta["chapters"] if ch["index"] >= a.ilk and (not a.son or ch["index"] <= a.son)
                and (a.yeniden or ch["index"] not in done)]
        if a.en_cok:
            todo = todo[:a.en_cok]
        models = [m.strip() for m in a.model.split(",") if m.strip()]
        for ch in todo:
            t0 = time.time()
            try:
                data = process_chapter(store, a.slug, ch, models, prefer_tr=not a.makine, mode=a.yol)
            except RuntimeError as e:
                print(f"Bölüm {ch['number']}: durdu ({e})")
                break
            if not data:
                print(f"Bölüm {ch['number']}: atlandı (İngilizcesi yok, hazır Türkçesi geçmedi)")
                continue
            n = sum(len(p.get("items") or []) for p in data["pages"])
            how = f"hazır Türkçe, puan {data['qc']['score']}" if data.get("source") == "tr" else f"{n} yazı"
            print(f"Bölüm {ch['number']}: {len(data['pages'])} sayfa, {how} ({data['model']}, {time.time() - t0:.0f} sn)")


if __name__ == "__main__":
    main()
